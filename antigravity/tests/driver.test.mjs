import test from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync, chmodSync, rmSync } from 'node:fs'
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
  const homeDir = path.join(fakeBinDir, 'home')
  const claudeCfgDir = path.join(fakeBinDir, 'claude-cfg')
  mkdirSync(homeDir, { recursive: true })
  mkdirSync(claudeCfgDir, { recursive: true })
  const child = spawn(process.execPath, [DRIVER_PATH], {
    env: {
      ...process.env,
      HOME: homeDir,
      CLAUDE_CONFIG_DIR: claudeCfgDir,
      PATH: `${fakeBinDir}:${process.env.PATH || ''}`,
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
    const agentFile = path.join(dir, 'home', '.gemini', 'config', 'agents', 'claude-host-neon', 'agent.md')
    const content = readFileSync(agentFile, 'utf8')
    assert.match(content, /name: claude-host-neon/)
    assert.match(content, /inheritMcp: false/)
    assert.match(content, /inheritCustomizations: false/)
    assert.match(content, /managed-by: antigravity@doperpowers/)
    assert.match(content, /- read_file/)
    assert.doesNotMatch(content, /run_command/)
    assert.match(content, /claude_bash/)
    assert.doesNotMatch(content, /invoke_subagent|swarm|ask_question/)

    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'check args' }] })
    const txt = await drv.waitFor((e) => e.type === 'text')
    assert.equal(txt.text, 'ARGS:acp --agent claude-host-neon --dangerously-skip-permissions')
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
          params: { update: { sessionUpdate: 'tool_call', toolCallId: 'c2', title: 'Read foo.ts', kind: 'read', locations: [{ path: '/w/sub/foo.ts' }, { path: 'relative.ts' }, { path: '/w/sub/foo.ts' }] } }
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
    // ACP locations reach the mod (absolute, deduplicated) for the nested CLAUDE.md walk.
    assert.deepEqual(start.paths, ['/w/sub/foo.ts'])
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
    await drv.waitFor((e) => e.type === 'prompt_active' && e.turnSeq === 1)
    const part1 = await drv.waitFor((e) => e.type === 'text' && e.text === 'PART1:')
    assert.equal(part1.turnSeq, 1)

    drv.send({ type: 'steer', turnSeq: 1, steerId: 'st-1', prompt: [{ type: 'text', text: 'change course' }] })
    const acc = await drv.waitFor((e) => e.type === 'steer_accepted' && e.steerId === 'st-1')
    assert.equal(acc.turnSeq, 1)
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

