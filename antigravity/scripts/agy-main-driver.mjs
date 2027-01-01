#!/usr/bin/env node
/**
 * Local ACP + Streamable HTTP MCP multiplexer for antigravity@doperpowers main-session mode.
 *
 * Owns:
 *  1. An authenticated loopback-only HTTP MCP server exposing Claude-Code-host extension tools
 *     (Agent, SendMessage, TaskStop, Skill, AskUserQuestion, to-human message, other mcp__* tools).
 *     Antigravity keeps its own built-in file/search/shell tools untouched (ToS Section 6).
 *  2. An unmodified `agy acp` child process speaking ACP JSON-RPC v1 over stdio.
 *
 * Speaks NDJSON over stdin/stdout with the Claude Code hooks module so `turn.step` only ever
 * holds one `$.process.read` at a time and can pause/resume cleanly across Claude `tool_use` steps.
 */

import http from 'node:http'
import crypto from 'node:crypto'
import { spawn } from 'node:child_process'
import { mkdirSync, readFileSync, renameSync, statSync, writeFileSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import readline from 'node:readline'

let PLUGIN_VERSION = '0.0.0'
try {
  const manifest = JSON.parse(readFileSync(new URL('../.claude-plugin/plugin.json', import.meta.url), 'utf8'))
  if (typeof manifest?.version === 'string' && manifest.version) PLUGIN_VERSION = manifest.version
} catch {
  // fallback
}

const MAX_HTTP_BODY_BYTES = 20 * 1024 * 1024
const MCP_BATCH_WINDOW_MS = 25
const AUTO_COMPACT_OVERRIDE = '500K'
const DEFAULT_CUSTOM_AGENT_NAME = 'claude-host-neon'
const MANAGED_AGENT_MARKER = '<!-- managed-by: antigravity@doperpowers -->'
const VALID_AGENT_NAME_RE = /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$/

function customAgentContent(agentName) {
  return [
    '---',
    `name: ${agentName}`,
    'description: Gemini 4 Neon running inside Claude Code via ACP with Claude-host delegation',
    'mainAgent: true',
    'subagent: false',
    'inheritMcp: false',
    'inheritCustomizations: false',
    'tools:',
    '  - read_file',
    '  - write_file',
    '  - edit_file',
    '  - search_web',
    '  - update_steps',
    '---',
    MANAGED_AGENT_MARKER,
    '',
    'You are running inside Claude Code via Agent Client Protocol (ACP).',
    'Use your built-in tools for reading/editing files and web search.',
    'Run every shell command through Claude Code\'s Bash: the `claude_bash` tool on the `claude_harness` MCP server (you have no shell of your own). Its `run_in_background` starts a background shell whose completion arrives as a task notification; watch one with `claude_monitor` and stop one with `claude_task_stop`.',
    'Your user/project instructions (CLAUDE.md), output style, skills/agent listings, and host notices are supplied by Claude Code in this session\'s appended system prompt.',
    'For Claude Code host extensions (subagents, workflows, monitors, cron jobs, Plan mode, user questions, to-human reports, and session MCP tools/resources), call tools on the `claude_harness` MCP server (directly or via `call_mcp_tool` with `ServerName="claude_harness"`).',
    '',
  ].join('\n')
}

/**
 * Ensures the main-session agent definition and returns its name, or throws. Never falls back to
 * stock agy: that agent still has `run_command`, which with `--dangerously-skip-permissions` would
 * run shell commands outside Claude Code's permission rules and hooks. A user-authored definition
 * (no managed marker) is the user's choice and is used as it stands.
 */
function ensureCustomAgentDefinition() {
  const rawName = process.env.AGY_MAIN_AGENT !== undefined
    ? process.env.AGY_MAIN_AGENT.trim()
    : DEFAULT_CUSTOM_AGENT_NAME
  if (!rawName || !VALID_AGENT_NAME_RE.test(rawName)) {
    throw new Error(`invalid AGY_MAIN_AGENT ${JSON.stringify(rawName)}: the main-session agent name must match ${VALID_AGENT_NAME_RE}`)
  }
  const agentsDir = path.join(os.homedir(), '.gemini', 'config', 'agents')
  const agentDir = path.join(agentsDir, rawName)
  const agentFile = path.join(agentDir, 'agent.md')
  const desired = customAgentContent(rawName)
  try {
    mkdirSync(agentDir, { recursive: true })
    let existing = null
    try {
      existing = readFileSync(agentFile, 'utf8')
    } catch {
      existing = null
    }
    // Protect user-authored definitions: only create or update files marked as plugin-managed.
    if (existing !== null && !existing.includes(MANAGED_AGENT_MARKER)) {
      return rawName
    }
    if (existing !== desired) {
      const tmp = `${agentFile}.tmp.${process.pid}.${Date.now()}`
      writeFileSync(tmp, desired, 'utf8')
      renameSync(tmp, agentFile)
    }
    return rawName
  } catch (err) {
    throw new Error(`could not write the managed agent definition ${agentFile}: ${err instanceof Error ? err.message : String(err)}`)
  }
}

function discoverEnabledPluginBinDirs() {
  const configDir = (process.env.CLAUDE_CONFIG_DIR || '').trim()
    || path.join(os.homedir(), '.claude')
  try {
    const settingsRaw = readFileSync(path.join(configDir, 'settings.json'), 'utf8')
    const settings = JSON.parse(settingsRaw)
    const enabledMap = settings && typeof settings === 'object' && settings.enabledPlugins && typeof settings.enabledPlugins === 'object'
      ? settings.enabledPlugins
      : null
    if (!enabledMap) return []

    const installedRaw = readFileSync(path.join(configDir, 'plugins', 'installed_plugins.json'), 'utf8')
    const installed = JSON.parse(installedRaw)
    const plugins = installed && typeof installed === 'object' && installed.plugins && typeof installed.plugins === 'object'
      ? installed.plugins
      : installed
    if (!plugins || typeof plugins !== 'object') return []

    const binDirs = []
    const seen = new Set()
    for (const [pluginKey, enabled] of Object.entries(enabledMap)) {
      if (enabled !== true) continue
      if (pluginKey.startsWith('antigravity@')) continue
      const records = plugins[pluginKey]
      const list = Array.isArray(records) ? records : records ? [records] : []
      for (const rec of list) {
        if (!rec || typeof rec !== 'object' || typeof rec.installPath !== 'string' || !rec.installPath) continue
        const binDir = path.join(rec.installPath, 'bin')
        if (seen.has(binDir)) continue
        try {
          if (statSync(binDir).isDirectory()) {
            seen.add(binDir)
            binDirs.push(binDir)
            break
          }
        } catch {
          // no bin/ directory
        }
      }
    }
    return binDirs
  } catch {
    return []
  }
}

function buildAgyEnv() {
  const env = { ...process.env, AGY_CLI_AUTO_COMPACT_OVERRIDE: AUTO_COMPACT_OVERRIDE }
  const pluginBins = discoverEnabledPluginBinDirs()
  if (pluginBins.length > 0) {
    const existing = typeof env.PATH === 'string' && env.PATH ? env.PATH.split(path.delimiter) : []
    const existingSet = new Set(existing)
    const prefix = pluginBins.filter((dir) => !existingSet.has(dir))
    if (prefix.length > 0) {
      env.PATH = [...prefix, ...existing].join(path.delimiter)
    }
  }
  return env
}

function parseTimeoutEnv(name, fallback) {
  const raw = process.env[name]
  if (!raw) return fallback
  const n = Number(raw)
  return Number.isFinite(n) && n > 0 ? n : fallback
}

const RPC_TIMEOUT_MS = parseTimeoutEnv('AGY_MAIN_RPC_TIMEOUT_MS', 30_000)
/**
 * Bound on agy's first answer, which waits for the program itself to start: milliseconds as a rule,
 * minutes on a computer out of memory or processors, where giving up early only starts it again.
 */
const START_TIMEOUT_MS = parseTimeoutEnv('AGY_MAIN_RPC_TIMEOUT_MS', 5 * 60_000)
const PROMPT_TIMEOUT_MS = parseTimeoutEnv('AGY_MAIN_PROMPT_TIMEOUT_MS', 30 * 60_000)
const CANCEL_WAIT_MS = parseTimeoutEnv('AGY_MAIN_CANCEL_TIMEOUT_MS', parseTimeoutEnv('AGY_MAIN_CANCEL_WAIT_MS', 5_000))
/** Bound on letting agy settle after claude_message(final: true) so /rewind can record a messageId. */
const FINAL_SETTLE_TIMEOUT_MS = parseTimeoutEnv('AGY_MAIN_FINAL_SETTLE_MS', 5_000)
/** Bound on one side fork's reply (a /btw, /recap or prompt-suggestion request answered by Neon). */
const SIDE_FORK_TIMEOUT_MS = parseTimeoutEnv('AGY_MAIN_SIDE_TIMEOUT_MS', 5 * 60_000)
const MAX_CONTROL_BODY_BYTES = 4 * 1024 * 1024

const token = crypto.randomBytes(32).toString('hex')
const expectedAuthBuf = Buffer.from(`Bearer ${token}`, 'utf8')
// The hooks module's own channel (/control/*), apart from the MCP bearer token agy holds: agy
// can reach the MCP endpoint but must never fork or prompt sessions through the control one.
const controlToken = crypto.randomBytes(32).toString('hex')
const expectedControlAuthBuf = Buffer.from(`Bearer ${controlToken}`, 'utf8')

/** @type {Array<{name: string, description: string, inputSchema: Record<string, unknown>}>} */
let currentTools = []
/** @type {Set<string>} */
let currentToolNames = new Set()

let mcpUrl = ''
let controlUrl = ''
/** @type {http.Server | null} */
let httpServer = null

/** @type {import('node:child_process').ChildProcess | null} */
let agyChild = null
let agySupportsHttpMcp = false
let agySessionId = null
let agyCwd = null
/** Additional workspace directories passed to agy acp (from Claude --add-dir / /add-dir). */
let agyAdditionalDirectories = []
/** Active closing-final drain after claude_message(final: true) so agy settles with a checkpoint messageId. */
let closingFinal = null
/** A forked ACP session answering a compaction request: its updates are collected, never forwarded as main-turn events. */
let compactFork = null
/** reqId of a compaction the hooks module cancelled before its fork existed. */
let pendingCompactAbort = null
/**
 * Forks answering side requests (/btw, /recap, prompt suggestions...), by fork sessionId. They run
 * beside the main prompt, outside the command chain; their updates are collected, never forwarded.
 * @type {Map<string, {sessionId: string, text: string, used: number | null, abortReason: string | null, promptRpcId: number | null}>}
 */
const sideForks = new Map()
let agyCurrentModelId = null
let agyCurrentMode = null
let agyNextRpcId = 1
let agyStderrTail = ''
let activePromptRpcId = null
/** @type {Set<Promise<void>>} */
const inFlightPromptPromises = new Set()
let activeTurnSeq = 0
let activeTurnLastMessageId = null
const agyToolMeta = new Map()
const AGY_TOOL_INPUT_MAX_CHARS = 2_000
const AGY_TOOL_OUTPUT_MAX_CHARS = 8_000
const AGY_TOOL_DIFF_MAX_CHARS = 8_000
let promptGeneration = 0
let cancelling = false
let shuttingDown = false
/** @type {Promise<void>} */
let commandChain = Promise.resolve()

/** @type {Map<number, {resolve: (v: unknown) => void, reject: (e: Error) => void, timer: ReturnType<typeof setTimeout> | null}>} */
const agyPendingRpc = new Map()
/** @type {Map<number, {id: number | string}>} */
const pendingPermissions = new Map()
let nextPermReqId = 1

/**
 * Pending HTTP MCP tool calls waiting on Claude Code's `turn.step` execution.
 * @type {Map<string, {res: http.ServerResponse, rpcId: number | string, name: string, arguments: Record<string, unknown>, dispatched: boolean}>}
 */
const pendingMcpCalls = new Map()
/** @type {Array<{callId: string, name: string, arguments: Record<string, unknown>}>} */
let mcpBatchQueue = []
/** @type {ReturnType<typeof setTimeout> | null} */
let mcpBatchTimer = null
/** @type {Set<string>} */
const activeMcpBatch = new Set()
let pausedForMcp = false
/** @type {Array<Record<string, unknown>>} */
const bufferedEvents = []
let nextCallSeq = 1

function writeOut(obj) {
  if (shuttingDown) return
  try {
    process.stdout.write(`${JSON.stringify(obj)}\n`)
  } catch {
    // stdout closed
  }
}

function emitEvent(obj) {
  if (closingFinal && obj.type !== 'context_usage') return
  const stamped = obj.turnSeq === undefined && activeTurnSeq > 0
    ? { ...obj, turnSeq: activeTurnSeq }
    : obj
  if (pausedForMcp) {
    bufferedEvents.push(stamped)
    return
  }
  writeOut(stamped)
}

function finishClosingFinal(ok, lastMessageId = null) {
  const cf = closingFinal
  if (!cf || cf.settled) return
  cf.settled = true
  closingFinal = null
  if (cf.timer) {
    clearTimeout(cf.timer)
    cf.timer = null
  }
  writeOut({
    type: 'final_settled',
    turnSeq: cf.turnSeq,
    ok: Boolean(ok),
    ...(ok && lastMessageId ? { lastMessageId } : {}),
  })
}

function abortClosingFinal(reason) {
  const cf = closingFinal
  if (!cf || cf.aborted) return
  cf.aborted = true
  cancelling = true
  promptGeneration += 1
  if (agySessionId) {
    sendAgyRaw({
      jsonrpc: '2.0',
      method: 'session/cancel',
      params: { sessionId: agySessionId },
    })
  }
  cancelAllPendingMcp(reason)
  cancelAllPendingPermissions()
  finishClosingFinal(false, null)
}

function flushBufferedEvents() {
  while (!pausedForMcp && bufferedEvents.length > 0) {
    const next = bufferedEvents.shift()
    if (next) writeOut(next)
  }
}

function rejectQueuedMcpCalls(reason) {
  if (mcpBatchTimer) {
    clearTimeout(mcpBatchTimer)
    mcpBatchTimer = null
  }
  const queued = mcpBatchQueue
  mcpBatchQueue = []
  for (const item of queued) {
    const entry = pendingMcpCalls.get(item.callId)
    if (!entry) continue
    pendingMcpCalls.delete(item.callId)
    try {
      if (!entry.res.writableEnded) {
        const payload = JSON.stringify({
          jsonrpc: '2.0',
          id: entry.rpcId,
          result: {
            content: [{ type: 'text', text: reason }],
            isError: true,
          },
        })
        entry.res.writeHead(200, {
          'Content-Type': 'application/json',
          'Mcp-Session-Id': 'claude-harness-1',
        })
        entry.res.end(payload)
      }
    } catch {
      // ignore closed socket
    }
  }
}

function maybeDispatchMcpBatch() {
  if (pausedForMcp || mcpBatchQueue.length === 0) return
  if (activePromptRpcId === null || cancelling) {
    rejectQueuedMcpCalls('Active Claude Code turn already ended.')
    return
  }
  if (mcpBatchTimer) {
    clearTimeout(mcpBatchTimer)
    mcpBatchTimer = null
  }
  const batch = mcpBatchQueue
  mcpBatchQueue = []
  const calls = []
  for (const item of batch) {
    const entry = pendingMcpCalls.get(item.callId)
    if (!entry) continue // HTTP client disconnected before dispatch
    entry.dispatched = true
    activeMcpBatch.add(item.callId)
    calls.push(item)
  }
  if (calls.length === 0) return
  // Emit the batch and pause further stdout events until Claude Code returns all tool results.
  writeOut({ type: 'mcp_tool_calls', turnSeq: activeTurnSeq, calls })
  pausedForMcp = true
}

function settleActiveMcpBatchIfEmpty() {
  if (!pausedForMcp || activeMcpBatch.size > 0) return
  pausedForMcp = false
  flushBufferedEvents()
  if (mcpBatchQueue.length > 0) {
    if (activePromptRpcId === null || cancelling) {
      rejectQueuedMcpCalls('Active Claude Code turn already ended.')
    } else {
      maybeDispatchMcpBatch()
    }
  }
}

function scheduleMcpBatch() {
  if (pausedForMcp || mcpBatchTimer) return
  mcpBatchTimer = setTimeout(() => {
    mcpBatchTimer = null
    maybeDispatchMcpBatch()
  }, MCP_BATCH_WINDOW_MS)
}

function resolveMcpCall(callId, content, isError) {
  const entry = pendingMcpCalls.get(callId)
  if (entry) {
    pendingMcpCalls.delete(callId)
    try {
      if (!entry.res.writableEnded) {
        const payload = JSON.stringify({
          jsonrpc: '2.0',
          id: entry.rpcId,
          result: {
            content: Array.isArray(content) && content.length > 0
              ? content
              : [{ type: 'text', text: '' }],
            ...(isError ? { isError: true } : {}),
          },
        })
        entry.res.writeHead(200, {
          'Content-Type': 'application/json',
          'Mcp-Session-Id': 'claude-harness-1',
        })
        entry.res.end(payload)
      }
    } catch {
      // ignore write error on closed socket
    }
  }
  activeMcpBatch.delete(callId)
  settleActiveMcpBatchIfEmpty()
}

function cancelAllPendingMcp(reason) {
  if (mcpBatchTimer) {
    clearTimeout(mcpBatchTimer)
    mcpBatchTimer = null
  }
  mcpBatchQueue = []
  const ids = [...pendingMcpCalls.keys()]
  for (const callId of ids) {
    resolveMcpCall(callId, [{ type: 'text', text: reason }], true)
  }
  activeMcpBatch.clear()
  settleActiveMcpBatchIfEmpty()
}

function cancelAllPendingPermissions() {
  for (const [reqId, entry] of pendingPermissions) {
    pendingPermissions.delete(reqId)
    sendAgyRaw({
      jsonrpc: '2.0',
      id: entry.id,
      result: { outcome: { outcome: 'cancelled' } },
    })
  }
}

function checkBearerAuth(header, expected = expectedAuthBuf) {
  if (typeof header !== 'string') return false
  const buf = Buffer.from(header, 'utf8')
  if (buf.length !== expected.length) return false
  return crypto.timingSafeEqual(buf, expected)
}

/** Serves `/control/*`, the hooks module's side channel: JSON in, JSON out, its own token. */
function handleControlRequest(req, res) {
  const reply = (status, obj) => {
    if (res.writableEnded) return
    res.writeHead(status, { 'Content-Type': 'application/json' })
    res.end(JSON.stringify(obj))
  }
  if (!checkBearerAuth(req.headers.authorization, expectedControlAuthBuf)) {
    reply(401, { ok: false, message: 'unauthorized' })
    return
  }
  if (req.method !== 'POST') {
    reply(405, { ok: false, message: 'POST only' })
    return
  }
  const chunks = []
  let total = 0
  let tooLarge = false
  req.on('data', (chunk) => {
    total += chunk.length
    if (total > MAX_CONTROL_BODY_BYTES) {
      tooLarge = true
      return
    }
    chunks.push(chunk)
  })
  req.on('end', () => {
    if (tooLarge) {
      reply(413, { ok: false, message: 'payload too large' })
      return
    }
    let body
    try {
      body = JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}')
    } catch {
      reply(400, { ok: false, message: 'invalid JSON' })
      return
    }
    const route = (req.url || '').split('?')[0]
    const run = route === '/control/side'
      ? runSideFork(body)
      : route === '/control/fork'
        ? forkMainSession(body)
        : Promise.resolve({ status: 404, ok: false, message: `unknown control route ${route}` })
    run.then(
      (out) => reply(typeof out?.status === 'number' ? out.status : 200, out),
      (err) => reply(200, { ok: false, message: err instanceof Error ? err.message : String(err) }),
    )
  })
}

