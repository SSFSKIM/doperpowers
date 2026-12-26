// The review lane on the native Workflow tool. One script, one `level` argument,
// two shapes: low/medium/high dispatch a single reviewer agent (the same rungs
// the registered `doperpowers:reviewer-<level>` agents give a direct Agent-tool
// dispatch, for contexts without this tool); xhigh/max run the panel — one
// lens-free sweep, up to five diff-derived scalpel lenses, every finder a
// reviewer agent, one binding 3-state verifier over the merged pool, and a
// fresh gap-sweep pass (verified if non-empty). Every model judgment lives in
// an agent turn; everything else is deterministic.
//
// Invoke:  Workflow({ name: "doperpowers:code-review",
//                     args: { level, base, baseCommit, headCommit } })
// plugin.json's `workflows` key registers this file under that name. A
// `scriptPath` into the plugin cache is refused: the Workflow tool's read-path
// check admits only the working directory and added directories.
//
// args:
//   level       — low | medium | high | xhigh | max (default medium)
//   base        — the base ref the branch is reviewed against ("main")     REQUIRED
//   baseCommit  — `git merge-base <base> HEAD`, resolved by the caller     REQUIRED
//   headCommit  — `git rev-parse HEAD`, resolved by the caller             REQUIRED
//   repo        — absolute path of the checkout under review when it is not the
//                 session's cwd (a worktree, a scratch repo)
//   lens        — one scalpel mandate for a single-reviewer level (optional)
//   lenses      — an array replacing the panel's derived scalpel set (optional)
//   maxLenses   — cap on panel scalpels (default per level, at most 5)
//   finderAgent — agent type for every reviewer; defaults to
//                 "doperpowers:reviewer-<level>" on single-reviewer rungs and
//                 "doperpowers:reviewer-medium" on panel levels (the rung's
//                 model and effort below override the agent's own pin per call)
//   deriverModel / deriverEffort, finderModel / finderEffort,
//   verifierModel / verifierEffort — per-lane overrides of the level's ladder
//
// The script cannot run git (workflow scripts have no filesystem), so the caller
// resolves the pin and passes both commits. Every prompt names both, so every
// lane reviews one committed range even if a ref moves while it runs, and a
// different head is a different prompt — a different replay-cache identity. The
// caller re-resolves both commits when the run returns: if either moved, the
// verdict describes a diff that no longer exists and is read as `interrupted`.

export const meta = {
  name: 'code-review',
  description: 'Engine of the doperpowers:review-code skill, which pins the range and passes the args this needs: a single reviewer (low/medium/high) or the multi-lens panel with one binding 3-state verifier and a gap sweep (xhigh/max)',
  phases: [
    { title: 'Derive', detail: 'panel levels: read the diff, write the scalpel lenses' },
    { title: 'Find', detail: 'the reviewer, or the lens-free sweep + one reviewer per lens' },
    { title: 'Verify', detail: 'panel levels: one binding verifier over the merged candidate pool' },
    { title: 'Sweep', detail: 'panel levels: fresh gap-sweep pass for unlisted defects, verified if non-empty' },
  ],
}

// ---------------------------------------------------------------- Ladder
// The level is the routing input and pins every lane; the per-lane overrides
// in args are for the benchmark and for a pin change the human asked for. Sol at
// xhigh is the rung the X1 baseline was scored on (17/17 seeded, FP 0 as the
// codex engine's production default, on GPT-5.6 Sol); it was medium then, low
// from 2026-09-25, and medium again since 2026-09-29, when sol became GPT-6.1
// Sol and low and the xhigh panel moved back to sol at high. Every lane of both
// panels is on astra since 2026-12-26, by the human's instruction; low alone
// stays on sol. The verifier never runs below its finders:
// the panel's one recorded false positive came from a verifier at high under
// finders at xhigh, and it is the only stage between a plausible candidate and a
// published finding.
const LADDER = {
  low:    { shape: 'single', finder: { model: 'sol', effort: 'high' } },
  medium: { shape: 'single', finder: { model: 'astra', effort: 'medium' } },
  high:   { shape: 'single', finder: { model: 'astra', effort: 'high' } },
  xhigh:  { shape: 'panel', maxLenses: 5,
            deriver: { model: 'astra', effort: 'high' },
            finder: { model: 'astra', effort: 'high' },
            verifier: { model: 'astra', effort: 'high' } },
  max:    { shape: 'panel', maxLenses: 5,
            deriver: { model: 'astra', effort: 'xhigh' },
            finder: { model: 'astra', effort: 'high' },
            verifier: { model: 'astra', effort: 'high' } },
}

