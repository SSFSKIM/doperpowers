import { describe, expect, test } from 'claude-code/testing'
import type { EngineInterface, On, TurnStepChunk, TurnStepResult } from 'claude-code'
import { register } from '../../hooks/mods/register'

// The two external boundaries: a real hook chain with an in-memory Claude
// transcript, and the driver's stdio with deliberately fragmented replies.
function harness(store = new Map<string, { value: unknown; version: number }>()) {
  const hooks = new Map<string, Function>()
  const on = ((event: string, ...args: Function[]) => {
    hooks.set(event, args.at(-1)!)
    return { catch() {} }
  }) as unknown as On
  register(on, {})
  const sent: any[] = [],
    closed: string[] = [],
    agents: any[] = []
  const api: any[] = [],
    rows: any[] = []
  const reply: any[] = []
  let seq = 0
  const host = {
    session: {
      cwd: async () => '/tmp',
      root: async () => '/tmp',
      id: async () => 'host-1',
      model: async () => 'codex:astra',
      messages: async (opt: any = {}) => {
        if (opt.as) return api
        if (opt.after) {
          const i = rows.findIndex((r) => r.uuid === opt.after)
          return i < 0 ? { deny: 'missing' } : rows.slice(i + 1)
        }
        return rows.slice(-(opt.last ?? rows.length))
      },
    },
    prompt: { compose: async () => ({ sections: [] }) },
    plugin: { root: '/plugin' },
    store: {
      keys: async () => [...store.keys()],
      get: async (k: string, opt: any) =>
        opt?.isVersioned ? (store.get(k) ?? { value: undefined, version: 0 }) : store.get(k)?.value,
      set: async (k: string, value: unknown, opt: any) => {
        const v = store.get(k)?.version ?? 0
        const isSet = !opt || opt.ifVersion === v
        if (isSet) store.set(k, { value, version: v + 1 })
        return { isSet, version: isSet ? v + 1 : v }
      },
      delete: async (k: string, opt: any) => ({
        isDeleted: (!opt || opt.ifVersion === store.get(k)?.version) && store.delete(k),
        version: store.get(k)?.version ?? 0,
      }),
    },
    agent: {
      list: async () => [{ id: 'child', type: 'codex:sol' }],
      register: async (a: any) => {
        agents.push(a)
        return { agent: `codex:${a.name}` }
      },
    },
    tool: { list: async () => [] },
    ui: { log() {} },
    process: {
      open: async () => ({ token: `proc${++seq}` }),
      send: async ({ token, text }: any) => sent.push({ token, ...JSON.parse(text) }),
      read: async () => {
        const value = reply.shift()
        if (!value) throw Error('unexpected read')
        return { stream: 'stdout', text: typeof value === 'string' ? value : JSON.stringify(value) + '\n' }
      },
      close: async ({ token }: any) => closed.push(token),
    },
  } as unknown as EngineInterface
  const controller = new AbortController()
  const next = Object.assign(
    async (event: any) => (event.blocks ? event : event.tool ? { isOffered: false } : { id: 'host-1' }),
    {
      signal: controller.signal,
      origin: { plugin: 'engine' },
    },
  )
  const run = (event: string, e: any = {}) => hooks.get(event)!(host, e, next)
  const ask = async (text: string, turnId = 't', agentId?: string) => {
    rows.push({ role: 'user', text, toolUses: [], uuid: `u${turnId}` })
    api.push({ role: 'user', content: [{ type: 'text', text }] })
    await run('turn.start', { turnId, agentId, text })
  }
  const step = async (turnId = 't', model = 'codex:astra', agentId?: string, index = 0) => {
    const chunks: TurnStepChunk[] = []
    const stream = run('turn.step', { turnId, agentId, index, model, effort: 'high' }) as AsyncGenerator<
      TurnStepChunk,
      TurnStepResult
    >
    for (;;) {
      const ev = await stream.next()
      if (ev.done) return { result: ev.value, chunks }
      chunks.push(ev.value)
    }
  }
  const finish = async (text: string, turnId = 't', agentId?: string) => {
    rows.push({ role: 'assistant', text, toolUses: [], uuid: `a${turnId}` })
    api.push({ role: 'assistant', content: [{ type: 'text', text }] })
    await run('turn.complete', { reason: 'answer', turnId, agentId, answer: text })
  }
  return { host, agents, ask, step, finish, reply, run, sent, closed, store, rows, api, controller }
}
const done = {
  type: 'done',
  threadId: 'thread1',
  turnId: 'codex-turn-1',
  inputTokens: 120,
  outputTokens: 2,
  cachedTokens: 100,
}
const ok = { type: 'text', text: 'answer' }

