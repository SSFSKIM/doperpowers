import type { EngineInterface, On, SessionStartInput, TurnCompleteInput, TurnUsage } from 'claude-code'

/**
 * The tool as the model names it, `mcp__<plugin>__<name>` with the plugin's
 * manifest name; written out so the engine's scan reads the matchers (the
 * hooks below name it as a literal for the same reason).
 */
export const COMPACT = 'mcp__doperpowers__compact'

/**
 * What the engine subtracts from the compaction window before compacting on
 * its own: the output reserve (at most 20k) and the headroom below it (13k).
 * On a 1M window the threshold is 967k, on 900k 867k, on 200k 167k.
 */
const OUTPUT_RESERVE = 20_000
const HEADROOM = 13_000

export function thresholdOf(window: number): number {
  return Math.max(0, window - OUTPUT_RESERVE - HEADROOM)
}

/**
 * The context line's gate: from `floor` tokens on, one line each time the
 * main conversation's context reaches the next mark, `floor` plus a whole
 * number of `step`s (150k, 200k, 250k, ...). The line is a reading for the
 * model, never a prompt: nothing waits on it and no turn starts for it.
 * `DOPERPOWERS_COMPACT_CONTEXT_FLOOR` and `_STEP` (tokens) override them for
 * a launch; a step of 0 is a line at every growth from the floor on.
 */
export type ContextGate = { floor: number; step: number }
export const CONTEXT_GATE: ContextGate = { floor: 150_000, step: 50_000 }

/**
 * The mark a context of `tokens` has reached under `gate`, if it is past the
 * mark `last` the previous line stood for (0 before any, or after a
 * compaction); undefined when no line is due.
 */
export function markDue(tokens: number, last: number, gate: ContextGate): number | undefined {
  if (tokens < gate.floor) {
    return undefined
  }
  const mark = gate.step === 0 ? tokens : gate.floor + Math.floor((tokens - gate.floor) / gate.step) * gate.step
  return mark > last ? mark : undefined
}

/** What a response was answered over: its input tokens, cache-read and cache-written included (the status line's figure). */
export function inputOf(usage: Pick<TurnUsage, 'input_tokens' | 'cache_read_input_tokens' | 'cache_creation_input_tokens'>): number {
  return usage.input_tokens + usage.cache_read_input_tokens + usage.cache_creation_input_tokens
}

const k = (value: number) => `${Math.round(value / 1000)}k`

/**
 * The context line as the model reads it: the context's size against where
 * the harness compacts on its own, in thousands (`(context: 250k/467k)`).
 * The size alone where that point could not be read.
 */
export function contextLine(tokens: number, threshold: number | undefined): string {
  return threshold === undefined ? `(context: ${k(tokens)})` : `(context: ${k(tokens)}/${k(threshold)})`
}

export const RESUME_DEFAULT = 'Continue from the summary.'

/** What the hold on a prompt typed over a compacting turn leaves of its hook's budget, to pass the prompt on in. */
export const HOLD_SPARE_MS = 500

export type CompactRequest = {
  instructions?: string
  resume: string
}

/**
 * Reads the call's arguments: `instructions` and `resume`, strings, trimmed;
 * anything else is absent, and an absent `resume` is the default line.
 */
export function readRequest(args: Record<string, unknown>): CompactRequest {
  const text = (value: unknown) => (typeof value === 'string' && value.trim() !== '' ? value.trim() : undefined)
  const instructions = text(args.instructions)
  return { ...(instructions !== undefined && { instructions }), resume: text(args.resume) ?? RESUME_DEFAULT }
}

const n = (value: number) => value.toLocaleString('en-US')

/**
 * The compact tool as the model reads it once loaded: what a call does and
 * how to make it. When to make one is the guidance's alone.
 */
export function describeCompact(): string {
  return [
    'Compacts your own context. Runs when',
    'this turn ends: you write the summary that replaces the conversation',
    '(standard instructions plus your `instructions`), then `resume` is',
    'submitted to you as the next prompt. Background shells, monitors, MCP',
    'servers and subagents keep running. You write the summary yourself, with',
    'this whole conversation in view, and the last few messages stay verbatim',
    'after it, so nothing needs saving beforehand: no note to yourself on disk,',
    'no state restated in the arguments.',
    '',
    'How: the last tool call of the turn, alone, after pending results have',
    'arrived. It ends the turn, so anything the person should read comes before it.',
  ].join('\n')
}