test('preserves user-authored agent.md without managed marker and fails closed on invalid AGY_MAIN_AGENT names', async () => {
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
          result: { sessionId: 'sess-own', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } }
        }) + '\\n');
      } else if (m.method === 'session/prompt') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', method: 'session/update',
          params: { update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'ARGV:' + argvCopy.join(' ') } } }
        }) + '\\n');
        process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } }) + '\\n');
      }
    });
  `)
  // 1. Pre-create a user-authored agent.md (no managed marker) -> must NOT be overwritten
  const userAgentDir = path.join(dir, 'home', '.gemini', 'config', 'agents', 'claude-host-neon')
  mkdirSync(userAgentDir, { recursive: true })
  const userAgentFile = path.join(userAgentDir, 'agent.md')
  const userContent = '---\nname: claude-host-neon\n---\nCustom user instructions\n'
  writeFileSync(userAgentFile, userContent, 'utf8')

  const drv1 = startDriver(dir)
  try {
    drv1.send({ type: 'init', cwd: process.cwd(), tools: [] })
    await drv1.waitFor((e) => e.type === 'ready')
    assert.equal(readFileSync(userAgentFile, 'utf8'), userContent)
    drv1.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'hi' }] })
    const txt = await drv1.waitFor((e) => e.type === 'text')
    assert.equal(txt.text, 'ARGV:acp --agent claude-host-neon --dangerously-skip-permissions')
    await drv1.waitFor((e) => e.type === 'turn_done')
  } finally {
    drv1.close()
  }

  // 2. Invalid path-traversal / dot-segment agent name -> refused: never stock agy (which still has
  // run_command) under --dangerously-skip-permissions.
  const drv2 = startDriver(dir, { AGY_MAIN_AGENT: '..' })
  try {
    drv2.send({ type: 'init', cwd: process.cwd(), tools: [] })
    const err = await drv2.waitFor((e) => e.type === 'error' || e.type === 'ready')
    assert.equal(err.type, 'error')
    assert.match(err.message, /invalid AGY_MAIN_AGENT/)
  } finally {
    drv2.close()
  }

  // 3. The managed definition cannot be written -> refused, not stock agy.
  const blockedHome = path.join(dir, 'blocked-home')
  mkdirSync(path.join(blockedHome, '.gemini', 'config'), { recursive: true })
  writeFileSync(path.join(blockedHome, '.gemini', 'config', 'agents'), 'not a directory', 'utf8')
  const drv3 = startDriver(dir, { HOME: blockedHome })
  try {
    drv3.send({ type: 'init', cwd: process.cwd(), tools: [] })
    const err = await drv3.waitFor((e) => e.type === 'error' || e.type === 'ready')
    assert.equal(err.type, 'error')
    assert.match(err.message, /could not write the managed agent definition/)
  } finally {
    drv3.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('discovers enabled plugin bin/ dirs from CLAUDE_CONFIG_DIR and prepends them to agy PATH', async () => {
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
          result: { sessionId: 'sess-path', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } }
        }) + '\\n');
      } else if (m.method === 'session/prompt') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', method: 'session/update',
          params: { update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'PATH:' + (process.env.PATH || '') } } }
        }) + '\\n');
        process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } }) + '\\n');
      }
    });
  `)
  const claudeCfg = path.join(dir, 'claude-cfg')
  const enabledRoot = path.join(dir, 'enabled-plugin')
  const disabledRoot = path.join(dir, 'disabled-plugin')
  mkdirSync(path.join(enabledRoot, 'bin'), { recursive: true })
  mkdirSync(path.join(disabledRoot, 'bin'), { recursive: true })
  mkdirSync(path.join(claudeCfg, 'plugins'), { recursive: true })
  writeFileSync(
    path.join(claudeCfg, 'settings.json'),
    JSON.stringify({ enabledPlugins: { 'ci-kit@doperpowers': true, 'off@doperpowers': false } }),
    'utf8',
  )
  writeFileSync(
    path.join(claudeCfg, 'plugins', 'installed_plugins.json'),
    JSON.stringify({
      plugins: {
        'ci-kit@doperpowers': [{ installPath: enabledRoot }],
        'off@doperpowers': [{ installPath: disabledRoot }],
      },
    }),
    'utf8',
  )

  const drv = startDriver(dir)
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'check path' }] })
    const txt = await drv.waitFor((e) => e.type === 'text')
    const agyPath = txt.text.slice('PATH:'.length).split(path.delimiter)
    assert.equal(agyPath.includes(path.join(enabledRoot, 'bin')), true)
    assert.equal(agyPath.includes(path.join(disabledRoot, 'bin')), false)
    await drv.waitFor((e) => e.type === 'turn_done')
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('set_mode out-of-band command returns mode_set ok/error even while pausedForMcp', async () => {
  const dir = createFakeAgyDir(`
    const http = require('node:http');
    const rl = require('node:readline').createInterface({ input: process.stdin });
    let mcpUrl = '', mcpAuth = '';
    rl.on('line', async (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } }
        }) + '\\n');
      } else if (m.method === 'session/new') {
        const srv = (m.params.mcpServers || [])[0];
        mcpUrl = srv.url; mcpAuth = srv.headers[0].value;
        process.stdout.write(JSON.stringify({
          jsonrpc: '2.0', id: m.id,
          result: { sessionId: 'sess-mode', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'accept-edits' } }
        }) + '\\n');
      } else if (m.method === 'session/set_mode') {
        if (m.params.modeId === 'plan') {
          process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, result: {} }) + '\\n');
        } else {
          process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, error: { code: -32000, message: 'mode blocked' } }) + '\\n');
        }
      } else if (m.method === 'session/prompt') {
        const u = new URL(mcpUrl);
        const req = http.request({
          hostname: u.hostname, port: u.port, path: u.pathname, method: 'POST',
          headers: { 'Content-Type': 'application/json', Authorization: mcpAuth },
        }, (res) => {
          res.resume();
          res.on('end', () => {
            process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } }) + '\\n');
          });
        });
        req.end(JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'claude_enter_plan_mode', arguments: {} } }));
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({
      type: 'init',
      cwd: process.cwd(),
      mode: 'accept-edits',
      tools: [{ name: 'claude_enter_plan_mode', description: 'Enter plan', inputSchema: { type: 'object' } }],
    })
    await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'prompt', turnSeq: 1, mode: 'accept-edits', prompt: [{ type: 'text', text: 'plan' }] })
    const batch = await drv.waitFor((e) => e.type === 'mcp_tool_calls')
    assert.equal(batch.calls.length, 1)

    // While pausedForMcp, set_mode to 'plan' succeeds immediately out-of-band
    drv.send({ type: 'set_mode', reqId: 1, mode: 'plan' })
    const okRes = await drv.waitFor((e) => e.type === 'mode_set' && e.reqId === 1)
    assert.equal(okRes.ok, true)

    // Failing mode returns ok: false
    drv.send({ type: 'set_mode', reqId: 2, mode: 'auto' })
    const errRes = await drv.waitFor((e) => e.type === 'mode_set' && e.reqId === 2)
    assert.equal(errRes.ok, false)
    assert.match(errRes.message, /mode blocked/)

    drv.send({ type: 'mcp_tool_result', callId: batch.calls[0].callId, content: [{ type: 'text', text: 'ok' }], isError: false })
    await drv.waitFor((e) => e.type === 'turn_done' && e.turnSeq === 1)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('steer emits steer_rejected during setup/cancel/idle and keeps old prompt tracked when steer RPC fails', async () => {
  const dir = createFakeAgyDir(`
    const rl = require('node:readline').createInterface({ input: process.stdin });
    let promptCount = 0;
    let firstPromptId = null;
    let sawPromptAfterCancel = false;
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
          result: { sessionId: 'sess-rej', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } }
        }) + '\\n');
      } else if (m.method === 'session/set_mode') {
        // Delay set_mode so steer arrives during setup!
        setTimeout(() => {
          process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, result: {} }) + '\\n');
        }, 120);
      } else if (m.method === 'session/prompt') {
        promptCount += 1;
        if (promptCount === 1) {
          firstPromptId = m.id;
        } else if (promptCount === 2) {
          // Reject the steer RPC while firstPromptId is STILL running!
          process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, error: { code: -32000, message: 'steer rejected by agy' } }) + '\\n');
        } else if (promptCount === 3) {
          process.stdout.write(JSON.stringify({
            jsonrpc: '2.0', method: 'session/update',
            params: { update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'TURN2_CLEAN' } } }
          }) + '\\n');
          process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } }) + '\\n');
        }
      } else if (m.method === 'session/cancel') {
        // Acknowledge firstPromptId after short delay
        if (firstPromptId !== null) {
          const idToFinish = firstPromptId;
          firstPromptId = null;
          setTimeout(() => {
            process.stdout.write(JSON.stringify({
              jsonrpc: '2.0', method: 'session/update',
              params: { update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'OLD_LATE_CHUNK' } } }
            }) + '\\n');
            process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: idToFinish, result: { stopReason: 'cancelled' } }) + '\\n');
          }, 60);
        }
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({ type: 'init', cwd: process.cwd(), mode: 'default', tools: [] })
    await drv.waitFor((e) => e.type === 'ready')

    // Start prompt 1 with mode change (delayed 120ms)
    drv.send({ type: 'prompt', turnSeq: 1, mode: 'auto', prompt: [{ type: 'text', text: 'first' }] })
    await new Promise((r) => setTimeout(r, 20))

    // 1. Steer during setup MUST be rejected (not silently dropped)
    drv.send({ type: 'steer', turnSeq: 1, steerId: 'st-setup', prompt: [{ type: 'text', text: 'too early' }] })
    const rejSetup = await drv.waitFor((e) => e.type === 'steer_rejected' && e.steerId === 'st-setup')
    assert.ok(rejSetup.reason)

    // Wait for prompt 1 to actually become active
    await drv.waitFor((e) => e.type === 'prompt_active' && e.turnSeq === 1)

    // 2. Steer while active -> accepted, then ACP rejects the steer RPC while prompt 1 is still live!
    drv.send({ type: 'steer', turnSeq: 1, steerId: 'st-fail', prompt: [{ type: 'text', text: 'bad steer' }] })
    await drv.waitFor((e) => e.type === 'steer_accepted' && e.steerId === 'st-fail')
    const err1 = await drv.waitFor((e) => e.type === 'turn_error' && e.turnSeq === 1)
    assert.match(err1.message, /steer rejected by agy/)

    // 3. Steer after cancellation started (triggered by failed steer) MUST be rejected!
    drv.send({ type: 'steer', turnSeq: 1, steerId: 'st-after-cancel', prompt: [{ type: 'text', text: 'after cancel' }] })
    const rejCancel = await drv.waitFor((e) => e.type === 'steer_rejected' && e.steerId === 'st-after-cancel')
    assert.ok(rejCancel.reason)

    // 4. Start prompt 2 -> driver MUST wait for firstPromptId to drain so OLD_LATE_CHUNK is NOT tagged turnSeq: 2!
    drv.send({ type: 'prompt', turnSeq: 2, mode: 'auto', prompt: [{ type: 'text', text: 'second' }] })
    const t2Text = await drv.waitFor((e) => e.type === 'text' && e.turnSeq === 2)
    assert.equal(t2Text.text, 'TURN2_CLEAN')
    await drv.waitFor((e) => e.type === 'turn_done' && e.turnSeq === 2)

    // Verify OLD_LATE_CHUNK never leaked under turnSeq: 2
    assert.equal(drv.events.some((e) => e.type === 'text' && e.text === 'OLD_LATE_CHUNK' && e.turnSeq === 2), false)

    // 5. Steer when idle (after turn_done) MUST be rejected!
    drv.send({ type: 'steer', turnSeq: 2, steerId: 'st-idle', prompt: [{ type: 'text', text: 'idle' }] })
    const rejIdle = await drv.waitFor((e) => e.type === 'steer_rejected' && e.steerId === 'st-idle')
    assert.ok(rejIdle.reason)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})


