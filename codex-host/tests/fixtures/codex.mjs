#!/usr/bin/env node
// A stdio peer at the app-server boundary. No model, login, or workspace tools.
import { createInterface } from 'node:readline'
import { appendFileSync } from 'node:fs'

const mode = process.env.SERVER_MODE
const send = (message) => console.log(JSON.stringify(message))
const record = (event) => appendFileSync(process.env.TRACE, JSON.stringify(event) + '\n')
record(process.argv.slice(2))
let threadId,
  turn,
  n = 0
const notify = (method, params) => send({ method, params: { threadId, turnId: turn.id, ...params } })
const text = (delta, turnId = turn.id) => notify('item/agentMessage/delta', { itemId: 'msg', delta, turnId })
function complete(status = 'completed', error = null) {
  notify('turn/completed', { turn: { ...turn, status, error, completedAt: 1, durationMs: 200 } })
}
function tool(id, tool, args) {
  send({
    id,
    method: 'item/tool/call',
    params: { threadId, turnId: turn.id, callId: `c${id}`, namespace: null, tool, arguments: args },
  })
}
for await (const line of createInterface({ input: process.stdin })) {
  const request = JSON.parse(line)
  record(request)
  const { method, id, params } = request
  const respond = (result) => send({ id, result })
  switch (method) {
    case 'initialize':
      respond({ userAgent: 'test' })
      break
    case 'initialized':
      break
    case 'model/list': {
      const model = params.cursor ? 'gpt-6.3-astra' : 'gpt-6.2-sol'
      respond({ data: [{ id: model, model }], nextCursor: params.cursor || mode === 'missing' ? null : 'second' })
      break
    }
    case 'config/read':
      respond({ config: { mcp_servers: { catalog: { enabled: true } } } })
      break
    case 'thread/start':
    case 'thread/resume':
      threadId = mode === 'wrong-resume' ? 'unrelated' : (params.threadId ?? 'new')
      respond({
        thread: { id: threadId, turns: [] },
        cwd: params.cwd,
        model: params.model,
        modelProvider: 'openai',
        approvalPolicy: 'never',
        sandbox: { type: 'readOnly', networkAccess: false },
      })
      break
    case 'mcpServerStatus/list':
      respond({
        data: [{ name: 'catalog', runtimeStatus: mode === 'mcp' ? 'connected' : 'disabled', tools: {} }],
        nextCursor: null,
      })
      break
    case 'turn/start': {
      turn = {
        id: `turn${++n}`,
        status: 'inProgress',
        items: [],
        itemsView: 'full',
        error: null,
        clientTurnId: null,
        rootTurnId: null,
        startedAt: 1,
        completedAt: null,
        durationMs: null,
      }
      // Notifications may already be queued when the client receives the start response.
      text('δ')
      respond({ turn })
      text('stale', 'turn0')
      if (mode === 'duplicate') {
        tool(61, 'read_ticket', {})
        tool(61, 'read_ticket', {})
        complete()
        break
      }
      if (mode === 'event-error') {
        notify('error', { error: { message: 'terminal failure' }, willRetry: false })
        complete()
        break
      }
      if (mode === 'crash') process.exit(9)
      if (mode === 'failed') {
        complete('failed', { message: 'model rejected input', codexErrorInfo: null, additionalDetails: null })
        break
      }
      if (mode === 'reroute') {
        notify('model/rerouted', { fromModel: params.model, toModel: 'other', reason: 'unknown' })
        break
      }
      if (mode === 'unknown-tool') {
        tool(61, 'not_allowed', {})
        break
      }
      if (mode === 'calls' && n === 1) {
        tool(61, 'read_ticket', { ticket: 9 })
        tool('62', 'read_ticket', { ticket: 10 })
        break
      }
      text(params.model)
      complete()
      break
    }
    case 'turn/interrupt':
      respond({})
      break
    case undefined: {
      if (id !== 61) break
      const last = {
        totalTokens: 108,
        inputTokens: 100,
        cachedInputTokens: 40,
        cacheWriteInputTokens: 0,
        outputTokens: 8,
        reasoningOutputTokens: 3,
      }
      notify('thread/tokenUsage/updated', {
        tokenUsage: { last, total: { ...last, inputTokens: 4700 }, modelContextWindow: 700000 },
      })
      text('done')
      complete()
      break
    }
    default:
      send({ id, error: { code: -32601, message: `Unknown ${method}` } })
  }
}
