import { describe, expect, test, tier } from 'claude-code/testing'
import type { AgentInfo, EngineInterface, FsEntry, On } from 'claude-code'

import {
  COMMAND,
  formatStoppedList,
  isStoppedRefusal,
  parseResumeArgs,
  recordAlias,
  registerResumeAgent,
  resetResumeAgent,
  resolveAlias,
  rewriteJsonlText,
  stripPinRef,
  type SessionRecord,
  type StoppedAgent,
} from '../../hooks/mods/resume-agent'

tier('user')

type Handler = ($: unknown, e: Record<string, unknown>, next: (e: Record<string, unknown>) => Promise<unknown>) => Promise<unknown>
type Registration = { event: string; matcher?: Record<string, unknown>; handler: Handler }

type MockFile = { content: string; mtimeMs: number; size?: number }

function createHarness(opts?: {
  sessionId?: string
  transcriptPath?: string
  liveAgents?: AgentInfo[]
  inMemoryStopped?: Set<string>
  files?: Record<string, MockFile>
  existingDirs?: Set<string>
  pythonClone?: (argv: readonly string[]) => { exitCode: number; stdout: string; stderr: string }
  sendOverride?: (to: string, text: string) => { isDelivered: boolean; reason?: string } | undefined
  writeOverride?: (path: string, content: string) => void
}) {
  resetResumeAgent()
  const sessionId = opts?.sessionId ?? 'sess-1'
  const transcriptPath = opts?.transcriptPath ?? `/home/u/.claude/projects/-repo/${sessionId}.jsonl`
  const subDir = `${transcriptPath.slice(0, -'.jsonl'.length)}/subagents`
  const files = new Map<string, MockFile>(Object.entries(opts?.files ?? {}))
  const existingDirs = new Set<string>(opts?.existingDirs ?? [subDir])
  const store = new Map<string, unknown>()
  const inMemoryStopped = new Set<string>(opts?.inMemoryStopped ?? [])
  const liveAgents: AgentInfo[] = [...(opts?.liveAgents ?? [])]
  const sent: Array<{ to: string; text: string }> = []
  const toasts: string[] = []
  const timers: Array<() => void> = []
  let nowMs = 1_700_000_000_000

  const registered: Registration[] = []
  const on = ((event: string, matcherOrHandler: unknown, maybeHandler?: Handler) => {
    if (typeof matcherOrHandler === 'function') {
      registered.push({ event, handler: matcherOrHandler as Handler })
    } else {
      registered.push({ event, matcher: matcherOrHandler as Record<string, unknown>, handler: maybeHandler! })
    }
    return { catch: () => undefined }
  }) as unknown as On
  registerResumeAgent(on)

  const findHook = (event: string, matcherCheck?: (m: Record<string, unknown> | undefined) => boolean) =>
    registered.find((r) => r.event === event && (matcherCheck ? matcherCheck(r.matcher) : true))

  const coreSend = (to: string, text: string): { isDelivered: boolean; reason?: string } => {
    if (opts?.sendOverride) {
      const overridden = opts.sendOverride(to, text)
      if (overridden !== undefined) return overridden
    }
    if (inMemoryStopped.has(to)) {
      return {
        isDelivered: false,
        reason: `Agent "${to}" was stopped and was not resumed. Treat its work as cancelled; only start a new agent for it if the user explicitly asks.`,
      }
    }
    const metaFile = files.get(`${subDir}/agent-${to}.meta.json`)
    if (metaFile !== undefined) {
      const meta = JSON.parse(metaFile.content) as { stoppedByUser?: boolean }
      if (meta.stoppedByUser === true) {
        return {
          isDelivered: false,
          reason: `Agent ${to} was stopped and won't be resumed. Treat its work as cancelled; only launch a new agent if the user explicitly asks.`,
        }
      }
      sent.push({ to, text })
      return { isDelivered: true }
    }
    return { isDelivered: false, reason: `Unknown recipient ${to}` }
  }

  const $ = {
    session: {
      id: async () => sessionId,
      cwd: async () => '/repo',
      root: async () => '/repo',
      send: async (args: { to: string | { agentId: string }; text: string }) => {
        const to = typeof args.to === 'string' ? args.to : args.to.agentId
        const hook = findHook('session.send')
        const event = { to, text: args.text, origin: { kind: 'plugin', name: 'doperpowers' } }
        if (hook === undefined) return coreSend(to, args.text)
        return hook.handler($, event, async (nextE) => coreSend(String(nextE.to), String(nextE.text)))
      },
    },
    agent: {
      list: async () => liveAgents,
    },
    command: {
      register: async () => ({ command: COMMAND, dispose: async () => undefined }),
    },
    env: {
      get: async (k: string) => (k === 'HOME' ? '/home/u' : undefined),
    },
    clock: {
      now: async () => nowMs,
      after: (_ms: number, fn: () => void) => {
        timers.push(fn)
        return { cancel: () => undefined }
      },
    },
    ui: {
      log: () => undefined,
      toast: (msg: string) => {
        toasts.push(msg)
      },
    },
    store: {
      get: async (k: string) => store.get(k),
      set: async (k: string, v: unknown) => {
        store.set(k, JSON.parse(JSON.stringify(v)))
      },
      delete: async (k: string) => {
        store.delete(k)
      },
      keys: async () => [...store.keys()],
    },
    fs: {
      exists: async (p: string) => existingDirs.has(p) || files.has(p),
      read: async (p: string) => {
        const f = files.get(p)
        if (f === undefined) throw new Error(`ENOENT: ${p}`)
        return f.content
      },
      write: async (p: string, content: string) => {
        opts?.writeOverride?.(p, content)
        files.set(p, { content, mtimeMs: ++nowMs })
      },
      remove: async (p: string) => {
        files.delete(p)
      },
      list: async (dir: string): Promise<FsEntry[]> => {
        const prefix = `${dir}/`
        const out: FsEntry[] = []
        for (const [p, f] of files.entries()) {
          if (!p.startsWith(prefix)) continue
          const rest = p.slice(prefix.length)
          if (rest.includes('/')) continue
          out.push({ name: rest, kind: 'file', size: f.size ?? f.content.length, mtimeMs: f.mtimeMs, isLink: false })
        }
        return out
      },
    },
    process: {
      run: async (argv: readonly string[]) => {
        if (opts?.pythonClone) return opts.pythonClone(argv)
        // Default: simulate python3 unavailable so pure-TS rewrite path is exercised in unit tests.
        return { exitCode: 127, stdout: '', stderr: 'python3 not mocked' }
      },
    },
  } as unknown as EngineInterface

  const startSession = async (isInteractive = true) => {
    const startHook = findHook('session.start')
    await startHook?.handler($, { isInteractive }, async (e) => e)
    const classicStart = findHook('classic.SessionStart')
    await classicStart?.handler($, { hook_event_name: 'SessionStart', session_id: sessionId, transcript_path: transcriptPath }, async (e) => e)
  }

  const runCommand = async (args: string): Promise<string> => {
    const cmdHook = findHook('command.run')
    const res = (await cmdHook!.handler($, { command: COMMAND, args }, async () => ({}))) as { text?: string }
    return res.text ?? ''
  }

  const modelSend = async (to: string, text: string, agentId?: string) => {
    const sendHook = findHook('session.send')!
    return (await sendHook.handler(
      $,
      { to, text, origin: { kind: 'model' }, ...(agentId !== undefined ? { agentId } : {}) },
      async (nextE) => coreSend(String(nextE.to), String(nextE.text)),
    )) as { isDelivered: boolean; reason?: string }
  }

  const fireReport = async (
    report: { agentId: string; parentAgentId?: string; copiedTo?: readonly string[]; subagentType: string; status: 'completed' | 'failed' | 'stopped'; text: string },
    warning?: string,
  ) => {
    const reportHook = findHook('agent.report')!
    return (await reportHook.handler($, report, async (nextE) => ({
      text: String(nextE.text),
      ...(warning !== undefined ? { warning } : {}),
    }))) as { text?: string; consumed?: string }
  }

  const fireAbort = async (agentId: string) => {
    const hook = findHook('turn.complete')!
    await hook.handler($, { reason: 'aborted', isAborted: true, agentId }, async (e) => e)
  }

  const flushTimers = async () => {
    while (timers.length > 0) {
      const fn = timers.shift()!
      fn()
      for (let i = 0; i < 12; i++) await Promise.resolve()
    }
  }

  return { $, subDir, files, sent, toasts, store, liveAgents, inMemoryStopped, startSession, runCommand, modelSend, fireReport, fireAbort, flushTimers }
}