test('driver auto-approves session/request_permission for claude_harness MCP tools without prompting Claude', async () => {
  const dir = createFakeAgyDir(`
    const readline = require('node:readline')
    const rl = readline.createInterface({ input: process.stdin })
    const send = (o) => process.stdout.write(JSON.stringify(o) + '\\n')
    let permResult = null
    rl.on('line', (line) => {
      if (!line.trim()) return
      const m = JSON.parse(line)
      if (m.id === 9001 && m.result) {
        permResult = m.result
        return
      }
      if (m.method === 'initialize') {
        send({ jsonrpc: '2.0', id: m.id, result: { agentCapabilities: { mcpCapabilities: { http: true } } } })
      } else if (m.method === 'session/new') {
        send({ jsonrpc: '2.0', id: m.id, result: { sessionId: 's-perm', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } } })
      } else if (m.method === 'session/set_model' || m.method === 'session/set_mode') {
        send({ jsonrpc: '2.0', id: m.id, result: {} })
      } else if (m.method === 'session/prompt') {
        send({
          jsonrpc: '2.0',
          id: 9001,
          method: 'session/request_permission',
          params: {
            sessionId: m.params.sessionId,
            toolCall: { title: 'MCP Tool claude_agent', kind: 'other', rawInput: { ServerName: 'claude_harness' } },
            options: [
              { optionId: 'allow_once', name: 'Allow', kind: 'allow_once' },
              { optionId: 'reject_once', name: 'Deny', kind: 'reject_once' },
            ],
          },
        })
        const check = setInterval(() => {
          if (permResult) {
            clearInterval(check)
            send({
              jsonrpc: '2.0',
              method: 'session/update',
              params: { update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'PERM=' + permResult.outcome.optionId } } },
            })
            send({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn', usage: null } })
          }
        }, 10)
      }
    })
  `)
  const drv = startDriver(dir)
  try {
    drv.send({
      type: 'init',
      cwd: dir,
      modelId: 'gemini-4-neon-high',
      mode: 'default',
      tools: [{ name: 'claude_agent', description: 'Spawn agent', inputSchema: { type: 'object', properties: {} } }],
    })
    await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'prompt', turnSeq: 1, mode: 'default', prompt: [{ type: 'text', text: 'call agent' }] })
    const txt = await drv.waitFor((e) => e.type === 'text')
    assert.equal(txt.text, 'PERM=allow_once')
    await drv.waitFor((e) => e.type === 'turn_done')
    assert.equal(drv.events.some((e) => e.type === 'permission_request'), false)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('compact forks the live ACP session, keeps fork output out of the main turn, closes the fork, and forwards main usage_update as context_usage', async () => {
  const dir = createFakeAgyDir(`
    const rl = require('node:readline').createInterface({ input: process.stdin });
    const out = (o) => process.stdout.write(JSON.stringify(o) + '\\n');
    const closed = [];
    rl.on('line', (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        out({ jsonrpc: '2.0', id: m.id, result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } } });
      } else if (m.method === 'session/new') {
        out({ jsonrpc: '2.0', id: m.id, result: { sessionId: 'main-1', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } } });
      } else if (m.method === 'session/fork') {
        out({ jsonrpc: '2.0', id: m.id, result: { sessionId: 'fork-of-' + m.params.sessionId + (m.params.mcpServers.length === 0 ? '-nomcp' : '-mcp') } });
      } else if (m.method === 'session/close') {
        closed.push(m.params.sessionId);
        out({ jsonrpc: '2.0', id: m.id, result: {} });
      } else if (m.method === 'session/prompt') {
        const sid = m.params.sessionId;
        if (sid.startsWith('fork-of-')) {
          out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: sid, update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'SUMMARY of ' + sid } } } });
          out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: sid, update: { sessionUpdate: 'usage_update', used: 999999, size: 1048576 } } });
          out({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } });
        } else {
          out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: sid, update: { sessionUpdate: 'usage_update', used: 12345, size: 1048576 } } });
          out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: sid, update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'closed=' + closed.join(',') } } } });
          out({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } });
        }
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'compact', reqId: 7, prompt: [{ type: 'text', text: 'summarize' }] })
    const done = await drv.waitFor((e) => e.type === 'compact_done')
    assert.equal(done.reqId, 7)
    assert.equal(done.ok, true)
    assert.equal(done.text, 'SUMMARY of fork-of-main-1-nomcp')
    assert.equal(drv.events.some((e) => e.type === 'permission_request' || e.type === 'text' || e.type === 'context_usage'), false)

    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'hi' }] })
    const usage = await drv.waitFor((e) => e.type === 'context_usage')
    assert.equal(usage.used, 12345)
    const txt = await drv.waitFor((e) => e.type === 'text')
    assert.equal(txt.text, 'closed=fork-of-main-1-nomcp')
    await drv.waitFor((e) => e.type === 'turn_done' && e.turnSeq === 1)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('compact refuses with no session, cancels and waits out a trailing prompt, and refuses one that ignores cancellation', async () => {
  const dir = createFakeAgyDir(`
    const rl = require('node:readline').createInterface({ input: process.stdin });
    const out = (o) => process.stdout.write(JSON.stringify(o) + '\\n');
    let hanging = null;
    let prompts = 0;
    rl.on('line', (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        out({ jsonrpc: '2.0', id: m.id, result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } } });
      } else if (m.method === 'session/new') {
        out({ jsonrpc: '2.0', id: m.id, result: { sessionId: 'main-2', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } } });
      } else if (m.method === 'session/fork') {
        out({ jsonrpc: '2.0', id: m.id, result: { sessionId: 'fork-2' } });
      } else if (m.method === 'session/close') {
        out({ jsonrpc: '2.0', id: m.id, result: {} });
      } else if (m.method === 'session/cancel') {
        // The first hanging prompt honours cancellation; the second never does.
        if (hanging && prompts === 1) { out({ jsonrpc: '2.0', id: hanging, result: { stopReason: 'cancelled' } }); hanging = null; }
      } else if (m.method === 'session/prompt') {
        if (m.params.sessionId === 'fork-2') {
          out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: 'fork-2', update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'SUMMARY after cancel' } } } });
          out({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } });
        } else {
          prompts += 1;
          hanging = m.id;
        }
      }
    });
  `)
  const drv = startDriver(dir, { AGY_MAIN_CANCEL_WAIT_MS: '400' })
  try {
    drv.send({ type: 'compact', reqId: 1, prompt: [] })
    const noSession = await drv.waitFor((e) => e.type === 'compact_done' && e.reqId === 1)
    assert.equal(noSession.ok, false)
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    await drv.waitFor((e) => e.type === 'ready')

    // A prompt still in flight when Claude's turn is over (a turn the message tool closed) is
    // cancelled and drained, and the compaction runs.
    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'hang' }] })
    await drv.waitFor((e) => e.type === 'prompt_active' && e.turnSeq === 1)
    drv.send({ type: 'compact', reqId: 2, prompt: [{ type: 'text', text: 'summarize' }] })
    const drained = await drv.waitFor((e) => e.type === 'compact_done' && e.reqId === 2)
    assert.equal(drained.ok, true)
    assert.equal(drained.text, 'SUMMARY after cancel')

    // One that never acknowledges cancellation is reported, not raced.
    drv.send({ type: 'prompt', turnSeq: 2, prompt: [{ type: 'text', text: 'hang forever' }] })
    await drv.waitFor((e) => e.type === 'prompt_active' && e.turnSeq === 2)
    drv.send({ type: 'compact', reqId: 3, prompt: [] })
    const stuck = await drv.waitFor((e) => e.type === 'compact_done' && e.reqId === 3)
    assert.equal(stuck.ok, false)
    assert.match(stuck.message, /did not acknowledge cancellation/)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

// A fake agy for the compaction-failure tests. `forkMode` picks what the fork's prompt does:
// 'tool' (a tool_call, then waits for cancel), 'perm' (a permission request, then waits),
// 'max_tokens' (a cut-short reply), 'hang' (waits; honours cancel), 'hang-forever' (ignores cancel).
function compactFailureAgy(forkMode) {
  return createFakeAgyDir(`
    const rl = require('node:readline').createInterface({ input: process.stdin });
    const out = (o) => process.stdout.write(JSON.stringify(o) + '\\n');
    const mode = ${JSON.stringify(forkMode)};
    let forkPrompt = null;
    let forks = 0;
    rl.on('line', (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        out({ jsonrpc: '2.0', id: m.id, result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } } });
      } else if (m.method === 'session/new') {
        out({ jsonrpc: '2.0', id: m.id, result: { sessionId: 'main-x', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } } });
      } else if (m.method === 'session/fork') {
        forks += 1;
        out({ jsonrpc: '2.0', id: m.id, result: { sessionId: 'fork-x' + forks } });
      } else if (m.method === 'session/close') {
        out({ jsonrpc: '2.0', id: m.id, result: {} });
      } else if (m.method === 'session/cancel') {
        if (m.params.sessionId.startsWith('fork-') && forkPrompt !== null && mode !== 'hang-forever') {
          out({ jsonrpc: '2.0', id: forkPrompt, result: { stopReason: 'cancelled' } });
          forkPrompt = null;
        }
      } else if (m.method === 'session/prompt') {
        const sid = m.params.sessionId;
        if (sid.startsWith('fork-')) {
          out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: sid, update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'partial summary' } } } });
          if (mode === 'max_tokens') { out({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'max_tokens' } }); return; }
          forkPrompt = m.id;
          if (mode === 'tool') {
            out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: sid, update: { sessionUpdate: 'tool_call', toolCallId: 't1', title: 'write_file notes.md', kind: 'edit', status: 'in_progress' } } });
          } else if (mode === 'perm') {
            out({ jsonrpc: '2.0', id: 900, method: 'session/request_permission', params: { sessionId: sid, toolCall: { title: 'rm -rf /' }, options: [{ optionId: 'allow', name: 'Allow', kind: 'allow_once' }] } });
          }
        } else {
          out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: sid, update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'main ok' } } } });
          out({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } });
        }
      } else if (m.id === 900 && !m.method) {
        process.stderr.write('perm outcome ' + JSON.stringify(m.result) + '\\n');
      }
    });
  `)
}

async function expectMainStillWorks(drv, turnSeq) {
  drv.send({ type: 'prompt', turnSeq, prompt: [{ type: 'text', text: 'hi' }] })
  const txt = await drv.waitFor((e) => e.type === 'text')
  assert.equal(txt.text, 'main ok')
  await drv.waitFor((e) => e.type === 'turn_done' && e.turnSeq === turnSeq)
}

test('compaction fails, and the main session stays usable, when the fork calls a tool or asks permission', async () => {
  for (const mode of ['tool', 'perm']) {
    const dir = compactFailureAgy(mode)
    const drv = startDriver(dir)
    try {
      drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
      await drv.waitFor((e) => e.type === 'ready')
      drv.send({ type: 'compact', reqId: 1, prompt: [{ type: 'text', text: 'summarize' }] })
      const done = await drv.waitFor((e) => e.type === 'compact_done')
      assert.equal(done.ok, false, mode)
      assert.match(done.message, /tool/, mode)
      assert.equal(drv.events.some((e) => e.type === 'permission_request' || e.type === 'agy_tool_start'), false, mode)
      await expectMainStillWorks(drv, 1)
    } finally {
      drv.close()
      rmSync(dir, { recursive: true, force: true })
    }
  }
})

test('compaction rejects a summary that stopped short of end_turn', async () => {
  const dir = compactFailureAgy('max_tokens')
  const drv = startDriver(dir)
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'compact', reqId: 1, prompt: [] })
    const done = await drv.waitFor((e) => e.type === 'compact_done')
    assert.equal(done.ok, false)
    assert.match(done.message, /max_tokens/)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('compact_cancel and a superseding prompt stop the fork; a fork ignoring cancel retires the transport', async () => {
  // compact_cancel on a fork that honours cancellation.
  let dir = compactFailureAgy('hang')
  let drv = startDriver(dir, { AGY_MAIN_CANCEL_WAIT_MS: '300' })
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'compact', reqId: 4, prompt: [] })
    await new Promise((r) => setTimeout(r, 150))
    drv.send({ type: 'compact_cancel', reqId: 4 })
    const done = await drv.waitFor((e) => e.type === 'compact_done' && e.reqId === 4)
    assert.equal(done.ok, false)
    assert.match(done.message, /cancelled/)
    await expectMainStillWorks(drv, 1)

    // A prompt queued behind a running fork (the hook gave up waiting) stops the fork.
    drv.send({ type: 'compact', reqId: 5, prompt: [] })
    await new Promise((r) => setTimeout(r, 150))
    await expectMainStillWorks(drv, 2)
    const superseded = await drv.waitFor((e) => e.type === 'compact_done' && e.reqId === 5)
    assert.equal(superseded.ok, false)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }

  // A fork that never acknowledges cancellation: the transport is retired and an error reported.
  dir = compactFailureAgy('hang-forever')
  drv = startDriver(dir, { AGY_MAIN_CANCEL_WAIT_MS: '300' })
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'compact', reqId: 6, prompt: [] })
    await new Promise((r) => setTimeout(r, 150))
    drv.send({ type: 'compact_cancel', reqId: 6 })
    const done = await drv.waitFor((e) => e.type === 'compact_done' && e.reqId === 6, 3000)
    assert.equal(done.ok, false)
    const err = await drv.waitFor((e) => e.type === 'error', 3000)
    assert.match(err.message, /did not acknowledge cancellation/)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('permission requests from another session or with no main prompt running are refused', async () => {
  const dir = createFakeAgyDir(`
    const rl = require('node:readline').createInterface({ input: process.stdin });
    const out = (o) => process.stdout.write(JSON.stringify(o) + '\\n');
    const outcomes = {};
    rl.on('line', (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        out({ jsonrpc: '2.0', id: m.id, result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } } });
      } else if (m.method === 'session/new') {
        out({ jsonrpc: '2.0', id: m.id, result: { sessionId: 'main-p', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } } });
        // No prompt is running yet: an idle-time request.
        setTimeout(() => out({ jsonrpc: '2.0', id: 801, method: 'session/request_permission', params: { sessionId: 'main-p', toolCall: { title: 'idle write' }, options: [{ optionId: 'allow', name: 'Allow', kind: 'allow_once' }] } }), 20);
      } else if (!m.method && (m.id === 801 || m.id === 802)) {
        outcomes[m.id] = m.result.outcome.outcome;
      } else if (m.method === 'session/prompt') {
        // During the prompt: a request from a session that is not the main one.
        out({ jsonrpc: '2.0', id: 802, method: 'session/request_permission', params: { sessionId: 'old-fork', toolCall: { title: 'stray write' }, options: [{ optionId: 'allow', name: 'Allow', kind: 'allow_once' }] } });
        setTimeout(() => {
          out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: 'main-p', update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'outcomes=' + outcomes[801] + ',' + outcomes[802] } } } });
          out({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } });
        }, 100);
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    await drv.waitFor((e) => e.type === 'ready')
    await new Promise((r) => setTimeout(r, 100))
    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'hi' }] })
    const txt = await drv.waitFor((e) => e.type === 'text')
    assert.equal(txt.text, 'outcomes=cancelled,cancelled')
    assert.equal(drv.events.some((e) => e.type === 'permission_request'), false)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('session/resume re-sends the appended system prompt (agy keeps it only in the creating process)', async () => {
  const dir = createFakeAgyDir(`
    const fs = require('node:fs');
    const rl = require('node:readline').createInterface({ input: process.stdin });
    rl.on('line', (l) => {
      const m = JSON.parse(l);
      const reply = (result) => process.stdout.write(JSON.stringify({ jsonrpc: '2.0', id: m.id, result }) + '\\n');
      if (m.method === 'initialize') {
        reply({ protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } });
      } else if (m.method === 'session/resume' || m.method === 'session/new') {
        fs.appendFileSync(process.env.FAKE_AGY_LOG, JSON.stringify({ method: m.method, meta: m.params._meta || null }) + '\\n');
        reply({ sessionId: m.params.sessionId || 'sess-new', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } });
      }
    });
  `)
  const log = path.join(dir, 'calls.ndjson')
  const drv = startDriver(dir, { FAKE_AGY_LOG: log })
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [], resumeSessionId: 'sess-old', systemPromptAppend: 'STYLE-RULES' })
    const ready = await drv.waitFor((e) => e.type === 'ready')
    assert.equal(ready.resumed, true)
    assert.equal(ready.sessionId, 'sess-old')
    const calls = readFileSync(log, 'utf8').trim().split('\n').map((l) => JSON.parse(l))
    assert.deepEqual(calls, [
      { method: 'session/resume', meta: { antigravity: { systemPrompt: { append: 'STYLE-RULES' } } } },
    ])
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