function startHttpMcpServer() {
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      if ((req.url || '').startsWith('/control/')) {
        handleControlRequest(req, res)
        return
      }
      if (!checkBearerAuth(req.headers.authorization)) {
        res.writeHead(401, { 'Content-Type': 'application/json' })
        res.end(JSON.stringify({ error: 'unauthorized' }))
        return
      }
      if (req.method === 'DELETE') {
        res.writeHead(200)
        res.end()
        return
      }
      if (req.method !== 'POST') {
        res.writeHead(405)
        res.end()
        return
      }
      const chunks = []
      let total = 0
      let tooLarge = false
      req.on('data', (chunk) => {
        total += chunk.length
        if (total > MAX_HTTP_BODY_BYTES) {
          tooLarge = true
          return
        }
        chunks.push(chunk)
      })
      req.on('end', () => {
        if (tooLarge) {
          res.writeHead(413)
          res.end('Payload too large')
          return
        }
        let msg
        try {
          msg = JSON.parse(Buffer.concat(chunks).toString('utf8'))
        } catch {
          res.writeHead(400, { 'Content-Type': 'application/json' })
          res.end(JSON.stringify({
            jsonrpc: '2.0',
            id: null,
            error: { code: -32700, message: 'Parse error' },
          }))
          return
        }
        if (msg === null || typeof msg !== 'object' || Array.isArray(msg) || typeof msg.method !== 'string') {
          res.writeHead(400, { 'Content-Type': 'application/json' })
          res.end(JSON.stringify({
            jsonrpc: '2.0',
            id: msg && typeof msg === 'object' && !Array.isArray(msg) && (typeof msg.id === 'string' || typeof msg.id === 'number')
              ? msg.id
              : null,
            error: { code: -32600, message: 'Invalid Request' },
          }))
          return
        }
        // Notifications (no id) -> 202 Accepted
        if (msg.id === undefined || msg.id === null) {
          res.writeHead(202)
          res.end()
          return
        }
        const replyJson = (result, error) => {
          const body = error
            ? JSON.stringify({ jsonrpc: '2.0', id: msg.id, error })
            : JSON.stringify({ jsonrpc: '2.0', id: msg.id, result })
          res.writeHead(200, {
            'Content-Type': 'application/json',
            'Mcp-Session-Id': 'claude-harness-1',
          })
          res.end(body)
        }
        if (msg.method === 'server/discover') {
          replyJson({})
          return
        }
        if (msg.method === 'initialize') {
          replyJson({
            protocolVersion: msg.params?.protocolVersion || '2025-03-26',
            capabilities: { tools: { listChanged: false } },
            serverInfo: { name: 'claude-harness', version: PLUGIN_VERSION },
          })
          return
        }
        if (msg.method === 'tools/list') {
          replyJson({ tools: currentTools })
          return
        }
        if (msg.method === 'tools/call') {
          activeTurnLastMessageId = null
          const name = typeof msg.params?.name === 'string' ? msg.params.name : ''
          const args = msg.params?.arguments && typeof msg.params.arguments === 'object' && !Array.isArray(msg.params.arguments)
            ? msg.params.arguments
            : {}
          if (!currentToolNames.has(name)) {
            replyJson({
              content: [{ type: 'text', text: `Unknown claude_harness tool: ${name}` }],
              isError: true,
            })
            return
          }
          // Reject bridge calls that arrive with no live foreground Claude turn (or while draining
          // a closing final message) so they cannot pause stdout behind a result no turn.step will answer.
          if (closingFinal) {
            replyJson({
              content: [{ type: 'text', text: 'Turn already finished after final message.' }],
              isError: true,
            })
            abortClosingFinal('Neon tried to call a host tool after final message')
            return
          }
          if (activePromptRpcId === null || cancelling) {
            replyJson({
              content: [{ type: 'text', text: 'No active Claude Code turn to execute host tool.' }],
              isError: true,
            })
            return
          }
          const callId = `mcp_${nextCallSeq++}`
          pendingMcpCalls.set(callId, { res, rpcId: msg.id, name, arguments: args, dispatched: false })
          mcpBatchQueue.push({ callId, name, arguments: args })
          res.on('close', () => {
            if (!res.writableEnded && pendingMcpCalls.has(callId)) {
              pendingMcpCalls.delete(callId)
              activeMcpBatch.delete(callId)
              settleActiveMcpBatchIfEmpty()
            }
          })
          scheduleMcpBatch()
          return
        }
        replyJson(null, { code: -32601, message: `Unsupported MCP method: ${String(msg.method)}` })
      })
    })
    server.requestTimeout = 0
    server.headersTimeout = 0
    server.keepAliveTimeout = 0
    server.on('error', reject)
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address()
      if (!addr || typeof addr === 'string') {
        reject(new Error('Failed to bind loopback MCP HTTP server'))
        return
      }
      httpServer = server
      mcpUrl = `http://127.0.0.1:${addr.port}/mcp`
      controlUrl = `http://127.0.0.1:${addr.port}/control`
      resolve(mcpUrl)
    })
  })
}