describe('Codex in the Claude loop', () => {
  test('only the plugin agents register; non-Codex model calls go to the next hook unchanged', async () => {
    const h = harness()
    await h.run('session.start')
    expect(h.agents.map((a) => a.model)).toEqual(['codex:astra', 'codex:sol'])
    const req = { url: 'https://host/v1/messages', init: { body: JSON.stringify({ model: 'astra' }) } }
    expect(await h.run('http.fetch', req)).toEqual({ id: 'host-1' })
    expect(h.sent).toEqual([])
  })
  test('a completed reply anchors process resume; changing model does not duplicate its context', async () => {
    const a = harness()
    await a.ask('first')
    a.reply.push('{"type":"te', 'xt","text":"answer"}\n', done)
    const { result } = await a.step()
    expect(result.answer).toBe('answer')
    expect(result.usage?.cache_read_input_tokens).toBe(100)
    expect(a.sent[0].model).toBe('gpt-6.3-astra')
    await a.finish('answer')
    const b = harness(a.store)
    b.rows.push(...a.rows)
    b.api.push(...a.api)
    await b.ask('second', 't2')
    b.reply.push(ok, done)
    await b.step('t2', 'codex:sol')
    expect(b.sent[0].model).toBe('gpt-6.2-sol')
    expect(b.sent[0].threadId).toBe('thread1')
    expect(b.sent[0].expectedTurnId).toBe('codex-turn-1')
    expect(JSON.stringify(b.sent[0].input)).not.toContain('first')
    expect(JSON.stringify(b.sent[0].input)).toContain('second')
  })
  test('a removed anchor cannot resume a future turn or suppress retained tool evidence', async () => {
    const h = harness()
    await h.ask('dropped')
    h.reply.push(ok, done)
    await h.step()
    await h.finish('answer')
    h.api.length = h.rows.length = 0
    h.api.push({ role: 'user', content: [{ type: 'tool_result', tool_use_id: 'u', content: 'RAVEN' }] })
    await h.ask('after rewind', 'b')
    h.reply.push(ok, done)
    await h.step('b')
    const cmd = h.sent.filter((c) => c.type === 'turn').at(-1)
    expect(cmd.threadId).toBeUndefined()
    expect(JSON.stringify(cmd.input)).toContain('RAVEN')
    expect(JSON.stringify(cmd.input)).not.toContain('dropped')
  })
  test('child cancellation retires only its own in-flight process', async () => {
    const h = harness()
    await h.ask('one')
    await h.ask('two', 'b', 'child')
    h.reply.push(ok, done, ok, done)
    await h.step()
    await h.step('b', 'codex:sol', 'child')
    expect(h.sent[0].token).not.toBe(h.sent[1].token)
    await h.run('turn.complete', { turnId: 'b', agentId: 'child', reason: 'aborted' })
    expect(h.closed).toContain(h.sent[1].token)
    expect(h.closed).not.toContain(h.sent[0].token)
  })
  test('compaction uses a separate tool-free turn and leaves history intact on failure', async () => {
    const h = harness()
    await h.ask('keep this')
    h.reply.push({ type: 'error', message: 'offline' })
    expect((await h.run('session.compact', { trigger: 'manual', messages: h.rows })).skip).toContain(
      'offline',
    )
    expect(h.sent[0].ephemeral).toBe(true)
    expect(h.sent[0].tools).toEqual([])
    h.reply.push({ type: 'text', text: 'summary' }, done)
    const res = await h.run('session.compact', { trigger: 'manual', messages: h.rows })
    expect(res.messages[0].text).toContain('summary')
  })
})