/**
 * Everything on when to compact, carried in every loop's plugin MCP server
 * instructions: in view from the first request on, while the tool waits
 * behind ToolSearch, and the one place it is said. `threshold` is where the
 * engine compacts on its own; undefined when the window could not be read.
 */
export function compactGuidance(threshold: number | undefined, gate: ContextGate = CONTEXT_GATE): string {
  const own = threshold === undefined ? "near the window's end" : `at about ${n(threshold)} tokens`
  // The example a mark the window can reach: 250k, or the first mark where 250k is past the threshold.
  const sample = Math.max(gate.floor, 250_000)
  const example = contextLine(threshold !== undefined && sample > threshold ? gate.floor : sample, threshold)
  const cadence = gate.step === 0 ? 'as it grows' : `at each ${n(gate.step)} more`
  return [
    'mcp__doperpowers__compact compacts your own context (main conversation only; subagents and forks cannot).',
    '',
    `The harness compacts on its own ${own}, a backstop rather than the plan. When you face a moment you think is the right time to compact, compact with mcp__doperpowers__compact (alone; the call ends your turn), unasked and mid-turn included.`,
    `From ${n(gate.floor)} tokens on you see your context's size ${cadence}, as a line like ${example}: a reading, not a request; it needs no reply.`,
    '',
    'A right time is a clean checkpoint your summary can carry the work across. Under ~300k, compact once the work at hand is done or little of substance remains; from 300k on, at any reasonable checkpoint.',
    'Not during an active design discussion whose state is the conversation itself (wait until written down), or while a question, decision, subagent, or job you need to judge is pending.',
    '',
    "Every compaction (manual or auto, main session or subagent) summarizes the conversation for your next self, so nothing needs saving beforehand: no note to yourself on disk, no state restated in the call's arguments.",
    'Do not keep ad-hoc memory, status, or pending logs on disk across resets — leave session state to the compaction summary and durable state to the repo, git, and workflow-required records.',
  ].join('\n')
}

/**
 * The plugin's server block in an MCP instructions delta: its heading and
 * the engine's one line under it ("Tools registered by the doperpowers
 * plugin through $.tool.register.").
 */
const SERVER_BLOCK = /^## doperpowers\n[^\n]*$/m

/** How every version of the guidance has begun. */
const GUIDANCE_OPENING = 'mcp__doperpowers__compact compacts your own context'

/**
 * The delta's text with the plugin's block carrying `guidance`; a delta
 * without the block, or whose block already carries guidance of any version,
 * is left as it is. After a reload the engine runs the hook again over the
 * text it answered before, in a message every live loop has cached, so any
 * change there (another copy, or this version's wording in place of an
 * earlier one's) rewrites each loop's whole context. A running loop keeps
 * the guidance it was first given until its next compaction.
 */
export function withGuidance(text: string, guidance: string): string {
  return text.replace(SERVER_BLOCK, (block) =>
    block.startsWith(`## doperpowers\n${GUIDANCE_OPENING}`) ? block : `## doperpowers\n${guidance}`,
  )
}

/**
 * The compact tool's result, which the model reads only where the turn goes
 * on after the call (`endsOnCompact`): what happens next, so it ends its turn
 * instead of waiting.
 */
export function scheduledText(request: CompactRequest): string {
  return [
    'Compaction is scheduled for the end of this turn. End your turn now without starting new work.',
    `After the reset you will be prompted with: "${request.resume}"`,
  ].join('\n')
}

/**
 * Whether a refused compaction only lost its place: the engine starts
 * whatever waits in its queue (a message, a notification, a command) the
 * moment a turn ends, before that turn's turn.complete hooks run, and a
 * compaction called from one then finds that turn begun (2.1.356: "a turn is
 * in flight", "an external turn is driving the conversation", "a newer turn
 * began before the compaction could be applied"). The request then stands.
 */
export function isOutrun(why: string): boolean {
  return /\bturn is (running|in flight|driving)\b|\bnewer turn began\b/.test(why)
}

/** Why a compaction did not run, as the model reads it: the engine's words without the call they answered. */
export function notRunReason(why: string): string {
  return why.replace(/^[^:]+: \$\.session\.compact: /, '')
}

