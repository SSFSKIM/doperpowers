import test from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdtempSync, readFileSync, writeFileSync, chmodSync, rmSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import readline from 'node:readline'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const DRIVER_PATH = path.resolve(__dirname, '../scripts/agy-main-driver.mjs')

function createFakeAgyDir(scriptBody) {
  const dir = mkdtempSync(path.join(os.tmpdir(), 'fake-agy-'))
  const agyPath = path.join(dir, 'agy')
  writeFileSync(agyPath, `#!/usr/bin/env node\n${scriptBody}\n`, 'utf8')
  chmodSync(agyPath, 0o755)
  return dir
}

function startDriver(fakeBinDir, extraEnv = {}) {
  const child = spawn(process.execPath, [DRIVER_PATH], {
    env: {
      ...process.env,
      PATH: `${fakeBinDir}:${process.env.PATH || ''}`,
      AGY_MAIN_AGENT_DIR: path.join(fakeBinDir, 'agents'),
      ...extraEnv,
    },
    stdio: ['pipe', 'pipe', 'pipe'],
  })
  const rl = readline.createInterface({ input: child.stdout })
  const events = []
  const waiters = []
  rl.on('line', (line) => {
    if (!line.trim()) return
    let ev
    try { ev = JSON.parse(line) } catch { return }
    const idx = waiters.findIndex((w) => w.pred(ev))
    if (idx >= 0) {
      const [w] = waiters.splice(idx, 1)
      clearTimeout(w.timer)
      w.resolve(ev)
    } else {
      events.push(ev)
    }
  })

  function send(obj) {
    child.stdin.write(`${JSON.stringify(obj)}\n`)
  }

  function waitFor(pred, timeoutMs = 5000) {
    const idx = events.findIndex(pred)
    if (idx >= 0) {
      const [ev] = events.splice(idx, 1)
      return Promise.resolve(ev)
    }
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        const i = waiters.findIndex((w) => w.resolve === resolve)
        if (i >= 0) waiters.splice(i, 1)
        reject(new Error(`Timed out waiting for driver event (buffered: ${JSON.stringify(events)})`))
      }, timeoutMs)
      waiters.push({ pred, resolve, timer })
    })
  }

  function close() {
    try { send({ type: 'shutdown' }) } catch { /* ignore */ }
    setTimeout(() => {
      try { child.kill('SIGKILL') } catch { /* ignore */ }
    }, 300).unref()
  }

  return { child, send, waitFor, events, close }
}