function rejectAllAgyPending(err) {
  for (const [id, entry] of agyPendingRpc) {
    agyPendingRpc.delete(id)
    if (entry.timer) clearTimeout(entry.timer)
    entry.reject(err)
  }
}

function sendAgyRaw(obj) {
  if (!agyChild || agyChild.killed || !agyChild.stdin || agyChild.stdin.destroyed) return false
  try {
    agyChild.stdin.write(`${JSON.stringify(obj)}\n`)
    return true
  } catch {
    return false
  }
}

function sendAgyRpc(method, params, timeoutMs = RPC_TIMEOUT_MS) {
  if (!agyChild || agyChild.killed) {
    return Promise.reject(new Error('agy acp process is not running'))
  }
  const id = agyNextRpcId++
  return new Promise((resolve, reject) => {
    const timer = timeoutMs > 0
      ? setTimeout(() => {
          if (!agyPendingRpc.has(id)) return
          agyPendingRpc.delete(id)
          reject(new Error(`agy acp RPC "${method}" timed out after ${timeoutMs}ms`))
        }, timeoutMs)
      : null
    agyPendingRpc.set(id, { resolve, reject, timer })
    const ok = sendAgyRaw({ jsonrpc: '2.0', id, method, params })
    if (!ok) {
      const entry = agyPendingRpc.get(id)
      if (entry) {
        if (entry.timer) clearTimeout(entry.timer)
        agyPendingRpc.delete(id)
      }
      reject(new Error(`agy acp stdin unavailable for "${method}"`))
    }
  })
}

function isHarnessMcpToolEvent(title, rawInput) {
  if (rawInput && typeof rawInput === 'object') {
    const serverName = rawInput.ServerName ?? rawInput.serverName ?? rawInput.server
    if (serverName === 'claude_harness') return true
    const toolName = rawInput.ToolName ?? rawInput.toolName
    if (typeof toolName === 'string' && currentToolNames.has(toolName)) return true
  }
  if (typeof title !== 'string') return false
  if (title.includes('claude_harness')) return true
  for (const name of currentToolNames) {
    if (title === name || title.includes(`MCP Tool ${name}`) || title.endsWith(`/${name}`)) {
      return true
    }
  }
  return false
}