const sampleJsonl = (agentId: string, danglingToolUse = false) => {
  const rows = [
    JSON.stringify({ type: 'user', agentId, uuid: 'u1', sessionId: 'sess-1', cwd: '/repo', message: { role: 'user', content: 'remember TIGER-77' } }),
    JSON.stringify({
      type: 'assistant',
      agentId,
      uuid: 'a1',
      sessionId: 'sess-1',
      cwd: '/repo',
      message: { role: 'assistant', content: [{ type: 'tool_use', id: 'toolu_1', name: 'Bash', input: { command: 'sleep 20' } }] },
    }),
  ]
  if (!danglingToolUse) {
    rows.push(
      JSON.stringify({
        type: 'user',
        agentId,
        uuid: 'u2',
        sessionId: 'sess-1',
        cwd: '/repo',
        message: { role: 'user', content: [{ type: 'tool_result', tool_use_id: 'toolu_1', is_error: true, content: 'Interrupted' }] },
      }),
    )
  }
  return `${rows.join('\n')}\n`
}

describe('pure helpers', () => {
  test('parseResumeArgs handles list, target, --tree placement, and message tail', async () => {
    expect(parseResumeArgs('')).toEqual({ kind: 'list' })
    expect(parseResumeArgs('  list  ')).toEqual({ kind: 'list' })
    expect(parseResumeArgs('last')).toEqual({ kind: 'resume', target: 'last', tree: false })
    expect(parseResumeArgs('a12345678 --tree check   spacing')).toEqual({
      kind: 'resume',
      target: 'a12345678',
      tree: true,
      message: 'check   spacing',
    })
    expect(parseResumeArgs('--tree a12345678 keep going')).toEqual({
      kind: 'resume',
      target: 'a12345678',
      tree: true,
      message: 'keep going',
    })
    expect(parseResumeArgs('-t last')).toEqual({ kind: 'resume', target: 'last', tree: true })
  })

  test('resolveAlias and recordAlias flatten chains and guard cycles', async () => {
    const rec: SessionRecord = { aliases: {}, authorizedChildren: {}, updatedAt: 0 }
    recordAlias(rec, 'a1', 'a2')
    recordAlias(rec, 'a2', 'a3')
    expect(rec.aliases).toEqual({ a1: 'a3', a2: 'a3' })
    expect(resolveAlias(rec.aliases, 'a1')).toBe('a3')
    expect(resolveAlias({ x: 'y', y: 'x' }, 'x')).toBe('x')
  })

  test('stripPinRef removes SendMessage pin suffix', async () => {
    expect(stripPinRef('a3221ad81e619c2be [246073]')).toBe('a3221ad81e619c2be')
    expect(stripPinRef('a3221ad81e619c2be')).toBe('a3221ad81e619c2be')
  })

  test('isStoppedRefusal matches both live-memory and disk refusal wording', async () => {
    expect(isStoppedRefusal('Agent "a1" was stopped and was not resumed. Treat its work as cancelled.')).toBe(true)
    expect(isStoppedRefusal("Agent a1 was stopped and won't be resumed. Treat its work as cancelled.")).toBe(true)
    expect(isStoppedRefusal('Unknown recipient a1')).toBe(false)
    expect(isStoppedRefusal(undefined)).toBe(false)
  })

  test('rewriteJsonlText rewrites agentId and only closes dangling trailing tool_use', async () => {
    const clean = rewriteJsonlText(sampleJsonl('aold', false), 'aold', 'anew')
    const cleanRows = clean.trim().split('\n').map((l) => JSON.parse(l))
    expect(cleanRows.length).toBe(3)
    expect(cleanRows.every((r) => r.agentId === 'anew')).toBe(true)

    const dangling = rewriteJsonlText(sampleJsonl('aold', true), 'aold', 'anew')
    const danglingRows = dangling.trim().split('\n').map((l) => JSON.parse(l))
    expect(danglingRows.length).toBe(3)
    expect(danglingRows[2].type).toBe('user')
    expect(danglingRows[2].agentId).toBe('anew')
    expect(danglingRows[2].parentUuid).toBe('a1')
    expect(danglingRows[2].message.content[0]).toMatchObject({
      type: 'tool_result',
      tool_use_id: 'toolu_1',
      is_error: true,
    })
  })

  test('formatStoppedList nests stopped children beneath stopped parents', async () => {
    const parent: StoppedAgent = {
      id: 'aparent000000001',
      description: 'C1 foundation owner',
      agentType: 'general-purpose',
      model: 'fable',
      stoppedByUser: true,
      killedInMemory: true,
      mtimeMs: 1_700_000_000_000 - 120_000,
      jsonlBytes: 500,
      meta: { stoppedByUser: true },
    }
    const child: StoppedAgent = {
      id: 'achild0000000002',
      description: 'K8.s executor',
      agentType: 'doperpowers:plan-executor',
      model: 'opus',
      parentId: parent.id,
      stoppedByUser: true,
      killedInMemory: true,
      mtimeMs: 1_700_000_000_000 - 60_000,
      jsonlBytes: 300,
      meta: { stoppedByUser: true, parentAgentId: parent.id },
    }
    const out = formatStoppedList([parent, child], 1_700_000_000_000)
    expect(out).toContain('aparent00  C1 foundation owner (general-purpose, fable) — stopped by user, 2m ago · 1 stopped child')
    expect(out).toContain('  └─ achild000  K8.s executor (doperpowers:plan-executor, opus) — stopped by user, 1m ago')
  })
})