/**
 * What enters in the resume prompt's place when the compaction was skipped or
 * failed: the model ended its turn to be compacted, so it is told the
 * conversation is whole and handed its request back, to compact again or go
 * on. Never for one that was outrun: the notice would itself wait in the
 * queue, and outrun the next compaction the model asked for (31 of the 94
 * outrun on the MacBook, 2026-11-09 → 12-23, up to seven in a row).
 */
export function notRunText(request: CompactRequest, why: string): string {
  return [
    `The compaction you asked for did not run: ${notRunReason(why)}. Nothing was summarized; the conversation is whole.`,
    'If this is still a checkpoint, compact again (mcp__doperpowers__compact, alone); otherwise go on from where you were.',
    ...(request.instructions === undefined ? [] : [`Your instructions were: ${request.instructions}`]),
    ...(request.resume === RESUME_DEFAULT ? [] : [`Your resume prompt was: ${request.resume}`]),
  ].join('\n')
}

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

/** The response made up in place of the model's after a compact call: the turn's last row. */
export const COMPACTING = 'Compacting.'

/** How often a request still owed is tried while no main turn runs. */
export const RETRY_MS = 5_000

/** What the main loop kept since its last step began, for whether its next request is worth making. */
type Since = { isAsked: boolean; isOther: boolean }

const fresh = (): Since => ({ isAsked: false, isOther: false })

type Row = { role?: string; name?: string; content: readonly { type: string; name?: unknown; is_error?: unknown }[] }

/**
 * One kept main-loop row taken into `since`. Other than the compact call and
 * its answer, what counts is what the model has yet to answer: another
 * tool's call, a refused compact, a prompt delivered into the turn, a hook's
 * or a plugin's words. The engine's own attachments (a style reminder, a
 * date, a task reminder) do not: the summary is written with them in view.
 * `queue` is a record of what waits outside the conversation.
 */
export function note(since: Since, door: string, row: Row): Since {
  if (row.role === undefined || row.content.length === 0 || door === 'queue') {
    return since
  }
  if (door === 'response') {
    const calls = row.content.filter((block) => block.type === 'tool_use')
    return { isAsked: since.isAsked || calls.some((call) => call.name === COMPACT), isOther: since.isOther || calls.some((call) => call.name !== COMPACT) }
  }
  if (door === 'tool-result') {
    return { ...since, isOther: since.isOther || row.content.some((block) => block.is_error === true) }
  }
  return door === 'attachment' && row.name !== 'queued_command' ? since : { ...since, isOther: true }
}

/** Whether the main loop's step after `since`, its rows since the last one began, would carry the model nothing but its compact call's answer. */
export const endsOnCompact = (since: Since) => since.isAsked && !since.isOther

/**
 * The request the compact tool took, owed from the call until its resume
 * prompt or what tells it failed is submitted, or it is dropped (`isMet`:
 * another compaction stood, the person's or the harness's own, and the resume
 * prompt is what is left), and whether one is being made; the main turn
 * that runs; the main loop's rows since its last step began; the context
 * line's gate, read once from the environment, and the mark the last line
 * stood for; and the hold on prompts the person types over a turn that
 * called compact, from the call until the compaction's outcome or the
 * request's drop.
 */
let owed: (CompactRequest & { isMet?: true }) | undefined
let isCompacting = false
let mainTurn: string | undefined
let since = fresh()
let gate: ContextGate | undefined
let lastMark = 0
let held: { released: Promise<void>; release: () => void } | undefined

/** Whether a compaction the model asked for is still to come: a plugin reload in between would forget it. */
export const isCompactOwed = () => owed !== undefined

/** Forgets all of it; for tests, which share this module. */
export function resetCompact() {
  owed = undefined
  isCompacting = false
  mainTurn = undefined
  since = fresh()
  gate = undefined
  lastMark = 0
  held = undefined
}

/** Holds the person's prompts typed over this turn, until `release`. */
function hold() {
  if (held === undefined) {
    let release = () => {}
    const released = new Promise<void>((resolve) => (release = resolve))
    held = { released, release }
  }
}

function release() {
  held?.release()
  held = undefined
}

/** A main-conversation compaction stood: the next line starts over from the floor. */
function compacted() {
  lastMark = 0
}

/**
 * The window the engine compacts against: the compaction window where one is
 * set (client data, a setting, an experiment: /context's "Auto-compact
 * window"), else the model's. The `summary` breakdown estimates locally and
 * sends no request.
 */