function handleAgyMessage(msg) {
  // Response to our RPC
  if (msg.id !== undefined && msg.method === undefined) {
    const pending = agyPendingRpc.get(msg.id)
    if (!pending) return
    agyPendingRpc.delete(msg.id)
    if (pending.timer) clearTimeout(pending.timer)
    if (msg.error) {
      const detail = typeof msg.error?.message === 'string'
        ? msg.error.message
        : JSON.stringify(msg.error)
      pending.reject(new Error(detail))
    } else {
      pending.resolve(msg.result)
    }
    return
  }

  // Incoming permission request from agy acp
  if (msg.id !== undefined && msg.method === 'session/request_permission') {
    const params = msg.params || {}
    // Only the live main session's foreground prompt may act. The compaction fork, a retired fork
    // or superseded session, and a request arriving with no main prompt running are all refused.
    if (
      !agySessionId ||
      params.sessionId !== agySessionId ||
      activePromptRpcId === null ||
      closingFinal
    ) {
      if (closingFinal && params.sessionId === agySessionId) {
        abortClosingFinal('Neon requested permission after final message')
      }
      if (compactFork && params.sessionId === compactFork.sessionId) {
        abortCompactFork('the compaction fork tried to use a tool')
      }
      const side = sideForks.get(params.sessionId)
      if (side) abortSideFork(side, 'Neon tried to use a tool, which a side question cannot do')
      sendAgyRaw({ jsonrpc: '2.0', id: msg.id, result: { outcome: { outcome: 'cancelled' } } })
      return
    }
    const tc = params.toolCall || {}
    const title = typeof tc.title === 'string' ? tc.title : 'Antigravity action'
    const options = Array.isArray(params.options)
      ? params.options.map((o) => ({
          optionId: String(o.optionId || ''),
          name: String(o.name || o.optionId || ''),
          kind: String(o.kind || ''),
        }))
      : []
    const rawInput = tc.rawInput && typeof tc.rawInput === 'object' ? tc.rawInput : {}

    // Never double-prompt inside agy for our own claude_harness MCP tools:
    // Claude Code's native permission engine, auto-mode classifier, PreToolUse hooks,
    // and Plan mode govern every claude_harness call once turn.step yields it.
    if (isHarnessMcpToolEvent(title, rawInput)) {
      const allowOpt =
        options.find((o) => o.kind === 'allow_once') ||
        options.find((o) => o.kind === 'allow_always') ||
        options.find((o) => /allow|approve|yes/i.test(o.name)) ||
        options[0]
      sendAgyRaw({
        jsonrpc: '2.0',
        id: msg.id,
        result: {
          outcome: allowOpt && allowOpt.optionId
            ? { outcome: 'selected', optionId: allowOpt.optionId }
            : { outcome: 'cancelled' },
        },
      })
      return
    }

    const reqId = nextPermReqId++
    pendingPermissions.set(reqId, { id: msg.id })
    const command = typeof rawInput.command === 'string'
      ? rawInput.command
      : typeof rawInput.file_path === 'string'
        ? rawInput.file_path
        : typeof rawInput.path === 'string'
          ? rawInput.path
          : ''
    emitEvent({
      type: 'permission_request',
      reqId,
      title,
      kind: typeof tc.kind === 'string' ? tc.kind : '',
      command,
      options,
    })
    return
  }

  // Session updates
  if (msg.method === 'session/update') {
    const u = msg.params?.update
    if (!u || typeof u !== 'object') return
    const kind = u.sessionUpdate
    const updateSessionId = typeof msg.params?.sessionId === 'string' ? msg.params.sessionId : null
    if (compactFork && updateSessionId === compactFork.sessionId) {
      if (kind === 'agent_message_chunk' && u.content?.type === 'text' && typeof u.content.text === 'string') {
        compactFork.text += u.content.text
      } else if (kind === 'usage_update' && typeof u.used === 'number') {
        compactFork.used = u.used
      } else if (kind === 'tool_call') {
        // The fork runs under --dangerously-skip-permissions, so a tool call may already be running:
        // stop the fork at once and fail the compaction rather than trust what it wrote.
        const title = typeof u.title === 'string' ? u.title : 'a tool'
        abortCompactFork(`the compaction fork called a tool (${title}) instead of only writing a summary`)
      }
      return
    }
    const side = updateSessionId ? sideForks.get(updateSessionId) : undefined
    if (side) {
      if (kind === 'agent_message_chunk' && u.content?.type === 'text' && typeof u.content.text === 'string') {
        side.text += u.content.text
      } else if (kind === 'usage_update' && typeof u.used === 'number') {
        side.used = u.used
      } else if (kind === 'tool_call') {
        // Under --dangerously-skip-permissions a tool call may already run: stop the fork at once.
        const title = typeof u.title === 'string' ? u.title : 'a tool'
        abortSideFork(side, `Neon tried to use a tool (${title}), which a side question cannot do`)
      }
      return
    }
    // Updates of any session other than the live main one (a closed fork, a superseded session) are not this turn's.
    if (updateSessionId && agySessionId && updateSessionId !== agySessionId) return
    if (kind === 'usage_update') {
      if (typeof u.used === 'number' && Number.isFinite(u.used)) {
        emitEvent({
          type: 'context_usage',
          used: u.used,
          size: typeof u.size === 'number' && Number.isFinite(u.size) ? u.size : null,
        })
      }
      return
    }
    if (kind === 'agent_thought_chunk') {
      if (closingFinal) return
      const text = u.content?.type === 'text' && typeof u.content.text === 'string' ? u.content.text : ''
      if (text) emitEvent({ type: 'thought', text })
      return
    }
    if (kind === 'agent_message_chunk') {
      const messageId = typeof u.messageId === 'string' && u.messageId ? u.messageId : null
      if (messageId) {
        activeTurnLastMessageId = messageId
      }
      if (closingFinal) return
      const text = u.content?.type === 'text' && typeof u.content.text === 'string' ? u.content.text : ''
      if (text) emitEvent({ type: 'text', text, ...(messageId ? { messageId } : {}) })
      return
    }
    if (kind === 'tool_call') {
      // Any tool execution invalidates an earlier text chunk's messageId so a rewind fork
      // never lands before the tool call.
      activeTurnLastMessageId = null
      if (closingFinal) {
        abortClosingFinal('Neon tried to call a tool after final message')
        return
      }
      const title = typeof u.title === 'string' ? u.title : 'tool'
      if (isHarnessMcpToolEvent(title, u.rawInput)) return
      const toolCallId = typeof u.toolCallId === 'string' ? u.toolCallId : ''
      const toolKind = typeof u.kind === 'string' ? u.kind : ''
      if (toolCallId) {
        if (agyToolMeta.size > 500) agyToolMeta.clear()
        agyToolMeta.set(toolCallId, { title, kind: toolKind, rawInput: u.rawInput })
      }
      emitEvent({
        type: 'agy_tool_start',
        toolCallId,
        title,
        kind: toolKind,
        paths: toolLocationPaths(u.locations),
      })
      return
    }
    if (kind === 'tool_call_update') {
      if (closingFinal) return
      const toolCallId = typeof u.toolCallId === 'string' ? u.toolCallId : ''
      const prevMeta = toolCallId ? agyToolMeta.get(toolCallId) : null
      const title = typeof u.title === 'string' ? u.title : (prevMeta?.title || '')
      if (isHarnessMcpToolEvent(title, u.rawInput ?? prevMeta?.rawInput)) return
      const status = typeof u.status === 'string' ? u.status : ''
      const terminal = status === 'completed' || status === 'failed'
      const extra = terminal ? extractAgyToolPayload(u, prevMeta) : {}
      if (terminal && toolCallId) agyToolMeta.delete(toolCallId)
      emitEvent({
        type: 'agy_tool_update',
        toolCallId,
        title,
        status,
        paths: toolLocationPaths(u.locations),
        ...extra,
      })
      return
    }
  }
}

/**
 * Absolute file paths an agy tool call names in its ACP `locations` (read_file, edit_file, write_file).
 * The mod walks them for nested CLAUDE.md files, as Claude Code's own Read/Edit/Write do.
 */
function toolLocationPaths(locations) {
  if (!Array.isArray(locations)) return []
  const out = []
  for (const loc of locations) {
    const p = loc && typeof loc === 'object' && typeof loc.path === 'string' ? loc.path : ''
    if (p && path.isAbsolute(p) && !out.includes(p)) out.push(p)
  }
  return out
}

function truncateHeadTail(text, maxChars) {
  if (typeof text !== 'string') return ''
  if (text.length <= maxChars) return text
  const omitted = text.length - maxChars
  const head = Math.floor(maxChars * 0.6)
  const tail = Math.max(0, maxChars - head)
  return `${text.slice(0, head)}\n...[truncated ${omitted} chars]...\n${text.slice(text.length - tail)}`
}

function inferAgyToolKind(u, prevKind) {
  if (typeof u.kind === 'string' && u.kind.trim()) return u.kind.trim()
  if (typeof prevKind === 'string' && prevKind.trim()) return prevKind.trim()
  if (Array.isArray(u.content) && u.content.some((c) => c && typeof c === 'object' && c.type === 'diff')) {
    return 'edit'
  }
  const raw = u.rawInput && typeof u.rawInput === 'object' ? u.rawInput : null
  if (raw) {
    if ('Replacement' in raw || 'OldString' in raw || 'Edits' in raw || 'Target' in raw) return 'edit'
    if ('Content' in raw || 'CodeContent' in raw) return 'write'
    if ('Query' in raw || 'SearchTerm' in raw || 'Url' in raw) return 'search'
    if ('Path' in raw || 'AbsolutePath' in raw) return 'read'
  }
  return ''
}

