import type { EngineInterface, On, SessionMessage, ToolCallArgs } from 'claude-code'

import {
  APPEAL_DESCRIPTION,
  APPEAL_DESCRIPTION_AUTO,
  APPEAL_FALLBACK_MODEL,
  APPEAL_MODEL,
  APPEAL_SCHEMA,
  AUTO_ARGUMENT,
  JUDGE_SYSTEM,
  JUDGE_SYSTEM_AUTO,
  NO_PASS,
  REPORT_DAYS,
  RESERVED,
  SUGGEST_SYSTEM,
  TRUSTED_SOURCES,
  type ApiView,
  type Block,
  type CheckVerdict,
  type EvidenceParts,
  type Ledger,
  type LogEvent,
  type Relay,
  type Verdict,
  aggregate,
  appealCheck,
  applyRuling,
  autoRulingText,
  bashGeneration,
  bashStale,
  blockNotice,
  blockReason,
  bumpEpoch,
  canRelay,
  carriesHandle,
  endPass,
  isAppealable,
  judgePrompt,
  logLine,
  newLedger,
  nonTextBlocks,
  oversized,
  parseRuling,
  passCovers,
  passKey,
  recordBlock,
  recordFailure,
  relayHeldBy,
  reportText,
  rulingText,
  settingsEvidence,
  startBash,
  suggestPrompt,
  takePass,
} from './appeal-judge'
import type { AskSnapshot } from '../../sminos/types/sminos'

/**
 * The tool as the model names it, `mcp__<plugin>__<name>` with the plugin's
 * manifest name; written out so the engine's scan reads the matchers.
 */
export const APPEAL = 'mcp__doperpowers__appeal'

/**
 * The sminos plugin's ask snapshot (its types/sminos.d.ts): the session's
 * async asks, and how many times the human answered. Read for the judge's
 * evidence, and observed as it is written, since an answer reaches the model
 * through no prompt. Undefined where sminos is not loaded: no asks, no answers.
 */
const ASK = { plugin: 'sminos', key: 'ask' } as const

/** The snapshot's answered count, 0 for a value of no shape this reads (none written). */
const answeredOf = (value: unknown) => (isSnapshot(value) ? value.answered : 0)
const isSnapshot = (value: unknown): value is AskSnapshot =>
  value !== null && typeof value === 'object' && (value as { shape?: unknown }).shape === 2 && typeof (value as { answered?: unknown }).answered === 'number'

/**
 * A tool call's own arguments, as the engine reconstructs them: the envelope
 * fields off, and an argument whose name collided with one of them, which
 * the engine moved under `$shadowed`, put back.
 */
function toolInput(e: Record<string, unknown>): Record<string, unknown> {
  const own = Object.fromEntries(Object.entries(e).filter(([k]) => !RESERVED.has(k)))
  const shadowed = e.$shadowed
  return shadowed !== null && typeof shadowed === 'object' && !Array.isArray(shadowed) ? { ...own, ...(shadowed as Record<string, unknown>) } : own
}

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

/** Whether every block goes to the judge as it happens; `DOPERPOWERS_AUTO_APPEAL=0` turns it off. */
const autoAppealOn = async ($: EngineInterface) => (await $.env.get('DOPERPOWERS_AUTO_APPEAL'))?.trim() !== '0'

const judgeModel = async ($: EngineInterface) => (await $.env.get('DOPERPOWERS_APPEAL_MODEL')) ?? APPEAL_MODEL

/** The judge model asked once more when the first gives no ruling; `DOPERPOWERS_APPEAL_FALLBACK_MODEL=` (empty) turns it off. */
const fallbackModel = async ($: EngineInterface) => {
  const named = (await $.env.get('DOPERPOWERS_APPEAL_FALLBACK_MODEL'))?.trim() ?? APPEAL_FALLBACK_MODEL
  return named === '' ? undefined : named
}