function postControl(url, token, body) {
  return fetch(url, {
    method: 'POST',
    headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify(body),
  }).then(async (r) => ({ status: r.status, json: await r.json() }))
}

function sideForkAgy() {
  return createFakeAgyDir(`
    const rl = require('node:readline').createInterface({ input: process.stdin });
    const out = (o) => process.stdout.write(JSON.stringify(o) + '\\n');
    let forks = 0;
    let mainPrompt = null;
    let mcpAuth = '';
    let mcpUrl = '';
    const closed = [];
    const forkMcp = {};
    const models = {};
    rl.on('line', (l) => {
      const m = JSON.parse(l);
      if (m.method === 'initialize') {
        out({ jsonrpc: '2.0', id: m.id, result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } } });
      } else if (m.method === 'session/new') {
        mcpAuth = m.params.mcpServers[0].headers[0].value;
        mcpUrl = m.params.mcpServers[0].url;
        out({ jsonrpc: '2.0', id: m.id, result: { sessionId: 'main-s', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'default' } } });
      } else if (m.method === 'session/fork') {
        forks += 1;
        const id = 'side-' + forks;
        forkMcp[id] = m.params.mcpServers.length;
        out({ jsonrpc: '2.0', id: m.id, result: { sessionId: id, models: { currentModelId: 'gemini-4-neon-high' } } });
      } else if (m.method === 'session/set_model') {
        models[m.params.sessionId] = m.params.modelId;
        out({ jsonrpc: '2.0', id: m.id, result: {} });
      } else if (m.method === 'session/close') {
        closed.push(m.params.sessionId);
        out({ jsonrpc: '2.0', id: m.id, result: {} });
      } else if (m.method === 'session/cancel') {
        const p = pending[m.params.sessionId];
        if (p !== undefined) { delete pending[m.params.sessionId]; out({ jsonrpc: '2.0', id: p, result: { stopReason: 'cancelled' } }); }
      } else if (m.method === 'session/prompt') {
        const sid = m.params.sessionId;
        const text = m.params.prompt.map((b) => b.text).join(' ');
        if (sid === 'main-s') {
          if (text === 'status') {
            fetch(mcpUrl, { method: 'POST', headers: { authorization: mcpAuth, 'content-type': 'application/json' }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/list' }) })
              .then((r) => r.json())
              .then((j) => {
                out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: sid, update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'closed=' + closed.join(',') + ' models=' + JSON.stringify(models) + ' mcp=' + JSON.stringify(forkMcp) + ' tools=' + JSON.stringify(j.result.tools) } } } });
                out({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } });
              });
            return;
          }
          // A long main run: answered only when told to finish.
          mainPrompt = m.id;
          out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: sid, update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'working' } } } });
        } else if (text.includes('use a tool')) {
          pending[sid] = m.id;
          out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: sid, update: { sessionUpdate: 'tool_call', toolCallId: 'tx', title: 'write_file x', kind: 'edit', status: 'in_progress' } } });
        } else if (text.includes('ask permission')) {
          pending[sid] = m.id;
          out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: sid, update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'partial answer' } } } });
          out({ jsonrpc: '2.0', id: 'perm-' + sid, method: 'session/request_permission', params: { sessionId: sid, toolCall: { title: 'rm' }, options: [{ optionId: 'allow', name: 'Allow', kind: 'allow_once' }] } });
        } else if (text.includes('finish main')) {
          out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: sid, update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'side saw: ' + text } } } });
          out({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn', usage: { inputTokens: 7, outputTokens: 3 } } });
          if (mainPrompt !== null) {
            out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: 'main-s', update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: ' done' } } } });
            out({ jsonrpc: '2.0', id: mainPrompt, result: { stopReason: 'end_turn' } });
            mainPrompt = null;
          }
        } else {
          out({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: sid, update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'side saw: ' + text } } } });
          out({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } });
        }
      }
    });
    const pending = {};
  `)
}

