import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

const driver = fileURLToPath(new URL('../scripts/driver.mjs', import.meta.url))
const fixture = fileURLToPath(new URL('./fixtures/codex.mjs', import.meta.url))
const astra = 'gpt-6.3-astra',
  sol = 'gpt-6.2-sol'
function session(t, mode, bin = fixture) {
  const cwd = mkdtempSync(join(tmpdir(), 'codex-host-'))
  const trace = join(cwd, 'trace')
  const child = spawn(process.execPath, [driver], {
    cwd,
    stdio: ['pipe', 'pipe', 'inherit'],
    env: { ...process.env, TRACE: trace, SERVER_MODE: mode, CODEX_HOST_BIN: bin },
  })
  const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]()
  const closed = once(child, 'close')
  const timeout = setTimeout(() => child.kill(), 8000)
  t.after(async () => {
    clearTimeout(timeout)
    child.stdin.end()
    await closed
    rmSync(cwd, { recursive: true, force: true })
  })
  const send = (cmd) => child.stdin.write(JSON.stringify(cmd) + '\n')
  const turn = (extra) =>
    send({
      type: 'turn',
      cwd,
      ephemeral: false,
      model: astra,
      effort: 'high',
      instructions: 'host rules',
      tools: [{ type: 'function', name: 'read_ticket', description: 'test', inputSchema: { type: 'object' } }],
      input: [{ type: 'text', text: 'test', text_elements: [] }],
      ...extra,
    })
  return {
    send,
    turn,
    closed,
    eof: () => child.stdin.end(),
    next: async () => {
      const { value, done } = await lines.next()
      assert.equal(done, false, 'driver exited before emitting the expected event')
      return JSON.parse(value)
    },
    trace: () =>
      readFileSync(trace, 'utf8')
        .trimEnd()
        .split('\n')
        .map((l) => JSON.parse(l)),
  }
}

test('two pending calls correlate out of order, preserve errors and switch models on one thread', async (t) => {
  const s = session(t, 'calls')
  s.turn()
  assert.deepEqual(await s.next(), { type: 'text', text: 'δ' })
  const first = await s.next(),
    second = await s.next()
  assert.deepEqual(first, { type: 'tool', id: first.id, name: 'read_ticket', input: { ticket: 9 } })
  assert.deepEqual(second, { type: 'tool', id: second.id, name: 'read_ticket', input: { ticket: 10 } })
  assert.notEqual(first.id, second.id)
  assert.equal(typeof first.id, 'string')
  const contentItems = [{ type: 'inputText', text: 'denied' }]
  s.send({ type: 'result', id: second.id, success: false, contentItems })
  s.send({
    type: 'result',
    id: first.id,
    success: true,
    contentItems: [{ type: 'inputImage', imageUrl: 'data:image/png;base64,AA==' }],
  })
  assert.deepEqual(await s.next(), { type: 'text', text: 'done' })
  assert.deepEqual(await s.next(), {
    type: 'done',
    threadId: 'new',
    turnId: 'turn1',
    finalText: 'done',
    inputTokens: 100,
    cachedTokens: 40,
    outputTokens: 8,
  })
  s.turn({ model: sol, effort: 'xhigh' })
  assert.equal((await s.next()).text, 'δ')
  assert.equal((await s.next()).text, sol)
  assert.equal((await s.next()).type, 'done')
  const [args, ...wire] = s.trace()
  assert.equal(args[0], 'app-server')
  for (const feature of [
    'shell_tool',
    'unified_exec',
    'plugins',
    'hooks',
    'shell_snapshot',
    'multi_agent_v2',
    'sleep_tool',
  ])
    assert.ok(args.some((s, i) => s === '--disable' && args[i + 1] === feature))
  const requests = (method) => wire.filter((r) => r.method === method).map((r) => r.params)
  assert.equal(requests('initialize')[0].capabilities.experimentalApi, true)
  const [thread] = requests('thread/start')
  assert.equal(requests('thread/start').length, 1)
  assert.equal(thread.config.mcp_servers.catalog.enabled, false)
  assert.equal(thread.sandbox, 'read-only')
  assert.equal(thread.modelProvider, 'openai')
  assert.equal(thread.dynamicTools[0].name, 'read_ticket')
  assert.match(thread.developerInstructions, /host rules/)
  assert.deepEqual(
    requests('turn/start').map(({ threadId, model, effort, environments }) => [
      threadId,
      model,
      effort,
      environments,
    ]),
    [
      ['new', astra, 'high', []],
      ['new', sol, 'xhigh', []],
    ],
  )
  assert.deepEqual(wire.find((r) => r.id === '62').result, { success: false, contentItems })
  assert.equal(wire.find((r) => r.id === 61).result.contentItems[0].type, 'inputImage')
})