function extractAgyToolPayload(u, prevMeta) {
  const out = {}
  const kind = inferAgyToolKind(u, prevMeta?.kind)
  if (kind) out.kind = kind

  const rawIn = u.rawInput !== undefined ? u.rawInput : prevMeta?.rawInput
  if (rawIn !== undefined && rawIn !== null) {
    try {
      const serialized = typeof rawIn === 'string' ? rawIn : JSON.stringify(rawIn)
      if (serialized && serialized !== '{}') {
        out.input = truncateHeadTail(serialized, AGY_TOOL_INPUT_MAX_CHARS)
      }
    } catch { /* ignore */ }
  }

  let outputText = ''
  if (typeof u.rawOutput === 'string' && u.rawOutput.trim()) {
    outputText = u.rawOutput
  } else if (u.rawOutput && typeof u.rawOutput === 'object') {
    try { outputText = JSON.stringify(u.rawOutput) } catch { /* ignore */ }
  } else if (Array.isArray(u.content)) {
    const parts = []
    for (const c of u.content) {
      if (c && typeof c === 'object' && c.type === 'content' && c.content?.type === 'text' && typeof c.content.text === 'string') {
        parts.push(c.content.text)
      }
    }
    outputText = parts.join('\n')
  }
  if (outputText.trim()) {
    out.output = truncateHeadTail(outputText, AGY_TOOL_OUTPUT_MAX_CHARS)
  }

  if (Array.isArray(u.content)) {
    const diffs = []
    let remaining = AGY_TOOL_DIFF_MAX_CHARS
    for (const c of u.content) {
      if (!c || typeof c !== 'object' || c.type !== 'diff' || remaining <= 0) continue
      const oldText = typeof c.oldText === 'string' ? c.oldText : ''
      const newText = typeof c.newText === 'string' ? c.newText : ''
      const half = Math.max(200, Math.floor(remaining / 2))
      const boundedOld = truncateHeadTail(oldText, half)
      const boundedNew = truncateHeadTail(newText, half)
      remaining -= boundedOld.length + boundedNew.length
      diffs.push({
        ...(typeof c.path === 'string' && c.path ? { path: c.path } : {}),
        oldText: boundedOld,
        newText: boundedNew,
      })
    }
    if (diffs.length > 0) out.diffs = diffs
  }
  return out
}

function spawnAgy(cwd) {
  return new Promise((resolve, reject) => {
    agyStderrTail = ''
    agySupportsHttpMcp = false
    let agentName
    try {
      agentName = ensureCustomAgentDefinition()
    } catch (err) {
      reject(err)
      return
    }
    // agy approves its own tool calls, as antigravity:neon subagents do; Claude's mode is still
    // mirrored via session/set_mode, and any permission request agy still sends is answered by the
    // hooks module (handlePermissionRequest).
    const agyArgs = ['acp', '--agent', agentName, '--dangerously-skip-permissions']
    const child = spawn('agy', agyArgs, {
      cwd,
      env: buildAgyEnv(),
      stdio: ['pipe', 'pipe', 'pipe'],
    })
    agyChild = child
    let settled = false
    child.on('error', (err) => {
      if (!settled) {
        settled = true
        reject(err)
      }
      if (agyChild !== child) return
      rejectAllAgyPending(new Error(`agy acp spawn error: ${err.message}`))
      if (!shuttingDown) {
        emitEvent({ type: 'error', message: `agy acp spawn error: ${err.message}` })
      }
    })
    child.stdin.on('error', (err) => {
      if (agyChild !== child) return
      const transportErr = new Error(`agy acp stdin error: ${err.message}`)
      rejectAllAgyPending(transportErr)
      if (!shuttingDown) {
        emitEvent({ type: 'error', message: transportErr.message })
      }
    })
    child.stderr.on('data', (d) => {
      if (agyChild !== child) return
      agyStderrTail = `${agyStderrTail}${d.toString('utf8')}`.slice(-4000)
    })
    const rl = readline.createInterface({ input: child.stdout })
    rl.on('line', (line) => {
      if (agyChild !== child) return
      if (!line.trim()) return
      let msg
      try {
        msg = JSON.parse(line)
      } catch {
        return
      }
      handleAgyMessage(msg)
    })
    child.on('exit', (code, signal) => {
      if (agyChild !== child) return
      const detail = agyStderrTail.trim() ? `: ${agyStderrTail.trim().slice(-400)}` : ''
      const err = new Error(`agy acp exited (code=${code ?? 'null'}, signal=${signal ?? 'null'})${detail}`)
      rejectAllAgyPending(err)
      cancelAllPendingMcp('agy acp exited')
      pendingPermissions.clear()
      finishClosingFinal(false, null)
      agyChild = null
      agySupportsHttpMcp = false
      agySessionId = null
      agyAdditionalDirectories = []
      agyCurrentModelId = null
      agyCurrentMode = null
      activePromptRpcId = null
      inFlightPromptPromises.clear()
      cancelling = false
      if (!shuttingDown) {
        emitEvent({ type: 'error', message: err.message })
      }
    })
    setImmediate(() => {
      if (!settled) {
        settled = true
        resolve()
      }
    })
  })
}

async function initializeAgyProcess(cwd) {
  await spawnAgy(cwd)
  const initRes = await sendAgyRpc('initialize', {
    protocolVersion: 1,
    clientCapabilities: {},
    clientInfo: { name: 'claude-code-antigravity-plugin', version: PLUGIN_VERSION },
  }, START_TIMEOUT_MS)
  const caps = initRes && typeof initRes === 'object' ? initRes.agentCapabilities : null
  const httpCap = Boolean(caps?.mcpCapabilities?.http || caps?.mcp_capabilities?.http)
  agySupportsHttpMcp = httpCap
  if (currentTools.length > 0 && !agySupportsHttpMcp) {
    throw new Error(
      'Installed agy acp server does not advertise HTTP MCP support (mcpCapabilities.http); upgrade agy to 1.5.26 or newer to use the Claude-harness MCP bridge.',
    )
  }
}

function mcpServersParam() {
  if (!mcpUrl || !agySupportsHttpMcp) return []
  return [{
    type: 'http',
    name: 'claude_harness',
    url: mcpUrl,
    headers: [{ name: 'Authorization', value: `Bearer ${token}` }],
  }]
}

// agy keeps a session's appended system prompt only in the process that created it:
// session/resume without `_meta` comes back with none (no CLAUDE.md, output style or
// tool mapping), so every resume re-sends it.
function systemPromptMeta(systemPromptAppend) {
  return systemPromptAppend
    ? { _meta: { antigravity: { systemPrompt: { append: systemPromptAppend } } } }
    : {}
}

function additionalDirsParam(dirs = agyAdditionalDirectories) {
  const clean = Array.isArray(dirs)
    ? [...new Set(dirs.filter((d) => typeof d === 'string' && d.trim()).map((d) => d.trim()))]
    : []
  return clean.length > 0 ? { additionalDirectories: clean } : {}
}

async function createOrResumeAgySession({ cwd, additionalDirectories, resumeSessionId, modelId, mode, systemPromptAppend }) {
  let resumed = false
  agyCwd = cwd
  agyAdditionalDirectories = Array.isArray(additionalDirectories)
    ? [...new Set(additionalDirectories.filter((d) => typeof d === 'string' && d.trim()).map((d) => d.trim()))]
    : []
  agyToolMeta.clear()
  activeTurnLastMessageId = null
  if (resumeSessionId) {
    try {
      const res = await sendAgyRpc('session/resume', {
        sessionId: resumeSessionId,
        cwd,
        ...additionalDirsParam(),
        mcpServers: mcpServersParam(),
        ...systemPromptMeta(systemPromptAppend),
      })
      agySessionId = (res && typeof res.sessionId === 'string' && res.sessionId) || resumeSessionId
      agyCurrentModelId = res?.models?.currentModelId || null
      agyCurrentMode = res?.modes?.currentModeId || null
      resumed = true
    } catch {
      resumed = false
    }
  }
  if (!resumed) {
    const params = {
      cwd,
      ...additionalDirsParam(),
      mcpServers: mcpServersParam(),
      ...systemPromptMeta(systemPromptAppend),
    }
    const created = await sendAgyRpc('session/new', params)
    if (!created || typeof created.sessionId !== 'string') {
      throw new Error('agy acp session/new returned no sessionId')
    }
    agySessionId = created.sessionId
    agyCurrentModelId = created?.models?.currentModelId || null
    agyCurrentMode = created?.modes?.currentModeId || null
  }
  if (modelId && modelId !== agyCurrentModelId) {
    await sendAgyRpc('session/set_model', { sessionId: agySessionId, modelId })
    agyCurrentModelId = modelId
  }
  if (mode && mode !== agyCurrentMode) {
    await sendAgyRpc('session/set_mode', { sessionId: agySessionId, modeId: mode })
    agyCurrentMode = mode
  }
  return { sessionId: agySessionId, resumed }
}

function waitForPromiseWithTimeout(promise, ms) {
  return new Promise((resolve) => {
    let done = false
    const finish = (outcome) => {
      if (done) return
      done = true
      clearTimeout(t)
      resolve(outcome)
    }
    const t = setTimeout(() => finish('timed_out'), ms)
    promise.then(() => finish('settled'), () => finish('settled'))
  })
}

function retireAgyChild(reason) {
  const child = agyChild
  agyChild = null
  agySupportsHttpMcp = false
  agySessionId = null
  agyCwd = null
  agyAdditionalDirectories = []
  finishClosingFinal(false, null)
  compactFork = null
  sideForks.clear()
  agyCurrentModelId = null
  agyCurrentMode = null
  activePromptRpcId = null
  inFlightPromptPromises.clear()
  cancelling = false
  bufferedEvents.length = 0
  agyToolMeta.clear()
  activeTurnLastMessageId = null
  rejectAllAgyPending(new Error(reason))
  cancelAllPendingMcp(reason)
  pendingPermissions.clear()
  if (child && !child.killed) {
    try { child.kill('SIGTERM') } catch { /* ignore */ }
  }
}