/**
 * The session's ledger, and its log: one file per session, seeded from what
 * the file held at start and rewritten whole on each event, the writes in
 * order. Module memory: a hot reload forgets open blocks and passes.
 */
let ledger: Ledger = newLedger()
let log: { path: string; lines: string[]; writing: Promise<void> } | undefined
/** The ask snapshot's answered count when last read: a write that grows it ends the passes. */
let answered = 0
/**
 * The calls the appeal is relaying now, by pass key, each to its block: the
 * pass the relay spends is logged as `relayed` or `no-relay`, not `used`, and
 * a relay its pass no longer answers is refused rather than left at an ask,
 * which the engine never resolves for a plugin's call (2.1.321, 2.1.322).
 */
const relaying = new Map<string, string>()

/** What refuses a relayed call whose grant's pass no longer covers it. */
const RELAY_UNCOVERED = (block: string) => ({
  decision: 'deny' as const,
  reason: `The grant of appeal ${block} no longer covers this call: a prompt or an answer arrived, or the directory changed, after the ruling. Run it again if it is still wanted.`,
})

/** Forgets them all; for tests, which share this module. */
export function resetAppeal() {
  ledger = newLedger()
  log = undefined
  answered = 0
  relaying.clear()
}

async function record($: EngineInterface, event: LogEvent) {
  if (log === undefined) {
    return
  }
  const own = log
  own.lines.push(logLine(await $.clock.now(), event))
  // Each write waits for the one before it, so a later event's snapshot is
  // never overwritten by an earlier one's finishing last.
  own.writing = own.writing.then(() => $.fs.write(own.path, `${own.lines.join('\n')}\n`)).catch((error: unknown) => {
    $.ui.log(`appeal: the log could not be written: ${message(error)}`)
  })
  await own.writing
}

/**
 * Session start: the log, with the events a file of this session already
 * holds (a reload, a resume), and the tool, in every loop. A headless run in
 * auto mode is blocked too, so no `isInteractive` matcher.
 */
export async function appealStart($: EngineInterface) {
  const home = await $.env.get('HOME')
  if (home !== undefined) {
    const path = `${home}/.claude/appeals/${await $.session.id()}.jsonl`
    let lines: string[] = []
    try {
      if (await $.fs.exists(path)) {
        lines = (await $.fs.read(path)).split('\n').filter((l) => l.trim() !== '')
      }
    } catch (error) {
      $.ui.log(`appeal: the log could not be read: ${message(error)}`)
    }
    log = { path, lines, writing: Promise.resolve() }
  }
  // Growth is measured from here: a module started into a session the human
  // already answered in (a reload) ends no pass for what came before it.
  try {
    answered = answeredOf((await $.state.get(ASK)).value)
  } catch (error) {
    $.ui.log(`appeal: the asks could not be read: ${message(error)}`)
  }
  const description = (await autoAppealOn($)) ? APPEAL_DESCRIPTION_AUTO : APPEAL_DESCRIPTION
  await $.tool.register({ name: 'appeal', description, inputSchema: APPEAL_SCHEMA })
  await $.command.register({ name: 'appeals', description: 'The auto-mode blocks appealed in the last 30 days, and the autoMode entries the grants suggest.' })
}

/**
 * `/appeals`: every session's log from the last 30 days, the counts and the
 * grants, and — when there are grants — the entries the judge model would
 * add to the user's autoMode settings, printed for the person to apply.
 */