if (!args || !args.base || !args.baseCommit || !args.headCommit) {
  throw new Error('code-review requires args.base, args.baseCommit (git merge-base <base> HEAD), and args.headCommit (git rev-parse HEAD)')
}
const level = args.level ?? 'medium'
const rung = LADDER[level]
if (!rung) throw new Error(`code-review: unknown level '${level}' (low | medium | high | xhigh | max)`)
const base = args.base
const baseCommit = args.baseCommit
const headCommit = args.headCommit
const defaultFinderAgent = rung.shape === 'single' ? `doperpowers:reviewer-${level}` : 'doperpowers:reviewer-medium'
const finderAgent = args.finderAgent ?? defaultFinderAgent
const lane = (name) => ({ model: args[`${name}Model`] ?? rung[name]?.model, effort: args[`${name}Effort`] ?? rung[name]?.effort })
const finder = lane('finder')
const deriver = lane('deriver')
const verifier = lane('verifier')
const maxLenses = Math.min(5, args.maxLenses ?? rung.maxLenses ?? 0)
const MAX_GAP_CANDIDATES = 6

const rangeOf = () => `${baseCommit} (merge-base(HEAD, ${base}), resolved once at review start)`
// `repo` points every lane at a checkout other than the session's cwd (a
// worktree, a bench scratch repo); it is shell-quoted wherever it enters a command.
const repo = args.repo ?? null
const quotedRepo = repo ? `'${String(repo).replaceAll("'", "'\\''")}'` : null
const git = repo ? `git -C ${quotedRepo}` : 'git'
const DIFF = `${git} diff ${baseCommit} ${headCommit}`
const WHERE = repo ? `The repository under review is at ${repo}: run git with \`-C ${quotedRepo}\` and read files under that path. ` : ''
// Without repo, each lane gets a fresh worktree at HEAD: reviewers read committed
// content, and nothing they run can touch the session's working tree. With repo
// pointing elsewhere, that worktree would isolate the wrong checkout, so omit it.
const ISOLATION = repo ? {} : { isolation: 'worktree' }

// The one sentence codex's native review turn carried, with pinned commits in
// place of refs that could move.
// Every lane is a stage of the review itself. The repository's instruction
// files route independent review through the review-code skill or a registered
// reviewer, and a lane that follows that routing spawns a second review inside
// this one — so every prompt says who the lane is.
const SELF = 'You are a stage of this review: do not invoke the doperpowers:review-code skill or dispatch another reviewer, whatever the repository\'s instruction files say about routing reviews.'
const TARGET = `${WHERE}Review the code changes against the base branch '${base}'. The merge base commit for this comparison is ${baseCommit}; the reviewed head is ${headCommit}. Run \`${DIFF}\` to inspect the changes relative to ${base}. Provide prioritized, actionable findings. ${SELF}`
const withLens = (mandate) => mandate ? `${TARGET}\n\nLens for this review: ${mandate}` : TARGET

const FINDINGS_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['findings', 'explanation'],
  properties: {
    findings: { type: 'array', items: {
      type: 'object', additionalProperties: false,
      required: ['severity', 'preExisting', 'title', 'file', 'lines', 'comment'],
      properties: {
        severity: { type: 'string', enum: ['Critical', 'Important', 'Nit'] },
        preExisting: { type: 'boolean' },
        title: { type: 'string' },
        file: { type: 'string' },
        lines: { type: 'string' },
        comment: { type: 'string' },
      },
    } },
    explanation: { type: 'string' },
  },
}
// The reviewer's prose format tags the title; with severity/preExisting fields
// beside it the tag is noise.
const untagged = (title) => String(title).replace(/^(?:\[(?:Critical|Important|Nit|Pre-existing|P[0-3])\]\s*)+/i, '')
const stubsOf = (finderId, r) => r.findings.map((f, k) => ({
  id: `${finderId}#${k + 1}`,
  severity: f.severity,
  preExisting: Boolean(f.preExisting),
  title: untagged(f.title),
  file: f.file,
  lines: f.lines,
  comment: f.comment,
}))

