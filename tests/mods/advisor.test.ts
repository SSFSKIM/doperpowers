import { describe, expect, test, tier } from 'claude-code/testing'
import type { EngineInterface, On, SessionMessage } from 'claude-code'

import { ADVISOR, isAdvisee, recordNote, registerAdvisor, render } from '../../hooks/mods/advisor'

tier('user')

type Handler = ($: unknown, e: Record<string, unknown>, next: (e: Record<string, unknown>) => Promise<unknown>) => Promise<unknown>

function spawnHook() {
  let hook: { matcher: Record<string, unknown>; handler: Handler } | undefined
  const on = ((event: string, matcher: Record<string, unknown>, handler: Handler) => {
    if (event === 'agent.spawn') hook = { matcher, handler }
    return { catch: () => undefined }
  }) as unknown as On
  registerAdvisor(on)
  if (hook === undefined) throw new Error('no agent.spawn hook registered')
  return hook
}

const user = (text: string): SessionMessage => ({ role: 'user', text, toolUses: [] })
const assistant = (text: string, toolUses: SessionMessage['toolUses'] = []): SessionMessage => ({ role: 'assistant', text, toolUses })

/**
 * An engine holding a transcript per loop (`main` for the main one) and
 * recording what is written; a write to a path in `failing` is refused, and
 * `noTmp` makes reading the environment throw.
 */
function engine(transcripts: Record<string, SessionMessage[] | { deny: string }>, failing: string[] = [], noTmp = false) {
  const written: Record<string, string> = {}
  const $ = {
    env: {
      get: async (name: string) => {
        if (noTmp) throw new Error('no environment')
        return name === 'TMPDIR' ? '/tmp/x/' : undefined
      },
    },
    session: {
      id: async () => 's1',
      messages: async (args: { agentId?: string }) => transcripts[args.agentId ?? 'main'] ?? { deny: `no agent ${args.agentId}` },
    },
    fs: {
      write: async (path: string, text: string) => {
        if (failing.includes(path)) throw new Error('EACCES')
        written[path] = text
      },
    },
  } as unknown as EngineInterface
  return { $, written }
}

const MAIN = '/tmp/x/doperpowers-advisor/s1/main.txt'
const A7 = '/tmp/x/doperpowers-advisor/s1/a7.txt'

const spawn = (over: Record<string, unknown> = {}) => ({
  tool_use_id: 't', prompt: 'Is the plan sound?', description: 'consult', subagentType: ADVISOR,
  parentModel: 'claude-opus-5-5', background: true, fork: false, ...over,
})

describe('isAdvisee', () => {
  test('serves Opus and Sonnet loops, not Fable or Haiku', async () => {
    expect(isAdvisee('claude-opus-5-5')).toBe(true)
    expect(isAdvisee('claude-sonnet-5-5[1m]')).toBe(true)
    expect(isAdvisee('claude-fable-5-2')).toBe(false)
    expect(isAdvisee('claude-haiku-5-5')).toBe(false)
  })
})

describe('render', () => {
  test('keeps user words, assistant text and each call with what it returned, results riding their calls', async () => {
    const text = render([
      user('Build the advisor.'),
      assistant('Reading the mods.', [{ tool_use_id: 'u1', tool: 'Read', input: { file_path: 'a.ts' }, text: 'contents', result: {} }]),
      { role: 'user', text: '', toolUses: [], toolResults: [{ tool_use_id: 'u1', text: 'contents', isError: false, result: {} }] } as SessionMessage,
      assistant('', [{ tool_use_id: 'u2', tool: 'Bash', input: { command: 'false' }, text: 'exit 1', isError: true, result: {} }]),
    ])
    expect(text).toBe('## user\nBuild the advisor.\n\n## assistant\nReading the mods.\n→ Read {"file_path":"a.ts"}\n← contents\n\n## assistant\n→ Bash {"command":"false"}\n← (error) exit 1')
  })

  test('drops the harness\'s reminders from user rows, and a row that held nothing else', async () => {
    expect(render([user('<system-reminder>mode on</system-reminder>'), user('Go on.<system-reminder>x</system-reminder>')])).toBe('## user\nGo on.')
  })

  test('clips a long result and leaves a call still in flight without one', async () => {
    const text = render([assistant('', [
      { tool_use_id: 'u1', tool: 'Read', input: {}, text: 'x'.repeat(5000), result: {} },
      { tool_use_id: 'u2', tool: 'Bash', input: { command: 'sleep 9' } },
    ])])
    expect(text.includes('[… 3000 more characters]')).toBe(true)
    expect(text.endsWith('→ Bash {"command":"sleep 9"}')).toBe(true)
  })

  test('cuts the oldest part of a copy past its ceiling', async () => {
    const big = Array.from({ length: 2000 }, (_, i) => user(`${i} ${'y'.repeat(2000)}`))
    const text = render(big)
    expect(text.startsWith('[earlier messages cut]\n')).toBe(true)
    expect(text.length).toBeLessThan(3_600_000)
    expect(text.includes('1999 ')).toBe(true)
  })

  test('bounds the copy in UTF-8 bytes, cutting on a character boundary', async () => {
    // Under the ceiling in UTF-16 units, over it in bytes (three a character);
    // the tails shift where the cut falls, so some land inside a character.
    for (const tail of ['', 'z', 'zz']) {
      const big = [...Array.from({ length: 2000 }, (_, i) => user(`${i} ${'가'.repeat(750)}`)), user(`end${tail}`)]
      const text = render(big)
      expect(text.length).toBeLessThan(3_500_000)
      expect(text.startsWith('[earlier messages cut]\n')).toBe(true)
      expect(new TextEncoder().encode(text).length).toBeLessThan(3_500_001)
      expect(text.includes('\uFFFD')).toBe(false)
      expect(text.endsWith(`1999 ${'가'.repeat(750)}\n\n## user\nend${tail}`)).toBe(true)
    }
  })
})