export async function appealsReport($: EngineInterface): Promise<string> {
  const home = await $.env.get('HOME')
  if (home === undefined) {
    return 'No appeal log: HOME is not set.'
  }
  const dir = `${home}/.claude/appeals`
  const since = (await $.clock.now()) - REPORT_DAYS * 24 * 60 * 60 * 1000
  const files: { text: string }[] = []
  if (await $.fs.exists(dir)) {
    for (const entry of await $.fs.list(dir)) {
      if (entry.kind === 'file' && entry.name.endsWith('.jsonl') && entry.mtimeMs >= since) {
        files.push({ text: await $.fs.read(`${dir}/${entry.name}`) })
      }
    }
  }
  const report = aggregate(files)
  let suggestions: string | undefined
  if (report.grants.length > 0) {
    const user = (await $.settings.read({ source: 'user' })) as { autoMode?: unknown }
    const reply = await $.model.complete({
      model: await judgeModel($),
      system: SUGGEST_SYSTEM,
      prompt: suggestPrompt(report, user.autoMode),
      effort: 'high',
      maxTokens: 4000,
      timeoutMs: 120_000,
    })
    suggestions = reply.isAnswered ? reply.text : `(no suggestions: the model gave no answer — ${reply.reason})`
  }
  return reportText(report, suggestions)
}

/**
 * The user's standing words the judge reads: the instruction files (each
 * skipped when absent) and, source by source, the settings the classifier
 * itself trusts.
 */
async function instructions($: EngineInterface): Promise<{ name: string; text: string }[]> {
  const home = await $.env.get('HOME')
  const root = await $.session.root()
  const paths = [
    ...(home === undefined ? [] : [{ path: `${home}/.claude/CLAUDE.md`, name: `${home}/.claude/CLAUDE.md (the user's own)` }]),
    { path: `${root}/CLAUDE.md`, name: `${root}/CLAUDE.md (in the repository)` },
    { path: `${root}/CLAUDE.local.md`, name: `${root}/CLAUDE.local.md (in the repository, untracked)` },
  ]
  // A file that is absent is skipped; one that is there and cannot be read
  // may hold a standing boundary: no evidence, no ruling (the throw fails
  // the appeal).
  const found: { name: string; text: string }[] = []
  for (const { path, name } of paths) {
    try {
      if (await $.fs.exists(path)) {
        found.push({ name, text: await $.fs.read(path) })
      }
    } catch (error) {
      throw new Error(`${path} could not be read: ${message(error)}`)
    }
  }
  // A trusted source that cannot be read may hold a deny rule the judge must
  // see: no evidence, no ruling (the caller fails the appeal on the throw).
  for (const source of TRUSTED_SOURCES) {
    try {
      found.push(...settingsEvidence(source, (await $.settings.read({ source })) as Record<string, unknown>))
    } catch (error) {
      throw new Error(`the ${source} settings could not be read: ${message(error)}`)
    }
  }
  return found
}

/** The evidence the judge reads for this block, gathered from the engine. */
async function evidence($: EngineInterface, block: Block, argument: string): Promise<EvidenceParts> {
  // sminos's value, read as another plugin's: whatever the engine does with
  // the read, the appeal goes on, with no answers if none can be read.
  let value: unknown
  try {
    value = (await $.state.get(ASK)).value
  } catch (error) {
    $.ui.log(`appeal: the asks could not be read: ${message(error)}`)
  }
  const answers = (isSnapshot(value) ? value.asks : [])
    .filter((ask) => ask.status === 'answered' && ask.answer !== undefined)
    .map((ask) => ({ questions: ask.questions.map((q) => q.question), answer: ask.answer ?? '' }))
  const main = await $.session.messages()
  const agent = block.agentId === undefined ? undefined : await $.session.messages({ agentId: block.agentId })
  // The API form carries what the engine delivered into a running turn,
  // which no row holds (appeal-judge.tsx's ApiView).
  const mainApi = await $.session.messages({ as: 'api' })
  const agentApi = block.agentId === undefined ? undefined : await $.session.messages({ as: 'api', agentId: block.agentId })
  return {
    block,
    argument,
    instructions: await instructions($),
    answers,
    main,
    agent: agent as readonly SessionMessage[] | { deny: string } | undefined,
    mainApi: mainApi as ApiView,
    agentApi: Array.isArray(agentApi) ? (agentApi as ApiView) : undefined,
  }
}

/**
 * A block judged: its ruling, by `model` (the fallback's, with `fellBack` the
 * configured one's failure, when that gave none), why neither gave one, or
 * `stale` when a prompt or an answer arrived after `epoch` while it read.
 */