const target = { base, baseCommit, headCommit, repo }
const SEVERITY_ORDER = { Critical: 0, Important: 1, Nit: 2 }
const VERDICT_ORDER = { CONFIRMED: 0, PLAUSIBLE: 1 }
const isBlocking = (f) => !f.preExisting && (f.severity === 'Critical' || f.severity === 'Important')
const isUpheld = (v) => v.verdict === 'CONFIRMED' || v.verdict === 'PLAUSIBLE'
const rankOf = (f) => {
  if (isBlocking(f)) return SEVERITY_ORDER[f.severity]            // 0: Critical, 1: Important
  if (f.preExisting && f.severity === 'Nit') return 5             // 5: pre-existing Nit (filtered out)
  if (f.preExisting) return 2 + SEVERITY_ORDER[f.severity]        // 2: Critical+preExisting, 3: Important+preExisting
  return 4                                                        // 4: Nit
}
const compareFindings = (a, b) =>
  rankOf(a) - rankOf(b) || (VERDICT_ORDER[a.verdict] ?? 0) - (VERDICT_ORDER[b.verdict] ?? 0)

// One transport retry on a fresh agent, as the codex engine gave every leaf: a
// gateway stream that ends mid-turn is a dead lane the first time and usually a
// fine one the second. The retry carries a different label, so a resume never
// conflates the dead turn with its replacement. A second death is final.
const once = async (label, run) => {
  const first = await run(label).catch(() => null)
  if (first) return first
  log(`${label} died — one retry`)
  return run(`${label}-retry`).catch(() => null)
}

// ---------------------------------------------------------------- Single reviewer
// One reviewer at the level's model and effort; its findings are the result, its
// own explanation the verdict's. A lost reviewer is `interrupted`, never clean.

if (rung.shape === 'single') {
  log(`review (${level}: ${finder.model}/${finder.effort}) against ${base} @ ${baseCommit.slice(0, 10)} (HEAD ${headCommit.slice(0, 10)})`)
  phase('Find')
  const r = await once('reviewer', (label) => agent(withLens(args.lens ?? null),
    { ...finder, ...ISOLATION, agentType: finderAgent, schema: FINDINGS_SCHEMA, label, phase: 'Find' }))
  if (!r || !Array.isArray(r.findings)) {
    return { verdict: 'interrupted', findings: [], lenses: [], target, level,
      coverage: [{ finder: 'reviewer', lens: args.lens ?? null, status: 'dead', candidates: 0 }],
      explanation: 'the reviewer did not complete — no verdict can be asserted' }
  }
  const findings = stubsOf('reviewer', r)
    .filter((s) => !(s.preExisting && s.severity === 'Nit'))
    .map((s) => ({ ...s, sources: ['reviewer'] }))
    .sort(compareFindings)
  const blockingCount = findings.filter(isBlocking).length
  const verdict = blockingCount > 0 ? 'incorrect' : 'correct'
  log(`review verdict: ${verdict} — ${r.explanation}`)
  return { verdict, findings, lenses: args.lens ? [args.lens] : [], target, level,
    coverage: [{ finder: 'reviewer', lens: args.lens ?? null, status: 'ok', candidates: findings.length }],
    explanation: r.explanation }
}

// ---------------------------------------------------------------- Derive

// A dead deriver is a lost review surface, not evidence that this diff warranted
// no scalpels. Finder rows join the same coverage account after the Find phase.
const coverage = []

const DERIVER_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['lenses'],
  properties: { lenses: { type: 'array', items: { type: 'string' } } },
}