async function compactionWindow($: EngineInterface): Promise<{ tokens?: number; window: number }> {
  const { context } = await $.session.usage({ breakdown: 'summary' })
  return { tokens: context.tokens, window: context.breakdown?.rawMaxTokens ?? context.window }
}

/** The gate, with each figure the environment overrides (a whole number of tokens). */
async function gateOf($: EngineInterface): Promise<ContextGate> {
  const figure = (value: string | undefined, fallback: number) => {
    const parsed = value === undefined ? NaN : Number(value)
    return Number.isInteger(parsed) && parsed >= 0 ? parsed : fallback
  }
  return {
    floor: figure(await $.env.get('DOPERPOWERS_COMPACT_CONTEXT_FLOOR'), CONTEXT_GATE.floor),
    step: figure(await $.env.get('DOPERPOWERS_COMPACT_CONTEXT_STEP'), CONTEXT_GATE.step),
  }
}

/**
 * The context line due for the main conversation's context at `tokens`,
 * where it reached a new mark; undefined when none is. Only a session that
 * draws on a surface gets one, as only such a session gets the guidance
 * that explains it. The mark is spent here, so a line refused or lost on
 * its way is not retried.
 */
async function dueLine($: EngineInterface, tokens: number | undefined): Promise<string | undefined> {
  if (tokens === undefined) {
    return undefined
  }
  gate ??= await gateOf($)
  // A shrink no session.compact event told of (a compaction on another path).
  if (tokens < lastMark) {
    lastMark = 0
  }
  const mark = markDue(tokens, lastMark, gate)
  if (mark === undefined) {
    return undefined
  }
  lastMark = mark
  if ((await $.session.surfaces()).length === 0) {
    return undefined
  }
  const threshold = await compactionWindow($).then(({ window }) => thresholdOf(window), () => undefined)
  return contextLine(tokens, threshold)
}

/**
 * Session start: registers the tool. Only a session with a person at the
 * prompt gets it: a headless (-p / SDK) session has no compactor a plugin
 * can call.
 */
export async function compactStart($: EngineInterface, _: SessionStartInput) {
  await $.tool.register({
    name: 'compact',
    description: describeCompact(),
    inputSchema: {
      type: 'object',
      properties: {
        instructions: {
          type: 'string',
          description:
            'Omit unless the summary needs steering it would not take on its own: a line or two on what it would get wrong, such as superseded material to drop.',
        },
        resume: { type: 'string', description: `One line: the prompt to receive after the reset; default "${RESUME_DEFAULT}"` },
      },
    },
  })
}

/**
 * Turn start: the main turn that runs, and the person's prompts held over the
 * one before it go. A request still owed stands: this turn started ahead of
 * its compaction, which runs at this one's end. A subagent's turn start (it
 * carries the agentId) is not the main conversation's and passes.
 */
export function compactTurnStart(e: { turnId: string; agentId?: string }) {
  if (e.agentId !== undefined) {
    return
  }
  mainTurn = e.turnId
  release()
}

/**
 * The compaction owed, if any, then the `resume` prompt, or where it was
 * skipped or failed what tells the model so; one or the other is submitted,
 * so a session nobody watches never stalls on a turn the model ended to be
 * compacted. Outrun by a waiting prompt's turn, the request stays owed, for
 * that turn's end. The person's prompts held over the turn go once the
 * outcome is in.
 */
export async function compactOwed($: EngineInterface) {
  const request = owed
  if (request === undefined || isCompacting) {
    return
  }
  isCompacting = true
  let notRun: string | undefined
  try {
    if (request.isMet !== true) {
      notRun = (await $.session.compact(request.instructions === undefined ? {} : { instructions: request.instructions })).skip
    }
    if (notRun !== undefined) {
      $.ui.toast(`compact: not compacted · ${notRun}`)
    } else if (request.isMet !== true) {
      // Its rows reach the bridge (the sminos plugin's) through its own
      // session.compact hook, as the person's /compact does: the re-entry
      // rule skips only this plugin's hooks.
      compacted()
    }
  } catch (error) {
    notRun = message(error)
    if (isOutrun(notRun)) {
      $.ui.log(`compact: another turn started first; the compaction waits for its end · ${notRun}`, { to: 'debug' })
      return
    }
    $.ui.toast(`compact: ${notRun}`)
    $.ui.log(`compact: the compaction failed: ${notRun}`)
  } finally {
    isCompacting = false
    release()
  }
  // Dropped meanwhile: the conversation it was asked in is gone.
  if (owed === undefined) {
    return
  }
  owed = undefined
  void $.prompt
    .submit({ text: notRun === undefined ? request.resume : notRunText(request, notRun) })
    .then((entered) => {
      if (entered.drop !== undefined) {
        $.ui.toast(`compact: the resume prompt did not enter · ${entered.drop}`)
      }
    })
    .catch((error: unknown) => $.ui.toast(`compact: the resume prompt was refused · ${message(error)}`))
}