type Judged =
  | { kind: 'ruled'; verdict: Verdict; response: string; model: string; fellBack?: { model: string; reason: string }; durationMs: number; now: number; usage: unknown }
  | { kind: 'failed'; reason: string }
  | { kind: 'stale' }

/** One model's ruling on the prompt, or why it gave none. */
async function ask($: EngineInterface, model: string, system: string, prompt: string): Promise<{ verdict: Verdict; response: string; usage: unknown } | { reason: string }> {
  let reply: Awaited<ReturnType<EngineInterface['model']['complete']>>
  try {
    reply = await $.model.complete({ model, system, prompt, effort: 'high', maxTokens: 8000, timeoutMs: 180_000 })
  } catch (error) {
    return { reason: message(error) }
  }
  if (!reply.isAnswered) {
    return { reason: reply.reason === 'api-error' ? `api-error ${reply.status ?? ''}`.trim() : reply.reason }
  }
  const ruling = parseRuling(reply.text)
  return ruling === undefined ? { reason: 'the judge gave no verdict' } : { ...ruling, usage: reply.usage }
}

/**
 * The judge on a block: the configured model, and when it gives no ruling,
 * the fallback model once on the same prompt. Evidence that cannot be read
 * is no model's failure: no ruling, and no fallback.
 */
async function judge($: EngineInterface, block: Block, argument: string, system: string, epoch: number): Promise<Judged> {
  const model = await judgeModel($)
  const fallback = await fallbackModel($)
  const started = await $.clock.now()
  let prompt: string
  try {
    prompt = judgePrompt(await evidence($, block, argument))
  } catch (error) {
    return { kind: 'failed', reason: message(error) }
  }
  let ruled = model
  let fellBack: { model: string; reason: string } | undefined
  // After each model's read, staleness first: a fallback reading a prompt
  // already stale is wasted, and a stale failure is the caller's to read afresh.
  let answer = await ask($, model, system, prompt)
  if (ledger.epoch !== epoch) {
    return { kind: 'stale' }
  }
  if ('reason' in answer && fallback !== undefined) {
    fellBack = { model, reason: answer.reason }
    ruled = fallback
    const second = await ask($, fallback, system, prompt)
    if (ledger.epoch !== epoch) {
      return { kind: 'stale' }
    }
    answer = 'reason' in second ? { reason: `${answer.reason}; the fallback ${fallback}: ${second.reason}` } : second
  }
  if ('reason' in answer) {
    return { kind: 'failed', reason: answer.reason }
  }
  const now = await $.clock.now()
  // After the last await before the pass is installed: a prompt, or an
  // answer to a question, that arrived since the appeal began makes the
  // evidence stale.
  if (ledger.epoch !== epoch) {
    return { kind: 'stale' }
  }
  return { kind: 'ruled', verdict: answer.verdict, response: answer.response, model: ruled, ...(fellBack !== undefined && { fellBack }), durationMs: now - started, now, usage: answer.usage }
}

const STALE = 'a prompt or an answer arrived while the judge was reading, so its evidence is stale'

/**
 * The automatic appeal of a block just made, in the blocked call's own hook:
 * what its result tells the model. A grant leaves the pass and runs nothing,
 * in any loop: the agent re-runs the call if it still wants it. Stale
 * evidence is read afresh once; a second stale read, or a judge that gives
 * no ruling, leaves the block to the agent's own appeal. A call too large to
 * review, or a Bash block another Bash command made stale meanwhile (its
 * shell may have moved), is refused as the agent's appeal would be.
 */