test('a running driver also rejects an older turn cursor without performing more work', async (t) => {
  const s = session(t, 'warm')
  s.turn()
  await s.next()
  await s.next()
  assert.equal((await s.next()).turnId, 'turn1')
  s.turn({ threadId: 'new', expectedTurnId: 'older' })
  assert.deepEqual(await s.next(), { type: 'stale' })
  await s.closed
  assert.equal(s.trace().filter((m) => m.method === 'turn/start').length, 1)
})

for (const mode of ['resume', 'legacy']) {
  test(`resume by id only after checking the latest turn (${mode})`, async (t) => {
    const s = session(t, mode)
    s.turn({ threadId: 'saved', expectedTurnId: 'prior' })
    assert.equal((await s.next()).text, 'δ')
    assert.equal((await s.next()).text, astra)
    const result = await s.next()
    assert.equal(result.threadId, 'saved')
    assert.equal(result.turnId, 'turn1')
    const resumed = s.trace().find((m) => m.method === 'thread/resume').params
    assert.equal(resumed.threadId, 'saved')
    const page = s.trace().find((m) => m.method === 'thread/turns/list')?.params ?? resumed.initialTurnsPage
    assert.equal(page.sortDirection, 'desc')
    assert.equal(page.limit, 1)
    assert.ok(!s.trace().some((m) => m.method === 'thread/start'))
  })
}
for (const mode of ['gone', 'empty', 'interrupted', 'advanced', 'wrong-resume', 'no-checkpoint']) {
  test(`stale checkpoint (${mode}) closes before any new Codex turn`, async (t) => {
    const s = session(t, mode)
    s.turn({
      threadId: 'saved',
      expectedTurnId: mode === 'no-checkpoint' ? undefined : mode === 'advanced' ? 'older' : 'prior',
    })
    assert.deepEqual(await s.next(), { type: 'stale' })
    await s.closed
    assert.ok(!s.trace().some((m) => m.method === 'turn/start' || m.method === 'thread/start'))
  })
}
for (const [mode, expected] of [
  ['message-final', 'answer'],
  ['message-legacy', 'answer'],
  ['message-partial', ''],
  ['message-commentary', ''],
]) {
  test(`stream progress separately from terminal text (${mode})`, async (t) => {
    const s = session(t, mode)
    s.turn()
    assert.equal((await s.next()).text, 'δ')
    const result = await s.next()
    assert.equal(result.type, 'done')
    assert.equal(result.turnId, 'turn1')
    assert.equal(result.finalText, expected)
  })
}

for (const [mode, pattern] of [
  ['missing', /gpt-6\.3-astra/],
  ['resume-error', /access denied/i],
  ['mcp', /mcp/i],
  ['failed', /model rejected input/],
  ['reroute', /rerout/i],
  ['unknown-tool', /tool/i],
  ['crash', /exit|closed/i],
  ['duplicate', /Repeated/],
  ['event-error', /terminal failure/],
]) {
  test(`fail closed: ${mode}`, async (t) => {
    const s = session(t, mode)
    s.turn(mode === 'resume-error' ? { threadId: 'saved', expectedTurnId: 'prior' } : {})
    let event = await s.next()
    if (event.type === 'text') event = await s.next()
    if (mode === 'duplicate') {
      assert.equal(event.type, 'tool')
      event = await s.next()
    }
    assert.equal(event.type, 'error')
    assert.match(event.message, pattern)
    await s.closed
    if (['missing', 'resume-error', 'mcp'].includes(mode))
      assert.ok(!s.trace().some((m) => m.method === 'turn/start'))
  })
}

test('relative overrides cannot select a workspace executable', async (t) => {
  const s = session(t, 'bad', './codex')
  s.turn()
  assert.match((await s.next()).message, /absolute/i)
})

for (const end of ['cancel', 'eof', 'stale result', 'overlap']) {
  test(`${end} retires pending requests and interrupts the active turn`, async (t) => {
    const s = session(t, 'calls')
    s.turn()
    await s.next()
    await s.next()
    await s.next()
    if (end === 'eof') s.eof()
    else if (end === 'cancel') s.send({ type: 'cancel' })
    else {
      if (end === 'overlap') s.turn()
      else s.send({ type: 'result', id: 'stale', success: true, contentItems: [] })
      assert.equal((await s.next()).type, 'error')
    }
    await s.closed
    assert.deepEqual(s.trace().find((r) => r.method === 'turn/interrupt')?.params, {
      threadId: 'new',
      turnId: 'turn1',
    })
    assert.ok(!s.trace().some((m) => m.result))
  })
}