test('a switch restores unquoted results even when code mode only emitted a masked derivative', async () => {
  const h = harness()
  await h.ask('count digits')
  h.reply.push(ok, done)
  await h.step()
  h.api.push(
    {
      role: 'assistant',
      content: [{ type: 'tool_use', id: 'a', name: 'Read', input: { file_path: '/label' } }],
    },
    { role: 'user', content: [{ type: 'tool_result', tool_use_id: 'a', content: 'JUNIPER-9142' }] },
  )
  await h.finish('4')
  await h.ask('full label', 'b')
  h.reply.push(ok, done)
  await h.step('b', 'codex:sol')
  expect(h.sent[1].threadId).toBe('thread1')
  expect(JSON.stringify(h.sent[1].input)).toContain('JUNIPER-9142')
  expect(JSON.stringify(h.sent[1].input)).not.toContain('count digits')
})

test('a denied real Claude call settles the matching driver callback without retry', async () => {
  const h = harness()
  h.host.tool.list = async () => [{ name: 'Write', description: 'write', mcp: false }]
  await h.ask('write')
  h.reply.push({ type: 'tool', id: 'driver1', name: 'Write', input: { file_path: '/x', content: 'example' } })
  const a = await h.step()
  const tool = a.chunks.find((c) => c.kind === 'tool')
  if (tool?.kind !== 'tool') throw Error('no tool call')
  h.api.push(
    { role: 'assistant', content: [{ type: 'tool_use', id: tool.id, name: 'Write', input: {} }] },
    {
      role: 'user',
      content: [{ type: 'tool_result', tool_use_id: tool.id, is_error: true, content: 'not permitted' }],
    },
  )
  h.reply.push(ok, done)
  await h.step('t', 'codex:astra', undefined, 1)
  expect(h.sent[1].id).toBe('driver1')
  expect(h.sent[1].success).toBe(false)
  expect(h.sent[1].contentItems[0].text).toBe('not permitted')
})

test('a validation probe stays local and a failed Codex side request never reaches the gateway', async () => {
  const h = harness()
  const req = (max_tokens: number) => ({
    url: 'https://host/v1/messages?beta=true',
    init: {
      body: JSON.stringify({
        model: 'codex:sol',
        max_tokens,
        messages: [{ role: 'user', content: 'recap' }],
      }),
    },
  })
  expect((await h.run('http.fetch', req(1))).value.status).toBe(200)
  expect(h.sent.length).toBe(0)
  h.reply.push({ type: 'error', message: 'unavailable' })
  expect((await h.run('http.fetch', req(100))).value.status).toBe(400)
  expect(h.sent[0].ephemeral).toBe(true)
})

test('when the outer to-human mod ends a turn, settle its final call once before the next prompt', async () => {
  const h = harness()
  h.host.tool.list = async () => [{ name: 'mcp__to-human__message', description: 'send', mcp: true }]
  await h.ask('send')
  h.reply.push({ type: 'tool', name: 'claude_message', id: 'd1', input: { text: 'hello', final: true } })
  const a = await h.step()
  const c = a.chunks.find((x) => x.kind === 'tool')
  if (c?.kind !== 'tool') throw Error('no tool')
  h.api.push(
    {
      role: 'assistant',
      content: [{ type: 'tool_use', id: c.id, name: c.name, input: { text: 'hello', final: true } }],
    },
    { role: 'user', content: [{ type: 'tool_result', tool_use_id: c.id, content: 'sent' }] },
  )
  h.reply.push(ok, done)
  await h.finish('Message sent to the human.')
  expect(h.sent[1].success).toBe(true)
  await h.ask('next', 'b')
  h.reply.push(ok, done)
  const b = await h.step('b')
  expect(h.sent[2].threadId).toBe('thread1')
  expect(b.result.toolUses).toEqual([
    { name: 'mcp__to-human__message', input: { text: 'answer', final: true } },
  ])
})