async function autoAppeal($: EngineInterface, block: Block): Promise<string> {
  // Refused before any judge, by hand too: no appeal to offer.
  const large = oversized(block)
  if (large !== undefined) {
    await record($, { event: 'no-ruling', block: block.id, reason: large, auto: true })
    return `Auto mode block ${block.id}. It cannot be appealed: ${large}`
  }
  let reason = STALE
  for (let attempt = 0; attempt < 2; attempt++) {
    const epoch = ledger.epoch
    const judged = await judge($, block, AUTO_ARGUMENT, JUDGE_SYSTEM_AUTO, epoch)
    // Whatever the judge said, an appeal by hand would be refused as stale.
    if (block.tool === 'Bash' && block.bashGen !== bashGeneration(ledger, block.agentId)) {
      const stale = bashStale(block.id)
      await record($, { event: 'no-ruling', block: block.id, reason: stale, auto: true })
      return `Auto mode block ${block.id}. Its automatic appeal could not rule: ${stale}`
    }
    if (judged.kind === 'failed') {
      reason = judged.reason
      break
    }
    if (judged.kind === 'stale') {
      continue
    }
    applyRuling(ledger, block, judged.verdict, judged.now, true)
    await record($, {
      event: 'ruling',
      block: block.id,
      verdict: judged.verdict,
      response: judged.response,
      argument: AUTO_ARGUMENT,
      model: judged.model,
      ...(judged.fellBack !== undefined && { fellBack: judged.fellBack }),
      durationMs: judged.durationMs,
      usage: judged.usage,
      auto: true,
      ...(attempt > 0 && { retried: true as const }),
    })
    $.ui.toast(`automatic appeal ${block.id} ${judged.verdict === 'grant' ? 'granted' : 'upheld'}: ${block.tool}`)
    if (judged.verdict === 'grant' && carriesHandle(block.input)) {
      await record($, { event: 'no-pass', block: block.id, reason: NO_PASS })
    }
    return autoRulingText(block, judged.verdict, judged.response)
  }
  await record($, { event: 'no-ruling', block: block.id, reason, auto: true })
  return blockNotice(block.id, reason)
}