const DERIVER_PROMPT = `${WHERE}You are preparing a multi-reviewer code-review panel for the diff between ${rangeOf()} and ${headCommit} (HEAD, resolved once at panel start) in this repository. Run \`${DIFF} --stat\` and skim the largest hunks with \`${DIFF}\`. Never modify the repository. ${SELF}

Write between 0 and ${maxLenses} scalpel lens mandates. Each mandate is at most two simple sentences naming one structural risk surface of this diff (example of the calibre required: "Pay attention to authorization and actor-identity assumptions in the changed API routes."). A separate lens-free reviewer already sweeps everything, so a mandate must earn its slot: fewer, sharper mandates beat coverage padding — a small single-concern diff deserves zero or one. Consider, only where this diff actually raises them: changed-logic accuracy, cross-file contract impact, behavior lost with removed or moved code, security surface, performance and resources, and high-bar structural design (only where a materially simpler design eliminates significant complexity, wrong module boundaries, duplicated sources of truth, unnecessary indirection, or a fragile bandaid / special case layered on shared infrastructure instead of fixing the root cause at the right depth).`

phase('Derive')
let lenses = args.lenses
if (!Array.isArray(lenses)) {
  const derived = await once('lens-deriver', (label) => agent(DERIVER_PROMPT, { ...deriver, ...ISOLATION, schema: DERIVER_SCHEMA, label, phase: 'Derive' }))
  lenses = derived ? derived.lenses : []
  if (!derived) {
    coverage.push({ finder: 'lens-deriver', lens: null, status: 'dead', candidates: 0 })
    log('lens-deriver died — coverage is incomplete; running the sweep alone')
  }
}
lenses = lenses.slice(0, maxLenses).map((l) => String(l).trim()).filter(Boolean)
log(`panel (${level}: finders ${finder.model}/${finder.effort}, verifier ${verifier.model}/${verifier.effort}): sweep + ${lenses.length} scalpel(s) against ${base} @ ${baseCommit.slice(0, 10)} (HEAD ${headCommit.slice(0, 10)})`)

// ---------------------------------------------------------------- Find

const finders = [
  { finderId: 'sweep', mandate: null },
  ...lenses.map((mandate, i) => ({ finderId: `scalpel-${i + 1}`, mandate })),
]

// All finders at once. The barrier is real: the verifier deduplicates across
// lanes, so it needs the whole pool. `parallel` turns a dead worker into null
// rather than losing the panel, and the array stays index-aligned with finders.
phase('Find')
const reviews = await parallel(finders.map(({ finderId, mandate }) => () =>
  once(finderId, (label) => agent(withLens(mandate),
    { ...finder, ...ISOLATION, agentType: finderAgent, schema: FINDINGS_SCHEMA, label, phase: 'Find' }))))

// Add the finder rows to the panel's coverage account. A lane that died is
// named as such: the verifier only ever sees the pool, so a lost finder with no
// coverage row would read downstream as a lane that found nothing.
const pool = []
reviews.forEach((r, i) => {
  const { finderId, mandate } = finders[i]
  if (!r || !Array.isArray(r.findings)) { coverage.push({ finder: finderId, lens: mandate, status: 'dead', candidates: 0 }); return }
  const stubs = stubsOf(finderId, r)
  coverage.push({ finder: finderId, lens: mandate, status: 'ok', candidates: stubs.length })
  pool.push(...stubs)
})
log(`pool: ${pool.length} candidate(s) from ${coverage.filter((c) => c.finder !== 'lens-deriver' && c.status === 'ok').length}/${finders.length} lanes`)

// ---------------------------------------------------------------- Verify

const VERIFIER_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['verdicts'],
  properties: { verdicts: { type: 'array', items: {
    type: 'object', additionalProperties: false,
    required: ['id', 'verdict', 'duplicateOf', 'severity', 'preExisting', 'comment'],
    properties: {
      id: { type: 'string' },
      verdict: { type: 'string', enum: ['CONFIRMED', 'PLAUSIBLE', 'REFUTED'] },
      // null = not a duplicate / no severity or preExisting on a refuted finding.
      duplicateOf: { type: ['string', 'null'] },
      severity: { type: ['string', 'null'], enum: ['Critical', 'Important', 'Nit', null] },
      preExisting: { type: ['boolean', 'null'] },
      comment: { type: 'string' },
    },
  } } },
}

