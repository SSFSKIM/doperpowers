import type { EngineInterface, On } from 'claude-code'
import { describe, expect, test, tier } from 'claude-code/testing'

import { SETTLE_MS, compactedLine, registerCompacted, shortOutput } from '../../hooks/mods/compacted'

tier('user')

const dim = (line: string) => `\u001b[2m${line}\u001b[22m`
const stdout = (...lines: string[]) => `<local-command-stdout>${lines.map(dim).join('\n')}</local-command-stdout>`
/** What `/compact` prints on 2.1.358 with this repository's hooks, shortened. */
const PRINTED = [
  'Compacted (ctrl+o to see full summary)',
  'PreCompact [cat "${CLAUDE_PLUGIN_ROOT}/hooks/compact-instructions.md"] completed successfully: These instructions override the summary template above where they differ:',
  '',
  '- Point to what lives in the repo',
  'PostCompact ["${CLAUDE_PLUGIN_ROOT}/hooks/smns-derive.sh"] completed successfully',
]
const SIZES = { tokensBefore: 438_700, tokensAfter: 37_960 }

describe("what /compact printed, as the report keeps it", () => {
  test('one line with both sizes, no hook that succeeded', async () => {
    expect(shortOutput(stdout(...PRINTED), SIZES)).toBe(stdout('Compacted: 439k → 38k'))
    expect(shortOutput(stdout(PRINTED[0]!), {})).toBe(stdout('Compacted'))
    expect(compactedLine({ tokensBefore: 1200, tokensAfter: 640 })).toBe('Compacted: 1k → 640')
  })

  test('a hook that did not succeed keeps its whole report', async () => {
    const failed = ['PreCompact [check.sh] failed: no space left', 'on the disk']
    expect(shortOutput(stdout(...PRINTED.slice(0, 4), ...failed, PRINTED[4]!), SIZES)).toBe(stdout('Compacted: 439k → 38k', ...failed))
  })

  test("another row's text is not one", async () => {
    for (const text of ['Compacted', stdout('Not enough messages to compact.'), stdout('Total cost: $1'), 'This session is being continued from a previous conversation']) {
      expect(shortOutput(text, SIZES)).toBeUndefined()
    }
  })
})

/**
 * The mod's hooks over a conversation the test keeps itself: `append` files a
 * row as the engine does, once the hooks have passed it on, and what the mod
 * appends goes in the same list.
 */
function conversation({ isOn = true, maws }: { isOn?: boolean; maws?: string } = {}) {
  type Hook = { event: string; matcher: { door?: string | RegExp; trigger?: RegExp; source?: RegExp }; run: (engine: EngineInterface, e: object, next: (e: object) => Promise<unknown>) => Promise<unknown> }
  const hooks: Hook[] = []
  registerCompacted(((event: string, matcher: Hook['matcher'], run: Hook['run']) => void hooks.push({ event, matcher, run })) as unknown as On, () => isOn)
  const rows: string[] = []
  const waits: { ms: number; run: () => Promise<void> }[] = []
  const engine = {
    env: { get: async () => maws },
    clock: { after: (ms: number, run: () => Promise<void>) => void waits.push({ ms, run }) },
    session: { append: async ({ message }: { message: { name: string; content: { text: string }[] } }) => (rows.push(`${message.name}: ${message.content[0]!.text}`), { uuid: 'u', message }) },
    ui: { log: () => {} },
  } as unknown as EngineInterface
  const fits = (matcher: string | RegExp | undefined, value: string) => (typeof matcher === 'string' ? matcher === value : matcher?.test(value) === true)
  const append = async (door: string, text: string, over: { name?: string; agentId?: string } = {}) => {
    const { name, agentId } = over
    const e = { door, ...(agentId !== undefined && { agentId }), message: { type: 'user', ...(name !== undefined && { name }), content: [{ type: 'text', text }] } }
    const chain = hooks.filter((h) => h.event === 'session.append' && fits(h.matcher.door, door))
    const run = (i: number, at: object): Promise<unknown> =>
      i < chain.length ? chain[i]!.run(engine, at, (n) => run(i + 1, n)) : (rows.push(`${name ?? door}: ${(at as typeof e).message.content[0]!.text}`), Promise.resolve(at))
    await run(0, e)
  }
  const compact = async (trigger: string, result: object = { messages: [], ...SIZES }, agentId?: string) => {
    for (const hook of hooks.filter((h) => h.event === 'session.compact' && fits(h.matcher.trigger, trigger))) {
      await hook.run(engine, { trigger, ...(agentId !== undefined && { agentId }) }, async () => result)
    }
    await append('compaction', 'Conversation compacted', { name: 'compact_boundary', ...(agentId !== undefined && { agentId }) })
    await append('compaction', 'summary', agentId === undefined ? {} : { agentId })
  }
  const begin = async (source: string) => {
    for (const hook of hooks.filter((h) => h.event === 'classic.SessionStart' && fits(h.matcher.source, source))) await hook.run(engine, { source }, async () => ({}))
  }
  return { rows, waits, append, compact, begin }
}

