import { describe, expect, test, tier } from 'claude-code/testing'
import type { EngineInterface, On } from 'claude-code'

import { CARRIER_AT, carrierRefusal, fromCarrier, NOTHING_SENT, refusedName, registerSend, resetSend, SAY_PARTIAL, sayResult, SEND_ADDRESSES, toCarrier } from '../../hooks/mods/send'

tier('user')

const SESSION = '1a000001-0000-4000-8000-000000000001'
type Run = { argv: string[]; stdin?: string; env?: Record<string, string> }
type Handler = (...args: unknown[]) => Promise<unknown> | unknown

/**
 * The mod's SendMessage hooks as registered, over an engine of plain records:
 * the CLI's answer (or a throw), the session id, and what each `next` saw.
 */
function harness(options: { session?: string; answer?: { exitCode: number; stdout: string; stderr?: string } | Error; native?: unknown } = {}) {
  const runs: Run[] = []
  const nexts: unknown[] = []
  const $ = {
    plugin: { root: '/plugin' },
    session: { id: async () => options.session ?? SESSION },
    process: {
      run: async (argv: string[], init: { stdin?: string; env?: Record<string, string> } = {}) => {
        runs.push({ argv, stdin: init.stdin, env: init.env })
        const a = options.answer ?? { exitCode: 0, stdout: 'recorded 1a000001:3 in proj\nrover: sent\n' }
        if (a instanceof Error) {
          throw a
        }
        return { exitCode: a.exitCode, stdout: a.stdout, stderr: a.stderr ?? '', isStdoutTruncated: false, isStderrTruncated: false }
      },
    },
  }
  const hooks: Record<string, { handler: Handler; caught?: Handler }> = {}
  const on = ((event: string, _matcher: unknown, handler: Handler) => {
    const entry: { handler: Handler; caught?: Handler } = { handler }
    hooks[event] = entry
    return { catch: (h: Handler) => (entry.caught = h) }
  }) as unknown as On
  resetSend()
  registerSend(on)
  const engine = $ as unknown as EngineInterface
  const next = async (e: unknown) => {
    nexts.push(e)
    return options.native ?? { result: { success: true, message: 'native' } }
  }
  /** One call through both hooks, as the engine runs them: tool.call, then (unless refused) tool.run. */
  const call = async (e: Record<string, unknown>) => {
    const called = (await hooks['tool.call']!.handler(engine, { tool: 'SendMessage', tool_use_id: 'toolu_1', message: 'hi', ...e }, async (x: unknown) => x)) as Record<string, unknown>
    if ('deny' in called && called.deny !== undefined) {
      return called
    }
    const run = hooks['tool.run']!
    try {
      return await run.handler(engine, called, next)
    } catch (error) {
      const n = Object.assign(next, { error: { kind: 'throw', message: (error as Error).message, budget: 1000 }, called: false })
      return run.caught!(engine, called, n)
    }
  }
  return { runs, nexts, call, hooks, engine, next }
}