// The verifier's contract, checked in code rather than trusted: exactly one
// verdict per candidate, and a duplicateOf graph that resolves — no phantom
// target, no duplicate of something refuted, no cycle. `existingIds` names
// already-upheld primary root findings when verifying a gap-sweep batch.
function checkPostconditions(verdicts, batch, existingIds = new Set()) {
  const errs = []
  const ids = new Set(batch.map((s) => s.id))
  const seen = new Map()
  for (const v of verdicts) {
    if (!ids.has(v.id)) errs.push(`phantom id ${v.id}`)
    seen.set(v.id, (seen.get(v.id) ?? 0) + 1)
  }
  for (const s of batch) if (!seen.has(s.id)) errs.push(`missing verdict for ${s.id}`)
  for (const [id, n] of seen) if (n > 1) errs.push(`duplicate verdict for ${id}`)
  const byId = new Map(verdicts.map((v) => [v.id, v]))
  for (const v of verdicts) {
    if (isUpheld(v)) {
      if (v.severity === null) errs.push(`upheld verdict for ${v.id} missing severity`)
      if (v.preExisting === null) errs.push(`upheld verdict for ${v.id} missing preExisting`)
    }
    if (!v.duplicateOf) continue
    if (existingIds.has(v.duplicateOf)) continue
    const target = byId.get(v.duplicateOf)
    if (!target) { errs.push(`duplicateOf ${v.duplicateOf} does not exist`); continue }
    if (target.verdict === 'REFUTED') errs.push(`duplicateOf targets refuted ${v.duplicateOf}`)
    let hops = 0, cur = target
    while (cur?.duplicateOf && !existingIds.has(cur.duplicateOf) && hops++ < verdicts.length) {
      cur = byId.get(cur.duplicateOf)
    }
    if (cur?.duplicateOf && !existingIds.has(cur.duplicateOf)) {
      errs.push(`duplicateOf cycle at ${v.id}`)
    }
  }
  return errs
}

// A candidate id is prefixed with the finder that raised it, so the roster
// tells the verifier what each reviewer was pointed at: a claim from a mandated
// lens reads differently from the same claim raised unprompted by the sweep.
const lensRoster = () => finders
  .map(({ finderId, mandate }) => `- ${finderId}: ${mandate ?? '(lens-free sweep)'}`)
  .join('\n')

const buildVerifierPrompt = (batch, { existingFindings = [], isGapSweep = false } = {}) => {
  const existingSection = existingFindings.length > 0
    ? `\n\nAlready-verified findings from earlier in this review (do not return verdicts for these ids; if a new candidate duplicates one of them, set duplicateOf to its id):\n${JSON.stringify(existingFindings, null, 2)}`
    : ''
  const rosterSection = isGapSweep
    ? '- gap-sweep: fresh second-pass sweep for unlisted defects'
    : lensRoster()

  return `${WHERE}You are the binding verifier of a multi-reviewer code-review panel. The candidate findings below came from independent reviewers of the diff against ${rangeOf()} at the reviewed head ${headCommit} — run \`${DIFF}\` and re-inspect the code (including enclosing functions and call sites) yourself before judging. Never modify the repository. ${SELF}

For every candidate id return exactly one verdict:
- CONFIRMED: you can name either (a) the concrete failure scenario (inputs/state and wrong output or crash, citing the code), or (b) for a structural design finding, the materially simpler design and its concrete pre-merge payoff (eliminating significant complexity, wrong module boundaries, duplicated sources of truth, unnecessary indirection, or a fragile bandaid / special case layered on shared infrastructure instead of fixing the root cause at the right depth — not style preferences or alternative abstractions of similar complexity).
- PLAUSIBLE: the defect mechanism is established in the code, though the runtime trigger is uncertain (concurrency race, cold cache, missing optional field, error handler, boundary off-by-one, retry/partial failure, config/env state). State the mechanism and what condition would confirm it. Do not refute an established mechanism solely because its runtime trigger is uncertain.
- REFUTED: factually wrong (quote the actual line), provably impossible from types/constants/invariants (show it), already guarded in this diff (cite the guard), unsupported by the code or available contracts (no established mechanism), required by a binding spec/contract (note: a deliberate implementation choice still qualifies as a structural finding when it meets (b)), a pre-existing Nit or audit of unrelated code outside touched/enclosing functions, or pure style with no observable effect.

For upheld findings (CONFIRMED or PLAUSIBLE), assign:
- severity: Critical (blocks merge — definite bug, security/data-integrity hazard, or broken core contract on realistic paths), Important (should fix before merge — meaningful defect under narrower conditions or high-bar structural issue), or Nit (optional, non-blocking). Set null on REFUTED.
- preExisting: false if this change introduced, re-exposed, or worsened the defect; true only for an untouched Critical or Important defect in adjacent/enclosing code that predates this change (uphold genuine Critical/Important pre-existing bugs with preExisting: true rather than refuting them; refute pre-existing Nits). Set null on REFUTED.
- duplicateOf: id of the strongest formulation if this is a true duplicate (null otherwise).
- comment: your evidence plus a concrete fix (or what to check if uncertain).

The reviewers, and the lens each was given (a candidate id carries its reviewer's label):
${rosterSection}${existingSection}

Candidates (JSON):
${JSON.stringify(batch, null, 2)}`
}

