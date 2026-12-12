import type { ToolInfo } from 'claude-code'
import type { Message as ApiMessage } from './context'

type ObjectValue = Record<string, unknown>
export type Catalog = {
  tools: {
    type: 'function'
    name: string
    description: string
    inputSchema: ObjectValue
    deferLoading?: boolean
  }[]
  hasMessage: boolean
  routes: Map<string, { name: string; wrapped: boolean }>
}

// $.tool.list() supplies descriptions but not the session's input schemas.
// Mirror the host vocabulary here; Claude still validates each actual call.
const str = { type: 'string' }
const num = { type: 'integer' }
const bool = { type: 'boolean' }
const array = (items: ObjectValue) => ({ type: 'array', items })
const choice = (...values: string[]) => ({ type: 'string', enum: values })
const object = (properties: ObjectValue = {}, ...required: string[]) => ({
  type: 'object',
  properties,
  required,
})
const path = { ...str, description: 'Absolute path' }
const dialog = object(
  {
    questions: array(
      object(
        {
          question: str,
          header: str,
          multiSelect: bool,
          options: array(object({ label: str, description: str, preview: str }, 'label', 'description')),
        },
        'question',
        'header',
        'multiSelect',
        'options',
      ),
    ),
    async: bool,
  },
  'questions',
)
const sheet = object({
  ask: array(
    object(
      {
        id: str,
        question: str,
        header: str,
        multiSelect: bool,
        context: str,
        options: array(
          object(
            {
              label: str,
              description: str,
              preview: str,
              previewFormat: choice('markdown', 'html'),
              recommended: bool,
            },
            'label',
          ),
        ),
        references: array(object({ path: str, lines: array(num) }, 'path')),
      },
      'question',
    ),
  ),
  withdraw: array(str),
})
const message = 'mcp__to-human__message'
const ask = 'mcp__sminos__AskUserQuestion'
// Workflow runs only on main. The child-only relay accepts Workflow's real
// arguments and asks main to start it with just {description: 'relay:<id>'}.
const relay = 'mcp__doperpowers__workflow'
const workflow = object({
  name: str,
  description: str,
  title: str,
  script: str,
  scriptPath: str,
  args: {},
  resumeFromRunId: str,
})
const mainOnly = new Set([
  'Workflow',
  message,
  ask,
  'mcp__maws__message',
  'mcp__doperpowers__compact',
  'mcp__doperpowers__AskUserQuestion',
  'AskUserQuestion',
])
const schemas: Record<string, ObjectValue> = {
  Bash: object(
    {
      command: str,
      description: str,
      timeout: num,
      run_in_background: bool,
      dangerouslyDisableSandbox: bool,
    },
    'command',
  ),
  Read: object({ file_path: path, offset: num, limit: num, pages: str, allow_large: bool }, 'file_path'),
  Write: object({ file_path: path, content: str }, 'file_path', 'content'),
  Edit: object(
    { file_path: path, old_string: str, new_string: str, replace_all: bool },
    'file_path',
    'old_string',
    'new_string',
  ),
  NotebookEdit: object(
    {
      notebook_path: path,
      cell_id: str,
      new_source: str,
      cell_type: choice('code', 'markdown'),
      edit_mode: choice('replace', 'insert', 'delete'),
    },
    'notebook_path',
    'new_source',
  ),
  Grep: object(
    {
      pattern: str,
      path: str,
      glob: str,
      type: str,
      output_mode: choice('content', 'files_with_matches', 'count'),
      '-A': num,
      '-B': num,
      '-C': num,
      '-n': bool,
      '-i': bool,
      context: num,
      head_limit: num,
      offset: num,
      multiline: bool,
    },
    'pattern',
  ),
  Glob: object({ pattern: str, path: str }, 'pattern'),
  Agent: object(
    {
      description: str,
      prompt: str,
      name: str,
      subagent_type: str,
      isolation: choice('worktree', 'remote'),
      model: choice('sonnet', 'opus', 'haiku', 'fable'),
      effort: choice('low', 'medium', 'high', 'xhigh', 'max'),
    },
    'description',
    'prompt',
  ),
  SendMessage: object({ to: str, message: str, summary: str, notify_when_idle: bool }, 'to', 'message'),
  ListAgents: object({ cursor: str }),
  Skill: object({ skill: str, args: str }, 'skill'),
  TaskStop: object({ task_id: str }, 'task_id'),
  Workflow: workflow,
  [relay]: workflow,
  Monitor: object(
    {
      description: str,
      timeout_ms: num,
      command: str,
      ws: object({ url: str, protocols: array(str) }, 'url'),
    },
    'description',
    'timeout_ms',
  ),
  CronCreate: object({ cron: str, prompt: str, recurring: bool, durable: bool }, 'cron', 'prompt'),
  CronDelete: object({ id: str }, 'id'),
  CronList: object(),
  WebFetch: object({ url: str, prompt: str, offset: num }, 'url', 'prompt'),
  WebSearch: object({ query: str, allowed_domains: array(str), blocked_domains: array(str) }, 'query'),
  ListMcpResourcesTool: object({ server: str }),
  ReadMcpResourceTool: object({ server: str, uri: str }, 'server', 'uri'),
  AskUserQuestion: dialog,
  [ask]: dialog,
  [message]: object(
    { text: str, final: { ...bool, description: 'True for the last message; ends your turn.' } },
    'text',
  ),
  mcp__web__fetch: object({ url: str, prompt: str, refresh: bool }, 'url'),
  mcp__doperpowers__compact: object({ instructions: str, resume: str }),
  mcp__doperpowers__end_run: object(),
}