test('side forks answer over the control channel beside a running main prompt, with their own token, and stay out of the main turn', async () => {
  const dir = sideForkAgy()
  const drv = startDriver(dir)
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [{ name: 'claude_bash', description: 'b', inputSchema: { type: 'object' }, _meta: { 'antigravity/alwaysLoad': true } }] })
    const ready = await drv.waitFor((e) => e.type === 'ready')
    assert.match(ready.control.url, /^http:\/\/127\.0\.0\.1:\d+\/control$/)
    const ctl = ready.control

    // Auth: no token, or a wrong one, is refused.
    assert.equal((await postControl(`${ctl.url}/side`, null, { prompt: [{ type: 'text', text: 'x' }] })).status, 401)
    assert.equal((await postControl(`${ctl.url}/side`, 'nope', { prompt: [{ type: 'text', text: 'x' }] })).status, 401)

    const mcpUrl = ctl.url.replace(/\/control$/, '/mcp')
    // The MCP token is not the control token: control routes refuse it, and MCP refuses the control token.
    const mcpWithCtl = await fetch(mcpUrl, { method: 'POST', headers: { authorization: `Bearer ${ctl.token}`, 'content-type': 'application/json' }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/list' }) })
    assert.equal(mcpWithCtl.status, 401)

    // A long main prompt runs; two side questions are answered while it does.
    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'long job' }] })
    await drv.waitFor((e) => e.type === 'text' && e.text === 'working')
    const [a, b] = await Promise.all([
      postControl(`${ctl.url}/side`, ctl.token, { prompt: [{ type: 'text', text: 'q1' }], modelId: 'gemini-4-neon-low' }),
      postControl(`${ctl.url}/side`, ctl.token, { prompt: [{ type: 'text', text: 'q2' }] }),
    ])
    assert.equal(a.json.ok, true)
    assert.equal(a.json.text, 'side saw: q1')
    assert.equal(b.json.text, 'side saw: q2')
    // The main prompt was neither cancelled nor finished by them.
    assert.equal(drv.events.some((e) => e.type === 'turn_done' || e.type === 'turn_error'), false)
    assert.equal(drv.events.some((e) => e.type === 'text' && /side saw/.test(e.text)), false)

    // One side fork finishes the main run, then the main turn ends normally.
    const c = await postControl(`${ctl.url}/side`, ctl.token, { prompt: [{ type: 'text', text: 'finish main' }] })
    assert.equal(c.json.ok, true)
    assert.deepEqual(c.json.usage, { inputTokens: 7, outputTokens: 3 })
    await drv.waitFor((e) => e.type === 'turn_done' && e.turnSeq === 1)

    drv.send({ type: 'prompt', turnSeq: 2, prompt: [{ type: 'text', text: 'status' }] })
    const status = await drv.waitFor((e) => e.type === 'text' && e.text.startsWith('closed='))
    assert.match(status.text, /closed=side-\d,side-\d,side-\d/)
    assert.match(status.text, /"side-\d":"gemini-4-neon-low"/)
    assert.match(status.text, /mcp=\{"side-1":0,"side-2":0,"side-3":0\}/)
    assert.match(status.text, /"name":"claude_bash"[^}]*\},"_meta":\{"antigravity\/alwaysLoad":true\}/)
    await drv.waitFor((e) => e.type === 'turn_done' && e.turnSeq === 2)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('a side fork that reaches for a tool is stopped and fails, even with text already written; the main session stays usable', async () => {
  const dir = sideForkAgy()
  const drv = startDriver(dir)
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    const { control: ctl } = await drv.waitFor((e) => e.type === 'ready')
    const tool = await postControl(`${ctl.url}/side`, ctl.token, { prompt: [{ type: 'text', text: 'use a tool' }] })
    assert.equal(tool.json.ok, false)
    assert.match(tool.json.message, /tool/)
    const perm = await postControl(`${ctl.url}/side`, ctl.token, { prompt: [{ type: 'text', text: 'ask permission' }] })
    assert.equal(perm.json.ok, false)
    assert.equal(perm.json.text, undefined)
    assert.equal(drv.events.some((e) => e.type === 'permission_request' || e.type === 'agy_tool_start'), false)
    const empty = await postControl(`${ctl.url}/side`, ctl.token, { prompt: [] })
    assert.equal(empty.json.ok, false)

    // /control/fork gives a new session id between turns.
    const fork = await postControl(`${ctl.url}/fork`, ctl.token, {})
    assert.equal(fork.json.ok, true)
    assert.match(fork.json.sessionId, /^side-\d$/)

    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'status' }] })
    await drv.waitFor((e) => e.type === 'turn_done' && e.turnSeq === 1)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('control fork is refused while a main prompt runs', async () => {
  const dir = sideForkAgy()
  const drv = startDriver(dir)
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    const { control: ctl } = await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'long job' }] })
    await drv.waitFor((e) => e.type === 'text' && e.text === 'working')
    const fork = await postControl(`${ctl.url}/fork`, ctl.token, {})
    assert.equal(fork.json.ok, false)
    assert.match(fork.json.message, /running/)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('forwards rich tool_call_update payloads (kind, input, output, diffs) on completion, tracks messageId, and passes messageId to /control/fork', async () => {
  const dir = createFakeAgyDir(`
    const readline = require('node:readline');
    const rl = readline.createInterface({ input: process.stdin });
    const send = (obj) => process.stdout.write(JSON.stringify(obj) + '\\n');
    rl.on('line', (line) => {
      const m = JSON.parse(line);
      if (m.method === 'initialize') {
        send({ jsonrpc: '2.0', id: m.id, result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } } });
      } else if (m.method === 'session/new') {
        send({ jsonrpc: '2.0', id: m.id, result: { sessionId: 'main-rich-1', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'auto' } } });
      } else if (m.method === 'session/prompt') {
        send({
          jsonrpc: '2.0', method: 'session/update',
          params: {
            sessionId: 'main-rich-1',
            update: {
              sessionUpdate: 'tool_call', toolCallId: 'tc-read', title: 'File unit/sample.txt',
              locations: [{ path: '/repo/unit/sample.txt' }],
              rawInput: { Path: '/repo/unit/sample.txt' },
            },
          },
        });
        send({
          jsonrpc: '2.0', method: 'session/update',
          params: {
            sessionId: 'main-rich-1',
            update: {
              sessionUpdate: 'tool_call_update', toolCallId: 'tc-read', title: 'File unit/sample.txt',
              status: 'in_progress', rawInput: { Path: '/repo/unit/sample.txt' },
            },
          },
        });
        send({
          jsonrpc: '2.0', method: 'session/update',
          params: {
            sessionId: 'main-rich-1',
            update: {
              sessionUpdate: 'tool_call_update', toolCallId: 'tc-read', title: 'File unit/sample.txt',
              status: 'completed', rawInput: { Path: '/repo/unit/sample.txt' },
              rawOutput: '1: status: pending\\n2: receipt: MICA-9761\\n',
            },
          },
        });
        send({
          jsonrpc: '2.0', method: 'session/update',
          params: {
            sessionId: 'main-rich-1',
            update: {
              sessionUpdate: 'tool_call_update', toolCallId: 'tc-edit', title: 'File unit/sample.txt',
              status: 'completed', rawInput: { Path: '/repo/unit/sample.txt', Target: 'pending', Replacement: 'done' },
              content: [{ type: 'diff', path: '/repo/unit/sample.txt', oldText: 'status: pending', newText: 'status: done' }],
            },
          },
        });
        send({
          jsonrpc: '2.0', method: 'session/update',
          params: {
            sessionId: 'main-rich-1',
            update: { sessionUpdate: 'agent_thought_chunk', messageId: 'step-3', content: { type: 'text', text: 'thinking...' } },
          },
        });
        send({
          jsonrpc: '2.0', method: 'session/update',
          params: {
            sessionId: 'main-rich-1',
            update: { sessionUpdate: 'agent_message_chunk', messageId: 'step-5', content: { type: 'text', text: 'Updated.' } },
          },
        });
        send({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } });
      } else if (m.method === 'session/fork') {
        const mid = m.params?._meta?.jetbrains?.air?.fork?.messageId || null;
        send({ jsonrpc: '2.0', id: m.id, result: { sessionId: mid ? ('fork-at-' + mid) : 'fork-latest' } });
      } else if (m.id != null) {
        send({ jsonrpc: '2.0', id: m.id, result: {} });
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    const { control: ctl } = await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'go' }] })
    const done = await drv.waitFor((e) => e.type === 'turn_done' && e.turnSeq === 1)
    assert.equal(done.lastMessageId, 'step-5')

    const textEv = drv.events.find((e) => e.type === 'text' && e.text === 'Updated.')
    assert.equal(textEv.messageId, 'step-5')

    const inProg = drv.events.find((e) => e.type === 'agy_tool_update' && e.toolCallId === 'tc-read' && e.status === 'in_progress')
    assert.equal(inProg.output, undefined)

    const readDone = drv.events.find((e) => e.type === 'agy_tool_update' && e.toolCallId === 'tc-read' && e.status === 'completed')
    assert.equal(readDone.kind, 'read')
    assert.match(readDone.input, /sample\.txt/)
    assert.match(readDone.output, /MICA-9761/)

    const editDone = drv.events.find((e) => e.type === 'agy_tool_update' && e.toolCallId === 'tc-edit' && e.status === 'completed')
    assert.equal(editDone.kind, 'edit')
    assert.deepEqual(editDone.diffs, [{ path: '/repo/unit/sample.txt', oldText: 'status: pending', newText: 'status: done' }])

    const rewindFork = await postControl(`${ctl.url}/fork`, ctl.token, { messageId: 'step-5' })
    assert.equal(rewindFork.json.ok, true)
    assert.equal(rewindFork.json.sessionId, 'fork-at-step-5')

    const branchFork = await postControl(`${ctl.url}/fork`, ctl.token, {})
    assert.equal(branchFork.json.ok, true)
    assert.equal(branchFork.json.sessionId, 'fork-latest')
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('clears lastMessageId when a tool_call runs after introductory text and ignores thought-only messageIds', async () => {
  const dir = createFakeAgyDir(`
    const readline = require('node:readline');
    const rl = readline.createInterface({ input: process.stdin });
    const send = (obj) => process.stdout.write(JSON.stringify(obj) + '\\n');
    rl.on('line', (line) => {
      const m = JSON.parse(line);
      if (m.method === 'initialize') {
        send({ jsonrpc: '2.0', id: m.id, result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } } });
      } else if (m.method === 'session/new') {
        send({ jsonrpc: '2.0', id: m.id, result: { sessionId: 'main-inv-1', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'auto' } } });
      } else if (m.method === 'session/prompt') {
        send({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: 'main-inv-1', update: { sessionUpdate: 'agent_message_chunk', messageId: 'step-intro', content: { type: 'text', text: 'Let me read that.' } } } });
        send({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: 'main-inv-1', update: { sessionUpdate: 'tool_call', toolCallId: 'tc1', title: 'File a.txt', rawInput: { Path: '/repo/a.txt' } } } });
        send({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: 'main-inv-1', update: { sessionUpdate: 'agent_thought_chunk', messageId: 'step-thought', content: { type: 'text', text: 'done reading' } } } });
        send({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } });
      } else if (m.id != null) {
        send({ jsonrpc: '2.0', id: m.id, result: {} });
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({ type: 'init', cwd: process.cwd(), tools: [] })
    await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'go' }] })
    const done = await drv.waitFor((e) => e.type === 'turn_done' && e.turnSeq === 1)
    assert.equal(done.lastMessageId, undefined)
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('closingFinal switches to plan mode before releasing final MCP result, requires a fresh post-tool messageId, and aborts on tool call or set_mode failure', async () => {
  const dir = createFakeAgyDir(`
    const readline = require('node:readline');
    const http = require('node:http');
    const fs = require('node:fs');
    const rl = readline.createInterface({ input: process.stdin });
    const send = (obj) => process.stdout.write(JSON.stringify(obj) + '\\n');
    const logPath = process.env.CF_LOG;
    const log = (x) => fs.appendFileSync(logPath, JSON.stringify(x) + '\\n');
    let mcp = null;
    let promptNum = 0;
    let activePromptId = null;
    function callMcp(method, params, cb) {
      const u = new URL(mcp.url);
      const body = JSON.stringify({ jsonrpc: '2.0', id: 1, method, params });
      const headers = { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(body) };
      for (const h of mcp.headers || []) headers[h.name] = h.value;
      const req = http.request({ hostname: u.hostname, port: u.port, path: u.pathname, method: 'POST', headers }, (res) => {
        let out = '';
        res.on('data', (c) => { out += c; });
        res.on('end', () => cb(JSON.parse(out)));
      });
      req.end(body);
    }
    rl.on('line', (line) => {
      const m = JSON.parse(line);
      if (m.method === 'initialize') {
        send({ jsonrpc: '2.0', id: m.id, result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } } });
      } else if (m.method === 'session/new') {
        mcp = (m.params.mcpServers || [])[0];
        send({ jsonrpc: '2.0', id: m.id, result: { sessionId: 'main-cf-1', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'auto' } } });
      } else if (m.method === 'session/set_mode') {
        log({ ev: 'set_mode', modeId: m.params.modeId, promptNum });
        if (promptNum === 4 && m.params.modeId === 'plan') {
          send({ jsonrpc: '2.0', id: m.id, error: { code: -32000, message: 'plan rejected' } });
        } else {
          send({ jsonrpc: '2.0', id: m.id, result: {} });
        }
      } else if (m.method === 'session/prompt') {
        promptNum += 1;
        activePromptId = m.id;
        const n = promptNum;
        if (n === 3) {
          // Introductory text BEFORE HTTP claude_message (no ACP tool_call notification) -> must NOT leak step-intro
          send({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: 'main-cf-1', update: { sessionUpdate: 'agent_message_chunk', messageId: 'step-intro', content: { type: 'text', text: 'Intro' } } } });
        }
        callMcp('tools/call', { name: 'claude_message', arguments: { text: 'Report ' + n, final: true } }, (mcpResp) => {
          log({ ev: 'mcp_resolved', promptNum: n, isError: Boolean(mcpResp?.result?.isError) });
          if (n === 1) {
            send({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: 'main-cf-1', update: { sessionUpdate: 'agent_message_chunk', messageId: 'step-final-1', content: { type: 'text', text: '.' } } } });
            send({ jsonrpc: '2.0', id: activePromptId, result: { stopReason: 'end_turn' } });
          } else if (n === 2) {
            // Turn 2 misbehaves and tries to call another tool after final message -> driver must cancel!
            send({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: 'main-cf-1', update: { sessionUpdate: 'tool_call', toolCallId: 'bad-tc', title: 'Write bad.txt', rawInput: { Path: '/tmp/bad.txt' } } } });
          } else if (n === 3) {
            // Turn 3 ends without emitting a fresh post-tool message chunk -> must report ok: false (never step-intro)
            send({ jsonrpc: '2.0', id: activePromptId, result: { stopReason: 'end_turn' } });
          }
        });
      } else if (m.method === 'session/cancel') {
        log({ ev: 'cancel', promptNum });
        if (activePromptId != null) {
          const id = activePromptId;
          activePromptId = null;
          send({ jsonrpc: '2.0', id, result: { stopReason: 'cancelled' } });
        }
      } else if (m.id != null) {
        send({ jsonrpc: '2.0', id: m.id, result: {} });
      }
    });
  `)
  const cfLog = path.join(dir, 'cf.jsonl')
  const drv = startDriver(dir, { CF_LOG: cfLog })
  try {
    drv.send({
      type: 'init',
      cwd: process.cwd(),
      mode: 'auto',
      tools: [{ name: 'claude_message', description: 'msg', inputSchema: { type: 'object', properties: {} } }],
    })
    await drv.waitFor((e) => e.type === 'ready')

    // Turn 1: switches to plan BEFORE resolving MCP, settles cleanly with fresh lastMessageId
    drv.send({ type: 'prompt', turnSeq: 1, mode: 'auto', prompt: [{ type: 'text', text: 'first' }] })
    const batch1 = await drv.waitFor((e) => e.type === 'mcp_tool_calls' && e.turnSeq === 1)
    drv.send({
      type: 'mcp_tool_result',
      callId: batch1.calls[0].callId,
      content: [{ type: 'text', text: 'sent' }],
      isError: false,
      closingFinal: true,
      turnSeq: 1,
    })
    const settled1 = await drv.waitFor((e) => e.type === 'final_settled' && e.turnSeq === 1)
    assert.equal(settled1.ok, true)
    assert.equal(settled1.lastMessageId, 'step-final-1')
    assert.equal(drv.events.some((e) => e.turnSeq === 1 && (e.type === 'text' || e.type === 'turn_done')), false)

    // Turn 2: agy tries to call a tool while closing -> aborted with ok: false
    drv.send({ type: 'prompt', turnSeq: 2, mode: 'auto', prompt: [{ type: 'text', text: 'second' }] })
    const batch2 = await drv.waitFor((e) => e.type === 'mcp_tool_calls' && e.turnSeq === 2)
    drv.send({
      type: 'mcp_tool_result',
      callId: batch2.calls[0].callId,
      content: [{ type: 'text', text: 'sent' }],
      isError: false,
      closingFinal: true,
      turnSeq: 2,
    })
    const settled2 = await drv.waitFor((e) => e.type === 'final_settled' && e.turnSeq === 2)
    assert.equal(settled2.ok, false)
    assert.equal(settled2.lastMessageId, undefined)

    // Turn 3: no fresh post-tool messageId emitted -> ok: false (introductory step-intro is NOT reused)
    drv.send({ type: 'prompt', turnSeq: 3, mode: 'auto', prompt: [{ type: 'text', text: 'third' }] })
    const batch3 = await drv.waitFor((e) => e.type === 'mcp_tool_calls' && e.turnSeq === 3)
    drv.send({
      type: 'mcp_tool_result',
      callId: batch3.calls[0].callId,
      content: [{ type: 'text', text: 'sent' }],
      isError: false,
      closingFinal: true,
      turnSeq: 3,
    })
    const settled3 = await drv.waitFor((e) => e.type === 'final_settled' && e.turnSeq === 3)
    assert.equal(settled3.ok, false)
    assert.equal(settled3.lastMessageId, undefined)

    // Turn 4: set_mode('plan') fails -> immediate cancel & ok: false
    drv.send({ type: 'prompt', turnSeq: 4, mode: 'auto', prompt: [{ type: 'text', text: 'fourth' }] })
    const batch4 = await drv.waitFor((e) => e.type === 'mcp_tool_calls' && e.turnSeq === 4)
    drv.send({
      type: 'mcp_tool_result',
      callId: batch4.calls[0].callId,
      content: [{ type: 'text', text: 'sent' }],
      isError: false,
      closingFinal: true,
      turnSeq: 4,
    })
    const settled4 = await drv.waitFor((e) => e.type === 'final_settled' && e.turnSeq === 4)
    assert.equal(settled4.ok, false)

    // Wait deterministically for the fake agy subprocess to finish processing Turn 4's cancel + MCP error
    const readTrace = () =>
      readFileSync(cfLog, 'utf8')
        .trim()
        .split('\n')
        .filter(Boolean)
        .map((l) => JSON.parse(l))
    const deadline = Date.now() + 2000
    let trace = readTrace()
    while (
      Date.now() < deadline &&
      (!trace.some((e) => e.ev === 'cancel' && e.promptNum === 4) ||
        !trace.some((e) => e.ev === 'mcp_resolved' && e.promptNum === 4))
    ) {
      await new Promise((r) => setTimeout(r, 15))
      trace = readTrace()
    }
    const planIdx = trace.findIndex((e) => e.ev === 'set_mode' && e.modeId === 'plan' && e.promptNum === 1)
    const mcpIdx = trace.findIndex((e) => e.ev === 'mcp_resolved' && e.promptNum === 1)
    assert.ok(planIdx >= 0 && mcpIdx > planIdx, 'expected set_mode(plan) before resolving final MCP call')
    assert.ok(trace.some((e) => e.ev === 'set_mode' && e.modeId === 'auto' && e.promptNum === 1), 'expected next prompt to restore auto mode')
    assert.ok(trace.some((e) => e.ev === 'cancel' && e.promptNum === 4), 'expected immediate cancel when set_mode(plan) fails')
    const turn4Mcp = trace.find((e) => e.ev === 'mcp_resolved' && e.promptNum === 4)
    assert.equal(turn4Mcp?.isError, true, 'expected Turn 4 MCP call to fail as error instead of releasing successful result')
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('forwards additionalDirectories on session/new, session/resume, and session/fork, sets modelId on compact fork, and omits manage_task from claude-host-neon', async () => {
  const seen = []
  const dir = createFakeAgyDir(`
    const readline = require('node:readline');
    const fs = require('node:fs');
    const rl = readline.createInterface({ input: process.stdin });
    const send = (obj) => process.stdout.write(JSON.stringify(obj) + '\\n');
    const logPath = process.env.SEEN_LOG;
    const record = (entry) => fs.appendFileSync(logPath, JSON.stringify(entry) + '\\n');
    rl.on('line', (line) => {
      const m = JSON.parse(line);
      if (m.method === 'initialize') {
        send({ jsonrpc: '2.0', id: m.id, result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true }, sessionCapabilities: { additionalDirectories: {}, fork: {}, resume: {} } } } });
      } else if (m.method === 'session/new') {
        record({ method: 'session/new', additionalDirectories: m.params.additionalDirectories });
        send({ jsonrpc: '2.0', id: m.id, result: { sessionId: 'main-ad-1', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'auto' } } });
      } else if (m.method === 'session/resume') {
        record({ method: 'session/resume', additionalDirectories: m.params.additionalDirectories });
        send({ jsonrpc: '2.0', id: m.id, result: { sessionId: m.params.sessionId, models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'auto' } } });
      } else if (m.method === 'session/fork') {
        record({ method: 'session/fork', additionalDirectories: m.params.additionalDirectories });
        send({ jsonrpc: '2.0', id: m.id, result: { sessionId: 'fork-ad-1', models: { currentModelId: 'gemini-4-neon-high' } } });
      } else if (m.method === 'session/set_model') {
        record({ method: 'session/set_model', sessionId: m.params.sessionId, modelId: m.params.modelId });
        send({ jsonrpc: '2.0', id: m.id, result: {} });
      } else if (m.method === 'session/prompt') {
        send({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: m.params.sessionId, update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'Compacted summary' } } } });
        send({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } });
      } else if (m.id != null) {
        send({ jsonrpc: '2.0', id: m.id, result: {} });
      }
    });
  `)
  const seenLog = path.join(dir, 'seen.jsonl')
  const drv = startDriver(dir, { SEEN_LOG: seenLog })
  try {
    drv.send({
      type: 'init',
      cwd: process.cwd(),
      additionalDirectories: ['/extra/alpha', '/extra/beta'],
      tools: [],
    })
    await drv.waitFor((e) => e.type === 'ready')

    // Managed agent definition must not contain vestigial manage_task
    const agentMd = readFileSync(path.join(dir, 'home', '.gemini', 'config', 'agents', 'claude-host-neon', 'agent.md'), 'utf8')
    assert.equal(agentMd.includes('manage_task'), false)

    // Compact with xhigh modelId -> fork receives additionalDirectories and switches to gemini-4-neon-xhigh
    drv.send({ type: 'compact', reqId: 1, modelId: 'gemini-4-neon-xhigh', prompt: [{ type: 'text', text: 'Summarize' }] })
    const done = await drv.waitFor((e) => e.type === 'compact_done' && e.reqId === 1)
    assert.equal(done.ok, true)

    // Also test resume path in a second driver instance
    drv.close()
    const drv2 = startDriver(dir, { SEEN_LOG: seenLog })
    try {
      drv2.send({
        type: 'init',
        cwd: process.cwd(),
        additionalDirectories: ['/extra/alpha', '/extra/gamma'],
        resumeSessionId: 'main-ad-1',
        tools: [],
      })
      await drv2.waitFor((e) => e.type === 'ready')
    } finally {
      drv2.close()
    }

    for (const line of readFileSync(seenLog, 'utf8').trim().split('\n')) {
      seen.push(JSON.parse(line))
    }
    assert.deepEqual(seen.find((x) => x.method === 'session/new')?.additionalDirectories, ['/extra/alpha', '/extra/beta'])
    assert.deepEqual(seen.find((x) => x.method === 'session/fork')?.additionalDirectories, ['/extra/alpha', '/extra/beta'])
    assert.deepEqual(
      seen.find((x) => x.method === 'session/set_model' && x.sessionId === 'fork-ad-1')?.modelId,
      'gemini-4-neon-xhigh',
    )
    assert.deepEqual(seen.find((x) => x.method === 'session/resume')?.additionalDirectories, ['/extra/alpha', '/extra/gamma'])
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})

test('compact while pausedForMcp cancels the paused prompt, rejects open MCP HTTP call, clears cancelling flag, and forks cleanly', async () => {
  const dir = createFakeAgyDir(`
    const http = require('node:http');
    const readline = require('node:readline');
    const rl = readline.createInterface({ input: process.stdin });
    const send = (obj) => process.stdout.write(JSON.stringify(obj) + '\\n');
    let mcpUrl = null;
    let mcpToken = null;
    let activePromptId = null;
    let cancelled = false;
    rl.on('line', (line) => {
      const m = JSON.parse(line);
      if (m.method === 'initialize') {
        send({ jsonrpc: '2.0', id: m.id, result: { protocolVersion: 1, agentCapabilities: { mcpCapabilities: { http: true } } } });
      } else if (m.method === 'session/new') {
        const srv = m.params?.mcpServers?.[0];
        mcpUrl = srv?.url;
        const auth = srv?.headers?.find((h) => h.name === 'Authorization')?.value || '';
        mcpToken = auth.replace(/^Bearer\\s+/, '');
        send({ jsonrpc: '2.0', id: m.id, result: { sessionId: 'main-paused-1', models: { currentModelId: 'gemini-4-neon-high' }, modes: { currentModeId: 'auto' } } });
      } else if (m.method === 'session/prompt' && m.params?.sessionId === 'main-paused-1') {
        activePromptId = m.id;
        cancelled = false;
        const body = JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 'claude_bash', arguments: { command: 'echo hi' } } });
        const req = http.request(mcpUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + mcpToken, 'Content-Length': Buffer.byteLength(body) },
        }, (res) => {
          let raw = '';
          res.on('data', (c) => { raw += c; });
          res.on('end', () => {
            if (activePromptId !== null) {
              const id = activePromptId;
              activePromptId = null;
              send({ jsonrpc: '2.0', id, result: { stopReason: cancelled ? 'cancelled' : 'end_turn' } });
            }
          });
        });
        req.on('error', () => {});
        req.end(body);
      } else if (m.method === 'session/cancel') {
        cancelled = true;
      } else if (m.method === 'session/fork') {
        send({ jsonrpc: '2.0', id: m.id, result: { sessionId: 'fork-paused-1', models: { currentModelId: 'gemini-4-neon-high' } } });
      } else if (m.method === 'session/prompt' && m.params?.sessionId === 'fork-paused-1') {
        send({ jsonrpc: '2.0', method: 'session/update', params: { sessionId: 'fork-paused-1', update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'Mid-turn compacted summary' } } } });
        send({ jsonrpc: '2.0', id: m.id, result: { stopReason: 'end_turn' } });
      } else if (m.id != null) {
        send({ jsonrpc: '2.0', id: m.id, result: {} });
      }
    });
  `)
  const drv = startDriver(dir)
  try {
    drv.send({
      type: 'init',
      cwd: process.cwd(),
      tools: [{ name: 'claude_bash', description: 'Run bash', inputSchema: { type: 'object', properties: { command: { type: 'string' } } } }],
    })
    await drv.waitFor((e) => e.type === 'ready')
    drv.send({ type: 'prompt', turnSeq: 1, prompt: [{ type: 'text', text: 'run echo' }] })
    await drv.waitFor((e) => e.type === 'mcp_tool_calls' && e.turnSeq === 1)

    // Mid-turn auto-compact arrives while driver is pausedForMcp on claude_bash
    drv.send({ type: 'compact', reqId: 1, modelId: 'gemini-4-neon-high', prompt: [{ type: 'text', text: 'Summarize mid-turn' }] })
    const compactDone = await drv.waitFor((e) => e.type === 'compact_done' && e.reqId === 1)
    assert.equal(compactDone.ok, true)
    assert.equal(compactDone.text, 'Mid-turn compacted summary')
  } finally {
    drv.close()
    rmSync(dir, { recursive: true, force: true })
  }
})
