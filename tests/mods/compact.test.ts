import { describe, expect, test, tier } from 'claude-code/testing'
import type { EngineInterface, On, RenderSurface, SessionCompactTrigger } from 'claude-code'

import {
  COMPACT,
  COMPACTING,
  CONTEXT_GATE,
  HOLD_SPARE_MS,
  GRACE_MS,
  KEPT_MS,
  RENEW_MS,
  RETRY_MS,
  RESUME_DEFAULT,
  compactStart,
  compactTurnComplete,
  compactGuidance,
  compactTurnStart,
  contextLine,
  describeCompact,
  inputOf,
  isCompactOwed,
  isOutrun,
  markDue,
  note,
  notRunReason,
  notRunText,
  outcomeContext,
  outcomeText,
  readKept,
  readRequest,
  registerCompact,
  resetCompact,
  scheduledText,
  thresholdOf,
  withGuidance,
} from '../../hooks/mods/compact'

tier('user')

// The runtime's timers; the mods' declarations carry no host globals.
declare function setTimeout(fn: () => void, ms: number): unknown
declare function clearTimeout(timer: unknown): void

describe('thresholdOf', () => {
  test('is the window less the output reserve and the headroom', async () => {
    expect(thresholdOf(1_000_000)).toBe(967_000)
    expect(thresholdOf(200_000)).toBe(167_000)
  })

  test('never goes below zero', async () => {
    expect(thresholdOf(10_000)).toBe(0)
  })
})

describe('markDue', () => {
  test('nothing under the floor, the first line at the floor', async () => {
    expect(markDue(149_999, 0, CONTEXT_GATE)).toBeUndefined()
    expect(markDue(150_000, 0, CONTEXT_GATE)).toBe(150_000)
    expect(markDue(183_000, 0, CONTEXT_GATE)).toBe(150_000)
  })

  test('after a line, the next waits for the next mark', async () => {
    expect(markDue(199_999, 150_000, CONTEXT_GATE)).toBeUndefined()
    expect(markDue(203_000, 150_000, CONTEXT_GATE)).toBe(200_000)
    expect(markDue(312_000, 200_000, CONTEXT_GATE)).toBe(300_000)
  })

  test('a step of zero is a line at every growth from the floor on', async () => {
    expect(markDue(12_000, 0, { floor: 0, step: 0 })).toBe(12_000)
    expect(markDue(12_000, 12_000, { floor: 0, step: 0 })).toBeUndefined()
    expect(markDue(12_001, 12_000, { floor: 0, step: 0 })).toBe(12_001)
  })
})

describe('the context line', () => {
  test('the size against the harness threshold, in thousands', async () => {
    expect(contextLine(250_400, 467_000)).toBe('(context: 250k/467k)')
    expect(contextLine(203_600, 967_000)).toBe('(context: 204k/967k)')
    expect(contextLine(203_600, undefined)).toBe('(context: 204k)')
  })

  test("a response's input is its uncached, cache-read and cache-written tokens", async () => {
    expect(inputOf({ input_tokens: 3, cache_read_input_tokens: 200_000, cache_creation_input_tokens: 1_000 })).toBe(201_003)
  })
})

describe('readRequest', () => {
  test('trims both strings and defaults the resume line', async () => {
    expect(readRequest({ instructions: '  keep the ids ', resume: ' go on ' })).toEqual({ instructions: 'keep the ids', resume: 'go on' })
    expect(readRequest({})).toEqual({ resume: RESUME_DEFAULT })
  })

  test('reads anything but a non-empty string as absent', async () => {
    expect(readRequest({ instructions: 7, resume: '' })).toEqual({ resume: RESUME_DEFAULT })
    expect(readRequest({ instructions: '   ', resume: ['x'] })).toEqual({ resume: RESUME_DEFAULT })
  })
})

describe('texts', () => {
  test('the compact description says what a call does and how to make one, and leaves when to the guidance', async () => {
    const description = describeCompact()
    expect(description).toContain('Runs when\nthis turn ends')
    expect(description).toContain('subagents keep running')
    expect(description).toContain('nothing needs saving beforehand')
    expect(description.endsWith('How: the last tool call of the turn, alone, after pending results have\narrived. It ends the turn, so anything the person should read comes before it.')).toBe(true)
    expect(description).not.toContain('When.')
  })

  test('the guidance names the tool, the harness threshold, when to compact and when not to', async () => {
    const flat = (text: string) => text.replace(/\n/g, ' ')
    const guidance = flat(compactGuidance(967_000))
    expect(guidance.startsWith('mcp__doperpowers__compact compacts your own context (main conversation only; subagents and forks cannot).')).toBe(true)
    expect(guidance).toContain(
      'The harness compacts on its own at about 967,000 tokens, a backstop rather than the plan. When you face a moment you think is the right time to compact, compact with mcp__doperpowers__compact (alone; the call ends your turn)',
    )
    expect(compactGuidance(undefined)).toContain("compacts on its own near the window's end")
    expect(guidance).toContain('Under ~300k, compact once the work at hand is done or little of substance remains; from 300k on, at any reasonable checkpoint.')
    expect(guidance).toContain('Not during an active design discussion whose state is the conversation itself')
    // In the guidance, not only the description: the tool waits behind ToolSearch, and a note is written before it loads.
    expect(guidance).toContain('so nothing needs saving beforehand: do not write scratch files to disk as notes to yourself')
    expect(guidance).toContain('keep session state in the summary and durable state in the repo, git, and living specs or ledgers')
    expect(guidance).not.toContain('ToolSearch')
    expect(guidance).not.toContain('offer')
    expect(guidance).not.toContain('Not compacting')
  })

  test('the guidance says when the context line comes and that it asks nothing, by the gate', async () => {
    const gated = compactGuidance(967_000)
    expect(gated).toContain("From 150,000 tokens on you see your context's size at each 50,000 more, as a line like (context: 250k/967k): a reading, not a request; it needs no reply.")
    expect(compactGuidance(467_000)).toContain('(context: 250k/467k)')
    expect(compactGuidance(undefined)).toContain('(context: 250k)')
    expect(compactGuidance(967_000, { floor: 0, step: 0 })).toContain("From 0 tokens on you see your context's size as it grows")
    expect(compactGuidance(967_000, { floor: 400_000, step: 50_000 })).toContain('(context: 400k/967k)')
    // A window whose threshold is under 250k shows its first mark.
    expect(compactGuidance(167_000)).toContain('(context: 150k/167k)')
  })

  test("the guidance takes the place of the engine's line under the plugin's heading, and only there", async () => {
    const delta = [
      '# MCP Server Instructions',
      '',
      'The following MCP servers have provided instructions for how to use their tools and resources:',
      '',
      '## doperpowers',
      'Tools registered by the doperpowers plugin through $.tool.register.',
      '',
      '## doperpowers-extra',
      'Its own line.',
      '',
      '## web',
      'Tools registered by the web plugin through $.tool.register.',
    ].join('\n')
    // `$` patterns in the guidance are written as they are.
    expect(withGuidance(delta, "When. Then $& and $'.")).toBe(delta.replace('Tools registered by the doperpowers plugin through $.tool.register.', () => "When. Then $& and $'."))
    const others = '# MCP Server Instructions\n\n## web\nTools registered by the web plugin through $.tool.register.'
    expect(withGuidance(others, 'When.')).toBe(others)
  })

  test('a block that already carries guidance, this version or an earlier one, is left as it is', async () => {
    // After a reload the engine runs the hook again over the text it answered
    // before, in a message every live loop has cached: anything but the same
    // text rewrites each loop's whole context.
    const delta = [
      '## doperpowers',
      'Tools registered by the doperpowers plugin through $.tool.register.',
      '',
      '## web',
      'Tools registered by the web plugin through $.tool.register.',
    ].join('\n')
    const once = withGuidance(delta, compactGuidance(967_000))
    expect(withGuidance(once, compactGuidance(967_000))).toBe(once)
    expect(withGuidance(once, compactGuidance(867_000, { floor: 0, step: 0 }))).toBe(once)
    // The last version with the turn-end offer (7.259.0) is left as it is too.
    const offered = delta.replace('Tools registered by the doperpowers plugin through $.tool.register.', 'mcp__doperpowers__compact compacts your own context (main conversation only; subagents and forks cannot).\n\nWhen to compact: ...')
    expect(withGuidance(offered, compactGuidance(967_000))).toBe(offered)
    // An earlier version's wording (7.220.0), whose first line alone the old pattern replaced.
    const earlier = delta.replace(
      'Tools registered by the doperpowers plugin through $.tool.register.',
      'mcp__doperpowers__compact compacts your own context at a checkpoint of your\nchoosing, in the main conversation only (a subagent or a fork cannot\ncompact).',
    )
    expect(withGuidance(earlier, compactGuidance(967_000))).toBe(earlier)
  })

  test('the not-run text names why, hands the request back, and leaves out the default resume line', async () => {
    expect(notRunReason('doperpowers: $.session.compact: Error during compaction: overloaded')).toBe('Error during compaction: overloaded')
    expect(notRunReason('blocked by a hook')).toBe('blocked by a hook')
    const bare = notRunText({ resume: RESUME_DEFAULT }, 'blocked by a hook')
    expect(bare).toBe(
      'The compaction you asked for did not run: blocked by a hook. Nothing was summarized; the conversation is whole.\n' +
        'If this is still a checkpoint, compact again (mcp__doperpowers__compact, alone); otherwise go on from where you were.',
    )
    expect(notRunText({ instructions: 'keep the ids', resume: 'Pick up M3.' }, 'x').split('\n').slice(2)).toEqual([
      'Your instructions were: keep the ids',
      'Your resume prompt was: Pick up M3.',
    ])
  })

  test('a compaction outrun by another turn is told from one that failed', async () => {
    expect(isOutrun('doperpowers: $.session.compact: a turn is running (t1); the conversation compacts between turns, so call it from turn.complete or later')).toBe(true)
    expect(isOutrun('doperpowers: $.session.compact: a turn is in flight; the conversation compacts between turns')).toBe(true)
    expect(isOutrun('an external turn is driving the conversation; it compacts between turns')).toBe(true)
    expect(isOutrun('a newer turn began before the compaction could be applied')).toBe(true)
    expect(isOutrun('Error during compaction: Request timed out.')).toBe(false)
    expect(isOutrun('Compaction canceled.')).toBe(false)
  })

  test('the scheduled text tells the model to end its turn and what comes next', async () => {
    const text = scheduledText({ resume: 'Pick up milestone 3.' })
    expect(text).toContain('End your turn now')
    expect(text).toContain('"Pick up milestone 3."')
  })
})