// Keep client functions distinct from Codex's mcp__ namespace and retain
// the host name in the description for deferred search even when
// its alias needs shortening for the 64-character function-name limit.
function alias(name: string, routes: Catalog['routes']): string {
  if (name === message) return 'claude_message'
  if (name === ask) return 'claude_ask_user'
  if (!name.startsWith('mcp__')) return name
  const direct = 'claude_' + name
  if (/^[a-zA-Z0-9_-]{1,64}$/.test(direct)) return direct
  const base = 'claude_alias_' + name.replace(/[^a-zA-Z0-9_-]/g, '_')
  let hash = 2166136261
  for (let i = 0; i < name.length; i++) hash = Math.imul(hash ^ name.charCodeAt(i), 16777619)
  let candidate: string
  do {
    candidate = `${base.slice(0, 55)}_${(hash++ >>> 0).toString(16)}`
  } while (routes.has(candidate))
  return candidate
}

// An explicit JSON argument works even in clients that flatten an object
// schema with unspecified properties to an empty parameter list.
const wrappedSchema = object(
  { arguments_json: { ...str, description: 'JSON object of tool arguments, e.g. "{}" for no arguments.' } },
  'arguments_json',
)

export function buildCatalog(tools: readonly ToolInfo[], child: boolean): Catalog {
  const catalog: Catalog = { tools: [], hasMessage: false, routes: new Map() }
  const byName = new Map(tools.map((t) => [t.name, t]))
  for (const name of [...byName.keys()].sort()) {
    if (child ? mainOnly.has(name) : name === relay) continue
    if (name === 'AskUserQuestion' && byName.has(ask)) continue
    const mcp = name.startsWith('mcp__')
    if (!mcp && !Object.hasOwn(schemas, name)) continue
    const info = byName.get(name)!
    const schema =
      info.inputSchema ?? (name === ask && /question sheet/i.test(info.description) ? sheet : schemas[name])
    const exposed = alias(name, catalog.routes)
    const prefix = mcp ? `Claude tool ${name}. ` : ''
    catalog.tools.push({
      type: 'function',
      name: exposed,
      description: prefix + (info.description || name).slice(0, 4096),
      inputSchema: schema ?? wrappedSchema,
      deferLoading: mcp && name !== message && name !== ask,
    })
    catalog.routes.set(exposed, { name, wrapped: !schema })
    if (name === message) catalog.hasMessage = true
  }
  return catalog
}

function isObject(value: unknown): value is ObjectValue {
  return !!value && typeof value === 'object' && !Array.isArray(value)
}

export function resolveCall(
  catalog: Catalog,
  name: string,
  input: unknown,
): { name: string; input: ObjectValue } | null {
  const route = catalog.routes.get(name)
  if (!route || !isObject(input)) return null
  if (route.wrapped) {
    if (typeof input.arguments_json !== 'string') return null
    try {
      input = JSON.parse(input.arguments_json)
    } catch {
      return null
    }
    if (!isObject(input)) return null
  }
  return { name: route.name, input }
}

type Item = { type: 'inputText'; text: string } | { type: 'inputImage'; imageUrl: string }
const textItem = (text: string): Item => ({ type: 'inputText', text })

function asItem(block: ObjectValue): Item {
  if (block.type === 'text' && typeof block.text === 'string') return textItem(block.text)
  const src = block.source
  if (
    block.type === 'image' &&
    isObject(src) &&
    src.type === 'base64' &&
    typeof src.data === 'string' &&
    typeof src.media_type === 'string'
  ) {
    return { type: 'inputImage', imageUrl: `data:${src.media_type};base64,${src.data}` }
  }
  if (block.type === 'tool_reference') return textItem(`Claude tool: ${block.tool_name}`)
  return textItem(`[Unsupported Claude result block: ${block.type}]`)
}