test('to-human does not hide a failed startup behind the working record', async () => {
  const h = harness()
  h.host.tool.list = async () => [{ name: 'mcp__to-human__message', description: 'send', mcp: true }]
  await h.ask('hello')
  h.reply.push({ type: 'error', message: 'missing model' })
  const failure = await h.step()
  expect(failure.result.toolUses[0]?.name).toBe('mcp__to-human__message')
  expect(JSON.stringify(failure.result.toolUses[0]?.input)).toContain('missing model')
})

test('Claude project rules from prompt.context reach the model even when absent from API rows', async () => {
  const h = harness()
  await h.run('prompt.context', {
    blocks: [
      { name: 'claudeMd', text: 'Project marker HICKORY' },
      { name: 'userEmail', text: 'do not forward' },
    ],
  })
  await h.ask('which project?')
  h.reply.push(ok, done)
  await h.step()
  expect(h.sent[0].instructions).toContain('HICKORY')
  expect(h.sent[0].instructions).not.toContain('do not forward')
})

test('queued input starts before prior completion and late completion cannot discard its pending call', async () => {
  const h = harness()
  h.host.tool.list = async () => [{ name: 'Read', description: 'read', mcp: false }]
  await h.ask('first')
  h.reply.push(ok, done)
  await h.step()
  h.rows.push({ role: 'assistant', text: 'answer', toolUses: [], uuid: 'at' })
  h.api.push({ role: 'assistant', content: [ok] })
  await h.ask('read next', 'b')
  h.reply.push({ type: 'tool', id: 'call', name: 'Read', input: { file_path: '/x' } })
  const b = await h.step('b')
  expect(h.sent.filter((c) => c.type === 'turn').length).toBe(2)
  const tool = b.chunks.find((c) => c.kind === 'tool')
  if (tool?.kind !== 'tool') throw Error('expected read')
  await h.run('turn.complete', { reason: 'answer', turnId: 't', answer: 'answer' })
  h.api.push(
    {
      role: 'assistant',
      content: [{ type: 'tool_use', id: tool.id, name: 'Read', input: { file_path: '/x' } }],
    },
    { role: 'user', content: [{ type: 'tool_result', tool_use_id: tool.id, content: 'retained' }] },
  )
  h.reply.push(ok, { ...done, turnId: 'codex-turn-2' })
  expect((await h.step('b', 'codex:astra', undefined, 1)).result.answer).toBe('answer')
  expect(h.sent.at(-1).id).toBe('call')
})

for (const kind of ['explicit', 'automatic'])
  test(`a new instruction beside ${kind} final delivery gets its own answer`, async () => {
    const h = harness()
    h.host.tool.list = async () => [{ name: 'mcp__to-human__message', description: 'send', mcp: true }]
    await h.ask('original')
    if (kind === 'explicit')
      h.reply.push({ type: 'tool', name: 'claude_message', id: 'f', input: { text: 'first', final: true } })
    else
      h.reply.push(
        { type: 'text', text: 'progress' },
        { type: 'text', text: 'first' },
        { ...done, finalText: 'first' },
      )
    const a = await h.step()
    const call = a.chunks.find((c) => c.kind === 'tool')
    if (call?.kind !== 'tool') throw Error('missing delivery')
    expect(a.result.toolUses[0]?.input).toEqual({ text: 'first', final: true })
    h.api.push(
      {
        role: 'assistant',
        content: [{ type: 'tool_use', id: call.id, name: call.name, input: { text: 'first', final: true } }],
      },
      {
        role: 'user',
        content: [
          { type: 'tool_result', tool_use_id: call.id, content: 'sent' },
          { type: 'text', text: 'now continue' },
        ],
      },
    )
    h.reply.push({ type: 'text', text: 'second' }, { ...done, turnId: 'codex-turn-2' })
    const b = await h.step('t', 'codex:astra', undefined, 1)
    expect(b.result.toolUses).toEqual([
      { name: 'mcp__to-human__message', input: { text: 'second', final: true } },
    ])
    expect(h.sent[1].type).toBe(kind === 'explicit' ? 'result' : 'turn')
    expect(JSON.stringify(h.sent[1])).toContain('now continue')
    expect(JSON.stringify(h.sent[1])).not.toContain('original')
  })