describe('the kept request', () => {
  const now = 1_800_000_000_000
  const kept = { stage: 'due', resume: 'Resume M3.', instructions: 'keep the ids', session: 's1', at: now - 60_000 }

  test('is read back by the session that wrote it, while it is fresh', async () => {
    expect(readKept(kept, 's1', now)).toEqual({ stage: 'due', resume: 'Resume M3.', instructions: 'keep the ids' })
    expect(readKept({ ...kept, stage: 'failed', why: 'x' }, 's1', now)).toEqual({ stage: 'failed', resume: 'Resume M3.', instructions: 'keep the ids', why: 'x' })
    // A fork or a branch copies the rows.
    expect(readKept(kept, 's2', now)).toBeUndefined()
    // A session opened again later is left alone; so is one whose clock makes no sense.
    expect(readKept(kept, 's1', now + KEPT_MS)).toBeUndefined()
    expect(readKept(kept, 's1', now - 2 * KEPT_MS)).toBeUndefined()
  })

  test('that is over, or of another shape, is nothing', async () => {
    for (const data of [undefined, null, 'x', { stage: 'over' }, { ...kept, resume: 7 }, { ...kept, at: 'then' }, { ...kept, stage: 'later' }]) {
      expect(readKept(data, 's1', now)).toBeUndefined()
    }
  })
})

type Handler = (...args: unknown[]) => unknown
type Matcher = Record<string, unknown> | undefined
type Entered = { text: string } | { drop: string }
/** A kept row's data. */
type Row = Record<string, unknown>

const start = (isInteractive: boolean) => ({ cwd: '/', surface: isInteractive ? ('terminal' as const) : null, isInteractive })
const turnEnd = (agentId?: string, turnId = 't') => ({ ...(agentId !== undefined && { agentId }), turnId, answer: '', durationMs: 1, isAborted: false, reason: 'answer' as const })
const compactAt = (trigger: SessionCompactTrigger = 'manual', agentId?: string) => ({ trigger, ...(agentId !== undefined && { agentId }), messages: [] })
/** An MCP instructions delta as the engine renders it (2.1.310), the plugin's block among others. */
const SERVER_DELTA = [
  '# MCP Server Instructions',
  '',
  'The following MCP servers have provided instructions for how to use their tools and resources:',
  '',
  '## doperpowers',
  'Tools registered by the doperpowers plugin through $.tool.register.',
  '',
  '## web',
  'Tools registered by the web plugin through $.tool.register.',
].join('\n')

/** A matcher as the engine reads one: a RegExp tests a string, an object is a partial at any depth, else `===`. */
function matches(matcher: unknown, value: unknown): boolean {
  if (matcher instanceof RegExp) {
    return typeof value === 'string' && matcher.test(value)
  }
  if (typeof matcher === 'object' && matcher !== null) {
    return typeof value === 'object' && value !== null && Object.entries(matcher).every(([k, v]) => matches(v, (value as Record<string, unknown>)[k]))
  }
  return matcher === value
}

/** A response's usage whose input comes to `tokens`. */
const usageOf = (tokens: number) => ({ input_tokens: 1, cache_read_input_tokens: tokens - 1, cache_creation_input_tokens: 0, output_tokens: 10, model: 'm' })

/**
 * A registrar that keeps the matched hooks, and an engine of plain records:
 * what the hooks call is written down, and what they are told is set here.
 * The shares of the shared events are called as register.tsx calls them.
 * A prompt the mod submits waits until the test lets it enter or settles it.
 */