// $.process.send has a 4 MiB limit including the JSON envelope. An image
// cannot be partially forwarded. Keep room for feedback after a large item.
function bounded(items: Item[]): Item[] {
  const encoder = new TextEncoder()
  let left = 3_900_000
  const result: Item[] = []
  for (const item of items) {
    if (left < 1024) {
      result.push(textItem('[Remaining output omitted: Claude IPC size limit]'))
      break
    }
    const size = encoder.encode(JSON.stringify(item)).length + 1
    if (size > left) {
      result.push(
        textItem(`[Oversized ${item.type} omitted: Claude IPC size limit; request a smaller result]`),
      )
      left -= 256
    } else {
      result.push(item)
      left -= size
    }
  }
  return result
}

type Block = ApiMessage['content'][number]

function contents(result: Block): Block[] {
  const data = result.content
  if (typeof data === 'string') return data ? [{ type: 'text', text: data }] : []
  return Array.isArray(data) ? data.filter((b): b is Block => isObject(b) && typeof b.type === 'string') : []
}

// A step above ours can consume a request to perform its own tool call
// (e.g. sminos' attachment Read). Pair the original explicitly. An intervening
// Read contributes its media but never settles the pending request.
function exchange(messages: readonly ApiMessage[], id: string) {
  const start = messages.findLastIndex(
    (m) => m.role === 'assistant' && m.content.some((b) => b.type === 'tool_use' && b.id === id),
  )
  if (start < 0) return null
  let result: Block | undefined
  const extra: Block[] = []
  const reads = new Set<string>()
  for (const row of messages.slice(start + 1)) {
    if (row.role === 'assistant') {
      if (!result) return null
      reads.clear()
      for (const call of row.content) {
        if (call.type !== 'tool_use' || typeof call.id !== 'string') continue
        if (call.id.startsWith('toolu_codex_')) return null
        if (call.name === 'Read') reads.add(call.id)
      }
      // Includes to-human's synthetic end-turn acknowledgement.
      if (!reads.size) break
      continue
    }
    for (const block of row.content) {
      if (block.type === 'tool_result') {
        if (block.tool_use_id === id) result ??= block
        else if (typeof block.tool_use_id === 'string' && reads.delete(block.tool_use_id))
          extra.push(...contents(block))
      } else if (block.type === 'text' || block.type === 'image' || block.type === 'document') {
        extra.push(block)
      }
    }
  }
  return result && { result, extra }
}

// In the API transcript attachment names are gone. Match only the standalone
// announcements to-human ignores (STANDING_ATTACHMENTS), never an arbitrary
// system reminder: a question answer or a queued command needs the next turn.
function standing(block: Block): boolean {
  if (block.type !== 'text' || typeof block.text !== 'string') return false
  const value = block.text.trim()
  const wrapper = /^<system-reminder>([\s\S]*)<\/system-reminder>$/.exec(value)
  const content = (wrapper?.[1] ?? value).trim().replace(/^<artifact-content-authored-by-others\/>\s*/, '')
  if (content.includes('</system-reminder>')) return false
  return (
    !content ||
    /^<total_tokens>[^<]*<\/total_tokens>$/.test(content) ||
    /^doperpowers:to-human output style is active\./.test(content) ||
    /^The following (?:deferred tools are (?:now )?available via ToolSearch\b|tools just became available and are ready to use:|skills are available for use with the Skill tool:)/.test(
      content,
    )
  )
}

/** Input newly arrived beside a successful final delivery. Media receipts are
 * unwrapped so the next turn can read their original image blocks. */
export function followUp(messages: readonly ApiMessage[], hostId: string): Block[] {
  const pair = exchange(messages, hostId)
  if (!pair || pair.result.is_error === true) return []
  const feedback = contents(pair.result)
  const first = feedback[0]
  if (first?.type === 'text' && typeof first.text === 'string') {
    const [receipt, ...attached] = first.text.split(/\n\n(?=<system-reminder>)/)
    if (receipt === 'sent') feedback.splice(0, 1, ...attached.map((text) => ({ type: 'text', text })))
  }
  return [...feedback, ...pair.extra].filter((b) => !standing(b))
}

export function toolReply(
  messages: readonly ApiMessage[],
  id: string,
): { success: boolean; contentItems: Item[] } | null {
  const pair = exchange(messages, id)
  if (!pair) return null
  const success = pair.result.is_error !== true
  const items = contents(pair.result).map(asItem)
  if (!items.length) items.push(textItem(success ? 'ok' : 'Tool call failed'))
  return { success, contentItems: bounded(items.concat(pair.extra.map(asItem))) }
}
