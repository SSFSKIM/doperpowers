import { describe, expect, test, tier } from 'claude-code/testing'
import type { EngineInterface, On, ToolInfo } from 'claude-code'

import { LIST_DESCRIPTION, LIST_SCHEMA, LIST_TOOL, listResult, registerList, TOOLS_MARK, withListing } from '../../hooks/mods/list'

tier('user')

const SESSION = '1a000001-0000-4000-8000-000000000001'
type Handler = (...args: unknown[]) => Promise<unknown> | unknown

const tool = (name: string): ToolInfo => ({ name, description: name, mcp: false })

/** The listing's hooks as registered, over an engine of plain records. */
function harness(options: { session?: string; answer?: { exitCode: number; stdout: string; stderr?: string } } = {}) {
  const runs: { argv: string[]; stdin?: string; env?: Record<string, string> }[] = []
  const $ = {
    plugin: { root: '/plugin' },
    session: { id: async () => options.session ?? SESSION },
    process: {
      run: async (argv: string[], init: { stdin?: string; env?: Record<string, string> } = {}) => {
        runs.push({ argv, stdin: init.stdin, env: init.env })
        const a = options.answer ?? { exitCode: 0, stdout: '  @rover [1a2b3c4d]  seat  idle  on mac\n' }
        return { exitCode: a.exitCode, stdout: a.stdout, stderr: a.stderr ?? '', isStdoutTruncated: false, isStderrTruncated: false }
      },
    },
  }
  const hooks: Record<string, { handler: Handler; caught?: Handler }> = {}
  const on = ((event: string, matcher: unknown, handler?: Handler) => {
    const entry: { handler: Handler; caught?: Handler } = { handler: (handler ?? matcher) as Handler }
    hooks[event] = entry
    return { catch: (c: Handler) => (entry.caught = c) }
  }) as unknown as On
  registerList(on)
  return { runs, hooks, engine: $ as unknown as EngineInterface }
}

describe('the pool', () => {
  test('ListAgents out and the listing tool in, once, in the same answer', async () => {
    const h = harness()
    const answered = (await h.hooks['tool.list']!.handler(h.engine, {}, async () => ({ value: [tool('Bash'), tool('ListAgents'), tool(LIST_TOOL)] }))) as { value: ToolInfo[] }
    expect(answered.value.map((t) => t.name)).toEqual(['Bash', LIST_TOOL])
    const entry = answered.value[1]!
    expect(entry).toMatchObject({ mcp: false, isReadOnly: true, isDeferred: true })
    expect(entry.searchHint).toContain('list agents')
    expect(entry.searchHint).toContain('sessions')
  })

  test('an answer with no list stands as it is', async () => {
    const h = harness()
    const none = { deny: 'no' }
    expect(await h.hooks['tool.list']!.handler(h.engine, {}, async () => none)).toBe(none)
  })

  test('withListing keeps every other tool', () => {
    expect(withListing([tool('Read'), tool('Agent')]).map((t) => t.name)).toEqual(['Read', 'Agent', LIST_TOOL])
  })
})

describe('a call', () => {
  test("the call's own input to sminos listing on stdin, as this session; its words the result", async () => {
    const h = harness()
    const r = await h.hooks['tool.run']!.handler(h.engine, { tool: LIST_TOOL, tool_use_id: 'toolu_1', agentId: 'a1', org: true, words: ['parser'] }, async () => ({}))
    expect(r).toEqual({ result: '  @rover [1a2b3c4d]  seat  idle  on mac' })
    expect(h.runs).toEqual([{ argv: ['/plugin/skills/sminos/scripts/sminos', 'listing', '-'], stdin: JSON.stringify({ org: true, words: ['parser'] }), env: { CLAUDE_CODE_SESSION_ID: SESSION } }])
  })

  test("the CLI's refusal is the call's", async () => {
    const h = harness({ answer: { exitCode: 2, stdout: '', stderr: 'sminos listing: one view a call: question and who name different ones' } })
    const r = (await h.hooks['tool.run']!.handler(h.engine, { tool: LIST_TOOL, question: 'q', who: '@x' }, async () => ({}))) as { deny: string }
    expect(r.deny).toContain('one view a call')
  })

  test('a session with no id lists nothing', async () => {
    const h = harness({ session: 'not-a-uuid' })
    const r = (await h.hooks['tool.run']!.handler(h.engine, { tool: LIST_TOOL }, async () => ({}))) as { deny: string }
    expect(r.deny).toContain('no id')
    expect(h.runs).toEqual([])
  })

  test('a hook that fails refuses the call with why', async () => {
    const h = harness()
    const r = (await h.hooks['tool.run']!.caught!(h.engine, { tool: LIST_TOOL }, { error: { kind: 'timeout' } })) as { deny: string }
    expect(r.deny).toContain('ran out of time')
  })

  test('listResult: an empty success says so; a refusal with no words names its exit', () => {
    expect(listResult({ exitCode: 0, stdout: '', stderr: '' })).toEqual({ result: '(nothing listed)' })
    expect(listResult({ exitCode: 4, stdout: '', stderr: '' })).toEqual({ deny: 'sminos listing exited 4' })
  })
})

describe("the guide's mark", () => {
  test('the SessionStart payload the shell hooks read gains the mark, all else as it was', async () => {
    const h = harness()
    const seen: unknown[] = []
    const payload = { session_id: SESSION, hook_event_name: 'SessionStart', source: 'startup', cwd: '/w' }
    const r = await h.hooks['classic.SessionStart']!.handler(h.engine, payload, async (e: unknown) => (seen.push(e), { additionalContext: ['x'] }))
    expect(seen).toEqual([{ ...payload, [TOOLS_MARK]: true }])
    expect(r).toEqual({ additionalContext: ['x'] })
    expect(TOOLS_MARK).toBe('sminos_tools')
  })
})

describe('what the model reads', () => {
  test("the schema's keys are the CLI's (sminos_listing.INPUT_KEYS) and the description names each view", () => {
    expect(Object.keys(LIST_SCHEMA.properties).sort()).toEqual(
      ['all', 'channels', 'depth', 'done', 'here', 'machines', 'org', 'projects', 'question', 'states', 'subagents_of', 'view', 'who', 'words'],
    )
    for (const words of ['in place of ListAgents', "SendMessage's `to`", 'question', 'who', 'view "subagents"', 'view "machines"', 'sminos:thread', 'small-model call', 'ends with its @ address (the last column)', 'never compose one', 'A row with no address says why']) {
      expect(LIST_DESCRIPTION).toContain(words)
    }
  })
})
