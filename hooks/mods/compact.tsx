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
    'arrived; then end your turn.',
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
    `The harness compacts on its own ${own}, a backstop rather than the plan. When you face a moment you think is the right time to compact, compact with mcp__doperpowers__compact (alone, then end your turn), unasked and mid-turn included.`,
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
 * The compact tool's result: what happens next, so the model ends its turn
 * instead of waiting.
 */
export function scheduledText(request: CompactRequest): string {
  return [
    'Compaction is scheduled for the end of this turn. End your turn now without starting new work.',
    `After the reset you will be prompted with: "${request.resume}"`,
  ].join('\n')
}

/**
 * Why a compaction did not run, as the model reads it. The engine starts
 * whatever waits in its queue (a message, a notification, a command) the
 * moment a turn ends, before the turn's turn.complete hooks run, and a
 * compaction called from one then finds that turn begun (2.1.310); the
 * engine's own words for it are advice to the hook's author.
 */
export function notRunReason(why: string): string {
  if (/a turn is (running|in flight)/.test(why)) {
    return 'a prompt that was waiting (a message, a notification or a command) started its turn first'
  }
  return why.replace(/^[^:]+: \$\.session\.compact: /, '')
}

/**
 * What enters in the resume prompt's place when the compaction did not run:
 * the model ended its turn to be compacted, so it is told the conversation
 * is whole and handed its request back, to compact again or go on.
 */
export function notRunText(request: CompactRequest, why: string): string {
  return [
    `The compaction you asked for did not run: ${notRunReason(why)}. Nothing was summarized; the conversation is whole.`,
    'If this is still a checkpoint, compact again (mcp__doperpowers__compact, alone, then end your turn); otherwise go on from where you were.',
    ...(request.instructions === undefined ? [] : [`Your instructions were: ${request.instructions}`]),
    ...(request.resume === RESUME_DEFAULT ? [] : [`Your resume prompt was: ${request.resume}`]),
  ].join('\n')
}

const message = (error: unknown) => (error instanceof Error ? error.message : String(error))

/**
 * The request the compact tool took this turn, spent at the turn's end; the
 * context line's gate, read once from the environment; the mark the last
 * line stood for; and the hold on prompts the person types over a turn that
 * called compact, from the call until the compaction's outcome or the
 * request's drop.
 */
let pending: CompactRequest | undefined
let gate: ContextGate | undefined
let lastMark = 0
let held: { released: Promise<void>; release: () => void } | undefined

/** Forgets all of it; for tests, which share this module. */
export function resetCompact() {
  pending = undefined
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
 * The transcript's mark of a context line the model was handed: a dim
 * notice the model never reads and the to-human view cannot fold (no
 * plugin's render hook sees a `$.ui.log` row), so the person sees where
 * each line went in.
 */
export function markText(line: string): string {
  return `compact · the model was told ${line}`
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
 * Turn start: a request still pending is stale (its turn ended by an
 * interruption or an error, not by the model's answer) and is dropped, so a
 * turn the person starts is not compacted behind them, and the person's
 * prompts it held go. A subagent's turn start (it carries the agentId) is
 * not the main conversation's and passes.
 */
export function compactTurnStart(e: { agentId?: string }) {
  if (e.agentId !== undefined) {
    return
  }
  pending = undefined
  release()
}

/**
 * The end of a turn the model answered: the compaction it asked for, the
 * first moment after the turn is released (the engine compacts only between
 * turns), then the `resume` prompt, or where the compaction did not run (a
 * waiting prompt's turn began first, a hook skipped it, it failed) what
 * tells the model so; one or the other is submitted, so a session nobody
 * watches never stalls on a turn the model ended to be compacted. The
 * person's prompts held over the turn go once
 * the compaction's outcome is in. A main turn that ended otherwise
 * (interrupted, refused, an error) drops its request and lets them go. A
 * subagent's turn ends are not the main conversation's and pass.
 */
export async function compactTurnComplete($: EngineInterface, e: TurnCompleteInput) {
  if (e.agentId !== undefined) {
    return
  }
  if (e.reason !== 'answer') {
    pending = undefined
    release()
    return
  }
  if (pending === undefined) {
    return
  }
  const request = pending
  pending = undefined
  let notRun: string | undefined
  try {
    const outcome = await $.session.compact(request.instructions === undefined ? {} : { instructions: request.instructions })
    if (outcome.skip !== undefined) {
      notRun = outcome.skip
      $.ui.toast(`compact: not compacted · ${outcome.skip}`)
    } else {
      // Its rows reach the bridge (the sminos plugin's) through its own
      // session.compact hook, as the person's /compact does: the re-entry
      // rule skips only this plugin's hooks.
      compacted()
    }
  } catch (error) {
    notRun = message(error)
    $.ui.toast(`compact: ${message(error)}`)
    $.ui.log(`compact: the compaction failed: ${message(error)}`)
  } finally {
    release()
  }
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
 * Registers the tool and serves it. `compact` takes the request and answers
 * at once that the compaction runs when the turn ends, so the model ends its
 * turn. The session, turn and prompt events are taken with a matcher, since
 * the other mods register them too and an event is registered without one
 * once per module.
 */
export function registerCompact(on: On) {
  on('session.start', { isInteractive: true }, async ($, e, next) => {
    await compactStart($, e)
    return next(e)
  })

  // precompute keeps a summary for later; it replaces no conversation.
  on('session.compact', { trigger: /^/ }, async (_, e, next) => {
    const result = await next(e)
    if (e.agentId === undefined && e.trigger !== 'precompute' && result.skip === undefined) {
      compacted()
    }
    return result
  })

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
    const answered = yield* next(e)
    if (e.agentId === undefined && answered.toolUses.length > 0 && answered.usage !== null) {
      try {
        const line = await dueLine($, inputOf(answered.usage))
        if (line !== undefined) {
          const stored = await $.session.append({ message: { type: 'user', content: [{ type: 'text', text: line }] } })
          if (stored.deny !== undefined) {
            $.ui.log(`compact: the context line was refused · ${stored.deny}`, { to: 'debug' })
          } else {
            $.ui.log(markText(line))
          }
        }
      } catch (error) {
        $.ui.log(`compact: no context line after a step · ${message(error)}`, { to: 'debug' })
      }
    }
    return answered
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
  // model is then told the compaction did not run. One sent while no turn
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
    if (line === undefined) {
      return next(e)
    }
    const result = await next({ ...e, context: [...(e.context ?? []), line] })
    if (result.drop === undefined) {
      $.ui.log(markText(line))
    }
    return result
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
    pending = readRequest(e)
    hold()
    return { result: scheduledText(pending) }
  })
}
