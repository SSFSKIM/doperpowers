import { describe, expect, test } from 'claude-code/testing'
import type { ToolInfo } from 'claude-code'
import { buildCatalog, followUp, resolveCall, toolReply } from '../../hooks/mods/tools'

function tool(name: string, description = `Use ${name}`): ToolInfo {
  return { name, description, mcp: name.startsWith('mcp__') }
}

const message = 'mcp__to-human__message'
const ask = 'mcp__sminos__AskUserQuestion'

describe('Codex host capabilities', () => {
  test('the host list is authoritative; schemas give the model real Claude arguments', () => {
    const fixtures = [
      ['Read', { file_path: '/a', offset: 2 }],
      ['Write', { file_path: '/a', content: '' }],
      ['Edit', { file_path: '/a', old_string: 'x', new_string: 'y', replace_all: true }],
      ['Bash', { command: 'pwd', description: 'Show current directory', timeout: 10 }],
      ['Grep', { pattern: 'x', path: '/a', output_mode: 'content' }],
      ['Glob', { pattern: '**/*.txt' }],
      ['Agent', { description: 'Test agent', prompt: 'p', subagent_type: 'codex:sol' }],
      ['SendMessage', { to: 'worker', message: 'm' }],
      ['Skill', { skill: 'run' }],
    ] as const
    const c = buildCatalog(
      [...fixtures.map(([n]) => tool(n)), tool('EnterWorktree'), tool('ExitWorktree')],
      false,
    )
    expect(c.tools.length).toBe(fixtures.length)
    for (const [name, input] of fixtures) {
      const schema = c.tools.find((t) => t.name === name)!.inputSchema
      expect(schema.type).toBe('object')
      for (const key of Object.keys(input)) expect(Object.keys(schema.properties as object)).toContain(key)
      expect(resolveCall(c, name, input)).toEqual({ name, input })
    }
    for (const name of ['EnterWorktree', 'ExitWorktree', 'Workflow', 'constructor']) {
      expect(resolveCall(c, name, {})).toBe(null)
    }
    for (const invalid of [null, 'pwd', ['pwd']]) expect(resolveCall(c, 'Bash', invalid)).toBe(null)
    expect(resolveCall(buildCatalog([], false), 'Bash', { command: 'pwd' })).toBe(null)
  })

  test('child agents cannot reach session-only tools via the MCP catalog', () => {
    const mainOnly = [
      message,
      'mcp__maws__message',
      ask,
      'AskUserQuestion',
      'mcp__doperpowers__AskUserQuestion',
      'mcp__doperpowers__compact',
    ]
    const tools = [...mainOnly, 'Read'].map((n) => tool(n))
    const c = buildCatalog(tools, true)
    expect(c.hasMessage).toBe(false)
    expect(c.tools.map((t) => t.name)).toEqual(['Read'])
    const main = buildCatalog(tools, false)
    expect(main.hasMessage).toBe(true)
    const input = { text: 'sent only by main', final: true }
    expect(resolveCall(main, 'claude_message', input)).toEqual({ name: message, input })
    for (const t of main.tools) {
      if (t.name !== 'Read') expect(resolveCall(c, t.name, input)).toBe(null)
    }
  })

  test('only main launches Workflow (including a relay receipt); children request runs through its MCP relay', () => {
    const relay = 'mcp__doperpowers__workflow'
    const tools = [tool('Workflow'), tool(relay)]
    const main = buildCatalog(tools, false)
    expect(main.tools.map((t) => t.name)).toEqual(['Workflow'])
    const schema = main.tools[0]!.inputSchema
    expect(Object.keys(schema.properties as object)).toContain('description')
    expect(schema.required).toEqual([])
    const request = { description: 'relay:abc-7' }
    expect(resolveCall(main, 'Workflow', request)).toEqual({ name: 'Workflow', input: request })

    const child = buildCatalog(tools, true)
    expect(child.tools.length).toBe(1)
    expect(resolveCall(child, 'Workflow', request)).toBe(null)
    const input = { name: 'doperpowers:code-review', args: { repo: '/work' } }
    expect(resolveCall(child, child.tools[0]!.name, input)).toEqual({ name: relay, input })
    expect(child.tools[0]!.inputSchema).toEqual(schema)
    expect(buildCatalog([tool('Workflow')], true).tools).toEqual([])
    expect(buildCatalog([tool(relay)], false).tools).toEqual([])
  })

  test('the question sheet and the ordinary ask dialog use different payloads', () => {
    for (const [description, field] of [
      ['Put questions on a question sheet.', 'ask'],
      ['Ask via dialog', 'questions'],
    ] as const) {
      const c = buildCatalog([tool('AskUserQuestion'), tool(ask, description)], false)
      expect(c.tools.length).toBe(1)
      expect(Object.keys(c.tools[0]!.inputSchema.properties as object)).toContain(field)
      const input = { [field]: [{ question: 'Yes?' }] }
      expect(resolveCall(c, c.tools[0]!.name, input)).toEqual({ name: ask, input })
    }
  })

  test('schema-less MCP tools retain their identity and user arguments through deferred aliases', () => {
    const prefix = 'mcp__example__' + 'long'.repeat(19)
    const tools = [prefix + 'a', prefix + 'b', 'mcp__foo.bar__baz', 'mcp__foo_bar__baz'].map((n) =>
      tool(n, 'lookup\nRequired: sample'),
    )
    const c = buildCatalog(tools, false)
    expect(new Set(c.tools.map((t) => t.name)).size).toBe(tools.length)
    for (const { name } of tools) {
      const t = c.tools.find((t) => t.description.includes(name))!
      expect(t.deferLoading).toBe(true)
      expect(t.description).toContain('lookup\nRequired: sample')
      expect(/^[A-Za-z0-9_-]{1,64}$/.test(t.name)).toBe(true)
      expect(t.name.startsWith('mcp__')).toBe(false)
      const input = { sample: { n: 1 }, tool: 'Bash' }
      expect(resolveCall(c, t.name, { arguments_json: JSON.stringify(input) })).toEqual({ name, input })
      for (const arguments_json of ['bad JSON', '[]', 'null']) {
        expect(resolveCall(c, t.name, { arguments_json })).toBe(null)
      }
    }
  })

  test('a sanitized MCP name cannot silently become a different tool on resume', () => {
    const before = buildCatalog([tool('mcp__foo.bar__tool')], false)
    const after = buildCatalog([tool('mcp__foo_bar__tool')], false)
    expect(resolveCall(after, before.tools[0]!.name, { arguments_json: '{}' })).toBe(null)
  })

  test('explicit tool schemas need no fallback envelope', () => {
    const name = 'mcp__orchard__find'
    const inputSchema = { type: 'object', properties: { tag: { type: 'string' } }, required: ['tag'] }
    const c = buildCatalog([{ ...tool(name), inputSchema }], false)
    expect(c.tools[0]!.inputSchema).toEqual(inputSchema)
    expect(resolveCall(c, c.tools[0]!.name, { tag: 'berry' })).toEqual({ name, input: { tag: 'berry' } })
  })
})

