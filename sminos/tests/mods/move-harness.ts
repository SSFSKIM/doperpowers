import type { EngineInterface, On } from 'claude-code'

import { registerMove, registerMoveCalls, beforeRequest, moveAnswer, requestOver, resetMoveHooks } from '../../hooks/mods/move'
import { resetGate } from '../../hooks/mods/move-gate'
import { NOT_REPORTED } from '../../hooks/mods/move-rest'
import { resetMoving } from '../../hooks/mods/move-state'

/**
 * The move's hooks over an engine of plain records: loops whose turns make requests, calls that run until a test ends
 * them, an agent started by a message (`$.agent.call`'s SendMessage, `$.session.send`), files and a clock the test moves.
 */

export const SID = '5b000001-0000-4000-8000-00000000005b'
export const HOME = '/s'
export const OP = '00112233445566aa'
type Handler = (...args: unknown[]) => unknown
type Hook = { event: string; matcher: Record<string, unknown> | undefined; handler: Handler; onError?: Handler }
type Row = { door: string; agentId?: string; text: string; uuid: string }

export function moveHarness(options: { files?: Record<string, string>; env?: Record<string, string>; state?: Map<string, unknown>; noSend?: string[]; unreadable?: boolean; noProcess?: boolean; drops?: string[]; failing?: string[]; pid?: number } = {}) {
  resetMoving()
  resetGate()
  resetMoveHooks()
  const hooks: Hook[] = []
  const on = ((event: string, ...rest: unknown[]) => {
    const hook: Hook = { event, matcher: rest.length > 1 ? (rest[0] as Record<string, unknown>) : undefined, handler: rest[rest.length - 1] as Handler }
    hooks.push(hook)
    return { catch: (onError: Handler) => void (hook.onError = onError) }
  }) as unknown as On
  const files = new Map(Object.entries(options.files ?? {}))
  const state = options.state ?? new Map<string, unknown>()
  const rows: Row[] = []
  const logs: string[] = []
  const toasts: string[] = []
  /** What was asked of the engine, in order. */
  const calls: { op: string; args: unknown }[] = []
  /** The model requests made, by loop. */
  const requests: string[] = []
  /** What each loop does at its next request: the text of its answer (its turn ends), or, by default, nothing until told. */
  const answers = new Map<string, string>()
  const listed = new Map<string, { id: string; status: string; parentId?: string; type?: string; description?: string }>()
  const parents = new Map<string, string | undefined>()
  /** How long the engine makes up a loop's next request before it asks whether that may go. */
  const preparing = new Map<string, number>()
  /** Loops the engine has not started yet, by when it will have: it refuses a call made as one. */
  const unstarted = new Map<string, number>()
  let now = 1_000_000
  let minted = 0
  const timers: { at: number; every?: number; fn: () => void; cancelled: boolean }[] = []
  const plant = (ms: number, fn: () => void, every?: number) => {
    const t = { at: now + ms, every, fn, cancelled: false }
    timers.push(t)
    return { cancel: () => void (t.cancelled = true) }
  }
  const settle = async () => {
    for (let i = 0; i < 60; i++) {
      await Promise.resolve()
    }
  }
  /** Time passes, what is due runs. */
  const pass = async (ms: number, step = 100) => {
    const end = now + ms
    while (now < end) {
      now = Math.min(end, now + step)
      for (const t of [...timers]) {
        while (!t.cancelled && t.at <= now) {
          if (t.every === undefined) {
            t.cancelled = true
          } else {
            t.at += t.every
          }
          t.fn()
        }
      }
      await settle()
    }
    await settle()
  }
  const matches = (h: Hook, e: Record<string, unknown>) =>
    Object.entries(h.matcher ?? {}).every(([k, v]) => (v instanceof RegExp ? typeof e[k] === 'string' && v.test(e[k] as string) : e[k] === v))
  /** An event through every hook that hears it, then what the engine does. */
  const raise = async (event: string, e: Record<string, unknown>, core: (e: Record<string, unknown>) => unknown, origin = 'engine'): Promise<Record<string, unknown>> => {
    const heard = hooks.filter((h) => h.event === event && matches(h, e))
    const run = async (i: number, input: Record<string, unknown>): Promise<unknown> => {
      const hook = heard[i]
      if (hook === undefined) {
        return core(input)
      }
      const next = Object.assign(
        (inner: Record<string, unknown>) => {
          next.called = true
          return run(i + 1, inner)
        },
        { called: false, origin: { plugin: origin, tier: 'user' }, signal: new AbortController().signal, trace: [] },
      )
      try {
        return await hook.handler($, input, next)
      } catch (error) {
        if (hook.onError === undefined) {
          throw error
        }
        return hook.onError($, input, next)
      }
    }
    return (await run(0, e)) as Record<string, unknown>
  }
  const append = async (door: string, text: string, agentId?: string, uuid = `row-${++minted}`) => {
    const stored = await raise('session.append', { door, message: { type: 'user', content: [{ type: 'text', text }] }, uuid, origin: { kind: 'engine' }, ...(agentId !== undefined && { agentId }) }, (e) => {
      const message = e.message as { content: { text: string }[] }
      rows.push({ door, text: message.content[0]!.text, uuid, ...(agentId !== undefined && { agentId }) })
      return { uuid, message }
    })
    return stored
  }
  /** A loop's turn, up to its answer: requests until one is ended by the module or by `answers`. */
  const turn = async (agentId: string | undefined, text: string) => {
    const id = agentId ?? 'main'
    const turnId = `t-${id}-${++minted}`
    if (agentId !== undefined) {
      listed.set(agentId, { ...(listed.get(agentId) ?? { id: agentId }), status: 'running', ...(parents.get(agentId) !== undefined && { parentId: parents.get(agentId) }) })
    }
    await raise('turn.start', { turnId, text, ...(agentId !== undefined && { agentId }) }, () => ({ turnId }))
    await append('prompt', text, agentId)
    void (async () => {
      const ms = preparing.get(id)
      if (ms !== undefined) {
        await new Promise<void>((resolve) => plant(ms, resolve))
      }
      const may = await beforeRequest($, { turnId, ...(agentId !== undefined && { agentId }) } as Parameters<typeof beforeRequest>[1], undefined)
      if (may.kind === 'go') {
        requests.push(id)
        while (!answers.has(id)) {
          await new Promise<void>((resolve) => plant(50, resolve))
        }
      }
      requestOver(agentId)
      const said = may.kind === 'end' ? may.text : may.kind === 'go' ? (answers.get(id) as string) : ''
      answers.delete(id)
      await append('response', said, agentId)
      await raise('turn.complete', { turnId, reason: 'answer', answer: said, ...(agentId !== undefined && { agentId }) }, () => ({ text: said }))
      const a = agentId === undefined ? undefined : listed.get(agentId)
      if (a !== undefined) {
        // As the engine: a turn that ends while a child or a command of its own goes on is `waiting`.
        const waits = [...listed.values()].some((c) => c.parentId === agentId && c.status !== 'completed') || shells.some((s) => s.loop === agentId)
        a.status = waits ? 'waiting' : 'completed'
        if (shells.some((c) => c.loop === agentId)) {
          // As the engine: one that waits on a command says so to its parent, whose turn it starts.
          const parent = parents.get(agentId as string)
          const text = `${NOT_REPORTED}: it is waiting on its own background work`
          const r = await raise('agent.report', { agentId, status: 'completed', ...(parent !== undefined && { parentAgentId: parent }) }, () => ({ text }))
          reports.push({ id: agentId as string, isConsumed: r.consumed !== undefined })
          if (r.consumed === undefined) {
            await turn(parent, text)
          }
        }
      }
    })()
    await settle()
  }
  const reports: { id: string; isConsumed: boolean }[] = []
  /** Loops whose background Bash is refused. */
  const noShell = new Set<string>()
  const shells: { loop: string; command: string; id: string }[] = []
  const bash = async (loop: string, input: Record<string, unknown>) => {
    if (noShell.has(loop)) {
      return { deny: 'no Bash here' }
    }
    const checked = await raise('tool.check', { tool: 'Bash', input, tool_use_id: 'x' }, () => ({ decision: 'ask' }), 'sminos')
    if (checked.decision !== 'allow') {
      return { deny: 'the person would be asked' }
    }
    const id = `bg${shells.length + 1}`
    shells.push({ loop, command: String(input.command), id })
    return { text: `Command running in background with ID: ${id}. Output…`, result: { backgroundTaskId: id } }
  }
  const spawned: { id?: string; prompt: string; denied?: string }[] = []
  /** An agent resumed as the engine does it: its `agent.spawn` first. */
  const resume = async (id: string, text: string, parent: string | undefined, origin = 'engine') => {
    const r = await raise('agent.spawn', { resume: { agentId: id }, prompt: text, description: id, subagentType: 'general-purpose', background: true, ...(parent !== undefined && { parentAgentId: parent }) }, () => ({ agentId: id }), origin)
    spawned.push({ id, prompt: text, ...(typeof r.deny === 'string' && { denied: r.deny }) })
    if (r.deny === undefined) {
      parents.set(id, parent)
      await turn(id, text)
    }
    return r
  }
  const gone = new Set<string>()
  /** Agents busy with something: what is sent to them waits. */
  const queues = new Set<string>()
  /** What the engine's scheduler lists. */
  const crons: { id: string; prompt: string; recurring?: boolean; durable?: boolean; nextFireAt: number }[] = []
  /** The prompts another hook drops, each once. */
  const drops = [...(options.drops ?? [])]
  /** The paths that cannot be looked at. */
  const failing = new Set(options.failing ?? [])
  let id = SID
  const $ = {
    plugin: { name: 'sminos', root: '/plug' },
    env: { get: async (name: string) => ({ SMINOS_HOME: HOME, ...options.env })[name] },
    session: {
      id: async () => id,
      info: async () => ({ transcriptPath: '/t.jsonl' }),
      model: async () => 'haiku',
      cwd: async () => '/w',
      append: async (args: { message: { content: { text: string }[] }; agentId?: string }) => {
        calls.push({ op: 'append', args })
        rows.push({ door: 'note', text: args.message.content[0]!.text, uuid: `row-${++minted}`, ...(args.agentId !== undefined && { agentId: args.agentId }) })
        return { uuid: 'x' }
      },
      send: async (args: { to: { agentId: string }; text: string }) => {
        calls.push({ op: 'send', args })
        if (gone.has(args.to.agentId)) {
          return { isDelivered: false, reason: 'no transcript found' }
        }
        if (!queues.has(args.to.agentId)) {
          await resume(args.to.agentId, args.text, undefined, 'sminos')
        }
        return { isDelivered: true }
      },
    },
    agent: {
      list: async () => [...listed.values()].map((a) => ({ ...a })),
      call: async (args: { tool: string; agentId: string; input: Record<string, unknown> }) => {
        calls.push({ op: `agent.${args.tool}`, args })
        if ((unstarted.get(args.agentId) ?? 0) > now) {
          return { deny: `$.agent.call: not yet: agent ${args.agentId} has not started its loop yet` }
        }
        if (args.tool === 'SendMessage') {
          if (options.noSend?.includes(args.agentId)) {
            return { deny: '$.agent.call: that agent has no tool named "SendMessage"' }
          }
          if (gone.has(args.input.to as string)) {
            return { deny: 'no transcript found' }
          }
          await resume(args.input.to as string, args.input.message as string, args.agentId, 'sminos')
          return { text: '{"success":true}' }
        }
        return bash(args.agentId, args.input)
      },
    },
    tool: { call: async ({ tool, ...input }: { tool: string } & Record<string, unknown>) => (calls.push({ op: `tool.${tool}`, args: input }), tool === 'CronList' ? { result: { jobs: crons } } : bash('main', input)) },
    prompt: {
      submit: async (args: { text: string }) => {
        calls.push({ op: 'submit', args })
        if (drops.includes(args.text)) {
          drops.splice(drops.indexOf(args.text), 1)
          return { drop: 'another hook' }
        }
        const r = await raise('prompt.submit', { text: args.text, wait: true, origin: { kind: 'plugin', name: 'sminos' } }, (e) => ({ text: e.text }), 'sminos')
        if (r.drop === undefined) {
          await turn(undefined, args.text)
        }
        return r
      },
    },
    process: {
      run: (argv: readonly string[], init?: { stdin?: string }) => {
        if (options.noProcess === true) {
          return Promise.reject(new Error('EAGAIN'))
        }
        if (argv[0] === '/bin/sleep') {
          return new Promise((resolve) => plant(Number(argv[1]) * 1000, () => resolve({ exitCode: 0, stdout: '', stderr: '' })))
        }
        if (argv.join(' ') === '/bin/sh -c echo $PPID') {
          return Promise.resolve({ exitCode: 0, stdout: `${options.pid ?? 4000}\n`, stderr: '' })
        }
        calls.push({ op: 'run', args: { argv, stdin: init?.stdin } })
        return Promise.resolve({ exitCode: 0, stdout: argv[0]!.endsWith('guide.sh') ? 'the guide\n' : '', stderr: '' })
      },
    },
    fs: {
      exists: async (path: string) => {
        if (options.unreadable === true || failing.has(path)) {
          throw new Error('EPERM')
        }
        return files.has(path) || [...files.keys()].some((f) => f.startsWith(`${path}/`))
      },
      read: async (path: string) => {
        const text = failing.has(path) ? undefined : files.get(path)
        if (text === undefined) {
          throw new Error(`ENOENT: ${path}`)
        }
        return text
      },
      write: async (path: string, text: string) => {
        if (failing.has(path)) {
          throw new Error('ENOSPC')
        }
        files.set(path, text)
      },
      rename: async (from: string, to: string) => {
        if (failing.has(to)) {
          throw new Error('EIO')
        }
        files.set(to, files.get(from) as string)
        files.delete(from)
      },
      remove: async (path: string) => {
        if (!files.delete(path)) {
          throw new Error(`ENOENT: ${path}`)
        }
      },
    },
    state: {
      get: async (ref: { key: string }) => ({ value: state.get(ref.key), version: 1 }),
      set: async (ref: { key: string }, value: unknown) => (state.set(ref.key, value), { isSet: true, version: 2 }),
    },
    clock: {
      now: async () => now,
      sleep: (ms: number) => new Promise<void>((resolve) => plant(ms, resolve)),
      after: (ms: number, fn: () => void) => plant(ms, fn),
      every: (ms: number, fn: () => void) => plant(ms, fn, ms),
    },
    ui: { log: (text: string) => void logs.push(text), toast: (text: string) => void toasts.push(text) },
  } as unknown as EngineInterface
  registerMove(on)
  registerMoveCalls(on)

  /** A tool call of a loop; `begins`: the engine runs it (past its dialog). `end` gives its result. */
  const call = async (tool: string, options: { agentId?: string; begins?: boolean; input?: Record<string, unknown>; origin?: string; id?: string } = {}) => {
    const at = { tool, tool_use_id: options.id ?? `toolu_01${++minted}`, ...options.input, ...(options.agentId !== undefined && { agentId: options.agentId }) }
    let end: (r: Record<string, unknown>) => void = () => undefined
    let isRunning = false
    const outcome: { result?: Record<string, unknown> } = {}
    const done = raise('tool.call', at, async (e) => {
      const ended = new Promise<Record<string, unknown>>((resolve) => (end = resolve))
      if (options.begins === false) {
        return ended
      }
      return raise('tool.run', e, () => ((isRunning = true), ended), options.origin)
    }, options.origin).then((r) => (outcome.result = r))
    await settle()
    return { outcome, isRunning: () => isRunning, end: async (r: Record<string, unknown> = { text: 'done' }) => (end(r), await done, await settle()) }
  }
  /** The next request of a loop's turn, answered at once where it may go. */
  const step = async (agentId?: string) => {
    void beforeRequest($, { turnId: `t-${agentId ?? 'main'}`, ...(agentId !== undefined && { agentId }) } as Parameters<typeof beforeRequest>[1], undefined).then((may) => {
      if (may.kind === 'go') {
        requests.push(agentId ?? 'main')
        requestOver(agentId)
      }
    })
    await settle()
  }
  const op = async (name: string, body: Record<string, unknown> = {}) => {
    const r = await moveAnswer($, { id: 'c', op: name, move: OP, ...body } as Parameters<typeof moveAnswer>[1])
    await settle()
    return r as { ok: boolean; code?: string; error?: string; result?: Record<string, unknown> }
  }
  const start = async () => {
    await raise('session.start', { surface: 'terminal', cwd: '/w' }, () => ({ cwd: '/w' }))
    await settle()
  }
  /** The process goes on with another session. */
  const switchTo = async (session: string) => {
    id = session
    await raise('classic.SessionStart', { hook_event_name: 'SessionStart', session_id: session, source: 'resume' }, () => ({}))
    await settle()
  }
  const submit = (text: string, kind = 'composer') => raise('prompt.submit', { text, origin: { kind } }, (e) => ({ text: e.text }))
  return {
    step, $, answers, append, call, calls, crons, failing, files, gone, listed, logs, noShell, now: () => now, op, parents, pass, preparing, queues, raise, reports, requests, resume, rows, settle, shells, spawned, start, state, submit, switchTo, unstarted, toasts, turn }
}

export const gateFile = (name: string) => `${HOME}/gate/${SID}/${name}`
export const markerFile = `${HOME}/moved/${SID}.json`