function harness(
  options: {
    window?: number
    compactionWindow?: number
    tokens?: number
    surfaces?: RenderSurface[]
    env?: Record<string, string>
    compact?: () => Promise<unknown>
    usage?: () => never
    append?: () => Promise<unknown>
    /** The conversation's rows named doperpowers.compactOwed, for a module that starts on one. */
    rows?: Row[]
    session?: string
  } = {},
) {
  const hooks: { event: string; matcher: Matcher; handler: Handler; fallback?: Handler }[] = []
  const on = ((event: string, ...rest: unknown[]) => {
    const handler = rest[rest.length - 1] as Handler
    const matcher = rest.length > 1 ? (rest[0] as Matcher) : undefined
    const entry: (typeof hooks)[number] = { event, matcher, handler }
    hooks.push(entry)
    return { catch: (fallback: Handler) => void (entry.fallback = fallback) }
  }) as unknown as On
  const calls: { op: string; args: unknown }[] = []
  const record = (op: string) => (...args: unknown[]) => {
    calls.push({ op, args: args.length > 1 ? args : args[0] })
  }
  // The figure the next usage read answers; a test moves it between turns.
  // Undefined is the engine's answer until a response follows a compaction.
  // What the engine says the session does: `busy` where a prompt waited for the compaction, or a background agent runs.
  const state: { tokens: number | undefined; status: string; session: string } = { tokens: options.tokens ?? 12_000, status: 'idle', session: options.session ?? 's1' }
  // The mod's kept rows, and what the conversation holds after the newest of them.
  const rows: Row[] = options.rows ?? []
  const after: { role: string; text: string }[] = []
  // The timers the hooks started, run when a test says so.
  const timers: { ms: number; fn: () => void }[] = []
  // Prompts submitted and not yet settled, in the order they were queued.
  const queue: { text: string; settle: (entered: Entered) => void }[] = []
  const $ = {
    plugin: { name: 'doperpowers' },
    session: {
      surfaces: async () => options.surfaces ?? ['terminal'],
      // The breakdown, asked for, measures against the compaction window.
      usage: async (args?: { breakdown?: string }) => {
        options.usage?.()
        return {
          context: {
            tokens: state.tokens,
            window: options.window ?? 1_000_000,
            percent: 31,
            ...(args?.breakdown !== undefined &&
              options.compactionWindow !== undefined && { breakdown: { rawMaxTokens: options.compactionWindow, maxTokens: options.compactionWindow } }),
          },
          rateLimits: [],
        }
      },
      id: async () => state.session,
      info: async () => ({ transcriptPath: '', state: { status: state.status } }),
      messages: async (args: { name?: string; after?: string }) => (args.name !== undefined ? rows.map((data, i) => ({ role: 'user', text: '', toolUses: [], uuid: `r${i}`, data })) : after),
      append: async (args: unknown) => {
        const { name, data } = (args as { message: { name?: string; data?: Row } }).message
        if (name === 'doperpowers.compactOwed') {
          rows.push(data as Row)
          return { uuid: 'r', message: {} }
        }
        calls.push({ op: 'session.append', args })
        return options.append === undefined ? { uuid: 'u', message: (args as { message: unknown }).message } : options.append()
      },
      compact: async (args: unknown) => {
        calls.push({ op: 'session.compact', args })
        return options.compact === undefined ? { messages: [], tokensBefore: 362_400, tokensAfter: 20_000 } : options.compact()
      },
    },
    env: { get: async (name: string) => options.env?.[name] },
    tool: { register: async (spec: { name: string }) => (calls.push({ op: 'tool.register', args: spec }), { tool: `mcp__doperpowers__${spec.name}` }) },
    prompt: {
      submit: (args: { text: string }) =>
        new Promise<Entered>((settle) => {
          calls.push({ op: 'prompt.submit', args })
          queue.push({ text: args.text, settle })
        }),
    },
    ui: { toast: record('ui.toast'), log: record('ui.log') },
    clock: {
      after: (ms: number, fn: () => void) => {
        const timer = setTimeout(fn, ms)
        return { cancel: () => clearTimeout(timer) }
      },
      every: (ms: number, fn: () => void) => {
        timers.push({ ms, fn })
        return { cancel: () => {} }
      },
    },
  }
  resetCompact()
  registerCompact(on)
  // Real time, held still where a test moves it.
  const engine = $ as unknown as EngineInterface
  const mod = { start: compactStart, turnStart: compactTurnStart, turnComplete: compactTurnComplete }
  const find = (event: string, e: Record<string, unknown>) => {
    const hook = hooks.find((h) => h.event === event && matches(h.matcher ?? {}, e))
    if (hook === undefined) {
      throw new Error(`no ${event} hook for ${JSON.stringify(e)}`)
    }
    return hook
  }
  // Lets the detached submit settle: a few microtask turns, no timer.
  const settle = async () => {
    for (let i = 0; i < 60; i++) {
      await Promise.resolve()
    }
  }
  const call = (e: Record<string, unknown>) => find('tool.call', e).handler($, e, async () => ({}))
  /** A turn's start, of main or of the subagent `agentId`. */
  const begin = async (agentId?: string, turnId = 't') => {
    const e = { text: '', turnId, ...(agentId !== undefined && { agentId }) }
    await find('turn.start', e).handler($, e, async () => ({ turnId }))
  }
  /** A row main's conversation (or `agentId`'s) keeps. */
  const keep = async (door: string, message: Record<string, unknown>, agentId?: string) => {
    const e = { door, message, uuid: 'u', origin: { kind: 'engine' }, ...(agentId !== undefined && { agentId }) }
    await find('session.append', e).handler($, e, async () => ({ uuid: 'u', message }))
  }
  /** The rows of a response calling compact, and the call's own answer; `beside` are its other tool calls. */
  const askCompact = async (beside: string[] = []) => {
    const names = [COMPACT, ...beside]
    await keep('response', { type: 'assistant', role: 'assistant', content: names.map((name, i) => ({ type: 'tool_use', id: `c${i}`, name, input: {} })) })
    await call({ tool: COMPACT, tool_use_id: 'c0', resume: 'Resume M3.' })
    for (const [i] of names.entries()) {
      await keep('tool-result', { type: 'user', role: 'user', content: [{ type: 'tool_result', tool_use_id: `c${i}`, content: 'ok' }] })
    }
  }
  /** Main's step `index`, through the mod's turn.step hook: whether it asked the model, and what it streamed. */
  const request = async (index = 1, agentId?: string) => {
    let isAsked = false
    const e = { turnId: 't', index, model: 'm', messageCount: 3, ...(agentId !== undefined && { agentId }) }
    const next = (async function* () {
      isAsked = true
      return { turnId: 't', index, answer: 'A closing line.', toolUses: [], stopReason: 'end_turn', usage: null }
    }) as unknown as () => AsyncGenerator<unknown, unknown>
    const generator = find('turn.step', e).handler($, e, next) as AsyncGenerator<unknown, { answer: string; stopReason: string }>
    const chunks: unknown[] = []
    for (;;) {
      const item = await generator.next()
      if (item.done === true) return { isAsked, chunks, answered: item.value }
      chunks.push(item.value)
    }
  }
  /** An interactive session's start, through the mod's hook. */
  const open = () => find('session.start', start(true)).handler($, start(true), async () => ({}))
  /** The mod's own timers, once each. */
  const tick = async () => {
    for (const timer of timers) timer.fn()
    await settle()
  }
  /**
   * A model request of main (or of `agentId`), through the mod's turn.step
   * hook: its response answered over `tokens` (null: no usage), calling
   * `tools` tools. Answers what the hook returned.
   */
  const step = async (tokens: number | null, { tools = 1, agentId }: { tools?: number; agentId?: string } = {}) => {
    const e = { turnId: 't', index: 0, model: 'm', messageCount: 3, ...(agentId !== undefined && { agentId }) }
    const result = {
      turnId: 't',
      index: 0,
      answer: '',
      toolUses: Array.from({ length: tools }, (_, i) => ({ id: `u${i}`, name: 'Bash', input: {} })),
      stopReason: tools > 0 ? 'tool_use' : 'end_turn',
      usage: tokens === null ? null : usageOf(tokens),
    }
    const next = (async function* () {
      yield { kind: 'text', index: 0, text: '', ref: 1 }
      return result
    }) as unknown as () => AsyncGenerator<unknown, unknown>
    const generator = find('turn.step', e).handler($, e, next) as AsyncGenerator<unknown, unknown>
    for (;;) {
      const item = await generator.next()
      if (item.done === true) return item.value
    }
  }
  const end = async (e: Record<string, unknown> = turnEnd()) => {
    await find('turn.complete', e).handler($, e, async () => ({ text: '' }))
    await settle()
  }
  /** A main turn the model answers, begun after a response over `tokens` (the figure the engine reads then). */
  const turn = async (tokens?: number) => {
    if (tokens !== undefined) {
      state.tokens = tokens
    }
    await begin()
    await end()
  }
  /** The oldest prompt waiting enters, its turn starting; answers its text. */
  const enter = async () => {
    const waiting = queue.shift()
    if (waiting === undefined) {
      throw new Error('no prompt waits to enter')
    }
    await begin()
    waiting.settle({ text: waiting.text })
    await settle()
    return waiting.text
  }
  const submitted = () => calls.filter((c) => c.op === 'prompt.submit').map((c) => (c.args as { text: string }).text)
  /** The context lines appended, as the model reads them. */
  const lines = () =>
    calls
      .filter((c) => c.op === 'session.append')
      .map((c) => (c.args as { message: { content: { text: string }[] } }).message.content.map((b) => b.text).join(''))
  const registered = () => calls.filter((c) => c.op === 'tool.register').map((c) => (c.args as { name: string }).name)
  /**
   * A prompt the person types at the terminal, over the turn `turnId` (none:
   * the session was idle), as the engine raises it, its hook's budget
   * `remainingMs`: settles once the mod's hook passes it on, which `calls`
   * records.
   */
  const typed = (text: string, turnId?: string, remainingMs = 10_000) => {
    const e = { text, origin: { kind: 'composer' }, wait: false, ...(turnId !== undefined && { turnId }) }
    const next = Object.assign(
      async (down: { text: string; context?: string[] }) => {
        calls.push({ op: 'typed passed', args: down.text })
        return down
      },
      { budget: { ms: 10_000, remainingMs } },
    )
    return find('prompt.submit', e).handler($, e, next) as Promise<Entered>
  }
  const passed = () => calls.filter((c) => c.op === 'typed passed').map((c) => c.args)
  /**
   * A prompt from `kind` (a notification, a peer, the person) entering through
   * the mod's prompt.submit hook, the engine's usage figure set to `tokens`
   * first: answers what passed beneath, its context included.
   */
  const prompt = async (tokens: number | undefined, kind = 'task-notification', turnId?: string) => {
    state.tokens = tokens
    const e = { text: 'p', origin: { kind }, wait: false, ...(turnId !== undefined && { turnId }) }
    const next = Object.assign(async (down: { text: string; context?: string[] }) => down, { budget: { ms: 10_000, remainingMs: 10_000 } })
    return (await find('prompt.submit', e).handler($, e, next)) as { text: string; context?: string[] }
  }
  /** An MCP instructions delta of the loop `agentId` (none: the main conversation's) on its way to the model, answered `beneath` below the mod. */
  const attach = (text: string, agentId?: string, beneath: string | null = text) => {
    const e = { type: 'mcp_instructions_delta', text, origin: { kind: 'engine' }, ...(agentId !== undefined && { agentId }) }
    return find('prompt.attachment', e).handler($, e, async () => ({ text: beneath })) as Promise<{ text: string | null }>
  }
  const sessionCompact = (e: Record<string, unknown>, beneath: Record<string, unknown> = { messages: [], tokensBefore: 362_400, tokensAfter: 20_000 }) =>
    find('session.compact', e).handler($, e, async () => beneath) as Promise<Record<string, unknown>>
  return { calls, call, open, keep, askCompact, request, tick, timers, begin, step, end, turn, enter, submitted, lines, typed, passed, prompt, attach, sessionCompact, mod, engine, settle, registered, state, queue, hooks, rows, after }
}