describe('the advisor spawn', () => {
  test('is matched on the advisor type alone', async () => {
    expect(spawnHook().matcher).toEqual({ subagentType: ADVISOR })
  })

  test('refuses a caller not on Opus or Sonnet, naming its model', async () => {
    const { $ } = engine({ main: [] })
    let called = false
    const answer = await spawnHook().handler($, spawn({ parentModel: 'claude-fable-5-2' }), async () => (called = true))
    expect(called).toBe(false)
    expect(String((answer as { deny: string }).deny).includes('claude-fable-5-2')).toBe(true)
  })

  test('for the main conversation: foreground on Fable, the brief kept, its copy\'s path appended', async () => {
    const { $, written } = engine({ main: [user('Build it.')] })
    let passed: Record<string, unknown> = {}
    await spawnHook().handler($, spawn(), async (e) => ((passed = e), { model: 'claude-fable-5-2', agentId: 'adv' }))
    expect(passed.background).toBe(false)
    expect(passed.model).toBe('fable')
    expect(Object.keys(written)).toEqual([MAIN])
    expect(written[MAIN]).toBe('## user\nBuild it.')
    expect(passed.prompt).toBe(`Is the plan sound?\n\n${recordNote({ advisee: { path: MAIN } })}`)
  })

  test('holds the Fable pin against a caller passing another model', async () => {
    const { $ } = engine({ main: [] })
    let passed: Record<string, unknown> = {}
    await spawnHook().handler($, spawn({ model: 'opus' }), async (e) => ((passed = e), { model: 'claude-fable-5-2', agentId: 'adv' }))
    expect(passed.model).toBe('fable')
  })

  test('for a subagent: its own copy and the main conversation\'s', async () => {
    const { $, written } = engine({ main: [user('Ship the spec.')], a7: [user('Task 3 of the spec.')] })
    let passed: Record<string, unknown> = {}
    await spawnHook().handler($, spawn({ parentAgentId: 'a7' }), async (e) => ((passed = e), { model: 'claude-fable-5-2', agentId: 'adv' }))
    expect(Object.keys(written).sort()).toEqual([A7, MAIN])
    expect(String(passed.prompt).endsWith(recordNote({ advisee: { path: A7 }, main: { path: MAIN } }))).toBe(true)
  })

  test('a subagent\'s transcript that cannot be read leaves the main conversation\'s copy, naming why', async () => {
    const { $, written } = engine({ main: [user('Ship the spec.')] })
    let passed: Record<string, unknown> = {}
    await spawnHook().handler($, spawn({ parentAgentId: 'a7' }), async (e) => ((passed = e), { model: 'claude-fable-5-2', agentId: 'adv' }))
    expect(Object.keys(written)).toEqual([MAIN])
    const note = recordNote({ advisee: { failure: 'no agent a7' }, main: { path: MAIN } })
    expect(String(passed.prompt).endsWith(note)).toBe(true)
    expect(note.includes('no agent a7')).toBe(true)
    expect(note.includes('Judge from the brief')).toBe(false)
  })

  test('a main copy that cannot be written leaves the subagent\'s, naming why', async () => {
    const { $, written } = engine({ main: [user('Ship the spec.')], a7: [user('Task 3 of the spec.')] }, [MAIN])
    let passed: Record<string, unknown> = {}
    await spawnHook().handler($, spawn({ parentAgentId: 'a7' }), async (e) => ((passed = e), { model: 'claude-fable-5-2', agentId: 'adv' }))
    expect(Object.keys(written)).toEqual([A7])
    expect(String(passed.prompt).endsWith(recordNote({ advisee: { path: A7 }, main: { failure: 'EACCES' } }))).toBe(true)
  })

  test('without a copy, still spawns in the foreground and says why there is none', async () => {
    const { $ } = engine({ main: [] }, [MAIN])
    let passed: Record<string, unknown> = {}
    await spawnHook().handler($, spawn(), async (e) => ((passed = e), { model: 'claude-fable-5-2', agentId: 'adv' }))
    const note = recordNote({ advisee: { failure: 'EACCES' } })
    expect(String(passed.prompt).endsWith(note)).toBe(true)
    expect(note.includes('Judge from the brief')).toBe(true)
  })

  test('with no place for the copies, names both missing and still spawns on Fable in the foreground', async () => {
    const { $, written } = engine({ main: [], a7: [] }, [], true)
    let passed: Record<string, unknown> = {}
    await spawnHook().handler($, spawn({ parentAgentId: 'a7' }), async (e) => ((passed = e), { model: 'claude-fable-5-2', agentId: 'adv' }))
    expect(Object.keys(written)).toEqual([])
    expect(passed.background).toBe(false)
    expect(passed.model).toBe('fable')
    expect(String(passed.prompt).endsWith(recordNote({ advisee: { failure: 'no environment' }, main: { failure: 'no environment' } }))).toBe(true)
  })

  test('a follow-up by SendMessage passes untouched', async () => {
    const { $, written } = engine({ main: [] })
    const resumed = spawn({ resume: { agentId: 'adv' }, prompt: 'I disagree on point 2.' })
    let passed: Record<string, unknown> = {}
    await spawnHook().handler($, resumed, async (e) => ((passed = e), { model: 'claude-fable-5-2', agentId: 'adv' }))
    expect(passed).toEqual(resumed)
    expect(Object.keys(written)).toEqual([])
  })
})