test('reconnect rejects a retained anchor when the prefix was compacted in another lane', async () => {
  const h = harness()
  await h.ask('past')
  h.reply.push(ok, done)
  await h.step()
  await h.finish('answer')
  const b = harness(h.store)
  b.rows.push({ role: 'user', text: 'summary', uuid: 'summary', toolUses: [] }, h.rows[1])
  b.api.push({ role: 'user', content: [{ type: 'text', text: 'summary' }] }, h.api[1])
  await b.ask('next', 'b')
  b.reply.push(ok, done)
  await b.step('b')
  expect(b.sent[0].threadId).toBeUndefined()
  expect(JSON.stringify(b.sent[0].input)).toContain('summary')
})

test('only a pre-turn stale resume can restart the request from the Claude transcript', async () => {
  const h = harness()
  await h.ask('past')
  h.reply.push(ok, done)
  await h.step()
  await h.finish('answer')
  const b = harness(h.store)
  b.rows.push(...h.rows)
  b.api.push(...h.api)
  await b.ask('next', 'b')
  b.reply.push({ type: 'stale', message: 'missing thread' }, ok, done)
  expect((await b.step('b')).result.answer).toBe('answer')
  const turns = b.sent.filter((c) => c.type === 'turn')
  expect(turns.length).toBe(2)
  expect(turns[1].threadId).toBeUndefined()
  expect(JSON.stringify(turns[1].input)).toContain('past')
  await b.finish('answer', 'b')
  await b.ask('last', 'c')
  b.reply.push({ type: 'error', message: 'connection lost' })
  expect((await b.step('c')).result.answer).toContain('connection lost')
  expect(b.sent.filter((c) => c.type === 'turn').length).toBe(3)
  expect(b.store.size).toBe(0)
})

test('the per-loop Claude offer takes precedence over the session tool pool', async () => {
  const h = harness()
  h.host.tool.list = async () => [
    { name: 'Read', description: 'read', mcp: false },
    { name: 'Edit', description: 'edit', mcp: false },
  ]
  await h.run('tool.offer', { tool: 'Edit', for: 'list', agentId: 'child' })
  await h.ask('read', 'b', 'child')
  h.reply.push(ok, done)
  await h.step('b', 'codex:sol', 'child')
  expect(h.sent[0].tools.map((t: any) => t.name)).toEqual(['Read'])
})

test('a late stale signal after text must not replay the action', async () => {
  const h = harness()
  await h.ask('past')
  h.reply.push(ok, done)
  await h.step()
  await h.finish('answer')
  const b = harness(h.store)
  b.rows.push(...h.rows)
  b.api.push(...h.api)
  await b.ask('run', 'b')
  b.reply.push(ok, { type: 'stale' }, ok, done)
  const reply = await b.step('b')
  expect(reply.result.answer).toContain('Codex:')
  expect(b.sent.filter((c) => c.type === 'turn').length).toBe(1)
})

test('a completion already reading Claude rows when the queue advances cannot checkpoint its successor', async () => {
  const h = harness()
  await h.ask('first')
  h.reply.push(ok, done)
  await h.step()
  const readRows = h.host.session.messages
  let unblock!: () => void, entered!: () => void
  const pause = new Promise<void>((resolve) => {
    unblock = resolve
  })
  const reading = new Promise<void>((resolve) => {
    entered = resolve
  })
  h.host.session.messages = (async (options: any) => {
    if (options?.last) {
      entered()
      await pause
    }
    return readRows(options)
  }) as typeof readRows
  const first = h.finish('answer')
  await reading
  h.host.session.messages = readRows
  await h.ask('second', 'b')
  h.reply.push(ok, { ...done, threadId: 'next', turnId: 'next-turn' })
  await h.step('b')
  await h.finish('answer', 'b')
  unblock()
  await first
  await h.ask('third', 'c')
  h.reply.push(ok, done)
  await h.step('c')
  expect(h.sent.filter((c) => c.type === 'turn').at(-1).expectedTurnId).toBe('next-turn')
})