/**
 * The end of a main turn: the compaction owed, the first moment after the
 * turn is released (the engine compacts only between turns). An error or a
 * refusal is an end like any other: it may be that of a turn that came first,
 * and the request lost with it would leave the work the model ended its turn
 * to go on with waiting for nobody. An interruption drops the request, so a
 * turn the person starts next is not compacted behind them, and lets the
 * prompts it held go. A subagent's turn ends are not the main
 * conversation's and pass.
 */
export async function compactTurnComplete($: EngineInterface, e: TurnCompleteInput) {
  if (e.agentId !== undefined) {
    return
  }
  // The next turn may have started before this one's hooks ran.
  if (mainTurn === e.turnId) {
    mainTurn = undefined
  }
  if (e.reason === 'aborted') {
    owed = undefined
    release()
    return
  }
  await compactOwed($)
}

/**
 * Registers the tool and serves it. `compact` takes the request, answers at
 * once that the compaction runs when the turn ends, and the turn ends there:
 * the main loop's next step is answered here with a made-up response
 * (`COMPACTING`), without `next` and so without a request (the message tool's
 * way for a final message, to-human's `message.tsx`). Asked, the model wrote
 * a closing line over the whole context, 8 s at the median, and what arrived
 * meanwhile outran the compaction. Where that step carries anything else for
 * the model (`note`), the request goes. The session, turn and prompt events are taken with a matcher, since
 * the other mods register them too and an event is registered without one
 * once per module.
 */