const INSTALLED = ['compact_boundary: Conversation compacted', 'compaction: summary']
const LINE = 'to-human.compacted: ∷ Compacted: 439k → 38k'

describe("a compaction's one line in the conversation", () => {
  test("a typed /compact's own row says it, and no other is added", async () => {
    const c = conversation()
    await c.compact('manual')
    await c.append('command', '<command-name>/compact</command-name>')
    await c.append('compaction', stdout(...PRINTED))
    await c.append('prompt', 'go on')
    expect(c.rows).toEqual([...INSTALLED, 'command: <command-name>/compact</command-name>', `compaction: ${stdout('Compacted: 439k → 38k')}`, 'prompt: go on'])
    expect(c.waits).toEqual([])
  })

  test("the harness's or a tool's goes in ahead of the next row of the conversation, past the compaction's own, once", async () => {
    for (const trigger of ['auto', 'plugin']) {
      const c = conversation()
      await c.compact(trigger)
      await c.append('attachment', 'nested rules')
      await c.append('note', 'a plugin note')
      await c.append('prompt', 'resume')
      await c.append('response', 'on it')
      expect(c.rows).toEqual([...INSTALLED, 'attachment: nested rules', 'note: a plugin note', LINE, 'prompt: resume', 'response: on it'])
      await c.waits[0]!.run()
      expect(c.rows.filter((r) => r === LINE)).toHaveLength(1)
    }
  })

  test('with no row after it, the line is added on its own', async () => {
    const c = conversation()
    await c.compact('plugin')
    expect(c.rows).toEqual(INSTALLED)
    expect(c.waits.map((w) => w.ms)).toEqual([SETTLE_MS])
    await c.waits[0]!.run()
    expect(c.rows).toEqual([...INSTALLED, LINE])
  })

  test("a line still waiting is dropped when another conversation takes this one's place, and kept over the compaction's own start", async () => {
    for (const [source, said] of [['clear', false], ['resume', false], ['fork', false], ['compact', true]] as const) {
      const c = conversation()
      await c.compact('plugin')
      await c.begin(source)
      await c.append('prompt', 'next')
      await c.waits[0]!.run()
      expect(c.rows.includes(LINE)).toBe(said)
    }
  })

  test("nothing is said for a subagent's, a skipped or a precomputed one, before the view is on, or under a MAWS", async () => {
    const quiet = async (c: ReturnType<typeof conversation>, trigger = 'plugin', result?: object, agentId?: string) => {
      await c.compact(trigger, result, agentId)
      await c.append('compaction', stdout(...PRINTED))
      await c.append('prompt', 'next')
      expect(c.rows.slice(-2)).toEqual([`compaction: ${stdout(...PRINTED)}`, 'prompt: next'])
      expect(c.waits).toEqual([])
    }
    await quiet(conversation(), 'plugin', undefined, 'a1')
    await quiet(conversation(), 'plugin', { skip: 'a hook blocked it' })
    await quiet(conversation(), 'precompute')
    for (const trigger of ['manual', 'plugin']) {
      await quiet(conversation({ isOn: false }), trigger)
      await quiet(conversation({ maws: '9' }), trigger)
    }
  })
})