describe('the carrier', () => {
  test('each @ goes to ＠ and back, a to that holds ＠ already refused', async () => {
    expect(toCarrier('@a @"b c" @proj/x')).toBe(`${CARRIER_AT}a ${CARRIER_AT}"b c" ${CARRIER_AT}proj/x`)
    expect(fromCarrier(toCarrier('@a @log'))).toBe('@a @log')
    expect(carrierRefusal('@a')).toBe('')
    expect(carrierRefusal(`@a ${CARRIER_AT}b`)).toContain('U+FF20')
  })

  test('the result is the CLI lines; a refusal before anything was sent refuses the call with them', async () => {
    expect(sayResult({ exitCode: 0, stdout: 'rover: sent\n', stderr: '' })).toEqual({ result: { success: true, message: 'rover: sent' } })
    expect(sayResult({ exitCode: 2, stdout: `${NOTHING_SENT}\n`, stderr: 'sminos: nothing sent: worker is no sminos address\n' })).toEqual({
      deny: `${NOTHING_SENT}\nsminos: nothing sent: worker is no sminos address`,
    })
  })

  test('a partial or uncertain outcome is each recipient\'s line, with no whole-call claim', async () => {
    const partial = sayResult({ exitCode: SAY_PARTIAL, stdout: 'rover: sent\n@scout: refused: retired\n', stderr: '' })
    expect('deny' in partial).toBe(false)
    if (!('deny' in partial)) {
      expect(partial.result.success).toBe(false)
      expect(partial.content).toEqual([{ type: 'text', text: expect.stringContaining('rover: sent\n@scout: refused: retired') }])
      expect(partial.content![0]!.text).toMatch(/^Not every recipient/)
    }
    // A nonzero exit that never said nothing was sent (a crash, a refusal after an append) proves nothing.
    for (const r of [{ exitCode: 1, stdout: '', stderr: '' }, { exitCode: 1, stdout: 'recorded 1a:3 in proj\n', stderr: 'boom' }]) {
      const got = sayResult(r)
      expect('deny' in got).toBe(false)
      if (!('deny' in got)) {
        expect(got.content![0]!.text).toContain('may have reached')
      }
    }
  })

  test("the name in the engine's refusal", async () => {
    expect(refusedName({ success: false, message: "No agent named 'rover' is reachable.\nUse ListAgents" })).toBe('rover')
    expect(refusedName({ success: true, message: 'sent' })).toBe('')
  })
})