const use = (id: string) => ({
  role: 'assistant' as const,
  content: [{ type: 'tool_use', id, name: 'Read', input: { file_path: '/a' } }],
})
const result = (id: string, content: unknown, error = false) => ({
  type: 'tool_result',
  tool_use_id: id,
  content,
  is_error: error,
})
const text = (text: string) => ({ type: 'text', text })

describe('Codex dynamic tool responses', () => {
  test('a missing reply is not filled by an earlier turn or a sibling call', () => {
    const history = [use('x'), { role: 'user' as const, content: [result('x', 'stale')] }]
    expect(toolReply([...history, use('x')], 'x')).toBe(null)
    expect(
      toolReply(
        [...history, use('toolu_codex_y'), { role: 'user', content: [result('toolu_codex_y', 'other')] }],
        'x',
      ),
    ).toBe(null)
    expect(
      toolReply(
        [use('x'), { role: 'user', content: [result('y', 'other'), result('x', 'denied', true)] }],
        'x',
      ),
    ).toEqual({
      success: false,
      contentItems: [{ type: 'inputText', text: 'denied' }],
    })
  })

  test('a host media step cannot replace the outstanding callback or swallow its subsequent feedback', () => {
    const image = { type: 'image', source: { type: 'base64', media_type: 'image/png', data: 'QUJD' } }
    const mediaId = 'toolu_sminos_02c3'
    const rows = [
      use('original'),
      { role: 'user' as const, content: [result('original', 'denied', true), text('also see attachment')] },
      use(mediaId),
      { role: 'user' as const, content: [result('bogus', 'no'), result(mediaId, [image]), text('notice')] },
    ]
    expect(toolReply(rows, 'original')).toEqual({
      success: false,
      contentItems: [
        { type: 'inputText', text: 'denied' },
        { type: 'inputText', text: 'also see attachment' },
        { type: 'inputImage', imageUrl: 'data:image/png;base64,QUJD' },
        { type: 'inputText', text: 'notice' },
      ],
    })
    expect(toolReply(rows.slice(1), 'original')).toBe(null)
    expect(
      toolReply(
        [use('original'), use(mediaId), { role: 'user', content: [result('original', 'stale')] }],
        'original',
      ),
    ).toBe(null)
  })

  test('post-final continuation receives the queued request and media but not sent or standing announcements', () => {
    const image = { type: 'image', source: { type: 'base64', media_type: 'image/png', data: 'QUJD' } }
    const reminder = (value: string) => text(`<system-reminder>\n${value}\n</system-reminder>`)
    const call = {
      role: 'assistant' as const,
      content: [{ type: 'tool_use', name: message, id: 'final', input: { text: 'done', final: true } }],
    }
    const mediaId = 'toolu_sminos_2'
    const notices = [
      reminder(
        'doperpowers:to-human output style is active. Remember to follow the specific guidelines for this style.',
      ),
      reminder('<total_tokens>150000 tokens left</total_tokens>'),
      reminder('The following tools just became available and are ready to use:\nfoo'),
      reminder('The following deferred tools are now available via ToolSearch:\nfoo'),
      reminder('The following skills are available for use with the Skill tool:\n- run'),
    ]
    const alone = [call, { role: 'user' as const, content: [result('final', 'sent'), ...notices] }]
    expect(followUp(alone, 'final')).toEqual([])
    // Claude also appends hook context and standing attachments to the
    // tool result string itself, separated by a blank line.
    const hook = reminder('tool.call hook additional context: New answer')
    const style = reminder(
      '<artifact-content-authored-by-others/>\ndoperpowers:to-human output style is active.',
    )
    const merged = `sent\n\n${hook.text}\n\n${style.text}\n\n${notices[1]!.text}`
    expect(followUp([call, { role: 'user', content: [result('final', merged)] }], 'final')).toEqual([hook])
    const rows = [
      call,
      {
        role: 'user' as const,
        content: [
          result('final', [text('sent'), text('answer arrived')]),
          ...notices,
          reminder('A question was answered: yes.'),
          text('Wait, revise that'),
          image,
        ],
      },
      use(mediaId),
      {
        role: 'user' as const,
        content: [result(mediaId, [text('attached:'), image]), result('stale', 'no')],
      },
    ]
    expect(followUp(rows, 'final')).toEqual([
      text('answer arrived'),
      reminder('A question was answered: yes.'),
      text('Wait, revise that'),
      image,
      text('attached:'),
      image,
    ])
    expect(followUp(rows, 'unrelated')).toEqual([])
  })

  test('a final delivery receipt is still paired after to-human adds its synthetic end-turn text', () => {
    const rows = [
      {
        role: 'assistant' as const,
        content: [{ type: 'tool_use', name: message, id: 'final', input: { text: 'ok', final: true } }],
      },
      { role: 'user' as const, content: [result('final', 'sent')] },
      { role: 'assistant' as const, content: [text('Message sent to the human.')] },
    ]
    expect(toolReply(rows, 'final')).toEqual({
      success: true,
      contentItems: [{ type: 'inputText', text: 'sent' }],
    })
  })

  test('oversized host media cannot strand a pending call at the mod pipe limit', () => {
    const image = {
      type: 'image',
      source: { type: 'base64', media_type: 'image/png', data: 'A'.repeat(4 * 1024 * 1024) },
    }
    const reply = toolReply(
      [use('id'), { role: 'user', content: [result('id', [image]), text('additional feedback')] }],
      'id',
    )!
    expect(JSON.stringify(reply).length < 4 * 1024 * 1024).toBe(true)
    expect(JSON.stringify(reply)).toContain('omitted')
    expect(reply.contentItems.at(-1)).toEqual({ type: 'inputText', text: 'additional feedback' })
  })

  test('images and skill, nested-instruction and hook feedback survive the return to Codex', () => {
    const image = { type: 'image', source: { type: 'base64', media_type: 'image/png', data: 'QUJD' } }
    const rows = [
      use('id'),
      {
        role: 'user' as const,
        content: [
          result('id', [text('screenshot'), image]),
          text('<system-reminder>nested rules</system-reminder>'),
        ],
      },
      { role: 'user' as const, content: [text('skill instructions')] },
    ]
    expect(toolReply(rows, 'id')).toEqual({
      success: true,
      contentItems: [
        { type: 'inputText', text: 'screenshot' },
        { type: 'inputImage', imageUrl: 'data:image/png;base64,QUJD' },
        { type: 'inputText', text: '<system-reminder>nested rules</system-reminder>' },
        { type: 'inputText', text: 'skill instructions' },
      ],
    })
  })
})