describe('resume-agent hooks', () => {
  test('resumes in place under the same agentId when not blocked in memory', async () => {
    const aid = 'a1111111111111111'
    const base = '/home/u/.claude/projects/-repo/sess-1/subagents'
    const h = createHarness({
      files: {
        [`${base}/agent-${aid}.jsonl`]: { content: sampleJsonl(aid), mtimeMs: 1_699_999_900_000 },
        [`${base}/agent-${aid}.meta.json`]: {
          content: JSON.stringify({ agentType: 'general-purpose', description: 'Worker A', model: 'opus', stoppedByUser: true, finished: true }),
          mtimeMs: 1_699_999_900_000,
        },
      },
    })
    await h.startSession()

    const out = await h.runCommand('a11111111 Finish the PR')
    expect(out).toContain(`Resumed "Worker A" (${aid}) in place`)
    expect(h.sent.length).toBe(1)
    expect(h.sent[0]!.to).toBe(aid)
    expect(h.sent[0]!.text).toContain('Finish the PR')

    const updatedMeta = JSON.parse(h.files.get(`${base}/agent-${aid}.meta.json`)!.content) as Record<string, unknown>
    expect(updatedMeta.stoppedByUser).toBeUndefined()
    expect(updatedMeta.finished).toBe(true)
    // No clone files created.
    expect([...h.files.keys()].filter((k) => k.endsWith('.jsonl'))).toEqual([`${base}/agent-${aid}.jsonl`])
  })

  test('clones to a new id when live process blocks in-place resume, preserves original meta, and aliases SendMessage + child reports', async () => {
    const parentId = 'a2222222222222222'
    const base = '/home/u/.claude/projects/-repo/sess-1/subagents'
    const h = createHarness({
      inMemoryStopped: new Set([parentId]),
      files: {
        [`${base}/agent-${parentId}.jsonl`]: { content: sampleJsonl(parentId, true), mtimeMs: 1_699_999_950_000 },
        [`${base}/agent-${parentId}.meta.json`]: {
          content: JSON.stringify({ agentType: 'general-purpose', description: 'C1 owner', model: 'fable', stoppedByUser: true }),
          mtimeMs: 1_699_999_950_000,
        },
      },
    })
    await h.startSession()

    // Before human runs /resume-agent, model SendMessage stays blocked!
    const before = await h.modelSend(parentId, 'hello?')
    expect(before.isDelivered).toBe(false)

    // Human runs /resume-agent last
    const out = await h.runCommand('last')
    expect(out).toContain(`Resumed "C1 owner" (${parentId} -> `)
    expect(out).toContain('cloned from intact transcript')
    expect(h.sent.length).toBe(1)
    const clonedId = h.sent[0]!.to
    expect(clonedId).not.toBe(parentId)

    // Original meta.json restored with stoppedByUser intact; cloned meta.json cleaned.
    const origMeta = JSON.parse(h.files.get(`${base}/agent-${parentId}.meta.json`)!.content) as Record<string, unknown>
    expect(origMeta.stoppedByUser).toBe(true)
    const cloneMeta = JSON.parse(h.files.get(`${base}/agent-${clonedId}.meta.json`)!.content) as Record<string, unknown>
    expect(cloneMeta.stoppedByUser).toBeUndefined()
    expect(cloneMeta.finished).toBe(true)

    // Cloned JSONL rewrote agentId and closed the dangling tool_use.
    const cloneRows = h.files.get(`${base}/agent-${clonedId}.jsonl`)!.content.trim().split('\n').map((l) => JSON.parse(l))
    expect(cloneRows.length).toBe(3)
    expect(cloneRows.every((r) => r.agentId === clonedId)).toBe(true)

    // Future SendMessage to old parentId (including with pin ref) transparently routes to clonedId.
    const routed = await h.modelSend(`${parentId} [246073]`, 'update from main')
    expect(routed.isDelivered).toBe(true)
    expect(h.sent.at(-1)).toEqual({ to: clonedId, text: 'update from main' })

    // Surviving child's completion report aimed at old parentId is rerouted to clonedId and consumed.
    const rep = await h.fireReport(
      { agentId: 'asurviving0000001', parentAgentId: parentId, subagentType: 'Explore', status: 'completed', text: 'Found 3 files' },
      '[review warning]',
    )
    expect(rep.consumed).toContain(clonedId)
    expect(h.sent.at(-1)!.to).toBe(clonedId)
    expect(h.sent.at(-1)!.text).toContain('Found 3 files')
    expect(h.sent.at(-1)!.text).toContain('[review warning]')
  })

  test('supports eager --tree resume and wires child parentAgentId to cloned parent', async () => {
    const parentId = 'a3333333333333333'
    const childId = 'a4444444444444444'
    const base = '/home/u/.claude/projects/-repo/sess-1/subagents'
    const h = createHarness({
      inMemoryStopped: new Set([parentId, childId]),
      files: {
        [`${base}/agent-${parentId}.jsonl`]: { content: sampleJsonl(parentId), mtimeMs: 1_699_999_900_000 },
        [`${base}/agent-${parentId}.meta.json`]: {
          content: JSON.stringify({ agentType: 'general-purpose', description: 'Parent', stoppedByUser: true }),
          mtimeMs: 1_699_999_900_000,
        },
        [`${base}/agent-${childId}.jsonl`]: { content: sampleJsonl(childId), mtimeMs: 1_699_999_910_000 },
        [`${base}/agent-${childId}.meta.json`]: {
          content: JSON.stringify({ agentType: 'doperpowers:plan-executor', description: 'Child worker', parentAgentId: parentId, stoppedByUser: true }),
          mtimeMs: 1_699_999_910_000,
        },
      },
    })
    await h.startSession()

    const out = await h.runCommand(`${parentId.slice(0, 9)} --tree focus on auth module`)
    expect(out).toContain('Resumed "Parent"')
    expect(out).toContain('Resumed child "Child worker"')
    expect(h.sent.length).toBe(2)

    const parentCloneId = h.sent[0]!.to
    const childCloneId = h.sent[1]!.to
    // Root gets the human's custom message; child gets the default continuation prompt.
    expect(h.sent[0]!.text).toContain('focus on auth module')
    expect(h.sent[1]!.text).not.toContain('focus on auth module')
    expect(h.sent[1]!.text).toContain('Continue where you left off.')
    const childMeta = JSON.parse(h.files.get(`${base}/agent-${childCloneId}.meta.json`)!.content) as Record<string, unknown>
    expect(childMeta.parentAgentId).toBe(parentCloneId)
  })

  test('lazily revives pre-stopped child when resumed parent messages it, but refuses a newly stopped child', async () => {
    const parentId = 'a5555555555555555'
    const preStoppedChild = 'a6666666666666666'
    const laterStoppedChild = 'a7777777777777777'
    const base = '/home/u/.claude/projects/-repo/sess-1/subagents'
    const h = createHarness({
      inMemoryStopped: new Set([parentId, preStoppedChild, laterStoppedChild]),
      files: {
        [`${base}/agent-${parentId}.jsonl`]: { content: sampleJsonl(parentId), mtimeMs: 1_699_999_900_000 },
        [`${base}/agent-${parentId}.meta.json`]: {
          content: JSON.stringify({ agentType: 'general-purpose', description: 'Parent', stoppedByUser: true }),
          mtimeMs: 1_699_999_900_000,
        },
        [`${base}/agent-${preStoppedChild}.jsonl`]: { content: sampleJsonl(preStoppedChild), mtimeMs: 1_699_999_910_000 },
        [`${base}/agent-${preStoppedChild}.meta.json`]: {
          content: JSON.stringify({ agentType: 'Explore', description: 'Pre-stopped child', parentAgentId: parentId, stoppedByUser: true }),
          mtimeMs: 1_699_999_910_000,
        },
      },
    })
    await h.startSession()

    // Human resumes parent WITHOUT --tree
    const out = await h.runCommand(parentId)
    expect(out).toContain('1 stopped child subagent')
    const parentCloneId = h.sent[0]!.to

    // Later, parent spawns a new child and the user intentionally stops it!
    h.files.set(`${base}/agent-${laterStoppedChild}.jsonl`, { content: sampleJsonl(laterStoppedChild), mtimeMs: 1_700_000_005_000 })
    h.files.set(`${base}/agent-${laterStoppedChild}.meta.json`, {
      content: JSON.stringify({ agentType: 'Explore', description: 'Later child', parentAgentId: parentCloneId, stoppedByUser: true }),
      mtimeMs: 1_700_000_005_000,
    })

    // Resumed parent messages preStoppedChild -> lazily revived!
    const lazyRes = await h.modelSend(preStoppedChild, 'keep checking the tests', parentCloneId)
    expect(lazyRes.isDelivered).toBe(true)
    const childCloneId = h.sent.at(-1)!.to
    expect(childCloneId).not.toBe(preStoppedChild)
    expect(h.sent.at(-1)!.text).toContain('keep checking the tests')
    const childCloneMeta = JSON.parse(h.files.get(`${base}/agent-${childCloneId}.meta.json`)!.content) as Record<string, unknown>
    expect(childCloneMeta.parentAgentId).toBe(parentCloneId)

    // Resumed parent messages laterStoppedChild -> MUST STAY BLOCKED (not in snapshot)!
    const blockedLater = await h.modelSend(laterStoppedChild, 'try again', parentCloneId)
    expect(blockedLater.isDelivered).toBe(false)
  })

  test('toasts an undo hint once for user-stopped agents and never for TaskStop agents', async () => {
    const userStopped = 'a8888888888888888'
    const taskStopped = 'a9999999999999999'
    const base = '/home/u/.claude/projects/-repo/sess-1/subagents'
    const h = createHarness({
      files: {
        [`${base}/agent-${userStopped}.meta.json`]: {
          content: JSON.stringify({ description: 'Long build', stoppedByUser: true }),
          mtimeMs: 1_699_999_900_000,
        },
        [`${base}/agent-${taskStopped}.meta.json`]: {
          content: JSON.stringify({ description: 'Clean stop' }),
          mtimeMs: 1_699_999_900_000,
        },
      },
    })
    await h.startSession(true)

    await h.fireAbort(userStopped)
    await h.fireReport({ agentId: userStopped, subagentType: 'general-purpose', status: 'stopped', text: '' })
    await h.fireAbort(userStopped) // concurrent & duplicate stops must toast only once
    await h.fireAbort(taskStopped)
    await h.flushTimers()

    expect(h.toasts.length).toBe(1)
    expect(h.toasts[0]).toContain('Stopped "Long build"')
    expect(h.toasts[0]).toContain(`/resume-agent ${userStopped.slice(0, 9)}`)
  })

  test('warns when a stopped worktree directory no longer exists', async () => {
    const aid = 'ab000000000000001'
    const base = '/home/u/.claude/projects/-repo/sess-1/subagents'
    const h = createHarness({
      files: {
        [`${base}/agent-${aid}.jsonl`]: { content: sampleJsonl(aid), mtimeMs: 1_699_999_900_000 },
        [`${base}/agent-${aid}.meta.json`]: {
          content: JSON.stringify({ description: 'Worktree task', worktreePath: '/repo/.claude/worktrees/deleted', stoppedByUser: true }),
          mtimeMs: 1_699_999_900_000,
        },
      },
    })
    await h.startSession()

    const out = await h.runCommand(aid)
    expect(out).toContain('Warning: Working directory /repo/.claude/worktrees/deleted no longer exists')
    expect(h.sent[0]!.text).toContain('/repo/.claude/worktrees/deleted')
  })

  test('uses streaming python3 cloner for oversized transcripts and fast python3 meta scanner for large subagents dirs', async () => {
    const aid = 'ac000000000000001'
    const base = '/home/u/.claude/projects/-repo/sess-1/subagents'

    // 1) Oversized transcript fails cleanly if python3 fails.
    const hFail = createHarness({
      inMemoryStopped: new Set([aid]),
      files: {
        [`${base}/agent-${aid}.jsonl`]: { content: sampleJsonl(aid), mtimeMs: 1_699_999_900_000, size: 12_000_000 },
        [`${base}/agent-${aid}.meta.json`]: {
          content: JSON.stringify({ description: 'Huge agent', stoppedByUser: true }),
          mtimeMs: 1_699_999_900_000,
        },
      },
    })
    await hFail.startSession()
    expect(await hFail.runCommand(aid)).toContain('over $.fs 4 MiB limit')

    // 2) When python3 succeeds, oversized transcript clones via python3 without calling $.fs.read on the huge jsonl,
    //    and a >32-file subagents directory uses the batched python3 meta scanner.
    const files: Record<string, MockFile> = {}
    for (let i = 0; i < 40; i++) {
      const id = `anorm${String(i).padStart(12, '0')}`
      files[`${base}/agent-${id}.jsonl`] = { content: sampleJsonl(id), mtimeMs: 1_699_999_000_000 + i }
      files[`${base}/agent-${id}.meta.json`] = { content: JSON.stringify({ description: `Normal ${i}` }), mtimeMs: 1_699_999_000_000 + i }
    }
    files[`${base}/agent-${aid}.jsonl`] = { content: sampleJsonl(aid), mtimeMs: 1_699_999_900_000, size: 184_000_000 }
    files[`${base}/agent-${aid}.meta.json`] = {
      content: JSON.stringify({ description: '184 MiB owner', stoppedByUser: true }),
      mtimeMs: 1_699_999_900_000,
    }

    const invocations: string[] = []
    const hOk = createHarness({
      inMemoryStopped: new Set([aid]),
      files,
      pythonClone: (argv) => {
        const script = argv[2] ?? ''
        if (script.includes('os.listdir(sub_dir)')) {
          invocations.push('scan')
          return {
            exitCode: 0,
            stdout: JSON.stringify({ [aid]: { description: '184 MiB owner', stoppedByUser: true } }),
            stderr: '',
          }
        }
        invocations.push('clone')
        const [, , , srcPath, dstPath, oldId, newId] = argv
        const srcContent = hOk.files.get(srcPath!)!.content
        hOk.files.set(dstPath!, { content: rewriteJsonlText(srcContent, oldId!, newId!), mtimeMs: 1_700_000_000_000 })
        return { exitCode: 0, stdout: '', stderr: '' }
      },
    })
    await hOk.startSession()

    const out = await hOk.runCommand(aid)
    expect(out).toContain(`Resumed "184 MiB owner" (${aid} -> `)
    expect(invocations).toEqual(['scan', 'clone'])
  })

  test('follows alias chain on repeated stops and reports ambiguous prefixes clearly', async () => {
    const a1 = 'ad100000000000001'
    const a2 = 'ad100000000000002'
    const base = '/home/u/.claude/projects/-repo/sess-1/subagents'
    const h = createHarness({
      inMemoryStopped: new Set([a1, a2]),
      files: {
        [`${base}/agent-${a1}.jsonl`]: { content: sampleJsonl(a1), mtimeMs: 1_699_999_900_000 },
        [`${base}/agent-${a1}.meta.json`]: { content: JSON.stringify({ description: 'First', stoppedByUser: true }), mtimeMs: 1_699_999_900_000 },
        [`${base}/agent-${a2}.jsonl`]: { content: sampleJsonl(a2), mtimeMs: 1_699_999_910_000 },
        [`${base}/agent-${a2}.meta.json`]: { content: JSON.stringify({ description: 'Second', stoppedByUser: true }), mtimeMs: 1_699_999_910_000 },
      },
    })
    await h.startSession()

    // Ambiguous prefix reports both matches.
    const ambig = await h.runCommand('ad1000')
    expect(ambig).toContain('Ambiguous prefix')

    // Resume a1 -> cloned1, then simulate cloned1 also getting stopped by user!
    await h.runCommand(a1)
    const cloned1 = h.sent[0]!.to
    h.inMemoryStopped.add(cloned1)
    h.files.set(`${base}/agent-${cloned1}.meta.json`, {
      content: JSON.stringify({ description: 'First', stoppedByUser: true }),
      mtimeMs: 1_700_000_010_000,
    })

    // User passes original a1 again -> follows alias to cloned1 and resumes to cloned2!
    const secondOut = await h.runCommand(a1)
    expect(secondOut).toContain(`Resumed "First" (${cloned1} -> `)
    const cloned2 = h.sent.at(-1)!.to
    expect(cloned2).not.toBe(cloned1)

    // Future SendMessage to original a1 now routes directly to cloned2!
    const routed = await h.modelSend(a1, 'ping third life')
    expect(routed.isDelivered).toBe(true)
    expect(h.sent.at(-1)).toEqual({ to: cloned2, text: 'ping third life' })
  })

  test('normalizes child parentId through aliases after parent second life', async () => {
    const parentId = 'ae100000000000001'
    const childId = 'ae200000000000002'
    const base = '/home/u/.claude/projects/-repo/sess-1/subagents'
    const h = createHarness({
      inMemoryStopped: new Set([parentId, childId]),
      files: {
        [`${base}/agent-${parentId}.jsonl`]: { content: sampleJsonl(parentId), mtimeMs: 1_699_999_900_000 },
        [`${base}/agent-${parentId}.meta.json`]: {
          content: JSON.stringify({ agentType: 'general-purpose', description: 'Parent', stoppedByUser: true }),
          mtimeMs: 1_699_999_900_000,
        },
        [`${base}/agent-${childId}.jsonl`]: { content: sampleJsonl(childId), mtimeMs: 1_699_999_910_000 },
        [`${base}/agent-${childId}.meta.json`]: {
          content: JSON.stringify({ agentType: 'Explore', description: 'Child', parentAgentId: parentId, stoppedByUser: true }),
          mtimeMs: 1_699_999_910_000,
        },
      },
    })
    await h.startSession()

    // First resume parent WITHOUT --tree -> cloned to c1, child stays stopped with parentAgentId=parentId.
    await h.runCommand(parentId)
    const c1 = h.sent[0]!.to

    // Now c1 gets stopped too!
    h.inMemoryStopped.add(c1)
    h.files.set(`${base}/agent-${c1}.meta.json`, {
      content: JSON.stringify({ agentType: 'general-purpose', description: 'Parent', stoppedByUser: true }),
      mtimeMs: 1_700_000_020_000,
    })

    // Listing must nest Child beneath c1, and `/resume-agent parentId --tree` must revive both c1 and Child.
    const listed = await h.runCommand('')
    expect(listed).toContain(`└─ ${childId.slice(0, 9)}`)
    expect(listed).toContain('1 stopped child')

    const treeOut = await h.runCommand(`${parentId} --tree`)
    expect(treeOut).toContain(`Resumed "Parent" (${c1} -> `)
    expect(treeOut).toContain('Resumed child "Child"')
    const c2 = h.sent[1]!.to
    const childClone = h.sent[2]!.to
    const childMeta = JSON.parse(h.files.get(`${base}/agent-${childClone}.meta.json`)!.content) as Record<string, unknown>
    expect(childMeta.parentAgentId).toBe(c2)
  })

  test('restores meta.json if Step A send throws and removes orphan clone files if Step B wake fails', async () => {
    const aThrow = 'af100000000000001'
    const aCloneFail = 'af200000000000002'
    const base = '/home/u/.claude/projects/-repo/sess-1/subagents'
    const h = createHarness({
      inMemoryStopped: new Set([aCloneFail]),
      files: {
        [`${base}/agent-${aThrow}.jsonl`]: { content: sampleJsonl(aThrow), mtimeMs: 1_699_999_900_000 },
        [`${base}/agent-${aThrow}.meta.json`]: {
          content: JSON.stringify({ description: 'Throws on send', stoppedByUser: true }),
          mtimeMs: 1_699_999_900_000,
        },
        [`${base}/agent-${aCloneFail}.jsonl`]: { content: sampleJsonl(aCloneFail), mtimeMs: 1_699_999_910_000 },
        [`${base}/agent-${aCloneFail}.meta.json`]: {
          content: JSON.stringify({ description: 'Clone wake fails', stoppedByUser: true }),
          mtimeMs: 1_699_999_910_000,
        },
      },
      sendOverride: (to) => {
        if (to === aThrow) throw new Error('transport exploded')
        if (to !== aCloneFail) return { isDelivered: false, reason: 'engine rejected cloned wake' }
        return undefined
      },
    })
    await h.startSession()

    const throwOut = await h.runCommand(aThrow)
    expect(throwOut).toContain('transport exploded')
    const restoredMeta = JSON.parse(h.files.get(`${base}/agent-${aThrow}.meta.json`)!.content) as Record<string, unknown>
    expect(restoredMeta.stoppedByUser).toBe(true)

    const beforeKeys = new Set(h.files.keys())
    const failOut = await h.runCommand(aCloneFail)
    expect(failOut).toContain('engine rejected cloned wake')
    // No orphan clone jsonl or meta.json left behind.
    expect([...h.files.keys()].sort()).toEqual([...beforeKeys].sort())
  })

  test('forwards rerouted agent.report to copiedTo recipients as well', async () => {
    const parentId = 'af300000000000001'
    const observerId = 'af400000000000002'
    const base = '/home/u/.claude/projects/-repo/sess-1/subagents'
    const h = createHarness({
      inMemoryStopped: new Set([parentId]),
      files: {
        [`${base}/agent-${parentId}.jsonl`]: { content: sampleJsonl(parentId), mtimeMs: 1_699_999_900_000 },
        [`${base}/agent-${parentId}.meta.json`]: {
          content: JSON.stringify({ description: 'Parent', stoppedByUser: true }),
          mtimeMs: 1_699_999_900_000,
        },
        [`${base}/agent-${observerId}.jsonl`]: { content: sampleJsonl(observerId), mtimeMs: 1_699_999_900_000 },
        [`${base}/agent-${observerId}.meta.json`]: {
          content: JSON.stringify({ description: 'Observer' }),
          mtimeMs: 1_699_999_900_000,
        },
      },
    })
    await h.startSession()

    await h.runCommand(parentId)
    const clonedParent = h.sent[0]!.to

    const rep = await h.fireReport({
      agentId: 'achild00000000001',
      parentAgentId: parentId,
      copiedTo: [observerId],
      subagentType: 'Explore',
      status: 'completed',
      text: 'Shared report body',
    })
    expect(rep.consumed).toContain(clonedParent)
    const deliveredTo = h.sent.slice(1).map((s) => s.to)
    expect(deliveredTo).toEqual([clonedParent, observerId])
    expect(h.sent.at(-1)!.text).toContain('Shared report body')
  })
})