describe('SendMessage', () => {
  test("its description keeps the engine's and adds sminos's addresses", async () => {
    const h = harness()
    const d = (await h.hooks['tool.describe']!.handler(h.engine, { tool: 'SendMessage', description: 'NATIVE TEXT' }, async (e: unknown) => e)) as { description: string }
    expect(d.description.startsWith('NATIVE TEXT')).toBe(true)
    expect(d.description).toContain(SEND_ADDRESSES)
    for (const token of ['@<channel>/all', '@log:<channel>', '@here', '@project:<p>', '<session id>.<agent id>']) {
      expect(SEND_ADDRESSES).toContain(token)
    }
  })

  test('through the hook, a partial outcome answers with each line and denies nothing', async () => {
    const h = harness({ answer: { exitCode: SAY_PARTIAL, stdout: 'rover: sent\n@scout: refused: retired\n' } })
    const r = (await h.call({ to: '@rover @scout' })) as { deny?: string; content?: { text: string }[] }
    expect(r.deny).toBeUndefined()
    expect(r.content![0]!.text).toContain('@scout: refused: retired')
    const n = harness({ answer: { exitCode: 4, stdout: `${NOTHING_SENT}\n`, stderr: 'sminos: no session rover' } })
    expect(((await n.call({ to: '@rover' })) as { deny?: string }).deny).toContain('no session rover')
  })

  test('an @ address is carried past the checks and claimed: say --to as this session, the message on stdin', async () => {
    const h = harness()
    const r = await h.call({ to: '@rover @"a b"', message: '@all is just text' })
    expect(r).toEqual({ result: { success: true, message: 'recorded 1a000001:3 in proj\nrover: sent' } })
    expect(h.nexts).toEqual([])
    expect(h.runs).toEqual([{ argv: ['/plugin/skills/sminos/scripts/sminos', 'say', '--to', '@rover @"a b"', '-'], stdin: '@all is just text', env: { CLAUDE_CODE_SESSION_ID: SESSION } }])
  })

  test("a subagent's call names its own id as the sender", async () => {
    const h = harness()
    await h.call({ to: '@rover', agentId: 'a50a3cc217bc7d7f2' })
    expect(h.runs[0]!.argv).toEqual(['/plugin/skills/sminos/scripts/sminos', 'say', '--to', '@rover', '--from-agent', 'a50a3cc217bc7d7f2', '-'])
  })

  test('the tool.call hook hands on the carrier, never an @', async () => {
    const h = harness()
    const seen: unknown[] = []
    await h.hooks['tool.call']!.handler(h.engine, { tool: 'SendMessage', tool_use_id: 't', to: '@a @b', message: 'x' }, async (e: unknown) => seen.push(e))
    expect((seen[0] as { to: string }).to).toBe(`${CARRIER_AT}a ${CARRIER_AT}b`)
  })

  test('native names pass both hooks untouched: a bare name, a pin, a name with spaces, an agent id', async () => {
    for (const to of ['worker', 'worker [a1b2]', 'my helper', 'a50a3cc217bc7d7f2', 'agy-neon-x1-1', 'main']) {
      const h = harness()
      const r = await h.call({ to })
      expect(r).toEqual({ result: { success: true, message: 'native' } })
      expect((h.nexts[0] as { to: string }).to).toBe(to)
      expect(h.runs).toEqual([])
    }
  })

  test('a ＠ the mod did not write is never claimed', async () => {
    const h = harness()
    await h.call({ to: `${CARRIER_AT}rover` })
    expect(h.runs).toEqual([])
    expect((h.nexts[0] as { to: string }).to).toBe(`${CARRIER_AT}rover`)
  })

  test('an @ address holding a ＠ is refused before anything is sent', async () => {
    const h = harness()
    const r = (await h.call({ to: `@rover ${CARRIER_AT}x` })) as { deny?: string }
    expect(r.deny).toContain('U+FF20')
    expect(h.runs).toEqual([])
    expect(h.nexts).toEqual([])
  })

  test('with no session to name the call is refused, never sent as the operator', async () => {
    const h = harness({ session: '' })
    const r = (await h.call({ to: '@rover' })) as { deny?: string }
    expect(r.deny).toContain('never sent as the operator')
    expect(h.runs).toEqual([])
    expect(h.nexts).toEqual([])
  })

  test('a CLI refusal is the call’s refusal, with its words', async () => {
    const h = harness({ answer: { exitCode: 4, stdout: `@scout: refused: no member @scout\n${NOTHING_SENT}\n` } })
    expect(await h.call({ to: '@scout' })).toEqual({ deny: `@scout: refused: no member @scout\n${NOTHING_SENT}` })
  })

  test('a claimed call whose hook fails is refused, never run natively', async () => {
    const h = harness({ answer: new Error('spawn failed') })
    const r = (await h.call({ to: '@rover' })) as { deny?: string }
    expect(r.deny).toContain('spawn failed')
    expect(r.deny).toContain('not sent by any other route')
    expect(h.nexts).toEqual([])
  })

  test("the engine's refusal of a name sminos knows gains the @ form", async () => {
    const refusal = { result: { success: false, message: "No agent named 'rover' is reachable.\nUse ListAgents to see everyone you can message." } }
    const h = harness({ native: refusal, answer: { exitCode: 0, stdout: '@rover\n' } })
    const r = (await h.call({ to: 'rover' })) as { context?: string[] }
    expect(r.context).toEqual(['sminos knows rover: a session is reached through sminos, with SendMessage to "@rover"'])
    expect(h.runs[0]!.argv).toEqual(['/plugin/skills/sminos/scripts/sminos', 'who', '--address', '@rover'])
    const unknown = harness({ native: refusal, answer: { exitCode: 4, stdout: '' } })
    expect(((await unknown.call({ to: 'rover' })) as { context?: string[] }).context).toBeUndefined()
  })

  test('the @ form offered is the one the CLI reads back as that session, never a broadcast token', async () => {
    const refusal = { result: { success: false, message: "No agent named 'org' is reachable." } }
    const h = harness({ native: refusal, answer: { exitCode: 0, stdout: '@proj/org\n' } })
    const r = (await h.call({ to: 'org' })) as { context?: string[] }
    expect(r.context).toEqual(['sminos knows org: a session is reached through sminos, with SendMessage to "@proj/org"'])
    const none = harness({ native: refusal, answer: { exitCode: 0, stdout: '' } })
    expect(((await none.call({ to: 'org' })) as { context?: string[] }).context).toBeUndefined()
  })
})