/** An appeal: the checks, the judge, the ruling, in the tool's own result. */
export async function appeal($: EngineInterface, e: { agentId?: string; block?: unknown; argument?: unknown }): Promise<{ result: unknown }> {
  // Read before the first await: a prompt from here on makes the evidence stale.
  const epoch = ledger.epoch
  // Inside the hook, the loop's own directory (a subagent's, in its loop).
  const checked = appealCheck(ledger, e.block, e.agentId, e.argument, await $.session.cwd())
  if (!checked.ok) {
    return { result: `Not appealed: ${checked.error}` }
  }
  const { block } = checked
  const argument = (e.argument as string).trim()
  const failed = async (reason: string) => {
    await record($, { event: 'no-ruling', block: block.id, reason })
    return { result: recordFailure(block, reason) }
  }
  const judged = await judge($, block, argument, JUDGE_SYSTEM, epoch)
  if (judged.kind !== 'ruled') {
    return failed(judged.kind === 'stale' ? STALE : judged.reason)
  }
  const ruling = judged
  const { model, now } = ruling
  applyRuling(ledger, block, ruling.verdict, now)
  await record($, {
    event: 'ruling',
    block: block.id,
    verdict: ruling.verdict,
    response: ruling.response,
    argument,
    model,
    ...(ruling.fellBack !== undefined && { fellBack: ruling.fellBack }),
    durationMs: ruling.durationMs,
    usage: ruling.usage,
  })
  $.ui.toast(`appeal ${block.id} ${ruling.verdict === 'grant' ? 'granted' : 'upheld'}: ${block.tool}`)
  if (ruling.verdict === 'grant' && !canRelay(block) && carriesHandle(block.input)) {
    await record($, { event: 'no-pass', block: block.id, reason: NO_PASS })
  }
  if (ruling.verdict !== 'grant' || !canRelay(block)) {
    return { result: rulingText(block, ruling.verdict, ruling.response) }
  }
  // A main-loop grant: the call runs now, by the plugin, in the session's
  // loop — the same shell and directory the judge read — and its result is
  // the appeal's. A plugin's call still meets the permission check, and a
  // call left at an ask there is never answered: on 2.1.321 and 2.1.322 it
  // waits until the person interrupts (69 minutes once; reproduced headless,
  // where it outlasted a 180 s timeout and ran in 2 s once a hook allowed
  // it), and older engines put it to the classifier. So the check is asked
  // first, running nothing, and the call runs only where nobody would be
  // asked: core allows it, or its plain ask meets the grant's pass. Anything
  // else is the model's re-run, where an ask is the person's to answer.
  // After each await, the epoch once more: a prompt or an answer that
  // arrived since the ruling leaves the call unrun.
  const key = passKey(block.agentId, block.tool, block.input)
  const hasPass = ledger.passes.get(key)?.block === block.id
  let relay: Relay
  if (ledger.epoch !== epoch) {
    relay = { kind: 'stale' }
  } else {
    let held: string | undefined
    let unchecked: string | undefined
    try {
      held = relayHeldBy((await $.tool.check({ tool: block.tool, input: block.input })) as CheckVerdict, hasPass)
    } catch (error) {
      unchecked = message(error)
    }
    if (unchecked !== undefined) {
      relay = { kind: 'unchecked', error: unchecked, hasPass }
    } else if (held !== undefined) {
      relay = { kind: 'held', why: held }
    } else if (ledger.epoch !== epoch) {
      relay = { kind: 'stale' }
    } else {
      try {
        // block.tool is whichever tool the classifier blocked: a name known only at run time.
        relaying.set(key, block.id)
        const ran = await $.tool.call({ tool: block.tool, ...(block.input as Record<string, unknown>) } as ToolCallArgs)
        relay = ran.deny !== undefined ? { kind: 'refused', deny: ran.deny } : { kind: 'ran', text: ran.text ?? '', isError: ran.isError === true, result: ran.result }
      } catch (error) {
        relay = { kind: 'refused', deny: message(error) }
      } finally {
        relaying.delete(key)
      }
      endPass(ledger, block)
    }
  }
  if (relay.kind === 'ran') {
    await record($, { event: 'relayed', block: block.id, isError: relay.isError, text: relay.text })
  } else {
    const reason =
      relay.kind === 'stale'
        ? 'a prompt or an answer arrived after the ruling'
        : relay.kind === 'held'
          ? `not run: ${relay.why}`
          : relay.kind === 'unchecked'
            ? `not run: the permission check failed: ${relay.error}`
            : relay.deny
    await record($, { event: 'no-relay', block: block.id, reason })
  }
  const text = rulingText(block, ruling.verdict, ruling.response, relay)
  // What the tool answered beyond text (an image) rides along as content blocks.
  const blocks = relay.kind === 'ran' ? nonTextBlocks(relay.result) : []
  return { result: blocks.length === 0 ? text : [{ type: 'text', text }, ...blocks] }
}

/**
 * Registers the tool and the hooks: a classifier block gets an id and a note;
 * the tool rules through the judge; a pass lets the identical re-run through
 * where core's own verdict is the plain ask the blocked call reached; a
 * prompt submitted ends every outstanding pass.
 */