describe('registerCompact', () => {
  test('registers the compact tool alone at session start, left to the engine to place behind ToolSearch', async () => {
    const h = harness()
    await h.mod.start(h.engine, start(true))
    expect(h.registered()).toEqual(['compact'])
    const spec = h.calls.find((c) => c.op === 'tool.register' && (c.args as { name: string }).name === 'compact')?.args as Record<string, unknown>
    expect(spec.description).toBe(describeCompact())
    expect('isDeferred' in spec).toBe(false)
    expect(h.hooks.filter((x) => x.event === 'tool.describe')).toEqual([])
  })

  test('nothing of the mod submits a prompt or holds a Stop: the context line starts no turn', async () => {
    const h = harness()
    expect(h.hooks.filter((x) => x.event === 'classic.Stop')).toEqual([])
    expect(h.hooks.filter((x) => x.event === 'prompt.submit')).toHaveLength(1)
    await h.mod.start(h.engine, start(true))
    for (const tokens of [150_000, 200_000, 250_000]) {
      await h.step(tokens)
      await h.turn(tokens + 10_000)
    }
    expect(h.lines()).toHaveLength(3)
    expect(h.submitted()).toEqual([])
  })

  test("the main conversation's server instructions carry the guidance, by the window and the gate", async () => {
    const h = harness({ env: { DOPERPOWERS_COMPACT_CONTEXT_FLOOR: '200000' } })
    await h.mod.start(h.engine, start(true))
    const text = (await h.attach(SERVER_DELTA)).text
    expect(text).toBe(withGuidance(SERVER_DELTA, compactGuidance(967_000, { floor: 200_000, step: CONTEXT_GATE.step })))
    expect(text).toContain('## doperpowers\nmcp__doperpowers__compact compacts your own context')
    expect(text).toContain('## web\nTools registered by the web plugin through $.tool.register.')
  })

  test('server instructions the hook already answered come back unchanged when it runs over them again', async () => {
    const h = harness()
    await h.mod.start(h.engine, start(true))
    const text = (await h.attach(SERVER_DELTA)).text!
    expect(await h.attach(text)).toEqual({ text })
  })

  test("a subagent's row rendered first carries the same guidance as the main conversation's", async () => {
    const h = harness()
    await h.mod.start(h.engine, start(true))
    const subagent = await h.attach(SERVER_DELTA, 'a1')
    expect(subagent).toEqual({ text: withGuidance(SERVER_DELTA, compactGuidance(967_000)) })
    expect(await h.attach(SERVER_DELTA)).toEqual(subagent)
  })

  test('a session without surfaces and an attachment dropped beneath are left as they are', async () => {
    const h = harness()
    await h.mod.start(h.engine, start(true))
    expect(await h.attach(SERVER_DELTA, undefined, null)).toEqual({ text: null })
    const headless = harness({ surfaces: [] })
    expect(await headless.attach(SERVER_DELTA)).toEqual({ text: SERVER_DELTA })
  })

  test('the guidance carries the window and env gate before session.start runs after a reload', async () => {
    const h = harness({
      compactionWindow: 900_000,
      env: { DOPERPOWERS_COMPACT_CONTEXT_FLOOR: '200000', DOPERPOWERS_COMPACT_CONTEXT_STEP: '25000' },
    })
    expect(h.registered()).toEqual([])
    const text = (await h.attach(SERVER_DELTA, 'fork')).text
    expect(text).toBe(withGuidance(SERVER_DELTA, compactGuidance(867_000, { floor: 200_000, step: 25_000 })))
    expect(text).toContain('compacts on its own at about 867,000 tokens')
    expect(text).toContain('From 200,000 tokens on')
    expect(await h.attach(SERVER_DELTA)).toEqual({ text })
    expect(h.registered()).toEqual([])
  })

  test('a failed window read still gives the guidance with its env gate', async () => {
    const h = harness({
      usage: () => {
        throw new Error('no session')
      },
      env: { DOPERPOWERS_COMPACT_CONTEXT_FLOOR: '0', DOPERPOWERS_COMPACT_CONTEXT_STEP: '0' },
    })
    const text = (await h.attach(SERVER_DELTA)).text
    expect(text).toBe(withGuidance(SERVER_DELTA, compactGuidance(undefined, { floor: 0, step: 0 })))
    expect(text).toContain("compacts on its own near the window's end")
  })

  test('a step that calls tools appends the context line once a new mark is reached, against the compaction window', async () => {
    const h = harness({ window: 1_000_000, compactionWindow: 500_000 })
    await h.mod.start(h.engine, start(true))
    expect((await h.attach(SERVER_DELTA)).text).toContain('at about 467,000 tokens')
    await h.step(149_000)
    expect(h.lines()).toEqual([])
    await h.step(152_300)
    expect(h.lines()).toEqual(['(context: 152k/467k)'])
    await h.step(190_000)
    await h.step(199_999)
    expect(h.lines()).toHaveLength(1)
    // A jump past several marks is one line.
    await h.step(312_000)
    expect(h.lines()).toEqual(['(context: 152k/467k)', '(context: 312k/467k)'])
    const append = h.calls.find((c) => c.op === 'session.append')!.args
    expect(append).toEqual({ message: { type: 'user', content: [{ type: 'text', text: '(context: 152k/467k)' }] } })
  })

  test("the step's own answer passes through untouched", async () => {
    const h = harness()
    await h.mod.start(h.engine, start(true))
    expect(await h.step(200_000)).toMatchObject({ stopReason: 'tool_use', usage: { cache_read_input_tokens: 199_999 } })
    expect(await h.step(260_000, { tools: 0 })).toMatchObject({ stopReason: 'end_turn' })
  })

  test('a step that ends the turn leaves its mark to the next prompt, from anyone, as context beside it', async () => {
    const h = harness()
    await h.mod.start(h.engine, start(true))
    await h.step(205_000, { tools: 0 })
    expect(h.lines()).toEqual([])
    expect(await h.prompt(205_400)).toEqual({ text: 'p', origin: { kind: 'task-notification' }, wait: false, context: ['(context: 205k/967k)'] })
    expect(await h.prompt(230_000, 'composer')).not.toHaveProperty('context')
    expect((await h.prompt(251_000, 'peer', 't')).context).toEqual(['(context: 251k/967k)'])
    expect(h.lines()).toEqual([])
  })

  test("a prompt's own context from above is kept, the line after it", async () => {
    const h = harness()
    await h.mod.start(h.engine, start(true))
    h.state.tokens = 300_000
    const e = { text: 'p', origin: { kind: 'composer' }, wait: false, context: ['from above'] }
    const next = Object.assign(async (down: unknown) => down, { budget: { ms: 10_000, remainingMs: 10_000 } })
    const hook = h.hooks.find((x) => x.event === 'prompt.submit')!
    expect(await hook.handler(h.engine, e, next)).toMatchObject({ context: ['from above', '(context: 300k/967k)'] })
  })

  test('a step with no usage, a subagent step, and a subagent turn start append nothing', async () => {
    const h = harness({ tokens: 400_000 })
    await h.mod.start(h.engine, start(true))
    await h.step(null)
    await h.step(400_000, { agentId: 'a1' })
    await h.begin('a1')
    expect(h.lines()).toEqual([])
  })

  test('a session without surfaces gets no line', async () => {
    const h = harness({ surfaces: [] })
    await h.step(400_000)
    expect(await h.prompt(450_000)).not.toHaveProperty('context')
    expect(h.lines()).toEqual([])
  })

  test('a main-conversation compaction starts the marks over, and a prompt before any figure after it carries no line', async () => {
    for (const trigger of ['manual', 'auto', 'plugin'] as const) {
      const h = harness()
      await h.mod.start(h.engine, start(true))
      await h.step(260_000)
      await h.sessionCompact(compactAt(trigger))
      expect(await h.prompt(undefined, 'plugin')).not.toHaveProperty('context')
      await h.step(262_000)
      expect(h.lines()).toEqual(['(context: 260k/967k)', '(context: 262k/967k)'])
    }
  })

  test("a skipped compaction, a subagent's or a precompute leaves the marks as they were", async () => {
    for (const [e, beneath] of [
      [compactAt(), { skip: 'blocked by a hook' }],
      [compactAt('auto', 'a1'), undefined],
      [compactAt('precompute'), undefined],
    ] as const) {
      const h = harness()
      await h.mod.start(h.engine, start(true))
      await h.step(260_000)
      await h.sessionCompact(e, beneath)
      await h.step(262_000)
      expect(h.lines()).toHaveLength(1)
    }
  })

  test('a figure below the last mark, with no compaction told of, starts the marks over', async () => {
    const h = harness()
    await h.mod.start(h.engine, start(true))
    await h.step(320_000)
    await h.step(160_000)
    expect(h.lines()).toEqual(['(context: 320k/967k)', '(context: 160k/967k)'])
  })

  test('the environment overrides the gate, a figure at a time, and a bad one is ignored', async () => {
    const every = harness({ env: { DOPERPOWERS_COMPACT_CONTEXT_FLOOR: '0', DOPERPOWERS_COMPACT_CONTEXT_STEP: '0' } })
    await every.mod.start(every.engine, start(true))
    await every.step(12_000)
    await every.step(12_400)
    await every.step(12_400)
    expect(every.lines()).toEqual(['(context: 12k/967k)', '(context: 12k/967k)'])

    const bad = harness({ env: { DOPERPOWERS_COMPACT_CONTEXT_FLOOR: 'abc', DOPERPOWERS_COMPACT_CONTEXT_STEP: '-1' } })
    await bad.mod.start(bad.engine, start(true))
    await bad.step(149_000)
    await bad.step(151_000)
    await bad.step(199_000)
    expect(bad.lines()).toEqual(['(context: 151k/967k)'])
  })

  test('a line refused beneath, or an append that throws, is logged and not retried; a window that cannot be read gives the size alone', async () => {
    const refused = harness({ append: async () => ({ deny: 'policy' }) })
    await refused.mod.start(refused.engine, start(true))
    await refused.step(160_000)
    await refused.step(170_000)
    expect(refused.lines()).toHaveLength(1)
    expect(refused.calls.some((c) => c.op === 'ui.log' && JSON.stringify(c.args).includes('policy'))).toBe(true)

    const thrown = harness({
      append: async () => {
        throw new Error('no loop')
      },
    })
    await thrown.mod.start(thrown.engine, start(true))
    expect(await thrown.step(160_000)).toMatchObject({ stopReason: 'tool_use' })
    expect(thrown.calls.some((c) => c.op === 'ui.log' && JSON.stringify(c.args).includes('no loop'))).toBe(true)

    let fail = false
    const blind = harness({
      usage: () => {
        if (fail) {
          throw new Error('no session')
        }
        return undefined as never
      },
    })
    await blind.mod.start(blind.engine, start(true))
    fail = true
    await blind.step(160_000)
    expect(blind.lines()).toEqual(['(context: 160k)'])
    // On a prompt the figure itself cannot be read: it passes with no line, logged.
    expect(await blind.prompt(260_000)).not.toHaveProperty('context')
    expect(blind.calls.some((c) => c.op === 'ui.log' && JSON.stringify(c.args).includes('no session'))).toBe(true)
  })

  test('a compact call is answered at once and compacted when the main turn ends, then the resume prompt enters', async () => {
    const h = harness()
    await h.mod.start(h.engine, start(true))
    await h.step(260_000)
    await h.begin()
    const answer = (await h.call({ tool: COMPACT, tool_use_id: 't1', instructions: 'keep the plan', resume: 'Resume M3.' })) as { result: string }
    expect(answer.result).toContain('End your turn now')
    expect(h.calls.some((c) => c.op === 'session.compact')).toBe(false)

    // A subagent's turn end in between is not the main conversation's.
    await h.end(turnEnd('a1'))
    expect(h.calls.some((c) => c.op === 'session.compact')).toBe(false)

    await h.end()
    const ops = h.calls.filter((c) => c.op === 'session.compact' || c.op === 'prompt.submit')
    expect(ops).toEqual([
      { op: 'session.compact', args: { instructions: 'keep the plan' } },
      { op: 'prompt.submit', args: { text: 'Resume M3.', wait: false } },
    ])
    expect(await h.enter()).toBe('Resume M3.')

    // This plugin's compaction passes no hook of its own, so it starts the
    // marks over itself: the same figure is a line again.
    await h.step(260_000)
    expect(h.lines()).toEqual(['(context: 260k/967k)', '(context: 260k/967k)'])

    // The request is spent: no turn end compacts again.
    await h.end()
    expect(h.calls.filter((c) => c.op === 'session.compact').length).toBe(1)
  })

  test('a request of a turn that did not end in an answer is dropped at its end', async () => {
    const h = harness()
    await h.call({ tool: COMPACT, tool_use_id: 't1' })
    await h.end({ ...turnEnd(), isAborted: true, reason: 'aborted' })
    expect(isCompactOwed()).toBe(false)
    await h.begin(undefined, 't2')
    await h.mod.turnComplete(h.engine, turnEnd(undefined, 't2'))
    await h.settle()
    expect(h.calls.some((c) => c.op === 'session.compact' || c.op === 'prompt.submit')).toBe(false)
  })

  test("a subagent's turn starting before the main turn ends keeps the request", async () => {
    const h = harness()
    await h.call({ tool: COMPACT, tool_use_id: 't1' })
    h.mod.turnStart({ turnId: 'x', agentId: 'a1' })
    await h.mod.turnComplete(h.engine, turnEnd())
    await h.settle()
    expect(h.calls.filter((c) => c.op === 'session.compact').length).toBe(1)
  })

  test('a call from a subagent is refused', async () => {
    const h = harness()
    const answer = (await h.call({ tool: COMPACT, tool_use_id: 't1', agentId: 'a1' })) as { deny?: string }
    expect(answer.deny).toContain('main conversation')
    await h.mod.turnComplete(h.engine, turnEnd())
    expect(h.calls.some((c) => c.op === 'session.compact')).toBe(false)
  })

  test("a prompt the person types over the turn that called compact passes once the compaction's outcome is in", async () => {
    let finish = () => {}
    const h = harness({ compact: () => new Promise((resolve) => (finish = () => resolve({ messages: [], tokensBefore: 400_000, tokensAfter: 20_000 }))) })
    await h.mod.start(h.engine, start(true))
    await h.begin()
    await h.call({ tool: COMPACT, tool_use_id: 't1', resume: 'Resume M3.' })
    const held = h.typed('and keep the ids', 't')
    await h.settle()
    expect(h.passed()).toEqual([])
    const ending = h.end()
    await h.settle()
    expect(h.calls.some((c) => c.op === 'session.compact')).toBe(true)
    expect(h.passed()).toEqual([])
    finish()
    await ending
    // Its turn is the first after the compaction, so it brings the resume prompt.
    expect(await held).toMatchObject({ text: 'and keep the ids', context: [outcomeContext({ stage: 'stood', resume: 'Resume M3.' })] })
    expect(h.passed()).toEqual(['and keep the ids'])
    expect(h.submitted()).toEqual([])
  })

  test("a held prompt goes on its own before its hook's budget runs out, the compaction still due", async () => {
    const h = harness()
    await h.mod.start(h.engine, start(true))
    await h.begin()
    await h.call({ tool: COMPACT, tool_use_id: 't1' })
    const held = h.typed('a long final reply', 't', HOLD_SPARE_MS + 50)
    await h.settle()
    expect(h.passed()).toEqual([])
    await held
    expect(h.passed()).toEqual(['a long final reply'])
    expect(h.calls.some((c) => c.op === 'session.compact')).toBe(false)
  })

  test('a prompt whose hold runs out while the compaction runs carries no line from before it', async () => {
    let finish = () => {}
    const h = harness({ tokens: 300_000, compact: () => new Promise((resolve) => (finish = () => resolve({ messages: [], tokensBefore: 300_000, tokensAfter: 20_000 }))) })
    await h.mod.start(h.engine, start(true))
    await h.begin()
    await h.call({ tool: COMPACT, tool_use_id: 't1' })
    const ending = h.end()
    await h.settle()
    expect(h.calls.some((c) => c.op === 'session.compact')).toBe(true)
    // The hook's budget runs out with the compaction still under way, a mark due.
    const held = (await h.typed('a long final reply', 't', HOLD_SPARE_MS + 50)) as { context?: string[] }
    expect(h.passed()).toEqual(['a long final reply'])
    expect(held).not.toHaveProperty('context')
    finish()
    await ending
  })

  test('a held prompt goes when the turn ends without an answer, and the request with it', async () => {
    const h = harness()
    await h.mod.start(h.engine, start(true))
    await h.begin()
    await h.call({ tool: COMPACT, tool_use_id: 't1' })
    const held = h.typed('stop there', 't')
    await h.end({ ...turnEnd(), isAborted: true, reason: 'aborted' })
    await held
    expect(h.passed()).toEqual(['stop there'])
    expect(h.calls.some((c) => c.op === 'session.compact' || c.op === 'prompt.submit')).toBe(false)
  })

  test('a prompt typed while idle, or over a turn that called no compact, is not held', async () => {
    const h = harness({ tokens: 12_000 })
    await h.mod.start(h.engine, start(true))
    await h.begin()
    await h.typed('over a plain turn', 't')
    await h.call({ tool: COMPACT, tool_use_id: 't1' })
    // The engine reserved the session for an idle prompt before raising it.
    await h.typed('from idle')
    expect(h.passed()).toEqual(['over a plain turn', 'from idle'])
  })

  test('a compaction that did not run is told to the model in the resume prompt\'s place, with its request', async () => {
    const skipped = harness({ compact: async () => ({ skip: 'blocked by a hook' }) })
    await skipped.call({ tool: COMPACT, tool_use_id: 't1' })
    await skipped.mod.turnComplete(skipped.engine, turnEnd())
    await skipped.settle()
    expect(skipped.calls.some((c) => c.op === 'ui.toast' && String(c.args).includes('blocked by a hook'))).toBe(true)
    expect(skipped.submitted()).toEqual([notRunText({ resume: RESUME_DEFAULT }, 'blocked by a hook')])

    // A real failure is told the same way.
    const failed = harness({
      compact: async () => {
        throw new Error('doperpowers: $.session.compact: Error during compaction: overloaded')
      },
    })
    await failed.call({ tool: COMPACT, tool_use_id: 't1', instructions: 'keep the plan', resume: 'Resume M3.' })
    await failed.mod.turnComplete(failed.engine, turnEnd())
    await failed.settle()
    const [told] = failed.submitted()
    expect(told).toContain('The compaction you asked for did not run: Error during compaction: overloaded.')
    expect(told).toContain('Your instructions were: keep the plan')
    expect(told).toContain('Your resume prompt was: Resume M3.')
  })

  /** A harness whose first `losses` compactions find another turn begun. */
  const outrun = (losses: number) => {
    let left = losses
    return harness({
      compact: async () => {
        if (left-- > 0) throw new Error('doperpowers: $.session.compact: a turn is in flight; the conversation compacts between turns')
        return { messages: [], tokensBefore: 400_000, tokensAfter: 20_000 }
      },
    })
  }
  const compactions = (h: ReturnType<typeof harness>) => h.calls.filter((c) => c.op === 'session.compact').map((c) => c.args)

  test('a compaction outrun by a waiting prompt runs at the end of that turn, with nothing queued or shown in between', async () => {
    const h = outrun(2)
    await h.mod.start(h.engine, start(true))
    await h.begin(undefined, 't1')
    await h.call({ tool: COMPACT, tool_use_id: 'c', instructions: 'keep the plan', resume: 'Resume M3.' })
    for (const turnId of ['t1', 't2']) {
      await h.end(turnEnd(undefined, turnId))
      // A prompt of the plugin's waiting here would outrun the next try itself.
      expect(h.submitted()).toEqual([])
      expect(isCompactOwed()).toBe(true)
      await h.begin(undefined, `t${Number(turnId.slice(1)) + 1}`)
    }
    expect(h.calls.filter((c) => c.op === 'ui.toast')).toEqual([])
    expect(h.calls.filter((c) => c.op === 'ui.log').every((c) => (c.args as [string, { to: string }])[1].to === 'debug')).toBe(true)
    await h.end(turnEnd(undefined, 't3'))
    expect(compactions(h)).toEqual(Array.from({ length: 3 }, () => ({ instructions: 'keep the plan' })))
    expect(h.submitted()).toEqual(['Resume M3.'])
    // Owed until the model answers over its resume prompt, so no reload comes between.
    await h.enter()
    expect(isCompactOwed()).toBe(true)
    await h.step(30_000)
    expect(isCompactOwed()).toBe(false)
  })

  test("an outrun request is dropped when the turn that came first is interrupted, and replaced by that turn's own call", async () => {
    const dropped = outrun(1)
    await dropped.call({ tool: COMPACT, tool_use_id: 'c' })
    await dropped.end(turnEnd(undefined, 't1'))
    await dropped.end({ ...turnEnd(undefined, 't2'), isAborted: true, reason: 'aborted' })
    await dropped.end(turnEnd(undefined, 't3'))
    expect(compactions(dropped)).toHaveLength(1)
    expect(dropped.submitted()).toEqual([])

    const replaced = outrun(1)
    await replaced.call({ tool: COMPACT, tool_use_id: 'c', resume: 'Resume M3.' })
    await replaced.end(turnEnd(undefined, 't1'))
    await replaced.call({ tool: COMPACT, tool_use_id: 'c', resume: 'Resume M4.' })
    await replaced.end(turnEnd(undefined, 't2'))
    expect(replaced.submitted()).toEqual(['Resume M4.'])
  })

  test('outrun by what is no turn (a slash command), the request is tried again while none runs, and never during one', async () => {
    const h = outrun(1)
    await h.open()
    expect(h.timers.map((t) => t.ms)).toEqual([RETRY_MS])
    await h.begin(undefined, 't1')
    await h.call({ tool: COMPACT, tool_use_id: 'c', resume: 'Resume M3.' })
    await h.tick()
    expect(compactions(h)).toHaveLength(0)
    await h.end(turnEnd(undefined, 't1'))
    expect(h.submitted()).toEqual([])
    await h.tick()
    expect(compactions(h)).toHaveLength(2)
    expect(h.submitted()).toEqual(['Resume M3.'])
    await h.tick()
    expect(compactions(h)).toHaveLength(2)
  })

  test("the next turn's start before the last one's end is through leaves that turn running, so no timer compacts under it", async () => {
    const h = outrun(1)
    await h.open()
    await h.begin(undefined, 't1')
    await h.call({ tool: COMPACT, tool_use_id: 'c' })
    await h.begin(undefined, 't2')
    await h.end(turnEnd(undefined, 't1'))
    await h.tick()
    expect(compactions(h)).toHaveLength(1)
    await h.end(turnEnd(undefined, 't2'))
    expect(compactions(h)).toHaveLength(2)
  })

  test("another compaction of the conversation, the person's or the harness's, leaves an outrun request its resume prompt alone", async () => {
    for (const trigger of ['manual', 'auto'] as const) {
      const h = outrun(1)
      await h.call({ tool: COMPACT, tool_use_id: 'c', resume: 'Resume M3.' })
      await h.end(turnEnd(undefined, 't1'))
      await h.sessionCompact(compactAt(trigger, 'a1'))
      await h.sessionCompact(compactAt(trigger))
      expect(h.submitted()).toEqual([])
      await h.end(turnEnd(undefined, 't2'))
      expect(compactions(h)).toHaveLength(1)
      expect(h.submitted()).toEqual(['Resume M3.'])
    }
    // A summary kept for later replaces nothing.
    const kept = outrun(1)
    await kept.call({ tool: COMPACT, tool_use_id: 'c' })
    await kept.end(turnEnd(undefined, 't1'))
    await kept.sessionCompact(compactAt('precompute'))
    await kept.end(turnEnd(undefined, 't2'))
    expect(compactions(kept)).toHaveLength(2)
  })

  test('an API error or a refusal in the turn that came first does not lose the request', async () => {
    for (const reason of ['error', 'refusal']) {
      const h = outrun(1)
      await h.call({ tool: COMPACT, tool_use_id: 'c', resume: 'Resume M3.' })
      await h.end(turnEnd(undefined, 't1'))
      await h.end({ ...turnEnd(undefined, 't2'), reason })
      expect(compactions(h)).toHaveLength(2)
      expect(h.submitted()).toEqual(['Resume M3.'])
    }
  })

  test("another conversation in this one's place drops the request; a swap that did not go through keeps it", async () => {
    const h = outrun(1)
    await h.open()
    await h.call({ tool: COMPACT, tool_use_id: 'c' })
    await h.end(turnEnd(undefined, 't1'))
    const load = (beneath: object) => h.hooks.find((x) => x.event === 'session.load')!.handler(h.engine, { messages: [] }, async () => beneath)
    await load({ skip: 'on hold' })
    expect(isCompactOwed()).toBe(true)
    await load({ id: 's2' })
    expect(isCompactOwed()).toBe(false)
    await h.tick()
    expect(compactions(h)).toHaveLength(1)
  })

  test('a compact call alone ends the turn: the next step makes no request', async () => {
    const h = harness()
    await h.askCompact()
    // The engine's own reminders ride every request and wait on nothing.
    await h.keep('attachment', { type: 'attachment', name: 'output_style', role: 'user', isMeta: true, content: [{ type: 'text', text: 'style' }] })
    await h.keep('queue', { type: 'user', role: 'user', content: [{ type: 'text', text: 'a message that waits' }] })
    const { isAsked, chunks, answered } = await h.request()
    expect(isAsked).toBe(false)
    expect(chunks).toEqual([{ kind: 'text', index: 0, text: COMPACTING }, { kind: 'stop', stopReason: 'end_turn', usage: null }])
    expect(answered).toMatchObject({ answer: COMPACTING, toolUses: [], stopReason: 'end_turn' })
    await h.keep('response', { type: 'assistant', role: 'assistant', content: [{ type: 'text', text: COMPACTING }] })
    await h.end()
    expect(h.submitted()).toEqual(['Resume M3.'])
  })

  test('the model is asked where the step carries it more: another call, a refused compact, a prompt or a hook\'s words delivered meanwhile', async () => {
    const beside = harness()
    await beside.askCompact(['Bash'])
    expect((await beside.request()).isAsked).toBe(true)

    for (const [door, message] of [
      ['attachment', { type: 'attachment', name: 'queued_command', role: 'user', content: [{ type: 'text', text: 'a peer writes' }] }],
      ['delivery', { type: 'user', role: 'user', content: [{ type: 'text', text: 'a delivery' }] }],
      ['hook-context', { type: 'attachment', name: 'hook_additional_context', role: 'user', content: [{ type: 'text', text: 'a hook says' }] }],
    ] as const) {
      const h = harness()
      await h.askCompact()
      await h.keep(door, message)
      expect((await h.request()).isAsked).toBe(true)
    }

    const refused = note(note({ isAsked: false, isOther: false }, 'response', { role: 'assistant', content: [{ type: 'tool_use', name: COMPACT }] }), 'tool-result', { role: 'user', content: [{ type: 'tool_result', is_error: true }] })
    expect(refused).toEqual({ isAsked: true, isOther: true })
  })

  test("a turn's first step, a subagent's, and a step after the request was dropped ask the model", async () => {
    const h = harness()
    await h.askCompact()
    expect((await h.request(1, 'a1')).isAsked).toBe(true)
    expect((await h.request(0)).isAsked).toBe(true)
    const dropped = harness()
    await dropped.askCompact()
    await dropped.end({ ...turnEnd(), isAborted: true, reason: 'aborted' })
    expect((await dropped.request()).isAsked).toBe(true)
  })

  /** The kept rows' stages, in order. */
  const stages = (h: ReturnType<typeof harness>) => h.rows.map((row) => row.stage)
  const stood = outcomeContext({ stage: 'stood', resume: 'Resume M3.' })
  /** A call compacted at its turn's end while a prompt waits, whose turn the engine is starting. */
  const waited = async (options: Parameters<typeof harness>[0] = {}) => {
    const h = harness(options)
    await h.open()
    await h.begin()
    h.state.status = 'busy'
    await h.call({ tool: COMPACT, tool_use_id: 'c', resume: 'Resume M3.' })
    await h.end()
    return h
  }

  test('the prompt that waited for the compaction starts the first turn after it and brings the resume prompt; none is queued behind it', async () => {
    const h = await waited()
    expect(compactions(h)).toHaveLength(1)
    expect(h.submitted()).toEqual([])
    expect((await h.prompt(undefined, 'peer')).context).toEqual([stood])
    // Once: not beside the next prompt, nor on its own.
    expect(await h.prompt(undefined, 'peer', 't2')).not.toHaveProperty('context')
    await h.tick()
    await h.step(20_000)
    await h.end(turnEnd(undefined, 't2'))
    await h.tick()
    expect(h.submitted()).toEqual([])
    expect(isCompactOwed()).toBe(false)
    expect(stages(h)).toEqual(['due', 'stood', 'over'])
  })

  test('a prompt whose hook runs before the compaction is answered waits for its outcome', async () => {
    let finish = () => {}
    const h = harness({ compact: () => new Promise((resolve) => (finish = () => resolve({ messages: [] }))) })
    await h.open()
    h.state.status = 'busy'
    await h.call({ tool: COMPACT, tool_use_id: 'c', resume: 'Resume M3.' })
    const ending = h.end()
    await h.settle()
    const entering = h.prompt(undefined, 'peer')
    await h.settle()
    finish()
    await ending
    expect((await entering).context).toEqual([stood])
  })

  test('a compaction that failed is told beside a prompt that waited, not queued behind it', async () => {
    const h = await waited({ compact: async () => ({ skip: 'blocked by a hook' }) })
    expect(h.submitted()).toEqual([])
    expect((await h.prompt(undefined, 'peer')).context).toEqual([notRunText({ resume: 'Resume M3.' }, 'blocked by a hook')])
  })

  test('a session busy with something else (a background agent) gets the resume prompt on its own once no prompt came', async () => {
    const h = await waited()
    await new Promise((resolve) => setTimeout(() => resolve(undefined), GRACE_MS + 100))
    expect(h.submitted()).toEqual(['Resume M3.'])
    // On its way, it is not brought by a prompt as well.
    expect(await h.prompt(undefined, 'peer')).not.toHaveProperty('context')
    await h.tick()
    expect(h.submitted()).toEqual(['Resume M3.'])
  })

  test("the harness's own compaction inside the turn that called lets a held prompt go, with the resume prompt", async () => {
    const h = harness()
    await h.begin()
    await h.call({ tool: COMPACT, tool_use_id: 'c', resume: 'Resume M3.' })
    const typed = h.typed('and keep the ids', 't')
    await h.settle()
    expect(h.passed()).toEqual([])
    await h.sessionCompact(compactAt('auto'))
    expect(await typed).toMatchObject({ context: [stood] })
  })

  test('a prompt refused beneath takes the outcome nowhere: the next one brings it', async () => {
    const h = await waited()
    const e = { text: 'p', origin: { kind: 'peer' }, wait: false }
    const next = Object.assign(async () => ({ drop: 'no' }), { budget: { ms: 10_000, remainingMs: 10_000 } })
    await h.hooks.find((x) => x.event === 'prompt.submit')!.handler(h.engine, e, next)
    expect((await h.prompt(undefined, 'peer')).context).toEqual([stood])
  })

  test('a turn that brought the resume prompt and was never answered has not told it: it is sent, once', async () => {
    // The interim mod rests a turn with no request; an API error ends one with no answer.
    for (const reason of ['answer', 'error']) {
      const h = await waited()
      await h.prompt(undefined, 'task-notification')
      await h.begin(undefined, 't2')
      await h.step(null, { tools: 0 })
      await h.end({ ...turnEnd(undefined, 't2'), reason })
      expect(h.submitted()).toEqual(['Resume M3.'])
      await h.enter()
      await h.end({ ...turnEnd(undefined, 't3'), reason: 'error' })
      await h.tick()
      expect(h.submitted()).toEqual(['Resume M3.'])
      expect(isCompactOwed()).toBe(false)
    }
  })

  test('a resume prompt the engine refuses is told to the person once, and goes with the next prompt', async () => {
    const h = harness()
    await h.open()
    await h.call({ tool: COMPACT, tool_use_id: 'c', resume: 'Resume M3.' })
    await h.end()
    h.queue.shift()!.settle({ drop: 'the session was stopped and nobody has sent input since' })
    await h.settle()
    await h.tick()
    expect(h.submitted()).toEqual(['Resume M3.'])
    expect(h.calls.filter((c) => c.op === 'ui.toast')).toHaveLength(1)
    expect((await h.prompt(undefined, 'composer')).context).toEqual([stood])
  })

  test('a call made in the turn that brought the last resume prompt is a request of its own', async () => {
    const h = await waited()
    await h.prompt(undefined, 'peer')
    // The engine runs the tool as the response streams, before the step is through.
    await h.call({ tool: COMPACT, tool_use_id: 'c2', resume: 'Resume M4.' })
    await h.step(20_000)
    expect(isCompactOwed()).toBe(true)
    h.state.status = 'idle'
    await h.end(turnEnd(undefined, 't2'))
    expect(compactions(h)).toHaveLength(2)
    expect(h.submitted()).toEqual(['Resume M4.'])
  })

  /** A module that starts on a conversation holding `rows`: a reload of the plugin, or a new process that resumes it. */
  const restarted = async (rows: Row[], options: Parameters<typeof harness>[0] = {}) => {
    const h = harness({ ...options, rows })
    await h.open()
    await h.settle()
    return h
  }
  const asked = async () => {
    const h = harness()
    await h.call({ tool: COMPACT, tool_use_id: 'c', instructions: 'keep the ids', resume: 'Resume M3.' })
    return h.rows
  }

  test('a request is kept from the call on, and a module that starts before its compaction makes it', async () => {
    const h = await restarted(await asked())
    expect(isCompactOwed()).toBe(true)
    await h.tick()
    expect(compactions(h)).toEqual([{ instructions: 'keep the ids' }])
    expect(h.submitted()).toEqual(['Resume M3.'])
  })

  test('one that starts after the compaction stood, or failed, tells the outcome and compacts nothing', async () => {
    for (const outcome of [{ stage: 'stood' }, { stage: 'failed', why: 'x' }]) {
      const [row] = await asked()
      const h = await restarted([{ ...row, ...outcome }])
      await h.tick()
      expect(h.submitted()).toEqual([])
      expect((await h.prompt(undefined, 'peer')).context).toEqual([outcomeContext({ resume: 'Resume M3.', instructions: 'keep the ids', ...outcome } as never)])
      expect(compactions(h)).toHaveLength(0)
    }
    const [row] = await asked()
    const quiet = await restarted([{ ...row, stage: 'stood' }])
    await new Promise((resolve) => setTimeout(() => resolve(undefined), GRACE_MS + 100))
    await quiet.tick()
    expect(quiet.submitted()).toEqual([outcomeText({ stage: 'stood', resume: 'Resume M3.' })])
  })

  test('a prompt that reaches the new module before its session start brings the outcome too', async () => {
    const [row] = await asked()
    const h = harness({ rows: [{ ...row, stage: 'stood' }] })
    expect((await h.prompt(undefined, 'peer')).context).toHaveLength(1)
  })

  test('a compaction the module before the reload was still making is not made again: its rows tell how it came out', async () => {
    const [row] = await asked()
    const h = await restarted([row!])
    h.rows.push({ ...row, stage: 'stood' })
    // That module's resume prompt is starting its turn.
    h.state.status = 'busy'
    await h.tick()
    expect(compactions(h)).toHaveLength(0)
    // The resume prompt that module sent is the outcome itself, once.
    const e = { text: 'Resume M3.', origin: { kind: 'plugin', name: 'doperpowers' }, wait: false }
    const next = Object.assign(async (down: object) => down, { budget: { ms: 10_000, remainingMs: 10_000 } })
    expect(await h.hooks.find((x) => x.event === 'prompt.submit')!.handler(h.engine, e, next)).not.toHaveProperty('context')
    await h.tick()
    await h.step(20_000)
    expect(h.submitted()).toEqual([])
    expect(isCompactOwed()).toBe(false)
  })

  test('a request over, of another session, too old, or answered since is not taken up', async () => {
    const [row] = await asked()
    const over = harness()
    await over.call({ tool: COMPACT, tool_use_id: 'c' })
    await over.end({ ...turnEnd(), isAborted: true, reason: 'aborted' })
    expect(stages(over)).toEqual(['due', 'over'])
    for (const [rows, options] of [
      [over.rows, {}],
      [[row!], { session: 'a fork' }],
      [[{ ...row, at: Date.now() - KEPT_MS - 1_000 }], {}],
      [[row!], { surfaces: [] }],
    ] as [Row[], Parameters<typeof harness>[0]][]) {
      const h = await restarted(rows, options)
      await h.tick()
      expect(isCompactOwed()).toBe(false)
      expect(compactions(h)).toHaveLength(0)
    }
    const answered = harness({ rows: [{ ...row, stage: 'stood' }] })
    answered.after.push({ role: 'user', text: 'Resume M3.' }, { role: 'assistant', text: 'M3 done.' })
    await answered.open()
    await answered.settle()
    expect(isCompactOwed()).toBe(false)
  })

  test('while a turn that came first runs on, the kept copy is written again before it grows too old', async () => {
    const [row] = await asked()
    const h = await restarted([{ ...row, at: Date.now() - RENEW_MS }])
    await h.step(20_000)
    await h.step(20_000)
    expect(stages(h)).toEqual(['due', 'due'])
    expect(Date.now() - Number(h.rows[1]!.at)).toBeLessThan(5_000)
  })

  test('another conversation ends the request in the rows of the one it was asked in; a rewind that leaves its row ends it again', async () => {
    const h = harness()
    await h.open()
    await h.call({ tool: COMPACT, tool_use_id: 'c' })
    const load = (beneath: () => object) => h.hooks.find((x) => x.event === 'session.load')!.handler(h.engine, { messages: [] }, async () => beneath())
    await load(() => ({ skip: 'on hold' }))
    expect(stages(h)).toEqual(['due', 'over', 'due'])
    await load(() => (expect(stages(h).at(-1)).toBe('over'), h.rows.splice(1), { id: 's1' }))
    expect(stages(h)).toEqual(['due', 'over'])
    expect(isCompactOwed()).toBe(false)
  })

  test("the person's Stop on the compaction drops the request, and nothing is sent", async () => {
    let refuse = (_: Error) => {}
    const h = harness({ compact: () => new Promise((_, reject) => (refuse = reject)) })
    await h.open()
    await h.call({ tool: COMPACT, tool_use_id: 'c', resume: 'Resume M3.' })
    const ending = h.end()
    await h.settle()
    const stop = h.hooks.find((x) => x.event === 'session.stop')!.handler(h.engine, { isTurnRunning: true }, async (e: unknown) => e)
    refuse(new Error('doperpowers: $.session.compact: Compaction canceled.'))
    await ending
    await stop
    await h.tick()
    expect(h.submitted()).toEqual([])
    expect(isCompactOwed()).toBe(false)
    expect(stages(h)).toEqual(['due', 'over'])
  })
})