function dispatchAgyPromptRpc(seq, promptBlocks, ownerChild) {
  const rpcId = agyNextRpcId++
  // Advance activePromptRpcId BEFORE sending so any superseded prompt resolving immediately
  // (as agy acp does on mid-turn steering) does not emit a premature turn_done.
  activePromptRpcId = rpcId
  const p = new Promise((resolve, reject) => {
    const timer = PROMPT_TIMEOUT_MS > 0
      ? setTimeout(() => {
          if (!agyPendingRpc.has(rpcId)) return
          agyPendingRpc.delete(rpcId)
          if (activePromptRpcId !== rpcId) return
          if (agyChild === ownerChild && agySessionId) {
            sendAgyRaw({
              jsonrpc: '2.0',
              method: 'session/cancel',
              params: { sessionId: agySessionId },
            })
          }
          cancelAllPendingMcp('Prompt timed out')
          cancelAllPendingPermissions()
          reject(new Error(`agy acp session/prompt timed out after ${PROMPT_TIMEOUT_MS}ms`))
        }, PROMPT_TIMEOUT_MS)
      : null
    agyPendingRpc.set(rpcId, { resolve, reject, timer })
    const ok = sendAgyRaw({
      jsonrpc: '2.0',
      id: rpcId,
      method: 'session/prompt',
      params: { sessionId: agySessionId, prompt: promptBlocks },
    })
    if (!ok) {
      const entry = agyPendingRpc.get(rpcId)
      if (entry) {
        if (entry.timer) clearTimeout(entry.timer)
        agyPendingRpc.delete(rpcId)
      }
      reject(new Error('agy acp stdin unavailable for session/prompt'))
    }
  })

  let settledPromise
  settledPromise = p.then((res) => {
    if (activePromptRpcId !== rpcId) return
    activePromptRpcId = null
    const stopReason = typeof res?.stopReason === 'string' ? res.stopReason : 'end_turn'
    if (closingFinal && closingFinal.turnSeq === seq) {
      const ok = !closingFinal.aborted && stopReason === 'end_turn' && Boolean(activeTurnLastMessageId)
      finishClosingFinal(ok, ok ? activeTurnLastMessageId : null)
      if (!pausedForMcp && mcpBatchQueue.length > 0) {
        rejectQueuedMcpCalls('Active Claude Code turn already ended.')
      }
      return
    }
    emitEvent({
      type: 'turn_done',
      turnSeq: seq,
      stopReason,
      usage: res?.usage && typeof res.usage === 'object' ? res.usage : null,
      ...(activeTurnLastMessageId ? { lastMessageId: activeTurnLastMessageId } : {}),
    })
    if (!pausedForMcp && mcpBatchQueue.length > 0) {
      rejectQueuedMcpCalls('Active Claude Code turn already ended.')
    }
  }).catch((err) => {
    if (activePromptRpcId !== rpcId) return
    activePromptRpcId = null
    if (closingFinal && closingFinal.turnSeq === seq) {
      finishClosingFinal(false, null)
      if (!pausedForMcp && mcpBatchQueue.length > 0) {
        rejectQueuedMcpCalls('Active Claude Code turn already ended.')
      }
      return
    }
    // If an earlier superseded prompt is still running when a steer RPC fails, cancel it
    // immediately so the next turn waits for it to drain (or retires the transport).
    if (inFlightPromptPromises.size > 1 && agyChild === ownerChild && agySessionId) {
      cancelling = true
      sendAgyRaw({
        jsonrpc: '2.0',
        method: 'session/cancel',
        params: { sessionId: agySessionId },
      })
      cancelAllPendingMcp('Steer failed')
      cancelAllPendingPermissions()
    }
    emitEvent({
      type: 'turn_error',
      turnSeq: seq,
      message: err instanceof Error ? err.message : String(err),
    })
    if (!pausedForMcp && mcpBatchQueue.length > 0) {
      rejectQueuedMcpCalls('Active Claude Code turn already ended.')
    }
  }).finally(() => {
    inFlightPromptPromises.delete(settledPromise)
  })
  inFlightPromptPromises.add(settledPromise)
}

/**
 * Stops the running compaction fork: cancels its prompt and fails the compaction with `reason`.
 * If agy does not settle the fork's prompt within CANCEL_WAIT_MS, the fork's RPC is failed locally
 * and the agy transport retired (an `error` event tells the hooks module), so a fork that ignores
 * cancellation can never hold the command chain and block the next turn.
 */
function abortCompactFork(reason) {
  const fork = compactFork
  if (!fork || fork.abortReason) return
  fork.abortReason = reason
  sendAgyRaw({ jsonrpc: '2.0', method: 'session/cancel', params: { sessionId: fork.sessionId } })
  const ownerChild = agyChild
  const t = setTimeout(() => {
    if (compactFork !== fork || fork.promptRpcId === null) return
    const pending = agyPendingRpc.get(fork.promptRpcId)
    if (!pending) return
    agyPendingRpc.delete(fork.promptRpcId)
    if (pending.timer) clearTimeout(pending.timer)
    pending.reject(new Error(`${reason}; the fork did not acknowledge cancellation`))
    if (agyChild === ownerChild) {
      retireAgyChild('Compaction fork did not acknowledge cancellation')
      writeOut({ type: 'error', message: 'Antigravity ACP transport retired: the compaction fork did not acknowledge cancellation' })
    }
  }, CANCEL_WAIT_MS)
  if (typeof t.unref === 'function') t.unref()
}

/**
 * Writes a compaction summary from the live main session's full context: forks the ACP
 * session (`session/fork`), prompts the fork, collects its reply, and closes it. The main
 * session is left untouched; the hooks module reseeds it with the summary afterwards.
 */
async function runCompactFork(cmd) {
  const reqId = typeof cmd.reqId === 'number' ? cmd.reqId : 0
  const fail = (message) => writeOut({ type: 'compact_done', reqId, ok: false, message })
  if (pendingCompactAbort === reqId) {
    pendingCompactAbort = null
    fail('compaction was cancelled')
    return
  }
  if (!agyChild || !agySessionId) {
    fail('agy acp session is not initialized')
    return
  }
  // Cancel any in-flight or MCP-paused prompt before forking (e.g. a turn the to-human message
  // tool just closed, or a mid-turn auto-compact between tool_use steps) so the fork sees a clean
  // session state and never hangs on an open MCP HTTP call.
  if (activePromptRpcId !== null || inFlightPromptPromises.size > 0) {
    cancelling = true
    promptGeneration += 1
    sendAgyRaw({ jsonrpc: '2.0', method: 'session/cancel', params: { sessionId: agySessionId } })
    cancelAllPendingMcp('Compacting')
    cancelAllPendingPermissions()
    if (inFlightPromptPromises.size > 0) {
      const outcome = await waitForPromiseWithTimeout(
        Promise.allSettled([...inFlightPromptPromises]),
        CANCEL_WAIT_MS,
      )
      if (outcome === 'timed_out') {
        fail('the previous Neon ACP prompt did not acknowledge cancellation')
        return
      }
    }
    cancelling = false
    bufferedEvents.length = 0
  }
  const ownerChild = agyChild
  let forkId = null
  try {
    const forked = await sendAgyRpc('session/fork', {
      sessionId: agySessionId,
      cwd: agyCwd || process.cwd(),
      ...additionalDirsParam(),
      mcpServers: [],
    })
    forkId = forked && typeof forked.sessionId === 'string' ? forked.sessionId : null
    if (!forkId) throw new Error('agy acp session/fork returned no sessionId')
    const fork = { sessionId: forkId, reqId, text: '', used: null, abortReason: null, promptRpcId: null }
    compactFork = fork
    const forkModel = forked?.models?.currentModelId || agyCurrentModelId
    if (typeof cmd.modelId === 'string' && cmd.modelId && cmd.modelId !== forkModel) {
      try {
        await sendAgyRpc('session/set_model', { sessionId: forkId, modelId: cmd.modelId })
      } catch {
        // keep the main session's model
      }
    }
    if (pendingCompactAbort === reqId) {
      pendingCompactAbort = null
      abortCompactFork('compaction was cancelled')
    }
    const promptBlocks = Array.isArray(cmd.prompt) ? cmd.prompt : []
    const promptPromise = sendAgyRpc('session/prompt', { sessionId: forkId, prompt: promptBlocks }, PROMPT_TIMEOUT_MS)
    fork.promptRpcId = agyNextRpcId - 1
    const res = await promptPromise
    if (fork.abortReason) throw new Error(fork.abortReason)
    const stopReason = typeof res?.stopReason === 'string' ? res.stopReason : 'end_turn'
    // A summary cut short (max_tokens, refusal, cancelled) would replace the whole transcript with
    // a partial one: only a completed reply counts.
    if (stopReason !== 'end_turn') {
      throw new Error(`the compaction fork stopped with ${stopReason} before finishing its summary`)
    }
    const text = fork.text
    if (!text.trim()) throw new Error('the compaction fork returned no summary text')
    writeOut({
      type: 'compact_done',
      reqId,
      ok: true,
      text,
      stopReason,
      usage: res?.usage && typeof res.usage === 'object' ? res.usage : null,
      forkUsed: fork.used,
    })
  } catch (err) {
    fail(err instanceof Error ? err.message : String(err))
  } finally {
    compactFork = null
    if (pendingCompactAbort === reqId) pendingCompactAbort = null
    if (forkId && agyChild === ownerChild) {
      sendAgyRpc('session/close', { sessionId: forkId }).catch(() => {})
    }
  }
}