export function registerAppeal(on: On) {
  on('session.start', { cwd: /^/ }, async ($, e, next) => {
    await appealStart($)
    return next(e)
  })

  on('command.run', { command: 'appeals' }, async ($) => ({ text: await appealsReport($) }))

  // Every call: a Bash call moves its loop's Bash generation before it runs
  // (its shell may change directory: the loop's pending Bash blocks are
  // stale and its other Bash passes void); a result that is a classifier
  // block is given its id.
  on('tool.call', { tool: /^/ }, async ($, e, next) => {
    const input = toolInput(e as Record<string, unknown>)
    if (e.tool === 'Bash') {
      startBash(ledger, e.agentId, input)
    }
    const result = await next(e)
    // A classifier block comes back as an error result; with a secrets guard
    // beneath (devcloud's, once doperpowers is placed outside it), as the
    // guard's deny when it scrubbed or noted something on the refusal.
    const text = result.deny ?? (result.isError === true ? result.text : undefined)
    if (typeof text !== 'string') {
      return result
    }
    const reason = blockReason(text)
    if (reason === undefined || !isAppealable(reason)) {
      return result
    }
    const cwd = await $.session.cwd()
    const block = recordBlock(ledger, { agentId: e.agentId, tool: e.tool, input, reason, cwd }, await $.clock.now())
    await record($, { event: 'block', block: block.id, agentId: e.agentId ?? null, tool: e.tool, input: block.input, reason, cwd })
    // The judge is awaited in `$` calls, which stop the hook's own clock.
    // Past `next`, a throw would leave the result to the catch's replay
    // without the notice: whatever fails here is the notice's reason.
    let notice: string
    try {
      notice = (await autoAppealOn($)) ? await autoAppeal($, block) : blockNotice(block.id)
    } catch (error) {
      notice = blockNotice(block.id, message(error))
    }
    // A deny carries no context: the notice goes on its text.
    return result.deny !== undefined ? { deny: `${result.deny}\n\n${notice}` } : { ...result, context: [...(result.context ?? []), notice] }
  }).catch((_, e, next) => next(e))

  on('tool.call', { tool: 'mcp__doperpowers__appeal' }, ($, e) => appeal($, e as { agentId?: string; block?: unknown; argument?: unknown }))

  // The pass: only over core's plain ask, never over a rule, a classic hook,
  // a setting's own check, a plugin's ask (a hook's ask is a person's), a
  // host's ask, or an organization's ceiling. Engines before 2.1.307 marked
  // the host's and a hook's person-only ask with `decider` instead, and a
  // session started on one still loads this plugin when a reload brings it.
  on('tool.check', { tool: /^/ }, async ($, e, next) => {
    const verdict = await next(e)
    const relayed = typeof e.tool_use_id === 'string' ? relaying.get(passKey(e.agentId, e.tool, e.input)) : undefined
    const unanswered = relayed !== undefined && verdict.decision === 'ask' ? RELAY_UNCOVERED(relayed) : verdict
    if (!passCovers(verdict as CheckVerdict) || e.approver === 'host' || e.ceiling !== undefined || typeof e.tool_use_id !== 'string') {
      return unanswered
    }
    const epoch = ledger.epoch
    const pass = takePass(ledger, e.agentId, e.tool, e.input, await $.clock.now(), await $.session.cwd())
    if (pass === undefined) {
      return unanswered
    }
    if (pass.block !== relayed) {
      await record($, { event: 'used', block: pass.block })
    }
    // After the last await: a prompt or an answer that arrived meanwhile
    // leaves the call to the classifier (the pass is spent either way), and a
    // relay refused.
    return ledger.epoch === epoch ? { decision: 'allow', reason: `appeal ${pass.block} granted` } : unanswered
  }).catch(async (_, e, next) => {
    const verdict = await next(e)
    const relayed = typeof e.tool_use_id === 'string' ? relaying.get(passKey(e.agentId, e.tool, e.input)) : undefined
    return relayed !== undefined && verdict.decision === 'ask' ? RELAY_UNCOVERED(relayed) : verdict
  })

  // Any prompt — the user's words, or anything that starts a turn in their
  // place — ends the passes: what a judge ruled on may no longer be wanted.
  on('prompt.submit', { text: /^/ }, (_, e, next) => {
    bumpEpoch(ledger)
    return next(e)
  }).catch((_, e, next) => next(e))

  // So does an answer to a question: an async one, which reaches the model
  // beside a tool result, and a blocking one, whose dialog's outcome is the
  // ask's own result — neither through a prompt. The ask (sminos's) counts
  // them in its snapshot, written as each comes.
  on('state.set', { plugin: 'sminos', key: 'ask' }, (_, e, next) => {
    const now = answeredOf(e.value)
    if (now > answered) {
      bumpEpoch(ledger)
    }
    answered = now
    return next(e)
  })
}
