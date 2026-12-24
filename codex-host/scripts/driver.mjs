// One driver per Claude loop. The only transport is stdio: NDJSON to the mod,
// app-server JSON-RPC to Codex. Never log config/read, prompt or tool bodies.
import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { homedir } from 'node:os'
import { isAbsolute, join } from 'node:path'

const runtime =
  process.env.CODEX_HOST_BIN || join(homedir(), '.local/share/doperpowers/codex/0.177.3/node_modules/.bin/codex')
const allowedModels = new Set(['gpt-6.3-astra', 'gpt-6.2-sol'])
const models = new Set()
const tools = new Set()
const calls = new Map() // driver-local handle -> app-server request id (string or number)
let server, threadId, lastTurnId, active, pendingRpc
let sequence = 0
let closing = false

function emit(event) {
  process.stdout.write(JSON.stringify(event) + '\n')
}

function send(message) {
  server.stdin.write(JSON.stringify(message) + '\n')
}

// Only an untrusted checkpoint, before turn/start, permits a fresh attempt.
// All other failures must stop the turn: the model may have performed work.
class StaleCheckpoint extends Error {}

function close(error) {
  if (closing) return
  closing = true
  if (error instanceof StaleCheckpoint) emit({ type: 'stale' })
  else if (error) {
    emit({ type: 'error', message: String(error.message || error).slice(0, 2000) })
    process.exitCode = 1
  }
  process.stdin.destroy()
  if (pendingRpc) clearTimeout(pendingRpc.timer)
  if (!server || server.exitCode !== null || server.signalCode !== null) return
  if (active?.id && server.stdin.writable) {
    send({ id: ++sequence, method: 'turn/interrupt', params: { threadId, turnId: active.id } })
  }
  server.stdin.end()
  // Give app-server a chance to flush a persisted thread on EOF, even if
  // Claude cancelled while waiting for a tool. Never wait on a stuck server.
  setTimeout(() => server.kill('SIGTERM'), 1500).unref()
  setTimeout(() => server.kill('SIGKILL'), 3000).unref()
}

// Client requests are strictly sequential. Incoming tool requests are a
// separate JSON-RPC direction and can overlap or reuse our numeric IDs.
function rpc(method, params) {
  return new Promise((resolve, reject) => {
    const id = ++sequence
    const timer = setTimeout(() => close(new Error(`Codex ${method} timed out`)), 60000)
    pendingRpc = { id, resolve, reject, timer }
    send({ id, method, params })
  })
}

function receive(msg) {
  if (!msg.method) {
    if (!pendingRpc || msg.id !== pendingRpc.id) return
    const { timer, resolve, reject } = pendingRpc
    clearTimeout(timer)
    pendingRpc = null
    if (msg.error) return reject(new Error(msg.error.message || 'Codex request failed'))
    resolve(msg.result)
    return
  }
  // Don't guess which turn owns a message. Some app-server builds send
  // notifications before turn/start has returned its authoritative ID.
  if (active?.early) active.early.push(msg)
  else handleEvent(msg)
}