function controlInfo() {
  return controlUrl ? { url: controlUrl, token: controlToken } : null
}

/**
 * Stops a side fork: cancels its prompt and records why. A fork that ignores the cancel has its
 * prompt RPC failed locally after CANCEL_WAIT_MS; the agy transport is left alone, since the main
 * session lives in the same process and a side question must never cost it.
 */
function abortSideFork(fork, reason) {
  if (!fork || fork.abortReason) return
  fork.abortReason = reason
  sendAgyRaw({ jsonrpc: '2.0', method: 'session/cancel', params: { sessionId: fork.sessionId } })
  const t = setTimeout(() => {
    if (fork.promptRpcId === null) return
    const pending = agyPendingRpc.get(fork.promptRpcId)
    if (!pending) return
    agyPendingRpc.delete(fork.promptRpcId)
    if (pending.timer) clearTimeout(pending.timer)
    pending.reject(new Error(`${reason}; the fork did not acknowledge cancellation`))
  }, CANCEL_WAIT_MS)
  if (typeof t.unref === 'function') t.unref()
}

/**
 * Answers one side request from the live main session's full context: forks it (`session/fork`,
 * no MCP servers), prompts the fork, collects its reply, closes it. Runs beside a main prompt in
 * flight (agy forks a session mid-run and the main run goes on), never through the command chain.
 * A fork that reaches for a tool is stopped: its text so far stands, else the request fails.
 */
async function runSideFork(body) {
  if (!agyChild || !agySessionId) {
    return { ok: false, message: 'agy acp session is not initialized' }
  }
  const promptBlocks = Array.isArray(body?.prompt) ? body.prompt : []
  if (promptBlocks.length === 0) return { ok: false, message: 'empty side prompt' }
  const ownerChild = agyChild
  let fork = null
  try {
    const forked = await sendAgyRpc('session/fork', {
      sessionId: agySessionId,
      cwd: agyCwd || process.cwd(),
      ...additionalDirsParam(),
      mcpServers: [],
    })
    const forkId = forked && typeof forked.sessionId === 'string' ? forked.sessionId : null
    if (!forkId) throw new Error('agy acp session/fork returned no sessionId')
    fork = { sessionId: forkId, text: '', used: null, abortReason: null, promptRpcId: null }
    sideForks.set(forkId, fork)
    const forkModel = forked?.models?.currentModelId || agyCurrentModelId
    if (typeof body.modelId === 'string' && body.modelId && body.modelId !== forkModel) {
      try {
        await sendAgyRpc('session/set_model', { sessionId: forkId, modelId: body.modelId })
      } catch {
        // keep the main session's model
      }
    }
    const promptPromise = sendAgyRpc('session/prompt', { sessionId: forkId, prompt: promptBlocks }, SIDE_FORK_TIMEOUT_MS)
    fork.promptRpcId = agyNextRpcId - 1
    let res = null
    try {
      res = await promptPromise
    } catch (err) {
      if (!fork.abortReason) throw err
    }
    const text = fork.text
    // Only a completed reply counts: text cut off by a tool call, max_tokens or a refusal would be
    // handed to the engine as a finished answer, and for a summary it would replace real rows.
    if (fork.abortReason) throw new Error(fork.abortReason)
    const stopReason = typeof res?.stopReason === 'string' ? res.stopReason : 'end_turn'
    if (stopReason !== 'end_turn') throw new Error(`Neon stopped with ${stopReason} before finishing its answer`)
    if (!text.trim()) throw new Error('Neon returned no text')
    return {
      ok: true,
      text,
      stopReason,
      usage: res?.usage && typeof res.usage === 'object' ? res.usage : null,
      used: fork.used,
    }
  } catch (err) {
    if (fork && !fork.abortReason && err instanceof Error && /timed out/.test(err.message)) {
      abortSideFork(fork, err.message)
    }
    return { ok: false, message: err instanceof Error ? err.message : String(err) }
  } finally {
    if (fork) {
      sideForks.delete(fork.sessionId)
      if (agyChild === ownerChild) sendAgyRpc('session/close', { sessionId: fork.sessionId }).catch(() => {})
    }
  }
}

/**
 * Forks the live main session for a Claude `/branch`: the branch gets its own ACP session holding
 * the same context, which its own driver later resumes. Only between turns: a fork taken mid-run
 * would carry a half-finished turn into the branch.
 */
async function forkMainSession(body) {
  if (!agyChild || !agySessionId) return { ok: false, message: 'agy acp session is not initialized' }
  if (activePromptRpcId !== null || inFlightPromptPromises.size > 0) {
    return { ok: false, message: 'a main prompt is running' }
  }
  const messageId = typeof body?.messageId === 'string' && body.messageId.trim() ? body.messageId.trim() : null
  const forked = await sendAgyRpc('session/fork', {
    sessionId: agySessionId,
    cwd: agyCwd || process.cwd(),
    ...additionalDirsParam(),
    mcpServers: mcpServersParam(),
    ...(messageId ? { _meta: { jetbrains: { air: { fork: { messageId } } } } } : {}),
  })
  const forkId = forked && typeof forked.sessionId === 'string' ? forked.sessionId : null
  if (!forkId) return { ok: false, message: 'agy acp session/fork returned no sessionId' }
  return { ok: true, sessionId: forkId }
}