// The repair is a FRESH agent — it knows nothing the prompt omits: not its role,
// not the range, not what CONFIRMED/PLAUSIBLE means — and its answer is binding
// when it passes, so it carries the whole contract with the violation on top.
const buildRepairPrompt = (errs, prompt) =>
  `A previous verifier's verdict set violated the contract: ${errs.join('; ')}. The full contract follows again, unchanged.

${prompt}

Return the full corrected verdicts array, covering every candidate id exactly once.`

async function verifyBatch(batch, { labelPrefix, phaseName, existingFindings = [], isGapSweep = false }) {
  if (batch.length === 0) return []
  const existingIds = new Set(existingFindings.map((f) => f.id))
  const prompt = buildVerifierPrompt(batch, { existingFindings, isGapSweep })
  const opts = { ...verifier, ...ISOLATION, schema: VERIFIER_SCHEMA, phase: phaseName }
  const attempt = await agent(prompt, { ...opts, label: labelPrefix }).catch(() => null)
  const errs = attempt ? checkPostconditions(attempt.verdicts, batch, existingIds) : [`${labelPrefix} died`]
  if (errs.length === 0) return attempt.verdicts
  log(`${labelPrefix} postconditions failed: ${errs.join('; ')} — one repair round`)
  const retry = await agent(buildRepairPrompt(errs, prompt), { ...opts, label: `${labelPrefix}-repair` }).catch(() => null)
  const errs2 = retry ? checkPostconditions(retry.verdicts, batch, existingIds) : [`${labelPrefix} repair died`]
  if (errs2.length === 0) return retry.verdicts
  log(`${labelPrefix} repair failed: ${errs2.join('; ')}`)
  return null
}

// `verified` is three-state: the verdicts, an empty array when there was nothing
// to judge, or null when the verifier could not be made to honour its contract —
// rendered below as an interrupted panel, never as a partially-trusted set.
phase('Verify')
const verified = await verifyBatch(pool, { labelPrefix: 'verifier', phaseName: 'Verify' })

// Unjudged candidates are not findings — nobody re-inspected them — but they are
// the only thing this run produced, so they ride along raw.
if (verified === null) {
  return { verdict: 'interrupted', findings: [], coverage, lenses, pool, target, level,
    explanation: 'verifier did not produce a contract-valid verdict set; raw candidate pool attached' }
}