function handleEvent({ id, method, params }) {
  const matches = active?.id && params?.threadId === threadId && (params.turnId ?? params.turn?.id) === active.id
  if (id !== undefined) {
    if (!matches || method !== 'item/tool/call') {
      send({ id, error: { code: -32601, message: 'No matching Claude tool request' } })
      return
    }
    if (params.namespace || !tools.has(params.tool)) throw new Error('Codex requested an unregistered tool')
    if (active.seen.has(params.callId)) throw new Error('Repeated Codex tool request')
    active.finalText = ''
    active.seen.add(params.callId)
    const handle = String(++sequence)
    calls.set(handle, id)
    emit({ type: 'tool', id: handle, name: params.tool, input: params.arguments })
    return
  }
  if (!matches) return
  switch (method) {
    case 'item/agentMessage/delta':
      if (params.delta) emit({ type: 'text', text: params.delta })
      break
    case 'item/completed': {
      // Deltas include commentary. Only a complete answer after the last tool
      // belongs in a human-facing final; older providers omit the phase.
      // Explicit '' suppresses the host's fallback to streamed progress.
      const item = params.item
      if (item.type === 'agentMessage')
        active.finalText = item.phase == null || item.phase === 'final_answer' ? item.text : ''
      break
    }
    case 'thread/tokenUsage/updated':
      // 'total' sums all requests; Claude needs current context occupancy.
      active.usage = params.tokenUsage.last
      break
    case 'error':
      if (!params.willRetry) throw new Error(params.error?.message || 'Codex turn failed')
      break
    case 'model/rerouted':
      throw new Error(`Codex rerouted ${params.fromModel} to ${params.toModel}; refusing substitution`)
    case 'turn/completed': {
      if (params.turn.status !== 'completed')
        throw new Error(params.turn.error?.message || `Codex turn ${params.turn.status}`)
      if (calls.size) throw new Error('Codex completed with outstanding tool calls')
      const { inputTokens = 0, outputTokens = 0, cachedInputTokens = 0 } = active.usage || {}
      const { id: turnId, finalText } = active
      lastTurnId = turnId
      active = null
      emit({
        type: 'done',
        threadId,
        turnId,
        finalText,
        inputTokens,
        outputTokens,
        cachedTokens: cachedInputTokens,
      })
      break
    }
  }
}

async function pages(method, params, visit) {
  let cursor = null
  do {
    const page = await rpc(method, { ...params, cursor })
    for (const entry of page.data) visit(entry)
    cursor = page.nextCursor
  } while (cursor)
}

async function launch(cwd) {
  if (!isAbsolute(runtime)) throw new Error('CODEX_HOST_BIN must be an absolute path')
  const args = [
    'app-server',
    '--stdio',
    '-c',
    'agents.enabled=false',
    '-c',
    'notify=[]',
    '-c',
    'project_doc_max_bytes=0',
    '-c',
    'web_search="disabled"',
    '--enable',
    'skip_host_skill_discovery',
  ]
  for (const feature of [
    'shell_tool',
    'sleep_tool',
    'shell_snapshot',
    'unified_exec',
    'multi_agent_v2',
    'plugins',
    'hooks',
    'memories',
    'chronicle',
    'apps',
    'code_mode',
  ]) {
    args.push('--disable', feature)
  }
  server = spawn(runtime, args, { cwd, stdio: ['pipe', 'pipe', 'ignore'] })
  server.on('error', (err) =>
    close(
      new Error(`Cannot start Codex (${err.code}); run the codex plugin's scripts/setup.sh or set CODEX_HOST_BIN`),
    ),
  )
  server.stdin.on('error', close)
  server.stdout.on('error', close)
  server.on('exit', (code, signal) =>
    close(new Error(`Codex exited (${signal || code}); check runtime and login`)),
  )
  const lines = createInterface({ input: server.stdout })
  lines.on('line', (line) => {
    if (closing) return
    try {
      receive(JSON.parse(line))
    } catch (e) {
      close(e)
    }
  })
  await rpc('initialize', {
    clientInfo: { name: 'claude_codex_host', version: '1' },
    capabilities: { experimentalApi: true },
  })
  send({ method: 'initialized' })
  await pages('model/list', { modelProvider: 'openai', includeHidden: true }, (m) => models.add(m.model))
}