test('rejects agy server lacking mcpCapabilities.http when tools are configured', async () => {
  const dir = createFakeAgyDir(`
    const rl = require('node:readline').createInterface({ input: process.stdin });
    rl.on('line', (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: false } } }
        }) + '\\n');
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({
      type: 'init',
      cwd: process.cwd(),
      tools: [{ name: 'claude_agent', description: 'a', inputSchema: { type: 'object' } }],
    })
    const err = await drv.waitFor((e) => e.type === 'error')
    assert.match(err.message, /1\.5\.26/)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('propagates session/set_mode errors and never prompts in stale mode', async () => {
  const dir = createFakeAgyDir(`
    const rl = require('node:readline').createInterface({ input: process.stdin });
    let prompted = false;
    rl.on('line', (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } }
        }) + '\\n');
      } else if (m.method === 'session/new') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { sessionId: 's1', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'auto' } }
        }) + '\\n');
      } else if (m.method === 'session/set_mode') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          error: { code: -32000, message: 'mode switch denied' }
        }) + '\\n');
      } else if (m.method === 'session/prompt') {
        prompted = true;
        process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } }) + '\\n');
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({ type: 'init', cwd: process.cwd(), mode: 'auto', tools: [] })
    await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'plan please' }], mode: 'plan' })
    const ev = await drv.waitFor((e) => e.type === 'turn_error' || e.type === 'turn_done')
    assert.equal(ev.type, 'turn_error')
    assert.match(ev.message, /mode switch denied/)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('HTTP MCP validates auth & JSON-RPC envelope, rejects idle calls, and dispatches queued calls on client disconnect', async () => {
  const dir = createFakeAgyDir(`
    const http = require('node:http');
    const rl = require('node:readline').createInterface({ input: process.stdin });
    let mcpUrl = '';
    let authHeader = '';

    function postMcp(body, auth = authHeader) {
      return new Promise((resolve, reject) => {
        const u = new URL(mcpUrl);
        const req = http.request({
          hostname: u.hostname, port: u.port, path: u.pathname, method: 'POST',
          headers: { 'Content-Type': 'application/json', ...(auth ? { Authorization: auth } : {}) }
        }, (res) => {
          const chunks = [];
          res.on('data', (c) => chunks.push(c));
          res.on('end', () => resolve({ status: res.statusCode, body: Buffer.concat(chunks).toString('utf8') }));
        });
        req.on('error', reject);
        req.write(typeof body === 'string' ? body : JSON.stringify(body));
        req.end();
      });
    }

    rl.on('line', async (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } }
        }) + '\\n');
      } else if (m.method === 'session/new') {
        const srv = m.params.mcpServers[0];
        mcpUrl = srv.url;
        authHeader = srv.headers[0].value;
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { sessionId: 's-http', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } }
        }) + '\\n');
      } else if (m.method === 'session/prompt') {
        // 1. Unauthorized request -> 401
        const r401 = await postMcp({ jsonrpc: '2.0', id: 1, method: 'tools/list' }, 'Bearer wrong');
        // 2. Malformed JSON-RPC envelope (array / null) -> 400 -32600
        const rBad = await postMcp('null');
        // 3. Fire call #1, wait for it to dispatch (60ms), fire call #2 (queued), then abort call #1!
        const u = new URL(mcpUrl);
        const req1 = http.request({
          hostname: u.hostname, port: u.port, path: u.pathname, method: 'POST',
          headers: { 'Content-Type': 'application/json', Authorization: authHeader }
        });
        req1.on('error', () => {});
        req1.write(JSON.stringify({ jsonrpc: '2.0', id: 10, method: 'tools/call', params: { name: 'claude_agent', arguments: { step: 1 } } }));
        req1.end();
        await new Promise((r) => setTimeout(r, 70));
        const p2 = postMcp({ jsonrpc: '2.0', id: 11, method: 'tools/call', params: { name: 'claude_agent', arguments: { step: 2 } } });
        await new Promise((r) => setTimeout(r, 20));
        req1.destroy(); // Disconnect client #1 -> must dispatch queued call #2!
        const r2 = await p2;
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', method: 'session/update',
          params: { update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: JSON.stringify({ s401: r401.status, sBad: rBad.status, badCode: JSON.parse(rBad.body).error.code, r2Text: JSON.parse(r2.body).result.content[0].text }) } } }
        }) + '\\n');
        process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } }) + '\\n');
        // 4. After prompt ends (idle!), call MCP -> must reject immediately with isError: true!
        setTimeout(async () => {
          const rIdle = await postMcp({ jsonrpc: '2.0', id: 12, method: 'tools/call', params: { name: 'claude_agent', arguments: { idle: true } } });
          const parsed = JSON.parse(rIdle.body);
          process.stdout.write(JSON.stringify({
            jsonrpc: '2.0', method: 'session/update',
            params: { update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'IDLE_ERR:' + String(parsed.result.isError) } } }
          }) + '\\n');
        }, 30);
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({
      type: 'init',
      cwd: process.cwd(),
      tools: [{ name: 'claude_agent', description: 'a', inputSchema: { type: 'object' } }],
    })
    await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'go' }] })

    // First batch is call #1 (step: 1) — do NOT reply; fake agy destroys req1!
    const batch1 = await drv.waitFor((e) => e.type === 'mcp_tool_calls')
    assert.equal(batch1.calls[0].arguments.step, 1)

    // After req1 disconnects, driver MUST automatically dispatch queued call #2 (step: 2)!
    const batch2 = await drv.waitFor((e) => e.type === 'mcp_tool_calls')
    assert.equal(batch2.calls[0].arguments.step, 2)
    drv.send({
      type: 'mcp_tool_result',
      callId: batch2.calls[0].callId,
      content: [{ type: 'text', text: 'STEP2_OK' }],
      isError: false,
    })

    const txt = await drv.waitFor((e) => e.type === 'text')
    const summary = JSON.parse(txt.text)
    assert.equal(summary.s401, 401)
    assert.equal(summary.sBad, 400)
    assert.equal(summary.badCode, -32600)
    assert.equal(summary.r2Text, 'STEP2_OK')
    await drv.waitFor((e) => e.type === 'turn_done')

    // Verify idle call got isError: true and did not emit mcp_tool_calls
    const idleTxt = await drv.waitFor((e) => e.type === 'text' && e.text.startsWith('IDLE_ERR:'))
    assert.equal(idleTxt.text, 'IDLE_ERR:true')
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('waits for cancelled prompt before advancing turnSeq so stale chunks stay tagged with old turnSeq', async () => {
  const dir = createFakeAgyDir(`
    const rl = require('node:readline').createInterface({ input: process.stdin });
    let pendingPrompt1 = null;
    rl.on('line', (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } }
        }) + '\\n');
      } else if (m.method === 'session/new') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { sessionId: 's-seq', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } }
        }) + '\\n');
      } else if (m.method === 'session/prompt') {
        const text = m.params.prompt[0].text;
        if (text === 'one') {
          pendingPrompt1 = m.id;
        } else {
          process.stdout.write(JSON.stringify({
            jsonrpc: '2.0', method: 'session/update',
            params: { update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'NEW_CHUNK' } } }
          }) + '\\n');
          process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } }) + '\\n');
        }
      } else if (m.method === 'session/cancel' && pendingPrompt1 !== null) {
        const id = pendingPrompt1;
        pendingPrompt1 = null;
        setTimeout(() => {
          process.stdout.write(JSON.stringify({
            jsonrpc: '2.0', method: 'session/update',
            params: { update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'STALE_CHUNK' } } }
          }) + '\\n');
          process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id, result: { stopReason: 'cancelled' } }) + '\\n');
        }, 40);
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'one' }] })
    await new Promise((r) => setTimeout(r, 30))
    drv.send({ type: 'prompt', turnSeq: 2, prompt: [{ type: 'text', text: 'two' }] })

    const stale = await drv.waitFor((e) => e.type === 'text' && e.text === 'STALE_CHUNK')
    assert.equal(stale.turnSeq, 1)
    const fresh = await drv.waitFor((e) => e.type === 'text' && e.text === 'NEW_CHUNK')
    assert.equal(fresh.turnSeq, 2)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('enforces RPC deadline timeout when agy stops responding', async () => {
  const dir = createFakeAgyDir(`
    // Hang forever on initialize
    process.stdin.resume();
  `)
  const drv = startDriver(dir, { AGY_MAIN_RPC_TIMEOUT_MS: '200' })
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    const err = await drv.waitFor((e) => e.type === 'error', 2000)
    assert.match(err.message, /timed out/)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('cancel during session/set_mode preserves acknowledged mode so next prompt re-syncs accurately', async () => {
  const dir = createFakeAgyDir(`
    const rl = require('node:readline').createInterface({ input: process.stdin });
    const modeLog = [];
    rl.on('line', (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } }
        }) + '\\n');
      } else if (m.method === 'session/new') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { sessionId: 's-mode-cancel', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } }
        }) + '\\n');
      } else if (m.method === 'session/set_mode') {
        const target = m.params.modeId;
        modeLog.push(target);
        const delay = target === 'auto' ? 60 : 5;
        setTimeout(() => {
          process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, result: {} }) + '\\n');
        }, delay);
      } else if (m.method === 'session/prompt') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', method: 'session/update',
          params: { update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: JSON.stringify(modeLog) } } }
        }) + '\\n');
        process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } }) + '\\n');
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({ type: 'init', cwd: process.cwd(), mode: 'default', tools: [] })
    await drv.waitFor((e) => e.type === 'ready')

    // Start prompt 1 switching default -> auto, then immediately cancel while set_mode is in flight
    drv.send({ type: 'prompt', turnSeq: 1, mode: 'auto', prompt: [{ type: 'text', text: 'first' }] })
    await new Promise((r) => setTimeout(r, 15))
    drv.send({ type: 'cancel' })

    // Next prompt wants default; driver MUST send set_mode('default') because auto was acknowledged!
    drv.send({ type: 'prompt', turnSeq: 2, mode: 'default', prompt: [{ type: 'text', text: 'second' }] })
    const txt = await drv.waitFor((e) => e.type === 'text' && e.turnSeq === 2)
    assert.deepEqual(JSON.parse(txt.text), ['auto', 'default'])
    await drv.waitFor((e) => e.type === 'turn_done' && e.turnSeq === 2)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('retires hung agy transport when cancellation times out instead of advancing activeTurnSeq', async () => {
  const dir = createFakeAgyDir(`
    const rl = require('node:readline').createInterface({ input: process.stdin });
    rl.on('line', (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } }
        }) + '\\n');
      } else if (m.method === 'session/new') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { sessionId: 's-hang', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } }
        }) + '\\n');
      } else if (m.method === 'session/prompt') {
        // Ignore prompt & ignore session/cancel forever!
      }
    });
  `)
  const drv = startDriver(dir, { AGY_MAIN_CANCEL_TIMEOUT_MS: '80' })
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    await drv.waitFor((e) => e.type === 'ready')

    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'hang' }] })
    await new Promise((r) => setTimeout(r, 25))
    drv.send({ type: 'prompt', turnSeq: 2, prompt: [{ type: 'text', text: 'next' }] })

    const err = await drv.waitFor((e) => e.type === 'turn_error' && e.turnSeq === 2, 2000)
    assert.match(err.message, /did not acknowledge cancellation; transport reset/)

    // Subsequent prompt sees retired transport cleanly (not initialized)
    drv.send({ type: 'prompt', turnSeq: 3, prompt: [{ type: 'text', text: 'after-retire' }] })
    const err3 = await drv.waitFor((e) => e.type === 'turn_error' && e.turnSeq === 3, 2000)
    assert.match(err3.message, /not initialized/)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('rejects queued MCP calls instead of dispatching them if active prompt ends while paused', async () => {
  const dir = createFakeAgyDir(`
    const http = require('node:http');
    const rl = require('node:readline').createInterface({ input: process.stdin });
    let mcpUrl = '';
    let auth = '';

    function postMcp(body) {
      return new Promise((resolve, reject) => {
        const u = new URL(mcpUrl);
        const req = http.request({
          hostname: u.hostname, port: u.port, path: u.pathname, method: 'POST',
          headers: { 'Content-Type': 'application/json', Authorization: auth },
        }, (res) => {
          const chunks = [];
          res.on('data', (c) => chunks.push(c));
          res.on('end', () => resolve(JSON.parse(Buffer.concat(chunks).toString('utf8'))));
        });
        req.on('error', reject);
        req.end(JSON.stringify(body));
      });
    }

    rl.on('line', async (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } }
        }) + '\\n');
      } else if (m.method === 'session/new') {
        mcpUrl = m.params.mcpServers[0].url;
        auth = m.params.mcpServers[0].headers[0].value;
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { sessionId: 's-ended-mcp', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } }
        }) + '\\n');
      } else if (m.method === 'session/prompt') {
        const u = new URL(mcpUrl);
        // Batch 1 call: opens HTTP call and gets dispatched (driver pauses)
        const req1 = http.request({
          hostname: u.hostname, port: u.port, path: u.pathname, method: 'POST',
          headers: { 'Content-Type': 'application/json', Authorization: auth },
        });
        req1.on('error', () => {});
        req1.end(JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'claude_agent', arguments: { description: 'a', prompt: 'b' } } }));

        // Wait past 25ms batch window so req1 is dispatched and pausedForMcp=true
        await new Promise((r) => setTimeout(r, 60));

        // Queue call 2 while paused
        const p2 = postMcp({ jsonrpc: '2.0', id: 2, method: 'tools/call', params: { name: 'claude_agent', arguments: { description: 'c', prompt: 'd' } } });
        await new Promise((r) => setTimeout(r, 20));

        // Prompt ends BEFORE req1 disconnects!
        process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } }) + '\\n');
        await new Promise((r) => setTimeout(r, 20));

        // Now req1 disconnects -> driver unpauses, flushes turn_done, and MUST reject p2 (not dispatch!)
        req1.destroy();
        const r2 = await p2;
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', method: 'session/update',
          params: { update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'QUEUED_ERR:' + String(r2.result && r2.result.isError) } } }
        }) + '\\n');
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({
      type: 'init',
      cwd: process.cwd(),
      tools: [{ name: 'claude_agent', description: 'Agent', inputSchema: { type: 'object' } }],
    })
    await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'go' }] })

    const batch1 = await drv.waitFor((e) => e.type === 'mcp_tool_calls')
    assert.equal(batch1.calls.length, 1)

    await drv.waitFor((e) => e.type === 'turn_done' && e.turnSeq === 1)
    const errText = await drv.waitFor((e) => e.type === 'text' && e.text.startsWith('QUEUED_ERR:'))
    assert.equal(errText.text, 'QUEUED_ERR:true')
    // Must NOT have dispatched any additional mcp_tool_calls batch after batch1 was consumed
    const extraDispatches = drv.events.filter((e) => e.type === 'mcp_tool_calls').length
    assert.equal(extraDispatches, 0)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('materializes custom claude-host-neon agent.md and launches agy with --agent', async () => {
  const dir = createFakeAgyDir(`
    const rl = require('node:readline').createInterface({ input: process.stdin });
    const argvCopy = process.argv.slice(2);
    rl.on('line', (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } }
        }) + '\\n');
      } else if (m.method === 'session/new') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { sessionId: 'sess-agent', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } }
        }) + '\\n');
      } else if (m.method === 'session/prompt') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', method: 'session/update',
          params: { update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'ARGS:' + argvCopy.join(' ') } } }
        }) + '\\n');
        process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } }) + '\\n');
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    await drv.waitFor((e) => e.type === 'ready')
    const agentFile = path.join(dir, 'agents', 'claude-host-neon', 'agent.md')
    const content = readFileSync(agentFile, 'utf8')
    assert.match(content, /name: claude-host-neon/)
    assert.match(content, /- read_file/)
    assert.match(content, /- run_command/)
    assert.doesNotMatch(content, /invoke_subagent|swarm|ask_question/)

    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'check args' }] })
    const txt = await drv.waitFor((e) => e.type === 'text')
    assert.equal(txt.text, 'ARGS:acp --agent claude-host-neon')
    await drv.waitFor((e) => e.type === 'turn_done' && e.turnSeq === 1)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('filters call_mcp_tool updates for claude_harness while forwarding native agy tools', async () => {
  const dir = createFakeAgyDir(`
    const rl = require('node:readline').createInterface({ input: process.stdin });
    rl.on('line', (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } }
        }) + '\\n');
      } else if (m.method === 'session/new') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { sessionId: 'sess-filt', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } }
        }) + '\\n');
      } else if (m.method === 'session/prompt') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', method: 'session/update',
          params: { update: { sessionUpdate: 'tool_call', toolCallId: 'c1', title: 'call_mcp_tool', rawInput: { ServerName: 'claude_harness', ToolName: 'claude_agent' } } }
        }) + '\\n');
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', method: 'session/update',
          params: { update: { sessionUpdate: 'tool_call_update', toolCallId: 'c1', title: 'call_mcp_tool', status: 'completed', rawInput: { ServerName: 'claude_harness' } } }
        }) + '\\n');
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', method: 'session/update',
          params: { update: { sessionUpdate: 'tool_call', toolCallId: 'c2', title: 'Read foo.ts', kind: 'read' } }
        }) + '\\n');
        process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } }) + '\\n');
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({
      type: 'init',
      cwd: process.cwd(),
      tools: [{ name: 'claude_agent', description: 'Agent', inputSchema: { type: 'object' } }],
    })
    await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'go' }] })
    const start = await drv.waitFor((e) => e.type === 'agy_tool_start')
    assert.equal(start.title, 'Read foo.ts')
    await drv.waitFor((e) => e.type === 'turn_done' && e.turnSeq === 1)
    assert.equal(drv.events.some((e) => e.type === 'agy_tool_start' && e.toolCallId === 'c1'), false)
    assert.equal(drv.events.some((e) => e.type === 'agy_tool_update' && e.toolCallId === 'c1'), false)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('steer supersedes activePromptRpcId so old prompt resolution does not emit premature turn_done', async () => {
  const dir = createFakeAgyDir(`
    const rl = require('node:readline').createInterface({ input: process.stdin });
    let firstPromptId = null;
    rl.on('line', (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } }
        }) + '\\n');
      } else if (m.method === 'session/new') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { sessionId: 'sess-steer', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } }
        }) + '\\n');
      } else if (m.method === 'session/prompt') {
        if (firstPromptId === null) {
          firstPromptId = m.id;
          process.stdout.write(JSON.stringify({
            jsonrpc: '2.0', method: 'session/update',
            params: { update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'PART1:' } } }
          }) + '\\n');
        } else {
          process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: firstPromptId, result: { stopReason: 'end_turn' } }) + '\\n');
          setTimeout(() => {
            process.stdout.write(JSON.stringify({
              jsonrpc: '2.0', method: 'session/update',
              params: { update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'STEERED_FINAL' } } }
            }) + '\\n');
            process.stdout.write(JSON.stringify({
              jsonrpc: '2.0', id: m.id,
              result: { stopReason: 'end_turn', usage: { inputTokens: 100, outputTokens: 10, cachedReadTokens: 0, cachedWriteTokens: 0 } }
            }) + '\\n');
          }, 40);
        }
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'long task' }] })
    const part1 = await drv.waitFor((e) => e.type === 'text' && e.text === 'PART1:')
    assert.equal(part1.turnSeq, 1)

    drv.send({ type: 'steer', turnSeq: 1, prompt: [{ type: 'text', text: 'change course' }] })
    const part2 = await drv.waitFor((e) => e.type === 'text' && e.text === 'STEERED_FINAL')
    assert.equal(part2.turnSeq, 1)
    const done = await drv.waitFor((e) => e.type === 'turn_done' && e.turnSeq === 1)
    assert.equal(done.usage?.outputTokens, 10)
    assert.equal(drv.events.filter((e) => e.type === 'turn_done').length, 0)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})