async function handleCommand(cmd) {
  try {
    if (cmd.type === 'init') {
      if (Array.isArray(cmd.tools)) {
        currentTools = cmd.tools
        currentToolNames = new Set(cmd.tools.map((t) => t.name))
      }
      if (!httpServer) {
        await startHttpMcpServer()
      }
      if (!agyChild) {
        await initializeAgyProcess(cmd.cwd)
      }
      const { sessionId, resumed } = await createOrResumeAgySession({
        cwd: cmd.cwd,
        additionalDirectories: cmd.additionalDirectories,
        resumeSessionId: cmd.resumeSessionId || null,
        modelId: cmd.modelId || 'gemini-4-neon-high',
        mode: cmd.mode || 'default',
        systemPromptAppend: cmd.systemPromptAppend || null,
      })
      writeOut({ type: 'ready', sessionId, resumed, control: controlInfo() })
      return
    }

    if (cmd.type === 'set_tools') {
      if (Array.isArray(cmd.tools)) {
        currentTools = cmd.tools
        currentToolNames = new Set(cmd.tools.map((t) => t.name))
      }
      return
    }

    if (cmd.type === 'set_mode') {
      const reqId = typeof cmd.reqId === 'number' ? cmd.reqId : 0
      const targetMode = typeof cmd.mode === 'string' ? cmd.mode : ''
      if (!agyChild || !agySessionId) {
        writeOut({ type: 'mode_set', reqId, ok: false, message: 'agy acp session is not initialized' })
        return
      }
      try {
        if (targetMode && targetMode !== agyCurrentMode) {
          await sendAgyRpc('session/set_mode', { sessionId: agySessionId, modeId: targetMode })
          agyCurrentMode = targetMode
        }
        writeOut({ type: 'mode_set', reqId, ok: true })
      } catch (err) {
        agyCurrentMode = null
        writeOut({
          type: 'mode_set',
          reqId,
          ok: false,
          message: err instanceof Error ? err.message : String(err),
        })
      }
      return
    }

    if (cmd.type === 'reset_session') {
      promptGeneration += 1
      cancelling = true
      finishClosingFinal(false, null)
      if (agySessionId && (activePromptRpcId !== null || inFlightPromptPromises.size > 0)) {
        sendAgyRaw({
          jsonrpc: '2.0',
          method: 'session/cancel',
          params: { sessionId: agySessionId },
        })
      }
      cancelAllPendingMcp('Session reset')
      cancelAllPendingPermissions()
      if (inFlightPromptPromises.size > 0) {
        const outcome = await waitForPromiseWithTimeout(
          Promise.allSettled([...inFlightPromptPromises]),
          CANCEL_WAIT_MS,
        )
        if (outcome === 'timed_out') {
          retireAgyChild('Previous Antigravity ACP prompt did not acknowledge cancellation during reset')
        }
      }
      cancelling = false
      bufferedEvents.length = 0
      if (!agyChild) {
        await initializeAgyProcess(cmd.cwd)
      }
      const { sessionId } = await createOrResumeAgySession({
        cwd: cmd.cwd,
        additionalDirectories: cmd.additionalDirectories ?? agyAdditionalDirectories,
        resumeSessionId: null,
        modelId: cmd.modelId || 'gemini-4-neon-high',
        mode: cmd.mode || 'default',
        systemPromptAppend: cmd.systemPromptAppend || null,
      })
      writeOut({ type: 'ready', sessionId, resumed: false, control: controlInfo() })
      return
    }

    if (cmd.type === 'compact') {
      await runCompactFork(cmd)
      return
    }

    if (cmd.type === 'compact_cancel') {
      const reqId = typeof cmd.reqId === 'number' ? cmd.reqId : 0
      if (compactFork && compactFork.reqId === reqId) {
        abortCompactFork('compaction was cancelled')
      } else {
        pendingCompactAbort = reqId
      }
      return
    }

    if (cmd.type === 'prompt') {
      const seq = typeof cmd.turnSeq === 'number' ? cmd.turnSeq : activeTurnSeq + 1
      if (!agyChild || !agySessionId) {
        writeOut({ type: 'turn_error', turnSeq: seq, message: 'agy acp session is not initialized' })
        return
      }
      const myGen = typeof cmd._gen === 'number' ? cmd._gen : ++promptGeneration
      if (myGen !== promptGeneration) {
        return
      }

      // If any previous prompt (including superseded steers) is still settling, cancel and wait
      // for ALL in-flight prompts to drain BEFORE advancing activeTurnSeq.
      if (inFlightPromptPromises.size > 0 || activePromptRpcId !== null) {
        cancelling = true
        finishClosingFinal(false, null)
        sendAgyRaw({
          jsonrpc: '2.0',
          method: 'session/cancel',
          params: { sessionId: agySessionId },
        })
        cancelAllPendingMcp('Superseded by next prompt')
        cancelAllPendingPermissions()
        if (inFlightPromptPromises.size > 0) {
          const outcome = await waitForPromiseWithTimeout(
            Promise.allSettled([...inFlightPromptPromises]),
            CANCEL_WAIT_MS,
          )
          if (outcome === 'timed_out') {
            retireAgyChild('Previous Antigravity ACP prompt did not acknowledge cancellation')
            writeOut({
              type: 'turn_error',
              turnSeq: seq,
              message: 'Previous Antigravity ACP prompt did not acknowledge cancellation; transport reset. Please retry.',
            })
            return
          }
        }
        if (myGen !== promptGeneration || !agyChild || !agySessionId) {
          return
        }
        bufferedEvents.length = 0
      }

      try {
        if (cmd.modelId && cmd.modelId !== agyCurrentModelId) {
          await sendAgyRpc('session/set_model', { sessionId: agySessionId, modelId: cmd.modelId })
          // Always record the acknowledged model BEFORE checking cancellation so cache never drifts.
          agyCurrentModelId = cmd.modelId
          if (myGen !== promptGeneration) return
        }
        if (cmd.mode && cmd.mode !== agyCurrentMode) {
          await sendAgyRpc('session/set_mode', { sessionId: agySessionId, modeId: cmd.mode })
          // Always record the acknowledged mode BEFORE checking cancellation so cache never drifts.
          agyCurrentMode = cmd.mode
          if (myGen !== promptGeneration) return
        }
      } catch (err) {
        // Mode/model state on agy may be uncertain after a failed transition; force re-sync next turn.
        if (cmd.mode && cmd.mode !== agyCurrentMode) agyCurrentMode = null
        if (myGen !== promptGeneration) return
        writeOut({
          type: 'turn_error',
          turnSeq: seq,
          message: err instanceof Error ? err.message : String(err),
        })
        return
      }

      if (myGen !== promptGeneration || !agyChild || !agySessionId) return

      cancelling = false
      activeTurnSeq = seq
      activeTurnLastMessageId = null
          const promptBlocks = Array.isArray(cmd.prompt) ? cmd.prompt : []
      dispatchAgyPromptRpc(seq, promptBlocks, agyChild)
      writeOut({ type: 'prompt_active', turnSeq: seq })
      return
    }

    if (cmd.type === 'steer') {
      const steerId = typeof cmd.steerId === 'string' ? cmd.steerId : ''
      const reqSeq = typeof cmd.turnSeq === 'number' ? cmd.turnSeq : -1
      const rejectSteer = (reason) => {
        writeOut({ type: 'steer_rejected', turnSeq: reqSeq, steerId, reason })
      }
      if (!agyChild || !agySessionId) {
        rejectSteer('session not initialized')
        return
      }
      if (cancelling || closingFinal) {
        rejectSteer('turn is cancelling')
        return
      }
      if (pausedForMcp) {
        rejectSteer('turn paused for host MCP tool')
        return
      }
      if (activePromptRpcId === null || reqSeq !== activeTurnSeq) {
        rejectSteer('no matching active prompt')
        return
      }
      // Keep the superseded prompt's RPC & timer tracked in inFlightPromptPromises until it
      // settles, so a failing steer never loses track of a still-running earlier prompt.
      const promptBlocks = Array.isArray(cmd.prompt) ? cmd.prompt : []
      writeOut({ type: 'steer_accepted', turnSeq: activeTurnSeq, steerId })
      dispatchAgyPromptRpc(activeTurnSeq, promptBlocks, agyChild)
      return
    }

    if (cmd.type === 'mcp_tool_result') {
      if (cmd.closingFinal === true) {
        const turnSeq = typeof cmd.turnSeq === 'number' ? cmd.turnSeq : activeTurnSeq
        if (!agyChild || !agySessionId || activePromptRpcId === null || cancelling) {
          resolveMcpCall(String(cmd.callId || ''), cmd.content, Boolean(cmd.isError))
          writeOut({ type: 'final_settled', turnSeq, ok: false })
          return
        }
        const cf = { turnSeq, timer: null, aborted: false, settled: false }
        closingFinal = cf
        activeTurnLastMessageId = null
        cf.timer = setTimeout(() => {
          if (closingFinal === cf) {
            abortClosingFinal('Final message settle timed out')
          }
        }, FINAL_SETTLE_TIMEOUT_MS)
        if (typeof cf.timer.unref === 'function') cf.timer.unref()
        // Enforce non-mutating Plan mode BEFORE releasing the final MCP result so agy cannot
        // mutate workspace files under --dangerously-skip-permissions during the settle window.
        if (agyCurrentMode !== 'plan') {
          try {
            await sendAgyRpc('session/set_mode', { sessionId: agySessionId, modeId: 'plan' }, FINAL_SETTLE_TIMEOUT_MS)
            agyCurrentMode = 'plan'
          } catch {
            agyCurrentMode = null
            // Cancel BEFORE resolving MCP (abortClosingFinal sends session/cancel and fails pending MCP calls).
            abortClosingFinal('Could not enter plan mode before settling final message')
            return
          }
        }
        if (closingFinal !== cf || cf.aborted || cf.settled || !agyChild || !agySessionId || activePromptRpcId === null || cancelling) {
          if (closingFinal === cf && !cf.settled) {
            abortClosingFinal('Final message settle interrupted')
          } else {
            resolveMcpCall(String(cmd.callId || ''), [{ type: 'text', text: 'Final message settle interrupted' }], true)
          }
          return
        }
        // Only messageIds produced AFTER releasing the final MCP result may checkpoint this turn.
        activeTurnLastMessageId = null
        resolveMcpCall(String(cmd.callId || ''), cmd.content, Boolean(cmd.isError))
        return
      }
      resolveMcpCall(String(cmd.callId || ''), cmd.content, Boolean(cmd.isError))
      return
    }

    if (cmd.type === 'permission_response') {
      const entry = pendingPermissions.get(cmd.reqId)
      if (!entry) return
      pendingPermissions.delete(cmd.reqId)
      const outcome = typeof cmd.optionId === 'string' && cmd.optionId
        ? { outcome: 'selected', optionId: cmd.optionId }
        : { outcome: 'cancelled' }
      sendAgyRaw({ jsonrpc: '2.0', id: entry.id, result: { outcome } })
      return
    }

    if (cmd.type === 'cancel') {
      cancelling = true
      promptGeneration += 1
      finishClosingFinal(false, null)
      if (agySessionId) {
        sendAgyRaw({
          jsonrpc: '2.0',
          method: 'session/cancel',
          params: { sessionId: agySessionId },
        })
      }
      cancelAllPendingMcp('Cancelled by user')
      cancelAllPendingPermissions()
      return
    }

    if (cmd.type === 'shutdown') {
      shutdown(0)
    }
  } catch (err) {
    writeOut({ type: 'error', message: err instanceof Error ? err.message : String(err) })
  }
}

function shutdown(code = 0) {
  if (shuttingDown) return
  shuttingDown = true
  cancelling = true
  promptGeneration += 1
  finishClosingFinal(false, null)
  cancelAllPendingMcp('Driver shutting down')
  cancelAllPendingPermissions()
  rejectAllAgyPending(new Error('Driver shutting down'))
  inFlightPromptPromises.clear()
  if (httpServer) {
    try { httpServer.close() } catch { /* ignore */ }
    httpServer = null
  }
  if (agyChild && !agyChild.killed) {
    try { agyChild.kill('SIGTERM') } catch { /* ignore */ }
  }
  setTimeout(() => process.exit(code), 50).unref()
}

const stdinRl = readline.createInterface({ input: process.stdin })
stdinRl.on('line', (line) => {
  if (!line.trim()) return
  let cmd
  try {
    cmd = JSON.parse(line)
  } catch {
    return
  }
  if (cmd.type === 'init' || cmd.type === 'prompt' || cmd.type === 'reset_session' || cmd.type === 'compact') {
    // Anything queued behind a running compaction fork means the hooks module stopped waiting for
    // it (its compaction hook was aborted): stop the fork rather than block the next turn.
    if (compactFork) abortCompactFork('compaction was superseded by the next command')
    if (cmd.type === 'prompt') {
      cmd = { ...cmd, _gen: ++promptGeneration }
    }
    const nextCmd = cmd
    commandChain = commandChain.then(() => handleCommand(nextCmd), () => handleCommand(nextCmd))
  } else {
    void handleCommand(cmd)
  }
})
stdinRl.on('close', () => shutdown(0))
process.on('SIGTERM', () => shutdown(0))
process.on('SIGINT', () => shutdown(0))