async function resume(common, threadId, expectedTurnId) {
  const page = { limit: 1, sortDirection: 'desc', itemsView: 'notLoaded' }
  let response
  try {
    response = await rpc('thread/resume', { ...common, threadId, excludeTurns: true, initialTurnsPage: page })
  } catch (error) {
    // 0.177.3 also uses -32600 for unrelated errors. Don't retry those.
    if (error.message === `no rollout found for thread id ${threadId}`) throw new StaleCheckpoint()
    throw error
  }
  if (response.thread.id !== threadId || !expectedTurnId) throw new StaleCheckpoint()
  // The newest turn must itself be complete. Never skip past interrupted
  // work in search of an older matching id, even if that work has no text.
  const latest =
    response.initialTurnsPage?.data[0] ??
    response.thread.turns.at(-1) ??
    (await rpc('thread/turns/list', { threadId, ...page })).data[0]
  if (latest?.status !== 'completed' || latest.id !== expectedTurnId) throw new StaleCheckpoint()
  return response
}

async function openThread(cmd) {
  // An empty mcp_servers override merges with the user's config, leaving
  // native tools enabled. Disable each server by name and check the result.
  const { config } = await rpc('config/read', { cwd: cmd.cwd })
  const mcp_servers = Object.fromEntries(Object.keys(config.mcp_servers ?? {}).map((k) => [k, { enabled: false }]))
  const common = {
    model: cmd.model,
    modelProvider: 'openai',
    cwd: cmd.cwd,
    sandbox: 'read-only',
    approvalPolicy: 'never',
    config: { mcp_servers },
    developerInstructions: cmd.instructions,
  }
  const response = cmd.threadId
    ? await resume(common, cmd.threadId, cmd.expectedTurnId)
    : await rpc('thread/start', {
        ...common,
        ephemeral: cmd.ephemeral,
        environments: [],
        dynamicTools: cmd.tools,
        allowProviderModelFallback: false,
      })
  threadId = response.thread.id
  if (!threadId) throw new Error('Codex returned no thread id')
  if (response.model !== cmd.model || response.modelProvider !== 'openai')
    throw new Error(`Codex did not select ${cmd.model}`)
  if (response.sandbox.type !== 'readOnly') throw new Error('Codex thread is not read-only')
  await pages('mcpServerStatus/list', { threadId }, (entry) => {
    if (entry.runtimeStatus !== 'disabled') throw new Error('Codex native MCP is enabled; refusing parallel tools')
  })
  for (const tool of cmd.tools) tools.add(tool.name)
}

async function start(cmd) {
  if (active) throw new Error('Codex turn already in progress')
  if (!allowedModels.has(cmd.model)) throw new Error('Unsupported Codex model')
  active = { seen: new Set() }
  if (!server) await launch(cmd.cwd)
  if (!models.has(cmd.model))
    throw new Error(`${cmd.model} unavailable in Codex; check login and pinned CLI version`)
  if (!threadId) await openThread(cmd)
  else if (cmd.threadId && (cmd.threadId !== threadId || cmd.expectedTurnId !== lastTurnId))
    throw new StaleCheckpoint()
  active.early = []
  const { turn } = await rpc('turn/start', {
    threadId,
    cwd: cmd.cwd,
    model: cmd.model,
    effort: cmd.effort,
    input: cmd.input,
    environments: [],
  })
  if (!turn.id) throw new Error('Missing Codex turn id')
  active.id = turn.id
  const queue = active.early
  delete active.early
  for (const event of queue) handleEvent(event)
}

function command(cmd) {
  switch (cmd.type) {
    case 'cancel':
      return close()
    case 'turn':
      return start(cmd).catch(close)
    case 'result': {
      if (!calls.has(cmd.id)) throw new Error('Unexpected Codex tool result')
      const id = calls.get(cmd.id)
      calls.delete(cmd.id)
      send({ id, result: { success: cmd.success, contentItems: cmd.contentItems } })
      return
    }
    default:
      throw new Error('Unknown Codex driver command')
  }
}

for (const signal of ['SIGTERM', 'SIGINT', 'SIGHUP']) process.on(signal, () => close())
process.stdout.on('error', () => close())
const host = createInterface({ input: process.stdin })
host.on('line', (line) => {
  if (closing) return
  try {
    command(JSON.parse(line))
  } catch (e) {
    close(e)
  }
})
host.on('close', () => close())