const primaryById = new Map(verified.map((v) => [v.id, v]))
const stubById = new Map(pool.map((s) => [s.id, s]))
// A duplicate may point at another duplicate — the postconditions forbid a cycle
// and a refuted target, not a chain — so credit follows the chain to its root.
const rootOf = (v, map) => {
  let cur = v
  while (cur.duplicateOf) {
    if (!map.has(cur.duplicateOf)) return cur.duplicateOf
    cur = map.get(cur.duplicateOf)
  }
  return cur.id
}
// Keep the strongest upheld classification in a duplicate group together with its
// matching title, location, and evidence, while preserving the group's id and sources.
const promoteIfStronger = (target, v, stub) => {
  if (v.preExisting && v.severity === 'Nit') return
  const candidate = { verdict: v.verdict, severity: v.severity, preExisting: v.preExisting }
  if (compareFindings(candidate, target) < 0) {
    target.verdict = v.verdict
    target.severity = v.severity
    target.preExisting = v.preExisting
    target.title = stub.title
    target.file = stub.file
    target.lines = stub.lines
    target.comment = v.comment
  }
}
// Resolve a verified batch into deduplicated findings (or promote into `existingById`
// when a duplicate targets an already-verified finding from an earlier pass).
// Only upheld verdicts contribute sources or promotions: a REFUTED duplicate is
// the verifier saying "the same claim, and it is wrong" in one breath.
function resolveBatch(verdictsList, verdictsById, stubsById, existingById = new Map()) {
  const groups = new Map()
  for (const v of verdictsList) {
    if (!isUpheld(v)) continue
    const rootId = rootOf(v, verdictsById)
    if (!groups.has(rootId)) groups.set(rootId, [])
    groups.get(rootId).push(v)
  }
  const added = []
  for (const [rootId, members] of groups) {
    const existing = existingById.get(rootId)
    if (existing) {
      for (const m of members) {
        const src = m.id.split('#')[0]
        if (!existing.sources.includes(src)) existing.sources.push(src)
        promoteIfStronger(existing, m, stubsById.get(m.id))
      }
      continue
    }
    const rootV = verdictsById.get(rootId)
    const rootStub = stubsById.get(rootId)
    const entry = {
      id: rootId, verdict: rootV.verdict, severity: rootV.severity, preExisting: rootV.preExisting,
      title: rootStub.title, file: rootStub.file, lines: rootStub.lines, comment: rootV.comment,
      sources: [...new Set(members.map((m) => m.id.split('#')[0]))],
    }
    for (const m of members) {
      if (m.id !== rootId) promoteIfStronger(entry, m, stubsById.get(m.id))
    }
    if (!(entry.preExisting && entry.severity === 'Nit')) added.push(entry)
  }
  return added
}

const primaryFindings = resolveBatch(verified, primaryById, stubById)

// ---------------------------------------------------------------- Sweep (Gap Sweep)
// One fresh reviewer pass seeing the verified list, looking ONLY for unlisted
// defects. Verified if non-empty so every published panel finding stays
// independently verified; zero extra verify calls when nothing new turns up.

const GAP_SWEEP_PROMPT = `${WHERE}You are performing a targeted gap sweep at the end of a multi-reviewer code review against ${rangeOf()} at the reviewed head ${headCommit}. Run \`${DIFF}\` and inspect enclosing functions. Never modify the repository. ${SELF}

Already-identified findings (do NOT re-derive, re-confirm, or rephrase any of these):
${primaryFindings.length > 0 ? JSON.stringify(primaryFindings, null, 2) : '(none)'}

Look ONLY for real defects not already listed above. Focus on what first passes tend to miss:
- guards, validations, or error paths dropped when code was moved, extracted, or replaced
- flipped config defaults, ordering/timing regressions, or subtle boundary/off-by-one conditions
- language/runtime footguns (falsy-zero, mutable defaults, late-binding closures, lock-scope shrinks, missing await, unescaped regex metachars)
- setup/teardown asymmetry or broken assertions in tests

Return up to ${MAX_GAP_CANDIDATES} genuinely new findings. If nothing new qualifies, return an empty findings array — do not pad.`

phase('Sweep')
const gapResult = await once('gap-sweep', (label) => agent(GAP_SWEEP_PROMPT,
  { ...finder, ...ISOLATION, agentType: finderAgent, schema: FINDINGS_SCHEMA, label, phase: 'Sweep' }))