export function registerCompact(on: On) {
  on('session.start', { isInteractive: true }, async ($, e, next) => {
    owed = undefined
    await compactStart($, e)
    // What outran a compaction may be no turn, with no end to try again at (a
    // slash command run from the queue), so a request still owed is also tried
    // while none runs.
    $.clock.every(RETRY_MS, () => {
      if (mainTurn === undefined) {
        void compactOwed($)
      }
    })
    return next(e)
  })

  // precompute keeps a summary for later; it replaces no conversation.
  on('session.compact', { trigger: /^/ }, async (_, e, next) => {
    const result = await next(e)
    if (e.agentId === undefined && e.trigger !== 'precompute' && result.skip === undefined) {
      compacted()
      // The person's /compact or the harness's own: the resume prompt is still to come.
      if (owed !== undefined) {
        owed = { ...owed, isMet: true }
      }
    }
    return result
  })

  // Another conversation in this one's place (/clear, /resume, a rewind): the
  // request was the old one's.
  on('session.load', async (_, e, next) => {
    const result = await next(e)
    if (result.skip === undefined) {
      owed = undefined
      mainTurn = undefined
      since = fresh()
      release()
    }
    return result
  }).catch((_, e, next) => next(e))

  on('turn.start', (_, e, next) => {
    compactTurnStart(e)
    return next(e)
  })

  // A main step that calls tools: the context line where its response left
  // a new mark, appended as a row for the model, which rides the next
  // request beside the tools' results (a system message there) and starts
  // no turn, so a long turn of tool calls sees its context grow. A step that
  // ends the turn leaves its mark to the next prompt (below): a row appended
  // then would wait for a request after that prompt's first, or land after a
  // compaction made in between.
  on('turn.step', { turnId: /./ }, async function* ($, e, next) {
    if (e.agentId === undefined) {
      const before = since
      since = fresh()
      // Never a turn's first step, which answers the prompt that began it.
      if (e.index > 0 && owed !== undefined && endsOnCompact(before)) {
        yield { kind: 'text', index: 0, text: COMPACTING }
        yield { kind: 'stop', stopReason: 'end_turn', usage: null }
        return { turnId: e.turnId, index: e.index, answer: COMPACTING, toolUses: [], stopReason: 'end_turn', usage: null }
      }
    }
    const answered = yield* next(e)
    // Nor beside a compact call, whose turn makes no further request.
    if (e.agentId === undefined && answered.toolUses.length > 0 && answered.usage !== null && !answered.toolUses.some((use) => use.name === COMPACT)) {
      try {
        const line = await dueLine($, inputOf(answered.usage))
        if (line !== undefined) {
          const stored = await $.session.append({ message: { type: 'user', content: [{ type: 'text', text: line }] } })
          if (stored.deny !== undefined) {
            $.ui.log(`compact: the context line was refused · ${stored.deny}`, { to: 'debug' })
          }
        }
      } catch (error) {
        $.ui.log(`compact: no context line after a step · ${message(error)}`, { to: 'debug' })
      }
    }
    return answered
  })

  on('session.append', { door: /./ }, async (_, e, next) => {
    const result = await next(e)
    if (e.agentId === undefined && result.deny === undefined) {
      since = note(since, e.door, result.message)
    }
    return result
  })

  // After core closed the turn, whatever it ended in (a turn's reason is
  // never empty).
  on('turn.complete', { reason: /./ }, async ($, e, next) => {
    const result = await next(e)
    await compactTurnComplete($, e)
    return result
  })

  // A prompt the person types over the turn that called compact waits for
  // the compaction. Let through, it is queued and starts its turn the moment
  // this turn ends, before turn.complete runs, so the compaction finds that
  // turn begun and does not run; held at this hook, it heads the queue
  // unscreened, which the engine does not drain (2.1.310), so the turn's end
  // compacts first and the prompt is answered on the compacted conversation.
  // The wait is the hook's own time, so it lasts no longer than the hook's
  // budget allows (HookBudget.ms) and then passes the prompt on itself: one
  // sent that long before the turn's end may begin its turn first, and the
  // compaction then waits for that turn's end. One sent while no turn
  // runs (no turnId) has already taken the session for its turn when it
  // reaches this hook (the engine reserves it first), so holding it would
  // only stall it.
  // Every prompt, whoever sent it, then carries the context line where the
  // last response left a new mark, as context the model reads beside it and
  // the person never sees: the first request of the turn it starts (or of
  // the running turn it is delivered into) is where it lands. After a
  // compaction the engine has no figure until the next response, so the
  // resume prompt and a prompt held over the compaction carry none, nor does
  // one whose hold ran out while the compaction was still running.
  on('prompt.submit', { text: /^/ }, async ($, e, next) => {
    if (e.origin.kind === 'composer' && e.turnId !== undefined && held !== undefined) {
      const left = next.budget.remainingMs - HOLD_SPARE_MS
      let timer: { cancel: () => void } | undefined
      await Promise.race([
        held.released,
        ...(Number.isFinite(left) ? [new Promise<void>((resolve) => (timer = $.clock.after(Math.max(0, left), resolve)))] : []),
      ])
      timer?.cancel()
    }
    // A hold that ran out with the compaction still under way: the figure is
    // the conversation's from before it, which the prompt will not run on.
    if (held !== undefined) {
      return next(e)
    }
    let line: string | undefined
    try {
      line = await dueLine($, (await $.session.usage()).context.tokens)
    } catch (error) {
      $.ui.log(`compact: no context line on a prompt · ${message(error)}`, { to: 'debug' })
    }
    return next(line === undefined ? e : { ...e, context: [...(e.context ?? []), line] })
  }).catch((_, e, next) => next(e))

  // Guidance rides server instructions while the tool waits behind ToolSearch.
  // The engine caches answers process-wide by attachment UUID, cleared on
  // reload; forks inherit those UUIDs, so the text must be loop-independent.
  // Reload does not await session.start: read the window and gate here,
  // without relying on compactStart's state.
  on('prompt.attachment', { type: 'mcp_instructions_delta' }, async ($, e, next) => {
    const result = await next(e)
    if (result.text === null || (await $.session.surfaces()).length === 0) {
      return result
    }
    const threshold = await compactionWindow($).then(({ window }) => thresholdOf(window), () => undefined)
    const gate = await gateOf($)
    return { ...result, text: withGuidance(result.text, compactGuidance(threshold, gate)) }
  })

  on('tool.call', { tool: 'mcp__doperpowers__compact' }, (_, e) => {
    if (e.agentId !== undefined) {
      return { deny: 'compact is for the main conversation; a subagent cannot compact its own context.' }
    }
    owed = readRequest(e)
    hold()
    return { result: scheduledText(owed) }
  })
}