let gapPool = []
let gapVerified = []
if (!gapResult || !Array.isArray(gapResult.findings)) {
  coverage.push({ finder: 'gap-sweep', lens: 'gap-sweep', status: 'dead', candidates: 0 })
  log('gap-sweep died — coverage is incomplete')
} else {
  gapPool = stubsOf('gap-sweep', gapResult)
  coverage.push({ finder: 'gap-sweep', lens: 'gap-sweep', status: 'ok', candidates: gapPool.length })
  if (gapPool.length === 0) {
    log('gap-sweep: 0 new candidates — skipping extra verification')
  } else {
    log(`gap-sweep: ${gapPool.length} new candidate(s) — verifying`)
    gapVerified = await verifyBatch(gapPool, {
      labelPrefix: 'gap-verifier',
      phaseName: 'Sweep',
      existingFindings: primaryFindings,
      isGapSweep: true,
    })
    if (gapVerified === null) {
      coverage.push({ finder: 'gap-verifier', lens: 'gap-sweep-verify', status: 'dead', candidates: gapPool.length })
    }
  }
}

// ---------------------------------------------------------------- Assemble
// Every judgement has been made — the finders raised, the verifier ruled,
// gap-sweep checked for misses, coverage recorded what the panel got. What is
// left is honesty: which losses a verdict is still allowed to stand on top of.

const findings = primaryFindings.map((f) => ({ ...f, sources: [...f.sources] }))
const findingById = new Map(findings.map((f) => [f.id, f]))

if (Array.isArray(gapVerified) && gapVerified.length > 0) {
  const gapById = new Map(gapVerified.map((v) => [v.id, v]))
  const gapStubById = new Map(gapPool.map((s) => [s.id, s]))
  findings.push(...resolveBatch(gapVerified, gapById, gapStubById, findingById))
}

findings.sort(compareFindings)

const sweepDead = coverage.some((c) => c.finder === 'sweep' && c.status !== 'ok')
const gapVerifierDead = gapVerified === null
const lostLenses = coverage.filter((c) => c.status !== 'ok')
const blocking = findings.filter(isBlocking)

let verdict = blocking.length > 0 ? 'incorrect' : 'correct'
let explanation = blocking.length > 0
  ? `blocking: ${blocking.slice(0, 3).map((f) => f.title).join('; ')}`
  : findings.length > 0
    ? `no blocking findings (${findings.length} non-blocking: nit/pre-existing)`
    : 'no confirmed or plausible findings'

// An empty (or non-blocking-only) verdict set means two different things — every
// lane reported and found no blockers, or the lanes that would have found one
// never reported. Only coverage tells them apart, so a clean verdict is asserted
// only when nothing was lost. A lost lane beside a blocking finding costs the
// panel its claim to completeness, never a real defect.
if (verdict === 'correct' && lostLenses.length > 0) {
  verdict = 'interrupted'
  explanation = `coverage incomplete (${lostLenses.map((c) => c.finder).join(', ')}) — a clean verdict cannot be asserted`
}
if (verdict === 'incorrect' && lostLenses.length > 0) {
  explanation += `; coverage partial: ${lostLenses.map((c) => c.finder).join(', ')}`
}
// The sweep is the only lane that reads the whole diff, so without it the panel
// cannot say what it missed: losing it fails the ROUND, whatever the scalpels
// confirmed. Interrupted withholds the claim of completeness, not the evidence.
if (sweepDead || gapVerifierDead) {
  verdict = 'interrupted'
  const reasons = []
  if (sweepDead) reasons.push('the lens-free sweep did not complete')
  if (gapVerifierDead) reasons.push('gap-sweep verifier did not produce a contract-valid verdict set; raw gap candidates attached')
  explanation = reasons.join('; ') +
    (findings.length > 0 ? `; ${findings.length} verified finding(s) attached as partial evidence` : '')
}
// A whole panel that found nothing is the shape a mis-aimed diff also makes.
if (verdict === 'correct' && pool.length === 0 && gapPool.length === 0) {
  explanation += ' (note: every finder returned zero findings — verify the diff target is what you intended)'
}
log(`panel verdict: ${verdict} — ${explanation}`)
const result = { verdict, findings, coverage, lenses, explanation, target, level }
if (gapVerifierDead) result.pool = gapPool
return result
