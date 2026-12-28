import { describe, expect, test, tier } from 'claude-code/testing'
import type { EngineInterface, On } from 'claude-code'

import { ASK_TOOL, ASYNC_RESULT, DISMISSED, PLUGIN, asyncAsks, deliveryText, registerAsk, resetAsk } from '../../hooks/mods/ask'
import {
  AGENTS_REFRESH_MS,
  BACKGROUND_WINDOW_MS,
  BLOCK_TAIL,
  FOLLOW_REASON,
  PANEL_REASON,
  READBACK_WAIT_MS,
  READBACK_WINDOW_MS,
  RELOAD_HOLD_MS,
  RELOAD_TAKEN_WAIT_MS,
  RELOADING_REASON,
  SELF_REASON,
  STOPPED_WAIT_MS,
  UNKNOWN_REASON,
  UNMEASURED_REASON,
  HEARTBEAT_MS,
  HEARTBEAT_POST_MS,
  HOLD_CHECK_MS,
  STALL_CHECKS,
  INTERRUPT_HOLD_MS,
  MANAGED_OFF_LINE,
  OFF_LINE,
  ON_LINE,
  OPS,
  RECORD_WAIT_MS,
  ROWS_POLLS,
  ROWS_POLL_MS,
  RESYNC_INPUT_CAP,
  RESYNC_MAX,
  STEER_LINE,
  STEP_END_WAIT_MS,
  TRANSCRIPT_RETRY_MS,
  TEXT_CAP,
  WAKE_LINE,
  compacted,
  measuredFor,
  onAskNote,
  registerBridge,
  resetBridge,
  routeOf,
  splitLines,
  stopNote,
  wakeText,
  withoutUserinfo,
} from '../../hooks/mods/bridge'
import { ROUTE_TABLES } from '../../hooks/mods/bridge-routes'
import { BTW_FRAME, BTW_REFUSAL_WAIT_MS, NOTHING_TO_FORK } from '../../hooks/mods/bridge-btw'
import { CONTROL_KEYS, OBSERVER_REASON, controlsOf } from '../../hooks/mods/bridge-controls'
import { AGENT_REF_MAX, TELL_LINE, agentStopNote, peerTellAgent } from '../../hooks/mods/bridge-agent-ops'
import { MEDIA_MOVED_REASON, MEDIA_RELOAD_REASON, MEDIA_WAKE_MS, mediaPrelude, mediaWakeText } from '../../hooks/mods/bridge-media'
import { ENGINE_BODY_MAX, LIVE_MARKER, MESSAGE, NONCE, NOTE, SID, SOCK, STORED_MARKER, beneath, childArgv, harness, hello, line } from './bridge-harness'
import { MOVED_RETRY_MS, MOVED_SOCKET_MS } from '../../hooks/mods/bridge-moved'
import { resyncEvents } from '../../hooks/mods/bridge-stream'

tier('user')

/** A poll's URL without the appearance it names (a fresh id each raise). */
const pollOf = (url: string) => url.replace(/&appearance=[A-Za-z0-9_-]{22}$/, '')

describe('splitLines', () => {
  test('cuts whole lines and keeps the unfinished rest', async () => {
    expect(splitLines('', 'a\nb\nc')).toEqual({ lines: ['a', 'b'], rest: 'c' })
    expect(splitLines('c', 'd\n')).toEqual({ lines: ['cd'], rest: '' })
    expect(splitLines('', '\n\n')).toEqual({ lines: [], rest: '' })
  })
})

describe('the child', () => {
  test('is spawned at session start as `sminos bridge --session <id>` from the plugin', async () => {
    const h = harness()
    await h.start()
    expect(h.children.length).toBe(1)
    expect(h.children[0]!.argv).toEqual(childArgv(h))
  })

  test('nothing is posted before its hello; then the session start, then a resync holding what happened meanwhile, to the socket hello names', async () => {
    const h = harness()
    await h.start()
    await h.hook('turn.start', { turnId: 't1' })(h.engine, { turnId: 't1', text: 'hi' }, async () => ({ turnId: 't1' }))
    await h.settle()
    expect(h.posts.length).toBe(0)
    h.children[0]!.write(hello())
    await h.settle()
    expect(h.posts[0]!.url).toBe('http://bridge/events')
    expect(h.posts[0]!.socketPath).toBe(SOCK)
    expect(h.events().map((e) => e.type)).toEqual(['session', 'resync'])
    expect(h.events()[0]).toMatchObject({ phase: 'start', session: SID, cwd: '/w', model: 'claude-haiku', version: '2.1.300', isInteractive: true })
    expect(h.events()[1]).toMatchObject({ turns: [{ turnId: 't1', agentId: null }], streaming: [], agents: [] })
  })

  test('an internal fork (SMNS_INTERNAL) gets no bridge', async () => {
    const h = harness({ env: { SMNS_INTERNAL: '1' } })
    await h.start()
    expect(h.children.length).toBe(0)
  })

  test('a child that ends is followed by a new one at once, then later each time it ends at once', async () => {
    const h = harness()
    await h.start()
    h.children[0]!.end()
    await h.settle()
    const respawns = () => h.timers.filter((t) => t.kind === 'after')
    expect(respawns().map((t) => t.ms)).toEqual([0])
    respawns()[0]!.fn()
    await h.settle()
    expect(h.children.length).toBe(2)
    expect(h.children[1]!.argv).toEqual(h.children[0]!.argv)
    // One extra immediate try is all a child that dies at once costs; then a second, doubling.
    for (const i of [1, 2]) {
      h.children[i]!.end()
      await h.settle()
      respawns().at(-1)!.fn()
      await h.settle()
    }
    expect(respawns().map((t) => t.ms)).toEqual([0, 1000, 2000])
    expect(h.children.length).toBe(4)
  })

  test('a child that ends after a stable run is followed by a new one at once, whatever the ones before it cost', async () => {
    const h = harness()
    await h.start()
    const respawns = () => h.timers.filter((t) => t.kind === 'after')
    for (const _ of [0, 1, 2]) {
      h.children.at(-1)!.end()
      await h.settle()
      respawns().at(-1)!.fn()
      await h.settle()
    }
    expect(respawns().map((t) => t.ms)).toEqual([0, 1000, 2000])
    // This one runs 30 s (STABLE_MS, by the engine's clock) before it ends.
    h.advance(30_000)
    h.children.at(-1)!.end()
    await h.settle()
    expect(respawns().map((t) => t.ms)).toEqual([0, 1000, 2000, 0])
  })

  test("a post in flight when its child dies fails without holding up the successor: the successor's session start and resync go at once", async () => {
    const h = harness({ hold: true })
    const releaseAll = async () => {
      for (let i = 0; i < h.posts.length; i++) {
        h.posts[i]!.release()
        await h.settle()
      }
    }
    await h.ready()
    await releaseAll()
    await h.turn('t1')
    await h.settle()
    const inFlight = h.posts.at(-1)!
    const timers = h.timers.length
    h.children[0]!.end()
    await h.settle()
    h.timers[timers]!.fn()
    await h.settle()
    h.children[1]!.write(hello(SID, SOCK, undefined, 'n1'))
    await h.settle()
    inFlight.fail()
    await h.settle()
    expect(h.timers.filter((t) => t.kind === 'after' && t.ms === 500).length).toBe(0)
    const start = h.posts.at(-1)!
    expect([start.nonce, start.events.map((e) => e.type)]).toEqual(['n1', ['session']])
    start.release()
    await h.settle()
    expect(h.posts.at(-1)!.events.map((e) => e.type)).toEqual(['resync'])
  })

  test("a retry's wait set for a child that then died does not hold up its successor, nor does its end clear the successor's own", async () => {
    const h = harness({ hold: true })
    const releaseAll = async () => {
      for (let i = 0; i < h.posts.length; i++) {
        h.posts[i]!.release()
        await h.settle()
      }
    }
    await h.ready()
    await releaseAll()
    await h.turn('t1')
    await h.settle()
    // The post fails while its child still stands: the retry waits RETRY_MS.
    h.posts.at(-1)!.fail()
    await h.settle()
    const obsolete = h.timers.filter((t) => t.kind === 'after' && t.ms === 500)
    expect(obsolete.length).toBe(1)
    const timers = h.timers.length
    h.children[0]!.end()
    await h.settle()
    h.timers[timers]!.fn()
    await h.settle()
    h.children[1]!.write(hello(SID, SOCK, undefined, 'n1'))
    await h.settle()
    const start = h.posts.at(-1)!
    expect([start.nonce, start.events.map((e) => e.type)]).toEqual(['n1', ['session']])
    // The successor's own post fails: its wait stands through the obsolete one's end.
    start.fail()
    await h.settle()
    const posted = h.posts.length
    obsolete[0]!.fn()
    await h.settle()
    expect(h.posts.length).toBe(posted)
    h.timers.filter((t) => t.kind === 'after' && t.ms === 500).at(-1)!.fn()
    await h.settle()
    expect(h.posts.length).toBe(posted + 1)
    expect(h.posts.at(-1)!.events.map((e) => e.type)).toEqual(['gap'])
  })

  test('a session whose id changed (a /clear) gets a child under the new id, the old one stopped', async () => {
    const h = harness()
    await h.ready()
    const beat = h.timers.find((t) => t.kind === 'every')!
    expect(beat.ms).toBe(HEARTBEAT_MS)
    const NEW = '6c000002-0000-4000-8000-00000000006c'
    h.setSession(NEW)
    beat.fn()
    await h.settle()
    expect(h.children[0]!.killed).toBe(true)
    expect(h.children[1]!.argv).toEqual(childArgv(h, NEW))
    // The stopped child is not respawned, and is said to be stopped, not to have failed.
    expect(h.timers.filter((t) => t.kind === 'after').length).toBe(0)
    expect(h.logs).toContain('bridge: the child was stopped')
    expect(h.logs.filter((l) => l.startsWith('bridge: the child failed'))).toEqual([])
  })

  test('a heartbeat whose state did not move is posted at most every HEARTBEAT_POST_MS; one that moved, at once (M8)', async () => {
    const h = harness()
    await h.ready()
    const beat = async () => {
      h.timers.find((t) => t.kind === 'every' && t.ms === HEARTBEAT_MS && !t.cancelled)!.fn()
      await h.settle()
    }
    await beat()
    const first = h.ofType('heartbeat').length
    expect(first).toBeGreaterThan(0)
    for (let i = 0; i < 4; i++) {
      h.advance(HEARTBEAT_MS)
      await beat()
    }
    expect(h.ofType('heartbeat'), 'the same state within the post interval: nothing posted').toHaveLength(first)
    h.advance(HEARTBEAT_POST_MS - 4 * HEARTBEAT_MS)
    await beat()
    expect(h.ofType('heartbeat'), 'past the interval: posted again').toHaveLength(first + 1)
    await h.turn('t9')
    const atTurn = h.ofType('heartbeat').length
    h.advance(HEARTBEAT_MS)
    await beat()
    expect(h.ofType('heartbeat').length, 'a state that moved: posted at the beat that sees it').toBe(atTurn + 1)
    // The child says its status line again at a heartbeat once its lease (30 s) is past; the uplink expires a
    // stream silent for 75 s: a quiet session's line is said within lease + post interval + one beat.
    expect(30_000 + HEARTBEAT_POST_MS + HEARTBEAT_MS).toBeLessThan(75_000)
  })

  test("every post carries the nonce of the child's hello; a restarted child's posts carry its own", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.settle()
    expect(h.posts.length).toBeGreaterThan(1)
    expect(h.posts.every((p) => p.nonce === NONCE)).toBe(true)
    const before = h.posts.length
    h.children[0]!.end()
    await h.settle()
    h.timers.find((t) => t.kind === 'after')!.fn()
    await h.settle()
    h.children[1]!.write(hello(SID, SOCK, undefined, 'n1'))
    await h.settle()
    expect(h.posts.slice(before).map((p) => p.nonce)).toEqual(['n1', 'n1'])
    // The session's start, then the resync in a post of its own.
    expect(h.posts.slice(before).map((p) => p.events.map((e) => e.type))).toEqual([['session'], ['resync']])
  })

  test('a post refused as another module instance\'s (409, a reload took the session) stops this one for good', async () => {
    const h = harness({ hold: true })
    await h.ready()
    h.posts[0]!.refuse()
    await h.settle()
    await h.turn('t1')
    for (const t of h.timers) {
      if (!t.cancelled) {
        t.fn()
      }
    }
    await h.settle()
    // Nothing more is posted, resync included; no heartbeat; no child respawned or started.
    expect(h.posts.length).toBe(1)
    expect(h.timers.find((t) => t.kind === 'every')!.cancelled).toBe(true)
    expect(h.children.length).toBe(1)
    expect(h.children[0]!.killed).toBe(true)
  })

  test("a 409 under a nonce the module has since replaced (its own child restarted) is a lost post: the new child's posts go on", async () => {
    const h = harness({ hold: true })
    await h.ready()
    h.children[0]!.end()
    await h.settle()
    h.timers.find((t) => t.kind === 'after')!.fn()
    await h.settle()
    h.children[1]!.write(hello(SID, SOCK, undefined, 'n1'))
    await h.settle()
    h.posts[0]!.refuse()
    await h.settle()
    h.timers.filter((t) => t.kind === 'after' && !t.cancelled).at(-1)!.fn()
    await h.settle()
    expect(h.posts.length).toBe(2)
    expect(h.posts[1]!.nonce).toBe('n1')
    expect(h.posts[1]!.events.map((e) => e.type)).toEqual(['session'])
    h.posts[1]!.release()
    await h.settle()
    expect(h.posts.length).toBe(3)
    expect(h.posts[2]!.nonce).toBe('n1')
    expect(h.posts[2]!.events.map((e) => e.type)).toEqual(['resync'])
  })

  test("the first post lost (session start and all): the recovery's resync carries the session's start info, which the child takes", async () => {
    const h = harness({ failAt: [0] })
    await h.ready()
    expect(h.posts[0]!.events.map((e) => e.type)).toEqual(['session'])
    await h.fire(500)
    expect(h.posts.slice(1).map((p) => p.events.map((e) => e.type))).toEqual([['gap'], ['resync']])
    expect(h.posts[2]!.events[0]).toMatchObject({ sessionInfo: { session: SID, cwd: '/w', surface: 'terminal', isInteractive: true, model: 'claude-haiku', version: '2.1.300' } })
  })

  test('the heartbeat carries the turn state', async () => {
    const h = harness()
    await h.ready()
    h.timers.find((t) => t.kind === 'every')!.fn()
    await h.settle()
    expect(h.ofType('heartbeat')[0]).toMatchObject({ state: { mainTurn: null, isStreaming: false, tools: [] } })
  })
})

describe('commands', () => {
  test('a line split across pieces is answered once whole: ping, with the turn state', async () => {
    const h = harness()
    await h.ready()
    h.children[0]!.write('{"id":"c1",')
    await h.settle()
    expect(h.ofType('result').length).toBe(0)
    h.children[0]!.write('"op":"ping"}\n')
    await h.settle()
    expect(h.ofType('result')[0]).toMatchObject({ id: 'c1', op: 'ping', ok: true, result: { pong: true, state: { mainTurn: null, isStreaming: false } } })
  })

  test('mid-turn, mid-model and mid-tool, ping says so', async () => {
    const h = harness()
    await h.ready()
    await h.hook('turn.start', { turnId: 't1' })(h.engine, { turnId: 't1', text: 'go' }, async () => ({ turnId: 't1' }))
    // During a model request of the main loop.
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: 'a' }], async () => {
      h.children[0]!.write(line({ id: 'c2', op: 'ping' }))
      await h.settle()
    })
    expect(h.ofType('result')[0]).toMatchObject({ id: 'c2', result: { state: { mainTurn: 't1', isStreaming: true } } })
    // During a Bash call.
    await h.hook('tool.call', { tool: 'Bash' })(h.engine, { tool: 'Bash', tool_use_id: 'tu1', command: 'sleep' }, async () => {
      h.children[0]!.write(line({ id: 'c3', op: 'ping' }))
      await h.settle()
      return { text: 'done' }
    })
    await h.settle()
    expect(h.ofType('result')[1]).toMatchObject({ id: 'c3', result: { state: { mainTurn: 't1', isStreaming: false, tools: ['Bash'] } } })
  })

  test('an op the mod does not know is refused, saying which', async () => {
    const h = harness()
    await h.ready()
    h.children[0]!.write(line({ id: 'c4', op: 'levitate' }))
    await h.settle()
    expect(h.ofType('result')[0]).toMatchObject({ id: 'c4', op: 'levitate', ok: false, error: 'unknown op: levitate' })
  })

  test('a line that is not JSON is passed by', async () => {
    const h = harness()
    await h.ready()
    h.children[0]!.write('garbage\n')
    h.children[0]!.write(line({ id: 'c5', op: 'ping' }))
    await h.settle()
    expect(h.ofType('result').map((e) => e.id)).toEqual(['c5'])
  })
})

describe('the stream', () => {
  test('turn.step: each chunk tagged with turn, agent, step and its index, the engine items left out; the stream passes unchanged', async () => {
    const h = harness()
    await h.ready()
    const chunks = [
      { kind: 'engine', ref: 1 },
      { kind: 'thinking', index: 0, text: 'hm' },
      { kind: 'text', index: 1, text: 'Hel' },
      { kind: 'text', index: 1, text: 'lo' },
      { kind: 'stop', stopReason: 'end_turn', usage: null },
    ]
    const { yielded, returned } = await h.step({ turnId: 't1', index: 2, model: 'm', effort: 'high', messageCount: 4 }, chunks)
    expect(yielded).toEqual(chunks)
    expect(returned).toMatchObject({ turnId: 't1', stopReason: 'end_turn' })
    const sent = h.ofType('chunk')
    expect(sent.map((e) => e.chunkIndex)).toEqual([0, 1, 2, 3])
    expect(sent[2]).toMatchObject({ turnId: 't1', agentId: null, step: 2, chunkIndex: 2, chunk: { kind: 'text', index: 1, text: 'lo' } })
    // No row came for its blocks: the step's end waits for them, at most this long.
    await h.fire(STEP_END_WAIT_MS)
    expect(h.ofType('step').map((e) => e.phase)).toEqual(['start', 'end'])
    expect(h.ofType('step')[0]).toMatchObject({ model: 'm', effort: 'high', messageCount: 4 })
    // Its stamp `t` is what DX4's step-end carries (sminos_plane).
    expect(h.ofType('step')[1]).toMatchObject({ stopReason: 'end_turn', t: expect.any(Number) })
  })

  test("a subagent's chunks carry its agentId", async () => {
    const h = harness()
    await h.ready()
    await h.step({ turnId: 'ts', index: 0, model: 'm', messageCount: 1, agentId: 'a7' }, [{ kind: 'text', index: 0, text: 'sub' }])
    expect(h.ofType('chunk')[0]).toMatchObject({ agentId: 'a7', turnId: 'ts', chunk: { text: 'sub' } })
  })

  test('one post in flight at a time; what comes meanwhile goes in the next, in order', async () => {
    const h = harness({ hold: true })
    await h.start()
    h.children[0]!.write(hello())
    await h.settle()
    expect(h.posts.length).toBe(1)
    await h.hook('turn.start', { turnId: 't1' })(h.engine, { turnId: 't1', text: '' }, async () => ({ turnId: 't1' }))
    await h.hook('turn.start', { turnId: 't2' })(h.engine, { turnId: 't2', text: '', agentId: 'a1' }, async () => ({ turnId: 't2' }))
    await h.settle()
    expect(h.posts.length).toBe(1)
    h.posts[0]!.release()
    await h.settle()
    // The resync goes alone, and what came meanwhile after it.
    expect(h.posts.length).toBe(2)
    expect(h.posts[1]!.events.map((e) => e.type)).toEqual(['resync'])
    h.posts[1]!.release()
    await h.settle()
    expect(h.posts.length).toBe(3)
    expect(h.posts[2]!.events.map((e) => e.turnId)).toEqual(['t1', 't2'])
  })

  test('a post lost mid-message: the next opens with the gap and a resync whose text covers its upTo', async () => {
    const h = harness({ hold: true })
    await h.start()
    h.children[0]!.write(hello())
    await h.settle()
    // The session's start, then its resync.
    h.posts[0]!.release()
    await h.settle()
    h.posts[1]!.release()
    await h.settle()
    const e = { turnId: 't1', index: 0, model: 'm', messageCount: 1 }
    const tag = { turnId: 't1', agentId: null, step: 0 }
    const gen = h.hook('turn.step', e)(h.engine, e, () => {
      const g = (async function* () {
        yield { kind: 'text', index: 0, text: 'A' }
        yield { kind: 'text', index: 0, text: 'B' }
        yield { kind: 'text', index: 0, text: 'C' }
        return { turnId: 't1', index: 0, answer: 'ABC', toolUses: [], stopReason: 'end_turn', usage: null }
      })() as AsyncGenerator<unknown, unknown> & { result: Promise<unknown> }
      g.result = Promise.resolve({ turnId: 't1', index: 0, stopReason: 'end_turn', usage: null })
      return g
    }) as AsyncGenerator<unknown, unknown>
    await gen.next() // step start posted (2); A queued
    await h.settle()
    h.posts[2]!.release()
    await h.settle()
    expect(h.posts[3]!.events).toMatchObject([{ type: 'chunk', ...tag, chunkIndex: 0 }])
    await gen.next() // B queued behind the post of A
    await h.settle()
    h.posts[3]!.fail() // A and B never reach the child
    await h.settle()
    expect(h.posts.length).toBe(4) // the next post waits
    h.timers.filter((t) => t.kind === 'after').at(-1)!.fn()
    await h.settle()
    // The gap, then the resync in a post of its own.
    expect(h.posts[4]!.events).toMatchObject([{ type: 'gap', dropped: 2 }])
    h.posts[4]!.release()
    await h.settle()
    expect(h.posts[5]!.events).toMatchObject([{ type: 'resync', streaming: [{ ...tag, upTo: 1, blocks: [{ index: 0, kind: 'text', text: 'AB', upTo: 1 }] }] }])
    h.posts[5]!.release()
    await gen.next() // C follows the resync
    await h.settle()
    expect(h.posts[6]!.events).toMatchObject([{ type: 'chunk', ...tag, chunkIndex: 2, chunk: { text: 'C' } }])
  })

  test('a child replaced mid-message gets the message so far in its first post', async () => {
    const h = harness()
    await h.ready()
    await h.step({ turnId: 't0', index: 0, model: 'm', messageCount: 1 }, [], async () => {
      // Mid-message: the child dies and the next says hello.
      await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1, agentId: 'a1' }, [{ kind: 'text', index: 0, text: 'Hel' }], async () => {
        h.children[0]!.end()
        await h.settle()
        h.timers.filter((t) => t.kind === 'after').at(-1)!.fn()
        await h.settle()
        h.children[1]!.write(hello())
        await h.settle()
        expect(h.posts.slice(-2).map((p) => p.events.map((e) => e.type))).toEqual([['session'], ['resync']])
        expect(h.posts.at(-1)!.events[0]).toMatchObject({
          streaming: [
            { turnId: 't0', agentId: null, step: 0, upTo: -1, blocks: [] },
            { turnId: 't1', agentId: 'a1', step: 0, upTo: 0, blocks: [{ index: 0, kind: 'text', text: 'Hel', upTo: 0 }] },
          ],
        })
      })
    })
  })

  test('tool calls and their results; every string capped at any depth, and each cut flagged', async () => {
    const h = harness()
    await h.ready()
    const long = 'x'.repeat(TEXT_CAP + 10)
    const edits = [{ old_string: long, new_string: 'y' }]
    await h.hook('tool.call', { tool: 'MultiEdit' })(h.engine, { tool: 'MultiEdit', tool_use_id: 'tu9', agentId: 'a1', file_path: '/f', edits }, async () => ({ text: long, isError: false }))
    await h.settle()
    const [call, result] = h.ofType('tool')
    expect(call).toMatchObject({ phase: 'call', toolUseId: 'tu9', tool: 'MultiEdit', agentId: 'a1', input: { file_path: '/f', edits: [{ new_string: 'y' }] }, truncated: true })
    const input = call!.input as { edits: { old_string: string }[] }
    expect(input.edits[0]!.old_string.length).toBe(TEXT_CAP)
    expect(Object.keys(input).sort()).toEqual(['edits', 'file_path'])
    expect(result).toMatchObject({ phase: 'result', toolUseId: 'tu9', isError: false, truncated: true })
    expect(String(result!.text).length).toBe(TEXT_CAP)
  })

  test('a denied call is reported denied; a long denial and a long prompt are cut and flagged', async () => {
    const h = harness()
    await h.ready()
    await h.hook('tool.call', { tool: 'Bash' })(h.engine, { tool: 'Bash', tool_use_id: 'tu2', command: 'rm' }, async () => ({ deny: 'no' }))
    await h.hook('tool.call', { tool: 'Bash' })(h.engine, { tool: 'Bash', tool_use_id: 'tu3', command: 'rm' }, async () => ({ deny: 'n'.repeat(TEXT_CAP + 1) }))
    await h.hook('turn.start', { turnId: 't1' })(h.engine, { turnId: 't1', text: 'p'.repeat(TEXT_CAP + 1) }, async () => ({ turnId: 't1' }))
    await h.settle()
    const tools = h.ofType('tool')
    expect(tools[1]).toMatchObject({ phase: 'result', denied: 'no' })
    expect(tools[1]!.truncated).toBeUndefined()
    expect(tools[3]).toMatchObject({ phase: 'result', truncated: true })
    expect(String(tools[3]!.denied).length).toBe(TEXT_CAP)
    expect(h.ofType('turn')[0]).toMatchObject({ phase: 'start', truncated: true })
    expect(String(h.ofType('turn')[0]!.text).length).toBe(TEXT_CAP)
  })

  test('subagents: spawned and stopped', async () => {
    const h = harness()
    await h.ready()
    const spawn = { tool_use_id: 'tu3', prompt: 'p', description: 'scout', subagentType: 'Explore', background: true, fork: false, parentModel: 'm', provider: { plugin: 'engine', tier: 'core' } }
    await h.hook('agent.spawn', spawn)(h.engine, spawn, async () => ({ model: 'claude-haiku', agentId: 'a9' }))
    await h.hook('classic.SubagentStop', { hook_event_name: 'SubagentStop' })(h.engine, { hook_event_name: 'SubagentStop', agent_id: 'a9', agent_type: 'Explore' }, async () => ({}))
    await h.settle()
    expect(h.ofType('agent')).toMatchObject([
      { phase: 'spawn', agentId: 'a9', subagentType: 'Explore', description: 'scout', background: true, model: 'claude-haiku', parentAgentId: null },
      { phase: 'stop', agentId: 'a9', agentType: 'Explore' },
    ])
  })

  test("turn boundaries, and the main turn's usage at its end", async () => {
    const h = harness()
    await h.ready()
    await h.hook('turn.start', { turnId: 't1' })(h.engine, { turnId: 't1', text: 'go' }, async () => ({ turnId: 't1' }))
    const usage = { input_tokens: 1, output_tokens: 2, cache_creation_input_tokens: 0, cache_read_input_tokens: 0, model: 'm' }
    await h.hook('turn.complete', { turnId: 't1' })(h.engine, { turnId: 't1', answer: 'ok', durationMs: 1, reason: 'answer', usage }, async () => ({ text: 'ok' }))
    await h.settle()
    expect(h.ofType('turn')).toMatchObject([
      { phase: 'start', turnId: 't1', agentId: null, text: 'go' },
      { phase: 'complete', turnId: 't1', reason: 'answer', usage },
    ])
    expect(h.ofType('usage')[0]).toMatchObject({ context: { tokens: 5000, window: 200000 } })
  })

  test("a /clear: the old child gets the end and nothing after it; the new session's events reach its own child", async () => {
    const h = harness()
    await h.ready()
    await h.hook('turn.start', { turnId: 'old' })(h.engine, { turnId: 'old', text: 'before' }, async () => ({ turnId: 'old' }))
    await h.hook('session.end', {})(h.engine, { reason: 'clear', sessionId: SID }, async () => ({}))
    await h.settle()
    // The new session's first turn, before its id is known.
    await h.hook('turn.start', { turnId: 'new' })(h.engine, { turnId: 'new', text: 'after' }, async () => ({ turnId: 'new' }))
    await h.settle()
    const toOld = () => h.posts.filter((p) => p.socketPath === SOCK).flatMap((p) => p.events)
    expect(toOld().at(-1)).toMatchObject({ type: 'session', phase: 'end', reason: 'clear' })
    expect(toOld().some((e) => e.turnId === 'new')).toBe(false)
    // The id is looked for at once, not at the heartbeat.
    const NEW = '6c000002-0000-4000-8000-00000000006c'
    const NEWSOCK = `/tmp/s/bridge/${NEW}.sock`
    h.setSession(NEW)
    h.timers.filter((t) => t.kind === 'after').at(-1)!.fn()
    await h.settle()
    expect(h.children[0]!.killed).toBe(true)
    expect(h.children[1]!.argv).toEqual(childArgv(h, NEW))
    h.children[1]!.write(hello(NEW, NEWSOCK))
    await h.settle()
    const toNew = h.posts.filter((p) => p.socketPath === NEWSOCK).flatMap((p) => p.events)
    expect(toNew.map((e) => e.type)).toEqual(['session', 'resync'])
    expect(toNew[0]).toMatchObject({ phase: 'start', session: NEW })
    expect(toNew[1]).toMatchObject({ turns: [{ turnId: 'new' }] })
    expect(toOld().some((e) => e.turnId === 'new')).toBe(false)
  })

  test('the session end is reported', async () => {
    const h = harness()
    await h.ready()
    await h.hook('session.end', {})(h.engine, { reason: 'prompt_input_exit', sessionId: SID }, async () => ({}))
    await h.settle()
    expect(h.ofType('session').map((e) => e.phase)).toEqual(['start', 'end'])
    expect(h.ofType('session')[1]).toMatchObject({ reason: 'prompt_input_exit' })
  })
})

describe('steer', () => {
  test('mid-turn: a user row appended to the conversation, mirrored in the transcript, its uuid answered', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const r = await h.command({ op: 'steer', text: 'also print the date' })
    expect(r).toMatchObject({ op: 'steer', ok: true, result: { row: 'row-1' } })
    // The owner's words under the steer's own first line: the row says it is a steer.
    expect(STEER_LINE).toBe('[sminos steer from human]')
    expect(h.calls[0]).toEqual({ op: 'append', args: { message: { type: 'user', content: [{ type: 'text', text: '[sminos steer from human]\nalso print the date' }] } } })
    // The mirror carries the words alone.
    expect(h.logs).toContain('steer: also print the date')
  })

  test("a steer whose text is the interrupt's marker or one of the bridge's notes goes in as a steer: its first line keeps the row from reading as either", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const moved = 'Task b1, the Bash command the interrupt moved to the background, was then stopped: it is not running, and no notification will come for it.'
    const texts = ['[Request interrupted by user]', '[Request interrupted by user from the desk]\nTask x was then stopped', stopNote('b1', 'desk'), `The interrupt came from the desk.\n${moved}`]
    for (const text of texts) {
      expect(await h.command({ op: 'steer', text })).toMatchObject({ ok: true })
    }
    const appended = h.calls.filter((c) => c.op === 'append').map((c) => (c.args as { message: { content: { text: string }[] } }).message.content[0]!.text)
    expect(appended).toEqual(texts.map((text) => `${STEER_LINE}\n${text}`))
  })

  test('idle: refused, nothing appended (a send is how an idle session is reached)', async () => {
    const h = harness()
    await h.ready()
    const r = await h.command({ op: 'steer', text: 'hello' })
    expect(r).toMatchObject({ ok: false })
    expect(String(r.error)).toContain('no turn is running')
    expect(h.calls.length).toBe(0)
  })

  test('a steer that arrives during the final response wakes the session once at the turn end, without repeating its text', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    // The final response streams; the steer is appended during it; the response ends the turn.
    await h.step({ turnId: 't1', index: 2, model: 'm', messageCount: 5 }, [{ kind: 'text', index: 0, text: 'Done.' }], async () => {
      await h.command({ op: 'steer', text: 'use tabs' })
    })
    await h.complete('t1')
    const submits = h.calls.filter((c) => c.op === 'submit').map((c) => c.args as { text: string; asUser?: boolean })
    expect(submits.length).toBe(1)
    expect(submits[0]!.asUser).toBe(true)
    expect(submits[0]!.text).not.toContain('use tabs')
    expect(submits[0]!.text).toBe(wakeText('answer', [NOTE]))
    // The next turn's end owes nothing.
    await h.turn('t2')
    await h.complete('t2')
    expect(h.calls.filter((c) => c.op === 'submit').length).toBe(1)
  })

  test("a steer whose append is still pending when its turn ends is bound to that turn: it wakes once the row is in, and no later turn's end", async () => {
    const h = harness({ holdAppend: true })
    await h.ready()
    await h.turn('t1')
    h.children[0]!.write(line({ id: 'late', op: 'steer', text: 'mind the tests' }))
    await h.settle()
    expect(h.appends.length).toBe(1)
    await h.complete('t1') // the turn ends while the append is pending
    expect(h.calls.filter((c) => c.op === 'submit').length).toBe(0)
    await h.turn('t2') // an unrelated turn starts before the append lands
    h.appends[0]!()
    await h.settle()
    expect(h.ofType('result').find((e) => e.id === 'late')).toMatchObject({ ok: true, result: { row: 'row-1' } })
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual([wakeText('answer', [NOTE])])
    await h.complete('t2')
    expect(h.calls.filter((c) => c.op === 'submit').length).toBe(1)
  })

  test('two steers pending when their turn answers wake it once, after both rows are in', async () => {
    const h = harness({ holdAppend: true })
    await h.ready()
    await h.turn('t1')
    h.children[0]!.write(line({ id: 's1', op: 'steer', text: 'one' }))
    h.children[0]!.write(line({ id: 's2', op: 'steer', text: 'two' }))
    await h.settle()
    expect(h.appends.length).toBe(2)
    await h.complete('t1')
    h.appends[0]!()
    await h.settle()
    expect(h.calls.filter((c) => c.op === 'submit').length).toBe(0) // the second is still outstanding
    h.appends[1]!()
    await h.settle()
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual([wakeText('answer', [NOTE, NOTE])])
  })

  test('an appended unread steer and a pending one on one answered turn wake it once, when the pending one lands', async () => {
    const h = harness({ holdAppend: true })
    await h.ready()
    await h.turn('t1')
    h.children[0]!.write(line({ id: 's1', op: 'steer', text: 'one' }))
    await h.settle()
    h.appends[0]!() // in, and no request reads it
    await h.settle()
    h.children[0]!.write(line({ id: 's2', op: 'steer', text: 'two' }))
    await h.settle()
    await h.complete('t1')
    expect(h.calls.filter((c) => c.op === 'submit').length).toBe(0) // waits for the outstanding append
    h.appends[1]!()
    await h.settle()
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual([wakeText('answer', [NOTE, NOTE])])
    await h.turn('t2')
    await h.complete('t2')
    expect(h.calls.filter((c) => c.op === 'submit').length).toBe(1)
  })

  test("a refused append settles its turn's wake: the other steer's row still wakes it once", async () => {
    const h = harness({ holdAppend: true, denyAppend: 'blocked' })
    await h.ready()
    await h.turn('t1')
    h.children[0]!.write(line({ id: 's1', op: 'steer', text: 'kept' }))
    h.children[0]!.write(line({ id: 's2', op: 'steer', text: 'blocked' }))
    await h.settle()
    h.appends[0]!()
    await h.settle()
    await h.complete('t1')
    expect(h.calls.filter((c) => c.op === 'submit').length).toBe(0)
    h.appends[1]!() // refused
    await h.settle()
    expect(h.ofType('result').find((e) => e.id === 's2')).toMatchObject({ ok: false })
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual([wakeText('answer', [NOTE])])
  })

  test('a pending steer whose turn is interrupted wakes nothing when its row lands', async () => {
    const h = harness({ holdAppend: true })
    await h.ready()
    await h.turn('t1')
    h.children[0]!.write(line({ id: 'late', op: 'steer', text: 'stop that' }))
    await h.settle()
    await h.complete('t1', 'aborted')
    h.appends[0]!()
    await h.settle()
    expect(h.calls.filter((c) => c.op === 'submit').length).toBe(0)
  })

  test('a steer a later request read is not submitted again; nor one whose turn was interrupted', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.command({ op: 'steer', text: 'read me' })
    await h.step({ turnId: 't1', index: 1, model: 'm', messageCount: 3 }, [])
    await h.complete('t1')
    await h.turn('t2')
    await h.command({ op: 'steer', text: 'too late' })
    await h.complete('t2', 'aborted')
    expect(h.calls.filter((c) => c.op === 'submit')).toEqual([])
  })
})

describe('interrupt', () => {
  test('aborts the main turn, then stops each Bash call the abort moved to the background, as Esc would', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    // An earlier Bash the model itself ran in the background: done before the interrupt.
    await h.hook('tool.call', { tool: 'Bash' })(h.engine, { tool: 'Bash', tool_use_id: 'tu0', command: 'srv &' }, async () => ({ text: 'Command running in background with ID: early01. Output is being written to: /x' }))
    let finish: (text: string) => void = () => undefined
    const running = h.hook('tool.call', { tool: 'Bash' })(h.engine, { tool: 'Bash', tool_use_id: 'tu1', command: 'python3 -c sleep' }, () => new Promise((resolve) => (finish = (text) => resolve({ text }))))
    await h.settle()
    const answered = h.command({ op: 'interrupt' })
    await h.settle()
    expect(h.calls[0]).toEqual({ op: 'abort', args: { turnId: 't1' } })
    finish('Command running in background with ID: b5y6zo7fe. Output is being written to: /tmp/o')
    await running
    const r = await answered
    expect(r).toMatchObject({ ok: true, result: { turnId: 't1', stopped: ['b5y6zo7fe'], running: [] } })
    expect(h.calls.filter((c) => c.op === 'tool')).toEqual([{ op: 'tool', args: { tool: 'TaskStop', task_id: 'b5y6zo7fe' } }])
  })

  test('idle: nothing to interrupt, said so', async () => {
    const h = harness()
    await h.ready()
    const r = await h.command({ op: 'interrupt' })
    expect(r).toMatchObject({ ok: true, result: { turnId: null, stopped: [], running: [] } })
    expect(h.calls.length).toBe(0)
  })

  test("only the aborted turn's calls: a background subagent's own background Bash in the same window is left running; a foreground subagent's is stopped", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const spawn = async (agentId: string, background: boolean) => {
      const e = { tool_use_id: `tu-${agentId}`, prompt: 'p', description: agentId, subagentType: 'general-purpose', background, fork: false, parentModel: 'm', provider: { plugin: 'engine', tier: 'core' } }
      await h.hook('agent.spawn', e)(h.engine, e, async () => ({ model: 'm', agentId }))
    }
    await spawn('bgagent', true)
    await spawn('fgagent', false)
    const finishers: Record<string, (text: string) => void> = {}
    const run = (id: string, agentId?: string) =>
      h.hook('tool.call', { tool: 'Bash' })(h.engine, { tool: 'Bash', tool_use_id: id, command: 'sleep', ...(agentId !== undefined && { agentId }) }, () => new Promise((resolve) => (finishers[id] = (text) => resolve({ text }))))
    const calls = [run('tu-main'), run('tu-bg', 'bgagent'), run('tu-fg', 'fgagent')]
    await h.settle()
    const answered = h.command({ op: 'interrupt' })
    await h.settle()
    finishers['tu-main']!('Command running in background with ID: mainbash. Output is being written to: /o')
    // The background subagent launches its own background Bash in the window: the same words.
    finishers['tu-bg']!('Command running in background with ID: subbash. Output is being written to: /o')
    finishers['tu-fg']!('Command running in background with ID: fgbash. Output is being written to: /o')
    await Promise.all(calls)
    const r = await answered
    expect(r).toMatchObject({ ok: true, result: { turnId: 't1', stopped: ['mainbash', 'fgbash'], running: [] } })
    expect(h.calls.filter((c) => c.op === 'tool').map((c) => (c.args as { task_id: string }).task_id)).toEqual(['mainbash', 'fgbash'])
  })

  test('a TaskStop that fails is no success: the answer names the task still running', async () => {
    const h = harness({ taskStopFails: ['stuck01'] })
    await h.ready()
    await h.turn('t1')
    let finish: (text: string) => void = () => undefined
    const running = h.hook('tool.call', { tool: 'Bash' })(h.engine, { tool: 'Bash', tool_use_id: 'tu1', command: 'sleep' }, () => new Promise((resolve) => (finish = (text) => resolve({ text }))))
    await h.settle()
    const answered = h.command({ op: 'interrupt' })
    await h.settle()
    finish('Command running in background with ID: stuck01. Output is being written to: /o')
    await running
    expect(await answered).toMatchObject({ ok: true, result: { turnId: 't1', stopped: [], running: ['stuck01'] } })
    await h.complete('t1', 'aborted')
    const record = said(h.conversation)
    expect(record).toContain('stuck01')
    expect(record).toContain('may still be running')
    expect(record).not.toContain('is not running')
  })

  test("the interrupt leaves the model its record, read at the next request: Esc's marker in a row of its own, then a note: from the desk, and the Bash call it moved to the background stopped, not running", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    let finish: (text: string) => void = () => undefined
    const running = h.hook('tool.call', { tool: 'Bash' })(h.engine, { tool: 'Bash', tool_use_id: 'tu1', command: 'python3 -c sleep' }, () => new Promise((resolve) => (finish = (text) => resolve({ text }))))
    await h.settle()
    const answered = h.command({ op: 'interrupt', from: 'desk' })
    await h.settle()
    finish('Command running in background with ID: b5y6zo7fe. Output is being written to: /tmp/o. You will be notified when it completes.')
    // The moved call's result goes back to the engine (which ends the turn on it) only once the record is in:
    // a turn queued behind this one takes its messages before it waits for any hook.
    const rowsWhenBack = Promise.resolve(running).then(() => h.conversation.length)
    expect(await rowsWhenBack).toBe(2)
    // What `sminos interrupt` and the desk read is unchanged.
    expect(await answered).toEqual(expect.objectContaining({ ok: true, result: { turnId: 't1', stopped: ['b5y6zo7fe'], running: [] } }))
    await h.complete('t1', 'aborted')
    await h.turn('t2')
    await h.step({ turnId: 't2', index: 0, model: 'm', messageCount: 4 }, [])
    const read = h.requests[h.requests.length - 1]!
    // The marker's row holds the marker alone, as Esc's does: a transcript's reader knows an interrupt by nothing else.
    expect(read).toEqual([
      { type: 'user', content: [{ type: 'text', text: '[Request interrupted by user]' }] },
      { type: 'user', content: [{ type: 'text', text: expect.stringMatching(/^The interrupt came from the desk\.\nTask b5y6zo7fe, .* was then stopped: it is not running/) }] },
    ])
    // The terminal draws no appended row: a transcript line mirrors both, on one line.
    expect(h.logs).toContain(`interrupt: ${said(read).split('\n').join(' ')}`)
    // Its rows are named on the stream, as every row the session keeps is.
    expect(h.ofType('row-seen').filter((e) => e.door === 'note').length).toBe(2)
  })

  test('an interrupt with nothing to stop still leaves the record; one not from the desk says it came from outside the terminal', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    expect(await h.command({ op: 'interrupt' })).toMatchObject({ ok: true, result: { turnId: 't1', stopped: [], running: [] } })
    await h.complete('t1', 'aborted')
    await h.turn('t2')
    await h.step({ turnId: 't2', index: 0, model: 'm', messageCount: 3 }, [])
    expect(said(h.requests[h.requests.length - 1]!)).toBe('[Request interrupted by user]\nThe interrupt came from outside the terminal.')
  })

  test('a marker a hook refused leaves no note after it: a note alone would read as no interrupt at all', async () => {
    const h = harness({ denyAppend: '[Request interrupted by user]' })
    await h.ready()
    await h.turn('t1')
    expect(await h.command({ op: 'interrupt', from: 'desk' })).toMatchObject({ ok: true, result: { turnId: 't1' } })
    expect(h.calls.filter((c) => c.op === 'append').length).toBe(1)
    expect(h.conversation).toEqual([])
    expect(h.logs.some((l) => l.startsWith('interrupt: '))).toBe(false)
  })

  test('a turn the bridge did not interrupt gets nothing extra: one that answered, and one aborted from the terminal', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.hook('tool.call', { tool: 'Bash' })(h.engine, { tool: 'Bash', tool_use_id: 'tu1', command: 'ls' }, async () => ({ text: 'a\nb' }))
    await h.complete('t1')
    await h.turn('t2')
    await h.complete('t2', 'aborted')
    await h.turn('t3')
    await h.step({ turnId: 't3', index: 0, model: 'm', messageCount: 6 }, [])
    expect(h.requests[h.requests.length - 1]).toEqual([])
    expect(h.calls.filter((c) => c.op === 'append')).toEqual([])
  })

  test('an interrupt naming its turn aborts that turn alone: another, or none, is refused turn-ended with nothing aborted', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.complete('t1')
    expect(await h.command({ op: 'interrupt', turn: 't1' })).toMatchObject({ ok: false, code: 'turn-ended' })
    await h.turn('t2')
    expect(await h.command({ op: 'interrupt', turn: 't1' })).toMatchObject({ ok: false, code: 'turn-ended' })
    expect(h.calls).toEqual([])
    expect(await h.command({ op: 'interrupt', turn: 't2' })).toMatchObject({ ok: true, result: { turnId: 't2' } })
    expect(h.calls[0]).toEqual({ op: 'abort', args: { turnId: 't2' } })
  })

  test('an abort the engine refuses records nothing, and the turn ends without waiting on it', async () => {
    const h = harness({ abortFails: true })
    await h.ready()
    await h.turn('t1')
    expect(await h.command({ op: 'interrupt', from: 'desk' })).toMatchObject({ ok: false })
    await h.complete('t1')
    expect(h.calls.filter((c) => c.op === 'append')).toEqual([])
  })

  test("a second interrupt of the same turn, which the engine refuses, leaves the first's record whole", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    let finish: (text: string) => void = () => undefined
    const running = h.hook('tool.call', { tool: 'Bash' })(h.engine, { tool: 'Bash', tool_use_id: 'tu1', command: 'sleep' }, () => new Promise((resolve) => (finish = (text) => resolve({ text }))))
    await h.settle()
    const first = h.command({ op: 'interrupt', from: 'desk' })
    await h.settle()
    expect(await h.command({ op: 'interrupt', from: 'desk' })).toMatchObject({ ok: false, error: expect.stringContaining('already ending') })
    finish('Command running in background with ID: b5y6zo7fe. Output is being written to: /o')
    expect(await Promise.resolve(running).then(() => h.conversation.length)).toBe(2)
    expect(await first).toMatchObject({ ok: true, result: { turnId: 't1', stopped: ['b5y6zo7fe'], running: [] } })
    await h.complete('t1', 'aborted')
    expect(h.calls.filter((c) => c.op === 'append').length).toBe(2)
    const record = said(h.conversation)
    expect(record).toMatch(/^\[Request interrupted by user\]\nThe interrupt came from the desk\.\n/)
    expect(record).toContain('b5y6zo7fe')
  })

  test('a moved Bash call waits for the record at most INTERRUPT_HOLD_MS (a TaskStop that never answers)', async () => {
    const h = harness({ taskStopHangs: true })
    await h.ready()
    await h.turn('t1')
    let finish: (text: string) => void = () => undefined
    let isBack = false
    const running = Promise.resolve(
      h.hook('tool.call', { tool: 'Bash' })(h.engine, { tool: 'Bash', tool_use_id: 'tu1', command: 'sleep' }, () => new Promise((resolve) => (finish = (text) => resolve({ text })))),
    ).then(() => (isBack = true))
    await h.settle()
    void h.command({ op: 'interrupt', from: 'desk' }).catch(() => undefined)
    await h.settle()
    finish('Command running in background with ID: stuck01. Output is being written to: /o')
    await h.settle()
    expect(isBack).toBe(false)
    await h.fire(INTERRUPT_HOLD_MS)
    await running
    expect(isBack).toBe(true)
  })
})

describe('interrupt: the reply it cut off', () => {
  /** The cut-off row's first line; the cut-off text follows it. */
  const CUT_OFF =
    'The interrupt cut off the reply you were writing. The person was shown what you had written of it, the text after this line, but it is not in the conversation as your reply.'
  const row = (text: string) => ({ type: 'user', content: [{ type: 'text', text }] })
  const MARKER = row('[Request interrupted by user]')
  /** The record the next request carries, once the interrupted turn ended. */
  const nextRead = async (h: ReturnType<typeof harness>) => {
    await h.complete('t1', 'aborted')
    await h.turn('t2')
    await h.step({ turnId: 't2', index: 0, model: 'm', messageCount: 5 }, [])
    return h.requests[h.requests.length - 1]!
  }

  test('text the turn streamed and no row kept goes in a third row, after the marker and the note, both unchanged; the thinking is left out', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const chunks = [
      { kind: 'thinking', index: 0, text: 'counting' },
      { kind: 'text', index: 1, text: '1, 2, ' },
      { kind: 'text', index: 1, text: '3, 4' },
    ]
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, chunks, async () => {
      // The thinking block completed: the engine kept it as a row. The text was cut mid-block.
      await h.responseRow({ type: 'thinking', thinking: 'counting', signature: 's' })
      expect(await h.command({ op: 'interrupt', from: 'desk' })).toMatchObject({ ok: true, result: { turnId: 't1', stopped: [], running: [] } })
    })
    expect(await nextRead(h)).toEqual([MARKER, row('The interrupt came from the desk.'), row(`${CUT_OFF}\n1, 2, 3, 4`)])
    // Each row is named on the stream, as every row the session keeps is.
    expect(h.ofType('row-seen').filter((e) => e.door === 'note').length).toBe(3)
  })

  test("with text cut off, the note is byte for byte today's: its origin and its task lines alone, the closed text DX4 and MAWS match whole", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    let finish: (text: string) => void = () => undefined
    const running = h.hook('tool.call', { tool: 'Bash' })(h.engine, { tool: 'Bash', tool_use_id: 'tu1', command: 'python3 -c sleep' }, () => new Promise((resolve) => (finish = (text) => resolve({ text }))))
    await h.settle()
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: 'Still counting: 1, 2' }], async () => {
      const answered = h.command({ op: 'interrupt', from: 'desk' })
      await h.settle()
      finish('Command running in background with ID: b5y6zo7fe. Output is being written to: /tmp/o')
      await running
      expect(await answered).toMatchObject({ ok: true, result: { turnId: 't1', stopped: ['b5y6zo7fe'], running: [] } })
    })
    const note =
      'The interrupt came from the desk.\nTask b5y6zo7fe, the Bash command the interrupt moved to the background, was then stopped: it is not running, and no notification will come for it.'
    expect(await nextRead(h)).toEqual([MARKER, row(note), row(`${CUT_OFF}\nStill counting: 1, 2`)])
    expect(h.logs).toContain(`interrupt: [Request interrupted by user] ${note.replace('\n', ' ')} The reply it cut off: Still counting: 1, 2`)
  })

  test('a block a row kept is no part of it: only the text no row kept', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const chunks = [
      { kind: 'text', index: 0, text: 'Counting now.' },
      { kind: 'text', index: 1, text: '1, 2' },
    ]
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, chunks, async () => {
      await h.responseRow({ type: 'text', text: 'Counting now.' })
      await h.command({ op: 'interrupt' })
    })
    expect(await nextRead(h)).toEqual([MARKER, row('The interrupt came from outside the terminal.'), row(`${CUT_OFF}\n1, 2`)])
  })

  test("a turn that left no text unkept gets today's record, no third row: its text kept, the unkept thinking, tool input, blank text and a subagent's text left out", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const chunks = [
      { kind: 'thinking', index: 0, text: 'hm' },
      { kind: 'text', index: 1, text: 'Hi' },
      { kind: 'tool', index: 2, id: 'toolu_9', name: 'Bash' },
      { kind: 'input', index: 2, json: '{"command": "ls' },
      { kind: 'text', index: 3, text: '\n\n' },
    ]
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, chunks, async () => {
      await h.responseRow({ type: 'text', text: 'Hi' })
      await h.step({ turnId: 'ts', index: 0, model: 'm', messageCount: 1, agentId: 'a7' }, [{ kind: 'text', index: 0, text: 'the subagent says' }], async () => {
        await h.command({ op: 'interrupt', from: 'desk' })
      })
    })
    expect(await nextRead(h)).toEqual([MARKER, row('The interrupt came from the desk.')])
    expect(h.logs).toContain('interrupt: [Request interrupted by user] The interrupt came from the desk.')
  })

  test('the mirror stays one line, the cut-off text held to its start and said to be cut; its row carries it whole', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const reply = Array.from({ length: 600 }, (_, i) => String(i + 1)).join('\n')
    const chunks = reply.match(/[\s\S]{1,50}/g)!.map((text) => ({ kind: 'text', index: 0, text }))
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, chunks, async () => {
      await h.command({ op: 'interrupt', from: 'desk' })
    })
    expect(await nextRead(h)).toEqual([MARKER, row('The interrupt came from the desk.'), row(`${CUT_OFF}\n${reply}`)])
    const mirror = h.logs.filter((l) => l.startsWith('interrupt: '))
    expect(mirror.length).toBe(1)
    expect(mirror[0]).not.toMatch(/[\r\n]/)
    const shown = /^interrupt: \[Request interrupted by user\] The interrupt came from the desk\. The reply it cut off: (.*)… \((\d+) more characters not shown\)$/.exec(mirror[0]!)
    expect(shown).not.toBeNull()
    const flat = reply.replaceAll('\n', ' ')
    expect(flat.startsWith(shown![1]!)).toBe(true)
    expect(shown![1]!.length).toBeGreaterThan(100)
    expect(shown![1]!.length).toBeLessThanOrEqual(500)
    expect(shown![1]!.length + Number(shown![2])).toBe(flat.length)
  })

  test('a short cut-off text is mirrored whole; a block the bridge kept only the tail of is said to start partway', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const long = `${'x'.repeat(BLOCK_TAIL)}end`
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: long }], async () => {
      await h.command({ op: 'interrupt', from: 'desk' })
    })
    expect(await nextRead(h)).toEqual([
      MARKER,
      row('The interrupt came from the desk.'),
      row(`${CUT_OFF} Only its end was kept, so the text starts partway through.\n${long.slice(-BLOCK_TAIL)}`),
    ])

    const short = harness()
    await short.ready()
    await short.turn('t1')
    await short.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: 'one\ntwo' }], async () => {
      await short.command({ op: 'interrupt', from: 'desk' })
    })
    expect(short.logs).toContain('interrupt: [Request interrupted by user] The interrupt came from the desk. The reply it cut off: one two')
  })

  test('a cut-off row a hook refused leaves the marker and the note kept and mirrored, the refusal in the debug log', async () => {
    const h = harness({ denyAppend: 'The interrupt cut off the reply' })
    await h.ready()
    await h.turn('t1')
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: '1, 2' }], async () => {
      expect(await h.command({ op: 'interrupt', from: 'desk' })).toMatchObject({ ok: true, result: { turnId: 't1' } })
    })
    expect(h.calls.filter((c) => c.op === 'append').length).toBe(3)
    expect(h.conversation).toEqual([MARKER, row('The interrupt came from the desk.')])
    expect(h.logs).toContain("bridge: the interrupt's record was refused: refused by a hook")
    expect(h.logs.filter((l) => l.startsWith('interrupt: '))).toEqual(['interrupt: [Request interrupted by user] The interrupt came from the desk.'])
  })

  test("the text is read once the abort is in: a chunk that lands meanwhile counts, though the abort's unwinding ends the step and the turn before the record", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const e = { turnId: 't1', index: 0, model: 'm', messageCount: 1 }
    const gen = h.hook('turn.step', e)(h.engine, e, () => {
      const g = (async function* () {
        yield { kind: 'text', index: 0, text: '1, 2, ' }
        yield { kind: 'text', index: 0, text: '3' }
        return { turnId: 't1', index: 0, answer: '', toolUses: [], stopReason: null, usage: null }
      })() as AsyncGenerator<unknown, unknown> & { result: Promise<unknown> }
      g.result = Promise.resolve({ turnId: 't1', index: 0, stopReason: null, usage: null })
      return g
    }) as AsyncGenerator<unknown, unknown>
    await gen.next()
    const abort = h.engine.turn.abort
    h.engine.turn.abort = async (args) => {
      await abort(args)
      // A chunk already on its way, then the step unwinds, its end goes out, and the turn ends.
      await gen.next()
      await gen.return(undefined)
      await h.fire(STEP_END_WAIT_MS)
      await h.complete('t1', 'aborted')
    }
    expect(await h.command({ op: 'interrupt', from: 'desk' })).toMatchObject({ ok: true, result: { turnId: 't1' } })
    expect(h.conversation).toEqual([MARKER, row('The interrupt came from the desk.'), row(`${CUT_OFF}\n1, 2, 3`)])
  })

  test("a row that keeps the reply while the marker is still going in: it was kept, so no third row", async () => {
    const h = harness({ holdAppend: true })
    await h.ready()
    await h.turn('t1')
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: '1, 2' }], async () => {
      h.children[0]!.write(line({ id: 'c-int', op: 'interrupt', from: 'desk' }))
      await h.settle()
      expect(h.appends.length).toBe(1)
      // The response's block completes and the engine keeps its row while the marker's append waits.
      await h.responseRow({ type: 'text', text: '1, 2' })
      h.appends[0]!()
      await h.settle()
      h.appends[1]!()
      await h.settle()
      // The marker and the note, and no row after them.
      expect(h.calls.filter((c) => c.op === 'append').length).toBe(2)
      await h.settle()
      expect(h.ofType('result').find((e) => e.id === 'c-int')).toMatchObject({ ok: true, result: { turnId: 't1' } })
    })
    expect(h.conversation).toEqual([MARKER, row('The interrupt came from the desk.')])
  })

  /** A turn whose text streamed, its message taken by the interrupt, then dropped by the abort's unwinding before `late` keeps rows. */
  const unwoundInterrupt = async (h: ReturnType<typeof harness>, late: () => Promise<void>) => {
    await h.ready()
    await h.turn('t1')
    const e = { turnId: 't1', index: 0, model: 'm', messageCount: 1 }
    const gen = h.hook('turn.step', e)(h.engine, e, () => {
      const g = (async function* () {
        yield { kind: 'thinking', index: 0, text: 'hm' }
        yield { kind: 'text', index: 1, text: '1, 2' }
        return { turnId: 't1', index: 0, answer: '', toolUses: [], stopReason: null, usage: null }
      })() as AsyncGenerator<unknown, unknown> & { result: Promise<unknown> }
      g.result = Promise.resolve({ turnId: 't1', index: 0, stopReason: null, usage: null })
      return g
    }) as AsyncGenerator<unknown, unknown>
    await gen.next()
    await gen.next()
    const abort = h.engine.turn.abort
    h.engine.turn.abort = async (args) => {
      await abort(args)
      await gen.return(undefined)
      await h.fire(STEP_END_WAIT_MS)
      await h.complete('t1', 'aborted')
      await late()
    }
    expect(await h.command({ op: 'interrupt', from: 'desk' })).toMatchObject({ ok: true, result: { turnId: 't1' } })
  }

  test("a row that keeps the reply after the abort's unwinding dropped its message, named row-seen: it was kept, so no third row", async () => {
    const h = harness()
    await unwoundInterrupt(h, () => h.responseRow({ type: 'text', text: '1, 2' }, { uuid: 'r-late' }))
    // The stream no longer pairs it: its step's end is out.
    expect(h.ofType('row-seen')).toContainEqual(expect.objectContaining({ uuid: 'r-late', door: 'response' }))
    expect(h.conversation).toEqual([MARKER, row('The interrupt came from the desk.')])
  })

  test("overlapping interrupts: a late row of the earlier turn keeps that turn's reply alone, and the later turn's cut-off row stands", async () => {
    const h = harness({ holdAppend: true })
    await h.ready()
    // Each turn streams, is interrupted with its record held at the marker, and unwinds out of the live state.
    for (const [turnId, text] of [['t1', '1, 2'], ['t2', 'a, b']] as const) {
      await h.turn(turnId)
      await h.step({ turnId, index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text }], async () => {
        h.children[0]!.write(line({ id: `c-${turnId}`, op: 'interrupt', from: 'desk' }))
        await h.settle()
      })
      await h.fire(STEP_END_WAIT_MS)
      await h.complete(turnId, 'aborted')
    }
    expect(h.appends.length).toBe(2)
    // The engine keeps the first turn's reply late: the stream pairs it no more.
    await h.responseRow({ type: 'text', text: '1, 2' }, { uuid: 'r-late' })
    expect(h.ofType('row-seen')).toContainEqual(expect.objectContaining({ uuid: 'r-late', door: 'response' }))
    for (let i = 0; i < h.appends.length; i++) {
      h.appends[i]!()
      await h.settle()
    }
    expect(h.conversation.filter((r) => r.content[0]!.text.startsWith(CUT_OFF))).toEqual([row(`${CUT_OFF}\na, b`)])
    expect(h.conversation).toEqual([MARKER, MARKER, row('The interrupt came from the desk.'), row('The interrupt came from the desk.'), row(`${CUT_OFF}\na, b`)])
  })

  test('a late row of another kind keeps none of the text: the third row stands', async () => {
    const h = harness()
    await unwoundInterrupt(h, () => h.responseRow({ type: 'thinking', thinking: 'hm', signature: 's' }))
    expect(h.conversation).toEqual([MARKER, row('The interrupt came from the desk.'), row(`${CUT_OFF}\n1, 2`)])
  })
})

/** The text of the user rows a conversation holds, as the model reads them. */
const said = (rows: { type: string; content: { type: string; text: string }[] }[]) =>
  rows
    .filter((r) => r.type === 'user')
    .flatMap((r) => r.content.map((b) => b.text))
    .join('\n')

/** Runs one turn.step hook with an empty response, recording the input the hook passed down. */
async function stepThrough(h: ReturnType<typeof harness>, e: Record<string, unknown>, seen: Record<string, unknown>[]) {
  const gen = h.hook('turn.step', e)(h.engine, e, (input: Record<string, unknown>) => {
    seen.push(input)
    const g = (async function* () {
      return { turnId: e.turnId, index: e.index, stopReason: 'end_turn', usage: null }
    })() as AsyncGenerator<unknown, unknown> & { result: Promise<unknown> }
    g.result = Promise.resolve({ turnId: e.turnId, index: e.index, stopReason: 'end_turn', usage: null })
    return g
  }) as AsyncGenerator<unknown, unknown>
  while (!(await gen.next()).done) {
    // drained
  }
  await h.settle()
}

describe('stop', () => {
  test("a background task stopped with TaskStop, idle or mid-turn, whoever started it: the main loop's or a subagent's", async () => {
    const h = harness()
    await h.ready()
    expect(await h.command({ op: 'stop', taskId: 'bsh01', from: 'desk' })).toMatchObject({ ok: true, result: { taskId: 'bsh01' } })
    await h.turn('t1')
    expect(await h.command({ op: 'stop', taskId: 'mon_02' })).toMatchObject({ ok: true, result: { taskId: 'mon_02' } })
    expect(h.calls.filter((c) => c.op === 'tool')).toEqual([
      { op: 'tool', args: { tool: 'TaskStop', task_id: 'bsh01' } },
      { op: 'tool', args: { tool: 'TaskStop', task_id: 'mon_02' } },
    ])
    expect(h.calls.some((c) => c.op === 'abort'), 'the turn runs on').toBe(false)
  })

  test('each stop leaves the model a note, the rows\' record that the task stopped: from the desk, or from outside the terminal', async () => {
    const h = harness()
    await h.ready()
    await h.command({ op: 'stop', taskId: 'bsh01', from: 'desk' })
    await h.command({ op: 'stop', taskId: 'mon_02' })
    const record = said(h.conversation)
    expect(record).toContain('Task bsh01, a background task, was stopped from the desk: it is not running.')
    expect(record).toContain('Task mon_02, a background task, was stopped from outside the terminal: it is not running.')
    expect(stopNote('bsh01', 'desk')).toBe('Task bsh01, a background task, was stopped from the desk: it is not running.')
  })

  test("the engine's refusal is the answer's error, in its words without the tool-error wrapping; no note", async () => {
    const h = harness({ taskStopFails: ['gone01'] })
    await h.ready()
    ;(h.engine as unknown as { tool: { call: (a: Record<string, unknown>) => Promise<unknown> } }).tool.call = async () => ({
      text: '<tool_use_error>Task gone01 is not running (status: completed)</tool_use_error>',
      isError: true,
    })
    expect(await h.command({ op: 'stop', taskId: 'gone01' })).toMatchObject({ ok: false, error: 'Task gone01 is not running (status: completed)' })
    expect(said(h.conversation)).not.toContain('gone01')
  })

  test("an agent's id or name is refused before any TaskStop, which would end the agent", async () => {
    const h = harness({ agents: [{ id: 'a1b2c3d4e5f6a7b8c', description: 'Find it', type: 'general-purpose', status: 'running', name: 'finder' }] })
    await h.ready()
    for (const taskId of ['a1b2c3d4e5f6a7b8c', 'finder']) {
      expect(await h.command({ op: 'stop', taskId })).toMatchObject({ ok: false, error: `${taskId} is an agent, not a background shell or monitor` })
    }
    expect(h.calls.filter((c) => c.op === 'tool')).toEqual([])
  })

  test('a task id that is none is refused before any TaskStop', async () => {
    const h = harness()
    await h.ready()
    for (const taskId of [undefined, '', 'a b', 'x'.repeat(65), 7]) {
      expect(await h.command({ op: 'stop', taskId })).toMatchObject({ ok: false, error: 'stop needs a task id' })
    }
    expect(h.calls.filter((c) => c.op === 'tool')).toEqual([])
  })
})

describe('an effect whose call breaks', () => {
  test("may have run: a steer's row, a message to an agent, an agent's stop and a delivery say unconfirmed; an abort the engine refuses says it did not run", async () => {
    const h = harness({ effectBreaks: true, abortFails: true, agents: [{ id: 'a1', description: 'd', type: 't', status: 'running' }] })
    await h.ready()
    await h.turn('t1')
    for (const body of [{ op: 'steer', text: 'x' }, { op: 'tell', agentId: 'a1', text: 'x' }, { op: 'stop-agent', agentId: 'a1' }]) {
      expect(await h.command(body)).toMatchObject({ ok: false, code: 'unconfirmed' })
    }
    await h.command({ op: 'deliver', key: { writer: 'rl10-send', seq: 1 }, text: 'x' })
    await h.settle()
    expect(h.ofType('delivered').at(-1)).toMatchObject({ outcome: 'refused', code: 'unconfirmed' })
    expect(await h.command({ op: 'interrupt' })).not.toHaveProperty('code')
  })
})

describe('stop-agent', () => {
  const BG = { id: 'a1b2c3d4e5f6a7b8c', description: 'Sleep a while', type: 'general-purpose', status: 'running', name: 'bg sleeper' }
  const FG = { id: 'af00000000000000f', description: 'Look around', type: 'Explore', status: 'running' }
  const DONE = { id: 'ad00000000000000d', description: 'Done already', type: 'general-purpose', status: 'completed', name: 'finished one' }

  test('one running agent stopped by its id with TaskStop: accepted, the spelling asked, no resolved id', async () => {
    const h = harness({ agents: [BG, FG] })
    await h.ready()
    expect(await h.command({ op: 'stop-agent', agentId: FG.id, from: 'desk' })).toMatchObject({ ok: true, result: { agentId: FG.id, accepted: true } })
    const answer = h.ofType('result').at(-1)!
    expect((answer.result as Record<string, unknown>).resolvedAgentId).toBeUndefined()
    expect(h.calls.filter((c) => c.op === 'tool')).toEqual([{ op: 'tool', args: { tool: 'TaskStop', task_id: FG.id } }])
  })

  test('a name with a space is resolved to the id the engine lists, stopped by that id, and answered with both', async () => {
    const h = harness({ agents: [BG, FG] })
    await h.ready()
    expect(await h.command({ op: 'stop-agent', agentId: 'bg sleeper', from: 'desk' })).toMatchObject({
      ok: true,
      result: { agentId: 'bg sleeper', accepted: true, resolvedAgentId: BG.id },
    })
    expect(h.calls.filter((c) => c.op === 'tool')).toEqual([{ op: 'tool', args: { tool: 'TaskStop', task_id: BG.id } }])
  })

  test('the parent is left the note row: stopped by the person, not to be started again or redone; from the desk or outside the terminal', async () => {
    const h = harness({ agents: [BG, FG] })
    await h.ready()
    await h.command({ op: 'stop-agent', agentId: 'bg sleeper', from: 'desk' })
    await h.command({ op: 'stop-agent', agentId: FG.id })
    expect(agentStopNote('bg sleeper', 'desk')).toBe(
      'Agent bg sleeper was stopped by the person from the desk: it is not running. Do not start it again or redo its task unless the person asks.',
    )
    const record = said(h.conversation)
    expect(record).toContain(agentStopNote('bg sleeper', 'desk'))
    expect(record).toContain(`Agent ${FG.id} was stopped by the person from outside the terminal: it is not running.`)
    // Each note is named as the row it became, as the stop's and the interrupt's are.
    expect(h.ofType('row-seen').filter((e) => e.door === 'note')).toHaveLength(2)
  })

  test('an id or name the engine lists as no running agent is refused unknown-agent before any TaskStop', async () => {
    const h = harness({ agents: [BG, DONE] })
    await h.ready()
    for (const agentId of ['nobody', DONE.id, 'finished one', 'Sleep a while', 'BG SLEEPER']) {
      expect(await h.command({ op: 'stop-agent', agentId })).toMatchObject({ ok: false, code: 'unknown-agent' })
    }
    expect(h.calls.filter((c) => c.op === 'tool')).toEqual([])
    expect(said(h.conversation)).toBe('')
  })

  test('a name two running agents hold is refused, naming their ids: stop one by its id', async () => {
    const twin = { ...FG, name: 'bg sleeper' }
    const h = harness({ agents: [BG, twin] })
    await h.ready()
    const answer = await h.command({ op: 'stop-agent', agentId: 'bg sleeper' })
    expect(answer).toMatchObject({ ok: false, code: 'ambiguous-agent' })
    expect(String(answer.error)).toContain(BG.id)
    expect(String(answer.error)).toContain(twin.id)
    expect(h.calls.filter((c) => c.op === 'tool')).toEqual([])
  })

  test("an id comes before a name, as the engine's resolver takes them", async () => {
    const h = harness({ agents: [{ ...BG, name: FG.id }, FG] })
    await h.ready()
    expect(await h.command({ op: 'stop-agent', agentId: FG.id })).toMatchObject({ ok: true, result: { agentId: FG.id } })
    expect(h.calls.filter((c) => c.op === 'tool')).toEqual([{ op: 'tool', args: { tool: 'TaskStop', task_id: FG.id } }])
  })

  test('an agent waiting or idle is still running; the ref is 1 to 128 characters, not blank, no control character', async () => {
    const h = harness({ agents: [{ ...BG, status: 'waiting' }, { ...FG, status: 'idle' }] })
    await h.ready()
    expect(await h.command({ op: 'stop-agent', agentId: BG.id })).toMatchObject({ ok: true })
    expect(await h.command({ op: 'stop-agent', agentId: FG.id })).toMatchObject({ ok: true })
    for (const agentId of [undefined, '', '   ', 'a\nb', 'a\u0000', 'x'.repeat(AGENT_REF_MAX + 1), 7]) {
      expect(await h.command({ op: 'stop-agent', agentId })).toMatchObject({ ok: false, error: 'stop-agent needs an agent id or name' })
    }
    expect(h.calls.filter((c) => c.op === 'tool')).toHaveLength(2)
  })

  test("TaskStop's refusal is the answer's error in the engine's words, and no note is left", async () => {
    const h = harness({ agents: [BG] })
    await h.ready()
    ;(h.engine as unknown as { tool: { call: (a: Record<string, unknown>) => Promise<unknown> } }).tool.call = async () => ({
      text: `<tool_use_error>Task ${BG.id} is not running (status: completed)</tool_use_error>`,
      isError: true,
    })
    expect(await h.command({ op: 'stop-agent', agentId: BG.id })).toMatchObject({ ok: false, error: `Task ${BG.id} is not running (status: completed)` })
    expect(said(h.conversation)).toBe('')
  })

  test("a foreground agent's Agent call, which the stop ends, returns to its loop only once the note is in", async () => {
    const h = harness({ agents: [FG], holdAppend: true })
    await h.ready()
    await h.turn('t1')
    let finish: () => void = () => undefined
    let isBack = false
    const call = Promise.resolve(
      h.hook('tool.call', { tool: 'Agent' })(h.engine, { tool: 'Agent', tool_use_id: 'tuA', description: 'Look around', prompt: 'look' }, () =>
        new Promise((resolve) => (finish = () => resolve({ text: '[Request interrupted by user for tool use]', isError: true }))),
      ),
    ).then(() => (isBack = true))
    await h.settle()
    const stopped = h.command({ op: 'stop-agent', agentId: FG.id, from: 'desk' })
    await h.settle()
    finish()
    await h.settle()
    expect(isBack, 'held for the note').toBe(false)
    h.appends.shift()!()
    await call
    expect(isBack).toBe(true)
    expect(await stopped).toMatchObject({ ok: true })
    expect(said(h.conversation)).toContain(agentStopNote(FG.id, 'desk'))
  })

  test('the hold is bounded: a note that never comes lets the Agent call go after INTERRUPT_HOLD_MS', async () => {
    const h = harness({ agents: [FG], holdAppend: true })
    await h.ready()
    await h.turn('t1')
    let finish: () => void = () => undefined
    let isBack = false
    const call = Promise.resolve(
      h.hook('tool.call', { tool: 'Agent' })(h.engine, { tool: 'Agent', tool_use_id: 'tuA', description: 'Look around', prompt: 'look' }, () =>
        new Promise((resolve) => (finish = () => resolve({ text: 'interrupted', isError: true }))),
      ),
    ).then(() => (isBack = true))
    await h.settle()
    void h.command({ op: 'stop-agent', agentId: FG.id }).catch(() => undefined)
    await h.settle()
    finish()
    await h.settle()
    expect(isBack).toBe(false)
    await h.fire(INTERRUPT_HOLD_MS)
    await call
    expect(isBack).toBe(true)
  })

  test('the id a caller resolved is the one acted on, kept apart from the spelling asked; one no longer running is refused, never its namesake', async () => {
    const replacement = { ...FG, id: 'ae00000000000000e', name: 'bg sleeper' }
    const h = harness({ agents: [BG, FG] })
    await h.ready()
    expect(await h.command({ op: 'stop-agent', agentId: 'bg sleeper', resolvedAgentId: BG.id, from: 'desk' })).toMatchObject({
      ok: true,
      result: { agentId: 'bg sleeper', accepted: true, resolvedAgentId: BG.id },
    })
    expect(said(h.conversation)).toContain(agentStopNote('bg sleeper', 'desk'))
    // BG ended and another agent took its name between the caller's check and the stop.
    h.setAgents([{ ...BG, status: 'killed' }, replacement])
    const answer = await h.command({ op: 'stop-agent', agentId: 'bg sleeper', resolvedAgentId: BG.id, from: 'desk' })
    expect(answer).toMatchObject({ ok: false, code: 'unknown-agent' })
    expect(String(answer.error)).toContain(BG.id)
    expect(await h.command({ op: 'tell', agentId: 'bg sleeper', resolvedAgentId: BG.id, text: 'hi' })).toMatchObject({ ok: false, code: 'unknown-agent' })
    expect(h.calls.filter((c) => c.op === 'tool')).toEqual([{ op: 'tool', args: { tool: 'TaskStop', task_id: BG.id } }])
    expect(h.calls.filter((c) => c.op === 'send')).toEqual([])
    for (const resolvedAgentId of ['', '  ', 'a\nb', 'x'.repeat(AGENT_REF_MAX + 1), 7]) {
      expect(await h.command({ op: 'stop-agent', agentId: 'bg sleeper', resolvedAgentId })).toMatchObject({ ok: false, error: 'stop-agent needs an agent id or name' })
    }
    // Any other spelling is checked against the list alone: one it does not hold is not running.
    expect(await h.command({ op: 'stop-agent', agentId: 'bg sleeper', resolvedAgentId: 'a b' })).toMatchObject({ ok: false, code: 'unknown-agent' })
  })

  test("a teammate's id is its address (`<name>@<team>`): a caller's resolved id is taken as the list spells it, for a stop and a message", async () => {
    const MATE = { id: 'worker@team', description: 'Work', type: 'teammate', status: 'running', name: 'worker' }
    const h = harness({ agents: [MATE] })
    await h.ready()
    expect(await h.command({ op: 'tell', agentId: 'worker', resolvedAgentId: MATE.id, text: 'hi' })).toMatchObject({ ok: true, result: { sent: true } })
    expect(await h.command({ op: 'stop-agent', agentId: 'worker', resolvedAgentId: MATE.id, from: 'desk' })).toMatchObject({
      ok: true,
      result: { agentId: 'worker', accepted: true, resolvedAgentId: MATE.id },
    })
    expect(h.calls.filter((c) => c.op === 'send')).toEqual([{ op: 'send', args: { to: { agentId: MATE.id }, text: `${TELL_LINE}\nhi` } }])
    expect(h.calls.filter((c) => c.op === 'tool')).toEqual([{ op: 'tool', args: { tool: 'TaskStop', task_id: MATE.id } }])
  })

  test("TaskStop refused by a hook is no stop: the hook's reason is the error, and no note is left", async () => {
    const h = harness({ agents: [BG] })
    await h.ready()
    ;(h.engine as unknown as { tool: { call: (a: Record<string, unknown>) => Promise<unknown> } }).tool.call = async () => ({ deny: 'policy: no stops today' })
    const answer = await h.command({ op: 'stop-agent', agentId: BG.id })
    expect(answer).toMatchObject({ ok: false })
    expect(String(answer.error)).toContain('policy: no stops today')
    expect(said(h.conversation)).toBe('')
    expect(h.ofType('row-seen').filter((e) => e.door === 'note')).toHaveLength(0)
  })

  test("a background agent's task notification waits for the stop's note, so the parent's next request carries both", async () => {
    const h = harness({ agents: [BG], holdAppend: true })
    await h.ready()
    const stopped = h.command({ op: 'stop-agent', agentId: BG.id, from: 'desk' })
    await h.settle()
    // TaskStop answered and queued the notification; the note is not kept yet.
    const notification = { type: 'user', content: [{ type: 'text', text: `<task-notification>\n<task-id>${BG.id}</task-id>\n<status>killed</status>\n</task-notification>` }] }
    let isKept = false
    const kept = Promise.resolve(
      h.hook('session.append', { door: 'delivery' })(h.engine, { door: 'delivery', message: notification, uuid: 'n1', origin: { kind: 'task-notification' } }, async (inner: Record<string, unknown>) => ({ message: inner.message, uuid: inner.uuid })),
    ).then(() => (isKept = true))
    // Another task's notification, and the queue's record of this one, are not held.
    await h.append('delivery', { type: 'user', content: [{ type: 'text', text: '<task-notification>\n<task-id>other</task-id>\n</task-notification>' }] })
    await h.append('queue', notification)
    expect(isKept, 'held for the note').toBe(false)
    h.appends.shift()!()
    await kept
    expect(isKept).toBe(true)
    expect(await stopped).toMatchObject({ ok: true })
  })

  test("the notification's hold is bounded: a note that never comes lets it go after INTERRUPT_HOLD_MS", async () => {
    const h = harness({ agents: [BG], holdAppend: true })
    await h.ready()
    void h.command({ op: 'stop-agent', agentId: BG.id }).catch(() => undefined)
    await h.settle()
    let isKept = false
    const message = { type: 'user', content: [{ type: 'text', text: `<task-notification><task-id>${BG.id}</task-id></task-notification>` }] }
    const kept = Promise.resolve(
      h.hook('session.append', { door: 'delivery' })(h.engine, { door: 'delivery', message, uuid: 'n1', origin: { kind: 'task-notification' } }, async (inner: Record<string, unknown>) => ({ message: inner.message, uuid: inner.uuid })),
    ).then(() => (isKept = true))
    await h.settle()
    expect(isKept).toBe(false)
    await h.fire(INTERRUPT_HOLD_MS)
    await kept
    expect(isKept).toBe(true)
  })

  test("a nested agent's note goes to the loop that spawned it, named as that loop's row; main's own agents' to main", async () => {
    const PARENT = { id: 'ap00000000000000p', description: 'Coordinate', type: 'general-purpose', status: 'running' }
    const CHILD = { ...FG, parentId: PARENT.id }
    const h = harness({ agents: [PARENT, CHILD, BG] })
    await h.ready()
    expect(await h.command({ op: 'stop-agent', agentId: CHILD.id, from: 'desk' })).toMatchObject({ ok: true })
    expect(await h.command({ op: 'stop-agent', agentId: BG.id, from: 'desk' })).toMatchObject({ ok: true })
    const appended = h.calls.filter((c) => c.op === 'append').map((c) => c.args as { agentId?: string; message: { content: { text: string }[] } })
    expect(appended.map((a) => [a.agentId, a.message.content[0]!.text])).toEqual([
      [PARENT.id, agentStopNote(CHILD.id, 'desk')],
      [undefined, agentStopNote(BG.id, 'desk')],
    ])
    expect(h.ofType('row-seen').filter((e) => e.door === 'note').map((e) => e.agentId)).toEqual([PARENT.id, null])
  })

  test('a note the session did not keep is in the answer: the agent is stopped, its parent was not told', async () => {
    const h = harness({ agents: [BG, FG], denyAppend: 'was stopped by the person' })
    await h.ready()
    const answer = await h.command({ op: 'stop-agent', agentId: BG.id, from: 'desk' })
    expect(answer).toMatchObject({ ok: true, result: { agentId: BG.id, accepted: true, noteError: 'refused by a hook' } })
    ;(h.engine as unknown as { session: { append: () => Promise<unknown> } }).session.append = async () => {
      throw new Error('the loop is gone')
    }
    expect(await h.command({ op: 'stop-agent', agentId: FG.id })).toMatchObject({ ok: true, result: { accepted: true, noteError: 'the loop is gone' } })
    expect(h.ofType('row-seen').filter((e) => e.door === 'note')).toHaveLength(0)
  })
})

describe('tell', () => {
  const BG = { id: 'a1b2c3d4e5f6a7b8c', description: 'Sleep a while', type: 'general-purpose', status: 'running', name: 'bg sleeper' }
  const DONE = { id: 'ad00000000000000d', description: 'Done already', type: 'general-purpose', status: 'completed', name: 'finished one' }

  test("the text goes to the running agent by its id through the engine's own send, under the line saying who wrote it, answered sent", async () => {
    const h = harness({ agents: [BG] })
    await h.ready()
    expect(await h.command({ op: 'tell', agentId: BG.id, text: 'Also check the cache.' })).toMatchObject({ ok: true, result: { sent: true } })
    expect(TELL_LINE).toBe('From the person at the desk, not from your coordinator:')
    expect(h.calls.filter((c) => c.op === 'send')).toEqual([{ op: 'send', args: { to: { agentId: BG.id }, text: `${TELL_LINE}\nAlso check the cache.` } }])
  })

  test('a name with a space is resolved to its id first, and the message goes to that id', async () => {
    const h = harness({ agents: [BG] })
    await h.ready()
    expect(await h.command({ op: 'tell', agentId: 'bg sleeper', text: 'hi' })).toMatchObject({ ok: true, result: { sent: true } })
    expect(h.calls.filter((c) => c.op === 'send')).toEqual([{ op: 'send', args: { to: { agentId: BG.id }, text: `${TELL_LINE}\nhi` } }])
  })

  test('an agent that is not running is refused unknown-agent and nothing is sent: a send would revive an ended one', async () => {
    const h = harness({ agents: [BG, DONE] })
    await h.ready()
    for (const agentId of ['nobody', DONE.id, 'finished one']) {
      expect(await h.command({ op: 'tell', agentId, text: 'hi' })).toMatchObject({ ok: false, code: 'unknown-agent' })
    }
    expect(h.calls.filter((c) => c.op === 'send')).toEqual([])
  })

  test("the engine's refusal to deliver is the answer's error, in its words", async () => {
    const h = harness({ agents: [BG], sendRefuses: 'the recipient is gone' })
    await h.ready()
    expect(await h.command({ op: 'tell', agentId: BG.id, text: 'hi' })).toMatchObject({ ok: false, error: 'the recipient is gone' })
  })

  test('the text is text, not blank; nothing is sent otherwise', async () => {
    const h = harness({ agents: [BG] })
    await h.ready()
    for (const text of [undefined, '', '  \n', 7]) {
      expect(await h.command({ op: 'tell', agentId: BG.id, text })).toMatchObject({ ok: false, error: 'tell needs an agent id or name, and the text' })
    }
    expect(await h.command({ op: 'tell', agentId: 'a\nb', text: 'hi' })).toMatchObject({ ok: false, error: 'tell needs an agent id or name, and the text' })
    expect(h.calls.filter((c) => c.op === 'send')).toEqual([])
  })
})

describe('peer-tell', () => {
  const BG = { id: 'a1b2c3d4e5f6a7b8c', description: 'Sleep a while', type: 'general-purpose', status: 'running', name: 'bg sleeper' }
  const DONE = { id: 'ad00000000000000d', description: 'Done already', type: 'general-purpose', status: 'completed', name: 'finished one' }

  test('delivers peer text verbatim without TELL_LINE and revives ended agents without consulting agent.list', async () => {
    const h = harness({ agents: [BG, DONE] })
    await h.ready()
    expect(OPS).not.toContain('peer-tell')
    expect(await h.command({ op: 'peer-tell', agentId: DONE.id, text: 'peer body\n[To reply, use MessageAgent with to: "@p/12345678"]' })).toMatchObject({
      ok: true,
      result: { sent: true },
    })
    expect(await h.command({ op: 'peer-tell', agentId: 'a_restarted_agent_1', text: 'from peer after restart' })).toMatchObject({
      ok: true,
      result: { sent: true },
    })
    expect(h.calls.filter((c) => c.op === 'send')).toEqual([
      { op: 'send', args: { to: { agentId: DONE.id }, text: 'peer body\n[To reply, use MessageAgent with to: "@p/12345678"]' } },
      { op: 'send', args: { to: { agentId: 'a_restarted_agent_1' }, text: 'from peer after restart' } },
    ])
  })

  test('refuses a stale session before sending or acknowledging a cached delivery', async () => {
    const h = harness()
    await h.ready()
    const request = { op: 'peer-tell', agentId: BG.id, text: 'once', key: 'proj:w:1:sid:a1', session: SID }
    const successor = '6c000002-0000-4000-8000-00000000006c'
    h.setSession(successor)
    expect(await h.command(request)).toMatchObject({ ok: false, code: 'refused', error: 'session changed' })
    expect(h.calls.filter((c) => c.op === 'send')).toHaveLength(0)
    h.setSession(SID)
    expect(await h.command(request)).toMatchObject({ ok: true, result: { sent: true } })
    h.setSession(successor)
    expect(await h.command(request)).toMatchObject({ ok: false, code: 'refused' })
    expect(h.calls.filter((c) => c.op === 'send')).toHaveLength(1)
  })

  test('refuses peer-tell during /clear even while the engine still reports the old session', async () => {
    const h = harness()
    await h.ready()
    await h.hook('session.end', {})(h.engine, { reason: 'clear', sessionId: SID }, async () => ({}))
    // The bridge sends no more events after session.end; check the answer directly.
    expect(await peerTellAgent(h.engine, BG.id, 'late', 'proj:w:1:sid:a1', SID)).toMatchObject({ ok: false, code: 'refused' })
    expect(h.calls.filter((c) => c.op === 'send')).toHaveLength(0)
  })

  test('deduplicates repeated peer-tell calls carrying the same delivery key', async () => {
    const h = harness({ agents: [BG] })
    await h.ready()
    expect(await h.command({ op: 'peer-tell', agentId: BG.id, text: 'once', key: 'proj:w:1:sid:a1' })).toMatchObject({
      ok: true,
      result: { sent: true },
    })
    expect(await h.command({ op: 'peer-tell', agentId: BG.id, text: 'once', key: 'proj:w:1:sid:a1' })).toMatchObject({
      ok: true,
      result: { sent: true, deduplicated: true },
    })
    expect(h.calls.filter((c) => c.op === 'send')).toHaveLength(1)
  })

  for (const refused of [false, true]) {
    test(`shares a pending peer-tell and ${refused ? 'releases a refusal' : 'remembers delivery'}`, async () => {
      const options = { agents: [BG], sendRefuses: refused ? 'stopped' : undefined }
      const h = harness(options)
      await h.ready()
      let release!: () => void
      const pending = new Promise<void>((resolve) => (release = resolve))
      const send = h.engine.session.send
      let attempts = 0
      h.engine.session.send = async (args) => {
        attempts++
        await pending
        return send(args)
      }
      const request = { op: 'peer-tell', agentId: BG.id, text: 'once', key: 'proj:w:1:sid:a1' }
      const both = Promise.all([h.command(request), h.command(request)])
      await h.settle()
      release()
      for (const answer of await both) {
        expect(answer).toMatchObject(refused ? { ok: false, code: 'refused' } : { ok: true, result: { sent: true } })
      }
      expect(attempts).toBe(1)
      options.sendRefuses = undefined
      expect(await h.command(request)).toMatchObject({ ok: true })
      expect(attempts).toBe(refused ? 2 : 1)
    })
  }

  test('returns code refused on engine refusal and bad-request on invalid id or blank text', async () => {
    const h = harness({ agents: [BG], sendRefuses: 'Agent was stopped by user' })
    await h.ready()
    expect(await h.command({ op: 'peer-tell', agentId: BG.id, text: 'hi' })).toMatchObject({
      ok: false,
      code: 'refused',
      error: 'Agent was stopped by user',
    })
    for (const bad of [
      { agentId: '', text: 'hi' },
      { agentId: 'has space', text: 'hi' },
      { agentId: 'a'.repeat(65), text: 'hi' },
      { agentId: BG.id, text: '' },
      { agentId: BG.id, text: '  \n' },
      { agentId: 123, text: 'hi' },
      { agentId: BG.id, text: 'hi', session: '  ' },
      { agentId: BG.id, text: 'hi', session: 42 },
    ]) {
      expect(await h.command({ op: 'peer-tell', ...bad })).toMatchObject({ ok: false, code: 'bad-request' })
    }
  })

})

describe('model and effort', () => {
  test("rewritten on each of the main loop's requests, not a subagent's; reported in the step and as an event", async () => {
    const h = harness()
    await h.ready()
    const r = await h.command({ op: 'model', model: 'claude-sonnet-5-5', effort: 'high' })
    expect(r).toMatchObject({ ok: true, result: { model: 'claude-sonnet-5-5', effort: 'high' } })
    expect(h.ofType('model')[0]).toMatchObject({ model: 'claude-sonnet-5-5', effort: 'high' })
    const seen: Record<string, unknown>[] = []
    await stepThrough(h, { turnId: 't1', index: 0, model: 'claude-haiku', effort: 'low', messageCount: 1 }, seen)
    await stepThrough(h, { turnId: 't2', index: 0, model: 'claude-haiku', messageCount: 1, agentId: 'a1' }, seen)
    expect(seen[0]).toMatchObject({ model: 'claude-sonnet-5-5', effort: 'high' })
    expect(seen[1]).toMatchObject({ model: 'claude-haiku', agentId: 'a1' })
    expect(seen[1]!.effort).toBeUndefined()
    expect(h.ofType('step').filter((e) => e.phase === 'start')[0]).toMatchObject({ model: 'claude-sonnet-5-5', effort: 'high' })
  })

  test("a family alias is resolved as the engine resolves it first, through the session's ANTHROPIC_DEFAULT_<FAMILY>_MODEL; one it does not map is refused", async () => {
    // A rewrite names the model sent on the wire: the engine resolves no alias there.
    const h = harness({ env: { ANTHROPIC_DEFAULT_SONNET_MODEL: 'claude-sonnet-5-5[1m]' } })
    await h.ready()
    expect(await h.command({ op: 'model', model: 'sonnet' })).toMatchObject({ ok: true, result: { model: 'claude-sonnet-5-5[1m]', effort: null } })
    const refused = await h.command({ op: 'model', model: 'opus' })
    expect(refused).toMatchObject({ ok: false })
    expect(String(refused.error)).toContain('ANTHROPIC_DEFAULT_OPUS_MODEL')
    expect(h.ofType('model').map((e) => e.model)).toEqual(['claude-sonnet-5-5[1m]'])
  })

  test('effort alone keeps the model; default clears both; an effort that is none is refused', async () => {
    const h = harness()
    await h.ready()
    expect(await h.command({ op: 'model', model: null, effort: 'max' })).toMatchObject({ ok: true, result: { model: null, effort: 'max' } })
    expect(await h.command({ op: 'model', model: 'default' })).toMatchObject({ ok: true, result: { model: null, effort: null } })
    const bad = await h.command({ op: 'model', model: 'claude-sonnet-5-5', effort: 'turbo' })
    expect(bad).toMatchObject({ ok: false })
    expect(String(bad.error)).toContain('effort')
  })

  test("a fresh module takes the choice and the delivered keys from the child's hello; every resync carries them", async () => {
    const h = harness()
    await h.start()
    h.children[0]!.write(hello(SID, SOCK, { override: { model: 'sonnet', effort: null }, delivered: { 'm/a': 4 } }))
    await h.settle()
    expect(h.ofType('resync')[0]).toMatchObject({ override: { model: 'sonnet', effort: null }, delivered: { 'm/a': 4 } })
    expect(await h.command({ op: 'deliver', key: { writer: 'm/a', seq: 4 }, text: 'x' })).toMatchObject({ ok: true, result: { duplicate: true } })
    const seen: Record<string, unknown>[] = []
    await stepThrough(h, { turnId: 't1', index: 0, model: 'claude-haiku', messageCount: 1 }, seen)
    expect(seen[0]).toMatchObject({ model: 'sonnet' })
  })

  test("a module that already holds its choice keeps it over a new child's hello, and hands it to that child", async () => {
    const h = harness()
    await h.ready()
    await h.command({ op: 'model', model: 'claude-opus-5-5' })
    h.children[0]!.end()
    await h.settle()
    h.timers.filter((t) => t.kind === 'after').at(-1)!.fn()
    await h.settle()
    h.children[1]!.write(hello(SID, SOCK, { override: null, delivered: {} }))
    await h.settle()
    expect(h.ofType('resync').at(-1)).toMatchObject({ override: { model: 'claude-opus-5-5', effort: null } })
  })
})

describe('a module reloaded mid-turn', () => {
  /** A module loaded into a session that already had its conversation (a reload, a resume): it saw no turn.start. */
  const RELOADED = { messages: [{ role: 'user', text: 'earlier' }] }
  const UNKNOWN = 'turn state unknown since the bridge reloaded; retry after the next model request'
  const RECORD = '/cfg/sessions/4242.json'
  /** The child's hello, naming the session record it reads (the engine's `<config>/sessions/<pid>.json`). */
  const helloWithRecord = () => line({ op: 'hello', session: SID, pid: 7, socket: SOCK, protocol: 1, nonce: NONCE, presence: RECORD })

  test('until the turn state is known, interrupt, steer and compact refuse, saying why; nothing is aborted, appended or compacted', async () => {
    const h = harness(RELOADED)
    await h.start()
    h.children[0]!.write(helloWithRecord())
    await h.settle()
    for (const body of [{ op: 'interrupt' }, { op: 'steer', text: 'and the date' }, { op: 'compact' }]) {
      expect(await h.command(body)).toMatchObject({ ok: false, error: UNKNOWN })
    }
    expect(h.calls).toEqual([])
    expect((await h.command({ op: 'ping' })).result).toMatchObject({ state: { mainTurn: null, isTurnUnknown: true } })
  })

  test("the running main turn is taken from its next request: interrupt aborts it, steer is taken, compact queues until it ends; the stream gets the turn, marked recovered", async () => {
    const h = harness(RELOADED)
    await h.ready()
    await h.step({ turnId: 't-old', index: 3, model: 'm', messageCount: 9 }, [{ kind: 'text', index: 0, text: 'still going' }])
    expect(h.ofType('turn')).toEqual([expect.objectContaining({ phase: 'start', turnId: 't-old', agentId: null, text: null, recovered: true })])
    expect(await h.command({ op: 'steer', text: 'and the date' })).toMatchObject({ ok: true, result: { row: expect.any(String) } })
    const compact = await h.command({ op: 'compact' })
    expect(compact).toMatchObject({ ok: true, result: { queued: true, turnId: 't-old' } })
    const answered = h.command({ op: 'interrupt' })
    await h.settle()
    expect(h.calls.find((c) => c.op === 'abort')).toEqual({ op: 'abort', args: { turnId: 't-old' } })
    await answered
    const ending = h.complete('t-old', 'aborted')
    await h.settle()
    expect(h.calls.filter((c) => c.op === 'compact').length).toBe(1)
    h.compactions[0]!.finish({ messages: [], tokensBefore: 9, tokensAfter: 1 })
    await ending
    expect(await h.command({ op: 'interrupt' })).toMatchObject({ ok: true, result: { turnId: null } })
  })

  test("the turn's own completion ends the unknown state: idle from there", async () => {
    const h = harness(RELOADED)
    await h.ready()
    await h.complete('t-old')
    expect(await h.command({ op: 'interrupt' })).toMatchObject({ ok: true, result: { turnId: null } })
    expect(await h.command({ op: 'compact' })).toMatchObject({ ok: true, result: { started: true } })
  })

  test('the session record saying idle ends it: read when a verb asks, and at each heartbeat', async () => {
    const h = harness(RELOADED)
    h.files[RECORD] = JSON.stringify({ pid: 4242, sessionId: SID, status: 'busy' })
    await h.start()
    h.children[0]!.write(helloWithRecord())
    await h.settle()
    expect(await h.command({ op: 'interrupt' })).toMatchObject({ ok: false, error: UNKNOWN })
    // Another session's record, or one that cannot be read, says nothing.
    h.files[RECORD] = JSON.stringify({ pid: 4242, sessionId: 'someone-else', status: 'idle' })
    expect(await h.command({ op: 'interrupt' })).toMatchObject({ ok: false, error: UNKNOWN })
    h.files[RECORD] = JSON.stringify({ pid: 4242, sessionId: SID, status: 'idle' })
    expect(await h.command({ op: 'interrupt' })).toMatchObject({ ok: true, result: { turnId: null } })
    const g = harness(RELOADED)
    g.files[RECORD] = JSON.stringify({ pid: 4242, sessionId: SID, status: 'idle' })
    await g.start()
    g.children[0]!.write(helloWithRecord())
    await g.settle()
    g.timers.find((t) => t.kind === 'every')!.fn()
    await g.settle()
    expect((await g.command({ op: 'ping' })).result).toMatchObject({ state: { mainTurn: null } })
    expect(((await g.command({ op: 'ping' })).result as { state: Record<string, unknown> }).state.isTurnUnknown).toBeUndefined()
  })

  test("a subagent's request names no main turn: nothing is recovered from it", async () => {
    const h = harness(RELOADED)
    await h.ready()
    await h.step({ turnId: 'ts', index: 0, model: 'm', messageCount: 1, agentId: 'a7' }, [{ kind: 'text', index: 0, text: 'sub' }])
    expect(h.ofType('turn')).toEqual([])
    expect(await h.command({ op: 'interrupt' })).toMatchObject({ ok: false, error: UNKNOWN })
  })

  test('a session the module started with (no message at load) is known idle from the start', async () => {
    const h = harness()
    await h.ready()
    expect(await h.command({ op: 'interrupt' })).toMatchObject({ ok: true, result: { turnId: null } })
  })
})

describe('compact', () => {
  test('asked mid-turn: queued, and run once the main turn has ended', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const r = await h.command({ op: 'compact', instructions: 'keep the plan' })
    expect(r).toMatchObject({ ok: true, result: { queued: true, turnId: 't1' } })
    expect(h.calls.length).toBe(0)
    await h.complete('ts', 'answer', 'a1') // a subagent's turn ending is not the main turn's
    expect(h.calls.length).toBe(0)
    const ending = h.complete('t1')
    await h.settle()
    expect(h.calls).toEqual([{ op: 'compact', args: { instructions: 'keep the plan' } }])
    h.compactions[0]!.finish({ messages: [], tokensBefore: 900, tokensAfter: 100 })
    await ending
    expect(h.ofType('compact')).toMatchObject([
      { phase: 'start', id: r.id },
      { phase: 'end', id: r.id, tokensBefore: 900, tokensAfter: 100 },
    ])
  })

  test('asked idle: started at once; a refusal ends it with the error', async () => {
    const h = harness()
    await h.ready()
    const r = await h.command({ op: 'compact' })
    expect(r).toMatchObject({ ok: true, result: { started: true } })
    expect(h.calls).toEqual([{ op: 'compact', args: {} }])
    h.compactions[0]!.fail(new Error('a turn is running'))
    await h.settle()
    expect(h.ofType('compact').at(-1)).toMatchObject({ phase: 'end', id: r.id, error: 'a turn is running' })
  })
})

describe('side question (btw)', () => {
  const USAGE = { input_tokens: 12, output_tokens: 34, cache_read_input_tokens: 5000, cache_creation_input_tokens: 7 }
  /** A `btw` op, answered once the bridge's short wait for a refusal has run out. */
  const ask = async (h: ReturnType<typeof harness>, prompt: unknown) => {
    const answered = h.command({ op: 'btw', prompt })
    await h.settle()
    await h.fire(BTW_REFUSAL_WAIT_MS)
    return answered
  }

  test("answered at once, started, the question asked under the frame; the start, then the end with the answer and its cost, follow the answer", async () => {
    const h = harness()
    await h.ready()
    const r = await ask(h, 'what did we decide about the cache?')
    expect(r).toMatchObject({ ok: true, result: { started: true, id: r.id } })
    expect(h.forks.map((f) => f.prompt)).toEqual([`${BTW_FRAME}\n\nwhat did we decide about the cache?`])
    expect(h.ofType('btw')).toMatchObject([{ phase: 'start', id: r.id }])
    const at = (e: Record<string, unknown>) => h.events().indexOf(e)
    expect(at(h.ofType('btw')[0]!)).toBeGreaterThan(at(r))
    h.forks[0]!.resolve({ isAnswered: true, text: 'Keep it per session.', usage: USAGE })
    await h.settle()
    expect(h.ofType('btw')[1]).toMatchObject({ type: 'btw', phase: 'end', id: r.id, text: 'Keep it per session.', usage: { input: 12, output: 34, cacheRead: 5000, cacheWrite: 7 } })
    expect(h.ofType('btw')[1]).not.toHaveProperty('truncated')
    // Nothing is written into the conversation.
    expect(h.calls.filter((c) => c.op === 'append' || c.op === 'submit' || c.op === 'command.run')).toEqual([])
  })

  test('mid-turn it runs beside the turn: nothing waits for the turn to end', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const r = await ask(h, 'one line: what is this session doing?')
    expect(r).toMatchObject({ ok: true, result: { started: true } })
    h.forks[0]!.resolve({ isAnswered: true, text: 'Running the tests.', usage: USAGE })
    await h.settle()
    expect(h.ofType('btw').map((e) => e.phase)).toEqual(['start', 'end'])
    // The turn still runs.
    expect(h.ofType('turn').filter((e) => e.phase === 'end')).toEqual([])
  })

  test('nothing to fork, which the engine knows at once, is refused with its code: no start, no end', async () => {
    const h = harness({ forkAnswer: { isAnswered: false, reason: 'nothing-to-fork' } })
    await h.ready()
    const r = await h.command({ op: 'btw', prompt: 'anything?' })
    expect(r).toMatchObject({ ok: false, code: 'nothing-to-fork', error: NOTHING_TO_FORK })
    await h.settle()
    expect(h.ofType('btw')).toEqual([])
  })

  test('an empty question is refused before any fork; a fork with no answer, or one that fails, still ends, saying why', async () => {
    const h = harness()
    await h.ready()
    expect(await h.command({ op: 'btw', prompt: '  ' })).toMatchObject({ ok: false, error: 'a side question is its text' })
    expect(await h.command({ op: 'btw' })).toMatchObject({ ok: false, error: 'a side question is its text' })
    expect(h.forks).toEqual([])
    const overloaded = await ask(h, 'a')
    h.forks[0]!.resolve({ isAnswered: false, reason: 'api-error', status: 529, error: 'overloaded', usage: USAGE })
    const broken = await ask(h, 'b')
    h.forks[1]!.reject(new Error('the plugin environment unloaded'))
    await h.settle()
    expect(h.ofType('btw').filter((e) => e.phase === 'end')).toMatchObject([
      { id: overloaded.id, reason: 'api-error', status: 529, error: 'overloaded', usage: { input: 12 } },
      { id: broken.id, reason: 'failed', error: 'the plugin environment unloaded' },
    ])
  })

  test('a long answer goes up cut to 64 KiB, marked truncated', async () => {
    const h = harness()
    await h.ready()
    const r = await ask(h, 'at length')
    h.forks[0]!.resolve({ isAnswered: true, text: '가'.repeat(30_000), usage: USAGE })
    await h.settle()
    expect(h.ofType('btw')[1]).toMatchObject({ phase: 'end', id: r.id, text: '가'.repeat(21_845), truncated: true })
  })

  test('a side question started in a module that is then reloaded ends once in its successor, aborted, under its own id', async () => {
    const kept = new Map<string, unknown>()
    const before = harness({ sessionState: kept })
    await before.ready()
    const r = await ask(before, 'still there?')
    expect(r).toMatchObject({ ok: true, result: { started: true } })
    // The reload: the engine aborts the fork with the module's environment, which says nothing more.
    const after = harness({ sessionState: kept, messages: [{ type: 'user' }] })
    await after.ready()
    expect(after.ofType('btw')).toEqual([expect.objectContaining({ phase: 'end', id: r.id, reason: 'aborted' })])
    // Once its end reached the child, nothing is left for a module after this one.
    const next = harness({ sessionState: kept, messages: [{ type: 'user' }] })
    await next.ready()
    expect(next.ofType('btw')).toEqual([])
  })

  test("a side question that ended leaves nothing for a successor; one the successor asks itself is its own", async () => {
    const kept = new Map<string, unknown>()
    const before = harness({ sessionState: kept })
    await before.ready()
    await ask(before, 'done soon')
    before.forks[0]!.resolve({ isAnswered: true, text: 'Done.', usage: USAGE })
    await before.settle()
    const after = harness({ sessionState: kept, messages: [{ type: 'user' }] })
    await after.ready()
    expect(after.ofType('btw')).toEqual([])
    const own = await ask(after, 'and now?')
    const again = harness({ sessionState: kept, messages: [{ type: 'user' }] })
    await again.ready()
    expect(again.ofType('btw')).toEqual([expect.objectContaining({ phase: 'end', id: own.id, reason: 'aborted' })])
  })

  test("an end that came while no child was there reaches the next child after its resync, once", async () => {
    const h = harness()
    await h.ready()
    const r = await ask(h, 'across a crash')
    const timers = h.timers.length
    h.children[0]!.end()
    await h.settle()
    // The fork answers before the replacement says hello.
    h.forks[0]!.resolve({ isAnswered: true, text: 'Still here.', usage: USAGE })
    await h.settle()
    h.timers[timers]!.fn()
    await h.settle()
    h.children[1]!.write(hello(SID, SOCK, undefined, 'n1'))
    await h.settle()
    const toNext = h.posts.filter((p) => p.nonce === 'n1').flatMap((p) => p.events)
    expect(toNext.map((e) => e.type)).toEqual(['session', 'resync', 'btw'])
    expect(toNext[2]).toMatchObject({ phase: 'end', id: r.id, text: 'Still here.' })
  })

  test('an end whose post failed goes again after the resync that follows, once; one the child took is not sent again', async () => {
    const h = harness({ hold: true })
    const releaseAll = async () => {
      for (const p of h.posts.filter((p) => !released.has(p))) {
        released.add(p)
        p.release()
        await h.settle()
      }
    }
    const released = new Set<(typeof h.posts)[number]>()
    await h.ready()
    await releaseAll()
    const answered = h.command({ op: 'btw', prompt: 'lost once' })
    await h.settle()
    await h.fire(BTW_REFUSAL_WAIT_MS)
    await releaseAll()
    const r = await answered
    await releaseAll()
    h.forks[0]!.resolve({ isAnswered: true, text: 'Twice?', usage: USAGE })
    await h.settle()
    const carrying = h.posts.at(-1)!
    expect(carrying.events.map((e) => [e.type, e.phase])).toEqual([['btw', 'end']])
    released.add(carrying)
    carrying.fail()
    await h.settle()
    await h.fire(500)
    await releaseAll()
    await h.fire(500)
    await releaseAll()
    const after = h.posts.slice(h.posts.indexOf(carrying) + 1).flatMap((p) => p.events)
    expect(after.map((e) => e.type)).toEqual(['gap', 'resync', 'btw'])
    expect(after[2]).toMatchObject({ phase: 'end', id: r.id, text: 'Twice?' })
    // Taken now: a later resync does not carry it again.
    h.children[0]!.end()
    await h.settle()
    h.timers.filter((t) => t.kind === 'after' && !t.cancelled).at(-1)!.fn()
    await h.settle()
    h.children[1]!.write(hello(SID, SOCK, undefined, 'n1'))
    await h.settle()
    await releaseAll()
    await releaseAll()
    expect(h.posts.filter((p) => p.nonce === 'n1').flatMap((p) => p.events).map((e) => e.type)).toEqual(['session', 'resync'])
  })
})

describe('the desk: media intake (MW5)', () => {
  const ROOT = `/w/.claude/desk-uploads/${SID}`
  const UP = 'Nonce_upload-1'
  const PNG = `${ROOT}/${UP}.0.png`
  const PDF = `${ROOT}/${UP}.1.pdf`
  const files = [
    { n: 0, path: PNG, name: 'photo.png', mediaType: 'image/png' },
    { n: 1, path: PDF, name: 'plan.pdf', mediaType: 'application/pdf' },
  ]
  /** The daemon's saved upload, as the bridge's stat finds it. */
  const saved = (h: ReturnType<typeof harness>, paths = [PNG, PDF]) => {
    h.stats[ROOT] = { kind: 'dir' }
    for (const p of paths) {
      h.stats[p] = { kind: 'file' }
    }
  }
  const media = (h: ReturnType<typeof harness>, upload = UP, these = files) => h.command({ op: 'media', upload, root: ROOT, files: these, rpc: upload })
  const kept = (h: ReturnType<typeof harness>) => ((h.sessionState.get('media') as { attachments: Record<string, unknown>[] } | undefined)?.attachments ?? [])
  const MAIN = (turnId: string, index: number) => ({ turnId, index, model: 'm', messageCount: 1 })
  const imageResult = (id: string) => [{ type: 'tool_result', tool_use_id: id, content: [{ type: 'image', source: { type: 'base64', media_type: 'image/png', data: 'iVBORw0KGgo=' } }] }]
  const pdfResult = (id: string) => [{ type: 'tool_result', tool_use_id: id, content: [{ type: 'text', text: 'PDF file read: x (599 bytes)' }, { type: 'document', source: { type: 'base64', media_type: 'application/pdf', data: 'JVBERi0=' } }] }]
  const resultOf = (h: ReturnType<typeof harness>, content: unknown[]) => h.append('tool-result', { type: 'user', role: 'user', content }, { origin: { kind: 'tool', tool: 'Read' } })
  const mediaEvents = (h: ReturnType<typeof harness>) => h.ofType('media')

  test('an upload is held in the session state before it is answered queued; its files are checked inside the root first', async () => {
    const h = harness()
    await h.ready()
    saved(h)
    const r = await media(h)
    expect(r).toMatchObject({ ok: true, result: { queued: true, upload: UP } })
    expect(kept(h)).toEqual([
      { upload: UP, index: 0, name: 'photo.png', mediaType: 'image/png', path: PNG, root: ROOT, state: 'pending' },
      { upload: UP, index: 1, name: 'plan.pdf', mediaType: 'application/pdf', path: PDF, root: ROOT, state: 'pending' },
    ])
    // Saved is the RPC's answer: no event.
    expect(mediaEvents(h)).toEqual([])
    expect(h.ofType('resync')[0]!.capabilities).toMatchObject({ ops: expect.arrayContaining(['media']), controls: { media: { available: true } } })
  })

  test('the same upload twice is one upload: the second is answered duplicate and holds nothing more', async () => {
    const h = harness()
    await h.ready()
    saved(h)
    await media(h)
    expect(await media(h)).toMatchObject({ ok: true, result: { duplicate: true, upload: UP } })
    expect(kept(h)).toHaveLength(2)
  })

  test('refused, nothing held: a path outside the root, a link, a missing file, a root that is not its own real path, a bad shape', async () => {
    const h = harness()
    await h.ready()
    saved(h)
    h.stats['/w/elsewhere.png'] = { kind: 'file' }
    expect(await media(h, 'u-out', [{ n: 0, path: '/w/elsewhere.png', name: 'x.png', mediaType: 'image/png' }])).toMatchObject({ ok: false })
    h.stats[`${ROOT}/u-link.0.png`] = { kind: 'file', isLink: true, realPath: '/etc/passwd' }
    expect(await media(h, 'u-link', [{ n: 0, path: `${ROOT}/u-link.0.png`, name: 'x.png', mediaType: 'image/png' }])).toMatchObject({ ok: false })
    expect(await media(h, 'u-gone', [{ n: 0, path: `${ROOT}/u-gone.0.png`, name: 'x.png', mediaType: 'image/png' }])).toMatchObject({ ok: false, error: expect.stringContaining('missing') })
    h.stats['/w/linked-root'] = { kind: 'dir', realPath: ROOT }
    expect(await h.command({ op: 'media', upload: 'u-root', root: '/w/linked-root', files: [{ n: 0, path: PNG, name: 'x.png', mediaType: 'image/png' }] })).toMatchObject({ ok: false })
    for (const bad of [
      { upload: '', root: ROOT, files },
      { upload: 'u', root: 'relative', files },
      { upload: 'u', root: ROOT, files: [] },
      { upload: 'u', root: ROOT, files: [...files, ...files, ...files] },
      { upload: 'u', root: ROOT, files: [{ ...files[0], mediaType: 'text/plain' }] },
      { upload: 'u', root: ROOT, files: [files[0], files[0]] },
      { upload: 'u', root: ROOT, files: [{ ...files[0], name: 'a\nb' }] },
    ]) {
      expect(await h.command({ op: 'media', ...bad })).toMatchObject({ ok: false })
    }
    expect(kept(h)).toEqual([])
  })

  test('idle, one wake after 2 s names the attachments, unless a turn starts first; at most one is owed', async () => {
    const h = harness()
    await h.ready()
    saved(h)
    await media(h)
    expect(h.calls.filter((c) => c.op === 'submit')).toEqual([])
    await h.fire(MEDIA_WAKE_MS)
    expect(h.calls.filter((c) => c.op === 'submit')).toEqual([{ op: 'submit', args: { text: mediaWakeText(['photo.png', 'plan.pdf']), asUser: true } }])
    expect(mediaWakeText(['photo.png', 'plan.pdf'])).toBe(`${WAKE_LINE}\nThe person attached photo.png and plan.pdf from the desk: the bridge reads them into the conversation now.`)
    // The person's own Send starts the turn first: no wake.
    const other = harness()
    await other.ready()
    saved(other)
    await media(other)
    await other.turn('t-person')
    await other.fire(MEDIA_WAKE_MS)
    expect(other.calls.filter((c) => c.op === 'submit')).toEqual([])
  })

  test('a main step claims one attachment, recorded before anything is yielded, and streams the prelude and that one Read; the step after claims the next, then passes through', async () => {
    const h = harness()
    await h.ready()
    saved(h)
    await media(h)
    await h.turn('t1')
    const e0 = MAIN('t1', 0)
    const gen = h.hook('turn.step', e0)(h.engine, e0, () => {
      throw new Error('a synthetic step calls no next')
    }) as AsyncGenerator<Record<string, unknown>, Record<string, unknown>>
    const first = await gen.next()
    const claimed = kept(h)[0]!
    expect(claimed).toMatchObject({ state: 'claimed', toolUseId: expect.stringMatching(/^toolu_sminos_[A-Za-z0-9_-]+$/) })
    expect(first.value).toEqual({ kind: 'text', index: 0, text: mediaPrelude('photo.png') })
    expect(mediaPrelude('photo.png')).toBe("[sminos bridge] The person attached photo.png from the desk: this Read is the bridge's, not your choice.")
    const rest: unknown[] = []
    let done = await gen.next()
    while (!done.done) {
      rest.push(done.value)
      done = await gen.next()
    }
    expect(rest).toEqual([
      { kind: 'tool', index: 1, id: claimed.toolUseId, name: 'Read' },
      { kind: 'input', index: 1, json: JSON.stringify({ file_path: PNG }) },
      { kind: 'stop', stopReason: 'tool_use', usage: null },
    ])
    expect(done.value).toMatchObject({ turnId: 't1', index: 0, stopReason: 'tool_use', toolUses: [{ name: 'Read', input: { file_path: PNG } }] })
    await resultOf(h, imageResult(String(claimed.toolUseId)))
    const second = await h.step(MAIN('t1', 1), [{ kind: 'text', index: 0, text: 'never' }])
    expect(second.yielded[1]).toMatchObject({ kind: 'tool', name: 'Read', id: kept(h)[1]!.toolUseId })
    expect(h.requests).toHaveLength(0)
    // A subagent's loop is never touched.
    expect(kept(h)[1]).toMatchObject({ state: 'claimed' })
    const sub = await h.step({ ...MAIN('t1', 0), agentId: 'a1' }, [{ kind: 'text', index: 0, text: 'sub' }])
    expect(sub.yielded).toEqual([{ kind: 'text', index: 0, text: 'sub' }])
    await resultOf(h, pdfResult(String(kept(h)[1]!.toolUseId)))
    const third = await h.step(MAIN('t1', 2), [{ kind: 'text', index: 0, text: 'I see a photo and a plan.' }])
    expect(third.yielded).toEqual([{ kind: 'text', index: 0, text: 'I see a photo and a plan.' }])
    expect(h.requests).toHaveLength(2)
  })

  test('read once its result holds the image or the document; forwarded when the next main step passes the conversation on; the last end is the upload\'s end', async () => {
    const h = harness()
    await h.ready()
    saved(h)
    await media(h)
    await h.turn('t1')
    await h.step(MAIN('t1', 0), [])
    const png = String(kept(h)[0]!.toolUseId)
    await resultOf(h, imageResult(png))
    expect(mediaEvents(h)).toMatchObject([{ type: 'media', id: UP, upload: UP, index: 0, state: 'read', toolUseId: png, phase: 'start' }])
    await h.step(MAIN('t1', 1), [])
    const pdf = String(kept(h)[1]!.toolUseId)
    await resultOf(h, pdfResult(pdf))
    await h.step(MAIN('t1', 2), [{ kind: 'text', index: 0, text: 'ok' }])
    expect(mediaEvents(h).map((e) => [e.index, e.state, e.phase])).toEqual([
      [0, 'read', 'start'],
      [1, 'read', 'start'],
      [0, 'forwarded', 'start'],
      [1, 'forwarded', 'end'],
    ])
    expect(mediaEvents(h).at(-1)!.attachments).toEqual([
      { index: 0, state: 'forwarded', toolUseId: png },
      { index: 1, state: 'forwarded', toolUseId: pdf },
    ])
    expect(kept(h).map((a) => a.state)).toEqual(['forwarded', 'forwarded'])
  })

  test("failed: a denied or error result with its text, a result with no image or document, a file no longer inside its root at the claim", async () => {
    const h = harness()
    await h.ready()
    saved(h)
    await media(h)
    await h.turn('t1')
    await h.step(MAIN('t1', 0), [])
    const id = String(kept(h)[0]!.toolUseId)
    await resultOf(h, [{ type: 'tool_result', tool_use_id: id, is_error: true, content: 'Permission to use Read has been denied.' }])
    expect(mediaEvents(h).at(-1)).toMatchObject({ index: 0, state: 'failed', reason: 'Permission to use Read has been denied.' })
    // The second was moved out of its root before its claim: failed, and the step passes through.
    h.stats[PDF] = { kind: 'file', realPath: '/w/plan.pdf' }
    const passed = await h.step(MAIN('t1', 1), [{ kind: 'text', index: 0, text: 'model' }])
    expect(passed.yielded).toEqual([{ kind: 'text', index: 0, text: 'model' }])
    expect(mediaEvents(h).at(-1)).toMatchObject({ index: 1, state: 'failed', reason: MEDIA_MOVED_REASON, phase: 'end' })
    // A result that holds neither.
    const t = harness()
    await t.ready()
    saved(t)
    await media(t, UP, [files[0]!])
    await t.turn('t2')
    await t.step(MAIN('t2', 0), [])
    await resultOf(t, [{ type: 'tool_result', tool_use_id: String(kept(t)[0]!.toolUseId), content: 'Wasted call: file unchanged since last read.' }])
    expect(mediaEvents(t).at(-1)).toMatchObject({ state: 'failed', reason: expect.stringContaining('no image or document') })
  })

  test('an Esc during the synthetic step leaves the claim aborted, never retried; a turn that ends with a claim unread ends it too', async () => {
    const h = harness()
    await h.ready()
    saved(h)
    await media(h)
    await h.turn('t1')
    const e0 = MAIN('t1', 0)
    const gen = h.hook('turn.step', e0)(h.engine, e0, () => {
      throw new Error('no next')
    }) as AsyncGenerator<Record<string, unknown>, Record<string, unknown>>
    await gen.next()
    await gen.return({})
    await h.settle()
    expect(mediaEvents(h)).toMatchObject([{ index: 0, state: 'aborted' }])
    // The turn ends (the Esc): the other is still pending, so one wake goes, which the engine refuses after an Esc.
    await h.complete('t1', 'interrupted')
    expect(h.calls.filter((c) => c.op === 'submit')).toHaveLength(1)
    // The person's next turn claims the pending one, never the aborted.
    await h.turn('t2')
    const next = await h.step(MAIN('t2', 0), [])
    expect(next.yielded[0]).toEqual({ kind: 'text', index: 0, text: mediaPrelude('plan.pdf') })
    await h.complete('t2', 'interrupted')
    expect(kept(h).map((a) => a.state)).toEqual(['aborted', 'aborted'])
    expect(mediaEvents(h).at(-1)).toMatchObject({ index: 1, state: 'aborted', phase: 'end' })
  })

  test('a turn that ends with an attachment pending (its last request ended end_turn) submits one wake; refused after an Esc, the attachment waits', async () => {
    const h = harness({ submitDrops: 'the session was stopped and nobody has sent input since' })
    await h.ready()
    saved(h)
    await h.turn('t1')
    await media(h)
    await h.fire(MEDIA_WAKE_MS)
    expect(h.calls.filter((c) => c.op === 'submit')).toEqual([])
    await h.complete('t1', 'answer')
    expect(h.calls.filter((c) => c.op === 'submit')).toHaveLength(1)
    await h.settle()
    expect(kept(h).map((a) => a.state)).toEqual(['pending', 'pending'])
    expect(h.calls.filter((c) => c.op === 'submit')).toHaveLength(1)
  })

  test('a reload reconciles: a claim whose result is in the transcript advances (forwarded once a response followed it), one with none is aborted, pending waits with the wake armed again', async () => {
    const sessionState = new Map<string, unknown>()
    const before = harness({ sessionState })
    await before.ready()
    saved(before, ['a', 'b', 'c', 'd'].map((u) => `${ROOT}/up-${u}.0.png`))
    await media(before, 'up-a', [{ n: 0, path: `${ROOT}/up-a.0.png`, name: 'a.png', mediaType: 'image/png' }])
    await media(before, 'up-b', [{ n: 0, path: `${ROOT}/up-b.0.png`, name: 'b.png', mediaType: 'image/png' }])
    await media(before, 'up-c', [{ n: 0, path: `${ROOT}/up-c.0.png`, name: 'c.png', mediaType: 'image/png' }])
    await media(before, 'up-d', [{ n: 0, path: `${ROOT}/up-d.0.png`, name: 'd.png', mediaType: 'image/png' }])
    await before.turn('t1')
    // Three claims, whose results the module never saw: the reload came first.
    await before.step(MAIN('t1', 0), [])
    await before.step(MAIN('t1', 1), [])
    await before.step(MAIN('t1', 2), [])
    expect(kept(before).map((x) => x.state)).toEqual(['claimed', 'claimed', 'claimed', 'pending'])
    const a = String(kept(before)[0]!.toolUseId)
    const b = String(kept(before)[1]!.toolUseId)
    const c = String(kept(before)[2]!.toolUseId)
    // The reload: a's result and b's are in the transcript (b's with nothing after it), c's is not; d was never claimed.
    const after = harness({ sessionState, messages: [{ role: 'user', text: 'x' }] })
    after.setApiConversation([
      { role: 'user', content: imageResult(a) },
      { role: 'assistant', content: [{ type: 'text', text: 'seen' }] },
      { role: 'user', content: imageResult(b) },
    ])
    // The session's engine record says idle once the child names it.
    after.files['/rec.json'] = JSON.stringify({ sessionId: SID, status: 'idle' })
    await after.start()
    after.children[0]!.write(line({ op: 'hello', session: SID, pid: 7, socket: SOCK, protocol: 1, nonce: NONCE, presence: '/rec.json' }))
    await after.settle()
    const states = Object.fromEntries(kept(after).map((x) => [x.upload, [x.state, x.reason]]))
    expect(states).toEqual({
      'up-a': ['forwarded', undefined],
      'up-b': ['read', undefined],
      'up-c': ['aborted', MEDIA_RELOAD_REASON],
      'up-d': ['pending', undefined],
    })
    expect(c).toMatch(/^toolu_sminos_/)
    // What changed is said, each once.
    expect(mediaEvents(after).map((e) => [e.upload, e.state])).toEqual([
      ['up-a', 'forwarded'],
      ['up-b', 'read'],
      ['up-c', 'aborted'],
    ])
    // The session is idle: its wake is armed again from now.
    await after.fire(MEDIA_WAKE_MS)
    expect(after.calls.filter((c) => c.op === 'submit')).toEqual([{ op: 'submit', args: { text: mediaWakeText(['d.png']), asUser: true } }])
  })

  test("a wake waiting to learn the turn's state is not sent when a turn started meanwhile", async () => {
    const sessionState = new Map<string, unknown>()
    const before = harness({ sessionState })
    await before.ready()
    saved(before, [`${ROOT}/up-d.0.png`])
    await media(before, 'up-d', [{ n: 0, path: `${ROOT}/up-d.0.png`, name: 'd.png', mediaType: 'image/png' }])
    // A reload: the module cannot see the turn's state until the session's record says it.
    const after = harness({ sessionState, messages: [{ role: 'user', text: 'x' }] })
    await after.start()
    after.children[0]!.write(line({ op: 'hello', session: SID, pid: 7, socket: SOCK, protocol: 1, nonce: NONCE, presence: '/rec.json' }))
    await after.settle()
    expect(kept(after).map((x) => x.state)).toEqual(['pending'])
    // The record's read is slow: the wake waits on it, and the person's Send starts a turn meanwhile.
    let release: (text: string) => void = () => undefined
    Object.defineProperty(after.files, '/rec.json', { configurable: true, get: () => new Promise<string>((resolve) => (release = resolve)) })
    await after.fire(MEDIA_WAKE_MS)
    await after.turn('t9')
    release(JSON.stringify({ sessionId: SID, status: 'idle' }))
    await after.settle()
    expect(after.calls.filter((c) => c.op === 'submit')).toEqual([])
  })

  test('a reload re-says a state the child never took, once', async () => {
    const sessionState = new Map<string, unknown>()
    const before = harness({ sessionState, hold: true })
    const released = new Set<(typeof before.posts)[number]>()
    const releaseAll = async () => {
      for (let round = 0; round < 5; round++) {
        for (const p of before.posts.filter((p) => !released.has(p))) {
          released.add(p)
          p.release()
          await before.settle()
        }
      }
    }
    await before.ready()
    await releaseAll()
    saved(before)
    const answered = media(before, UP, [files[0]!])
    await releaseAll()
    await answered
    await before.turn('t1')
    await before.step(MAIN('t1', 0), [])
    await releaseAll()
    // The read event's post is never answered: the module is reloaded first.
    await resultOf(before, imageResult(String(kept(before)[0]!.toolUseId)))
    expect(kept(before)[0]).toMatchObject({ state: 'read' })
    expect(kept(before)[0]!.told).toBeUndefined()
    const after = harness({ sessionState, messages: [{ role: 'user', text: 'x' }] })
    after.setApiConversation([])
    await after.ready()
    expect(mediaEvents(after)).toMatchObject([{ upload: UP, index: 0, state: 'read' }])
    expect(kept(after)[0]).toMatchObject({ told: 'read' })
  })
})

describe('deliver', () => {
  test("submits the text as the human's words, once per key: a key redelivered, or one at or below the writer's last, is a duplicate", async () => {
    const h = harness()
    await h.ready()
    const key = { writer: 'mac/human', seq: 7 }
    expect(await h.command({ op: 'deliver', key, text: '[sminos chat p e1 from human → @you]\nhi' })).toMatchObject({ ok: true, result: { submitted: true } })
    expect(await h.command({ op: 'deliver', key, text: 'again' })).toMatchObject({ ok: true, result: { duplicate: true } })
    expect(await h.command({ op: 'deliver', key, text: 'again' })).toMatchObject({ ok: true, result: { duplicate: true } })
    expect(await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 5 }, text: 'older' })).toMatchObject({ result: { duplicate: true } })
    expect(await h.command({ op: 'deliver', key: { writer: 'mac/other', seq: 5 }, text: 'other' })).toMatchObject({ result: { submitted: true } })
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => c.args)).toEqual([
      { text: '[sminos chat p e1 from human → @you]\nhi', asUser: true },
      { text: 'other', asUser: true },
    ])
    expect(h.ofType('delivered').map((e) => [e.key, e.outcome])).toEqual([
      [key, 'submitted'],
      [key, 'duplicate'],
      [key, 'duplicate'],
      [{ writer: 'mac/human', seq: 5 }, 'duplicate'],
      [{ writer: 'mac/other', seq: 5 }, 'submitted'],
    ])
  })

  test("a session's event is refused: a peer's words never enter as the human's", async () => {
    const h = harness()
    await h.ready()
    const key = { project: 'p1', writer: 'mac/5d000003-0000-4000-8000-0000000000c3', seq: 1 }
    expect(await h.command({ op: 'deliver', key, text: '[sminos chat p 5d000003:1 from peer → @you]\nhi' })).toMatchObject({ ok: false })
    expect(await h.command({ op: 'deliver', key: { writer: 'hub/0123456789abcdef0123456789abcdef', seq: 1 }, text: 'owner' }))
      .toMatchObject({ ok: true, result: { submitted: true } })
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => c.args)).toEqual([{ text: 'owner', asUser: true }])
    expect(h.ofType('delivered').map((e) => e.key)).toEqual([{ writer: 'hub/0123456789abcdef0123456789abcdef', seq: 1 }])
  })

  test("each project numbers a writer's events on its own: the mark is per project, and a key naming none is held to the bare mark", async () => {
    const h = harness()
    await h.ready()
    const p1 = { project: 'p1', writer: 'mac/s1', seq: 98 }
    const p2 = { project: 'p2', writer: 'mac/s1', seq: 98 }
    expect(await h.command({ op: 'deliver', key: p1, text: 'p1 98' })).toMatchObject({ result: { submitted: true } })
    expect(await h.command({ op: 'deliver', key: p2, text: 'p2 98' })).toMatchObject({ result: { submitted: true } })
    expect(await h.command({ op: 'deliver', key: { ...p2, seq: 6 }, text: 'p2 6' })).toMatchObject({ result: { duplicate: true } })
    expect(await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 6 }, text: 'bare 6' })).toMatchObject({ result: { submitted: true } })
    expect(await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 5 }, text: 'bare 5' })).toMatchObject({ result: { duplicate: true } })
    expect(await h.command({ op: 'deliver', key: { ...p1, project: '' }, text: 'x' })).toMatchObject({ ok: false })
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual(['p1 98', 'p2 98', 'bare 6'])
    expect(h.ofType('delivered').map((e) => [e.key, e.outcome])).toEqual([
      [p1, 'submitted'],
      [p2, 'submitted'],
      [{ ...p2, seq: 6 }, 'duplicate'],
      [{ writer: 'mac/s1', seq: 6 }, 'submitted'],
      [{ writer: 'mac/s1', seq: 5 }, 'duplicate'],
    ])
  })

  test("a channel's key scopes its project by the thread (`<channel>#<thread>`): one thread's seq is no repeat for another, nor for the channel", async () => {
    const h = harness()
    await h.ready()
    const a = { project: 'c1#t-a', writer: 'far/human', seq: 7 }
    expect(await h.command({ op: 'deliver', key: a, text: 'to a' })).toMatchObject({ result: { submitted: true } })
    expect(await h.command({ op: 'deliver', key: { ...a, project: 'c1#t-b' }, text: 'to b' })).toMatchObject({ result: { submitted: true } })
    expect(await h.command({ op: 'deliver', key: { ...a, seq: 6 }, text: 'a 6' })).toMatchObject({ result: { duplicate: true } })
    expect(await h.command({ op: 'deliver', key: { ...a, project: 'c1' }, text: 'channel' })).toMatchObject({ result: { submitted: true } })
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual(['to a', 'to b', 'channel'])
  })

  test("a hello's kept marks are honored as they come: a bare mark guards only keys naming no project, a scoped one only its project", async () => {
    const h = harness()
    await h.start()
    // #229: a bare mark a writer raised in one project, kept before keys named theirs.
    h.children[0]!.write(hello(SID, SOCK, { override: null, delivered: { 'mac/s1': 98, 'p1/mac/s2': 4 } }))
    await h.settle()
    expect(await h.command({ op: 'deliver', key: { project: 'p2', writer: 'mac/s1', seq: 6 }, text: 'p2 6' })).toMatchObject({ result: { submitted: true } })
    expect(await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 98 }, text: 'bare 98' })).toMatchObject({ result: { duplicate: true } })
    expect(await h.command({ op: 'deliver', key: { project: 'p1', writer: 'mac/s2', seq: 4 }, text: 'p1 4' })).toMatchObject({ result: { duplicate: true } })
    expect(await h.command({ op: 'deliver', key: { project: 'p3', writer: 'mac/s2', seq: 4 }, text: 'p3 4' })).toMatchObject({ result: { submitted: true } })
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual(['p2 6', 'p3 4'])
  })

  test("busy: the delivery goes into the running turn as a row, read at its next request; `submitted`, then `entered` with the row; mirrored; nothing submitted", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const key = { project: 'p1', writer: 'mac/s1', seq: 3 }
    const text = '[sminos chat p mac/s1:3 from peer → @you]\nthe build is green'
    expect(await h.command({ op: 'deliver', key, text })).toMatchObject({ ok: true, result: { submitted: true } })
    await h.settle()
    expect(h.calls).toEqual([{ op: 'append', args: { message: { type: 'user', content: [{ type: 'text', text }] } } }])
    expect(h.ofType('delivered').map((e) => [e.key, e.outcome, e.uuid])).toEqual([
      [key, 'submitted', undefined],
      [key, 'entered', 'row-1'],
    ])
    expect(h.logs).toContain('delivered: [sminos chat p mac/s1:3 from peer → @you] the build is green')
    // The next request carries it.
    await h.step({ turnId: 't1', index: 1, model: 'm', messageCount: 3 }, [])
    expect(h.requests.at(-1)!.map((m) => m.content[0]!.text)).toEqual([text])
  })

  test('busy: a turn that answers before any request read the delivered row wakes the session once; one a request read wakes nothing', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 1 }, text: 'unread' })
    await h.complete('t1')
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => c.args)).toEqual([{ text: wakeText('answer', [MESSAGE()]), asUser: true }])
    await h.turn('t2')
    await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 2 }, text: 'read' })
    await h.step({ turnId: 't2', index: 1, model: 'm', messageCount: 3 }, [])
    await h.complete('t2')
    expect(h.calls.filter((c) => c.op === 'submit').length).toBe(1)
  })

  test("a resync names the deliveries given to the engine and not in the conversation yet: one submitted until its row is kept, none after", async () => {
    const h = harness()
    await h.ready()
    const waits = async () => {
      h.children[0]!.write(hello())
      await h.settle()
      return h.ofType('resync').at(-1)!.waits
    }
    expect(await waits()).toEqual([])
    const key = { project: 'p1', writer: 'mac/s1', seq: 9 }
    await h.command({ op: 'deliver', key, text: 'when you can' })
    expect(await waits()).toEqual([key])
    await h.append('prompt', { type: 'user', role: 'user', content: [{ type: 'text', text: 'when you can' }] }, { uuid: 'row-w', origin: { kind: 'plugin', name: PLUGIN, asUser: true } })
    await h.settle()
    expect(h.ofType('delivered').at(-1)).toMatchObject({ key, outcome: 'entered' })
    expect(await waits()).toEqual([])
  })

  test('busy: an append the engine refuses is `refused` with the key whole, and wakes nothing', async () => {
    const h = harness({ denyAppend: 'blocked' })
    await h.ready()
    await h.turn('t1')
    const key = { project: 'p1', writer: 'mac/s1', seq: 4 }
    expect(await h.command({ op: 'deliver', key, text: 'blocked' })).toMatchObject({ ok: true, result: { submitted: true } })
    await h.settle()
    await h.complete('t1')
    expect(h.ofType('delivered').map((e) => [e.key, e.outcome, e.reason])).toEqual([
      [key, 'submitted', undefined],
      [key, 'refused', 'refused by a hook'],
    ])
    expect(h.calls.filter((c) => c.op === 'submit')).toEqual([])
  })

  test("a delivered row an Esc rewound past (the prompt handed back, the next one sent where it stood) goes in again as the next turn starts, named `entered` again", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const key = { writer: 'mac/s1', seq: 5 }
    await h.command({ op: 'deliver', key, text: 'the delivered words' })
    await h.complete('t1', 'aborted')
    expect(h.calls.filter((c) => c.op === 'submit')).toEqual([])
    h.setApiConversation([{ role: 'user', content: [{ type: 'text', text: 'the prompt, edited' }] }])
    await h.turn('t2')
    await h.settle()
    expect(h.calls.filter((c) => c.op === 'append').length).toBe(2)
    expect(h.ofType('delivered').map((e) => [e.outcome, e.uuid])).toEqual([
      ['submitted', undefined],
      ['entered', 'row-1'],
      ['entered', 'row-2'],
    ])
    // Given in t2, it is t2's: a turn that answers lets it go, and the next turn reads nothing.
    await h.step({ turnId: 't2', index: 1, model: 'm', messageCount: 3 }, [])
    await h.complete('t2')
    const reads = h.apiReads()
    await h.turn('t3')
    await h.settle()
    expect(h.apiReads()).toBe(reads)
    expect(h.calls.filter((c) => c.op === 'append').length).toBe(2)
  })

  test("a row given again as a turn starts is not in that turn's first request: a turn that answers in one request wakes once", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 8 }, text: 'given again' })
    await h.complete('t1', 'aborted')
    h.setApiConversation([])
    await h.turn('t2')
    await h.settle()
    // The first request was built as the turn began, before the row went in.
    await h.step({ turnId: 't2', index: 0, model: 'm', messageCount: 2 }, [])
    await h.complete('t2')
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual([wakeText('answer', [MESSAGE()])])
  })

  test('a delivered row an interrupted turn kept (Esc mid-tool) is let go at the next turn, not given again', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 6 }, text: 'kept words' })
    await h.complete('t1', 'aborted')
    h.setApiConversation([{ role: 'user', content: [{ type: 'text', text: 'prompt' }, { type: 'text', text: 'kept words' }] }, { role: 'user', content: 'next' }])
    await h.turn('t2')
    await h.settle()
    expect(h.calls.filter((c) => c.op === 'append').length).toBe(1)
    await h.complete('t2', 'aborted')
    await h.turn('t3')
    await h.settle()
    expect(h.calls.filter((c) => c.op === 'append').length).toBe(1)
    // t1's end checked it before its wake; t2's start let it go.
    expect(h.apiReads()).toBe(2)
  })

  test("idle: a prompt the engine refuses because the human stopped the session goes in as the busy path's row, and only the bridge's wake goes to the inbox: `submitted`, then `entered`; the key kept", async () => {
    for (const drop of ['the session was stopped and nobody has sent input since', 'the prompt was removed from the queue before it ran']) {
      const h = harness({ submitDrops: drop })
      await h.ready()
      const key = { project: 'p1', writer: 'mac/human', seq: 7 }
      const text = '[sminos chat p human:7 from human → @you]\nyes, go ahead'
      expect(await h.command({ op: 'deliver', key, text })).toMatchObject({ ok: true, result: { submitted: true } })
      await h.settle()
      expect([drop, h.calls]).toEqual([
        drop,
        [
          { op: 'submit', args: { text, asUser: true } },
          { op: 'append', args: { message: { type: 'user', content: [{ type: 'text', text }] } } },
        ],
      ])
      expect(h.ofType('delivered').map((e) => [e.key, e.outcome, e.uuid])).toEqual([
        [key, 'submitted', undefined],
        [key, 'entered', 'row-2'],
      ])
      // The human's words go in the conversation, never through the inbox, which the engine delivers as a peer's.
      expect(h.ofType('inbox').map((e) => [e.text, e.key])).toEqual([[wakeText('stopped', [MESSAGE('[sminos chat p human:7 from human → @you]')]), undefined]])
      expect(h.logs).toContain('delivered: [sminos chat p human:7 from human → @you] yes, go ahead')
      expect(await h.command({ op: 'deliver', key, text })).toMatchObject({ ok: true, result: { duplicate: true } })
      expect(h.calls.length).toBe(2)
    }
  })

  test('idle: a row given after a stop is checked as the next turn starts: one the conversation lacks goes in again, one it holds is let go', async () => {
    for (const isHeld of [false, true]) {
      const h = harness({ submitDrops: 'the session was stopped and nobody has sent input since' })
      await h.ready()
      await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 1 }, text: 'words after the Esc' })
      await h.settle()
      if (!isHeld) {
        h.setApiConversation([{ role: 'user', content: [{ type: 'text', text: 'a prompt sent where an earlier one stood' }] }])
      }
      // The turn the wake (or the human) starts.
      await h.turn('t1')
      await h.settle()
      expect([isHeld, h.apiReads(), h.calls.filter((c) => c.op === 'append').length]).toEqual([isHeld, 1, isHeld ? 1 : 2])
      expect([isHeld, h.ofType('delivered').map((e) => e.outcome)]).toEqual([isHeld, isHeld ? ['submitted', 'entered'] : ['submitted', 'entered', 'entered']])
      await h.step({ turnId: 't1', index: 1, model: 'm', messageCount: 3 }, [])
      await h.complete('t1')
      await h.turn('t2')
      await h.settle()
      expect([isHeld, h.apiReads()]).toEqual([isHeld, 1])
    }
  })

  test('idle: a stop that drops a prompt after it was taken (an Esc emptied the queue it waited in) puts it in as a row: woken through the inbox when no turn runs; bound to the turn the Esc is still ending, woken by its end', async () => {
    for (const isTurnEnding of [false, true]) {
      const h = harness({ holdSubmit: true })
      await h.ready()
      const key = { project: 'p1', writer: 'mac/human', seq: 2 }
      expect(await h.command({ op: 'deliver', key, text: 'queued words' })).toMatchObject({ ok: true, result: { submitted: true } })
      if (isTurnEnding) {
        await h.turn('t1')
      }
      h.submits[0]!({ drop: 'the prompt was removed from the queue before it ran' })
      await h.settle()
      expect([isTurnEnding, h.calls.filter((c) => c.op === 'append').length, h.ofType('delivered').map((e) => e.outcome)]).toEqual([isTurnEnding, 1, ['submitted', 'entered']])
      expect([isTurnEnding, h.ofType('inbox').length]).toEqual([isTurnEnding, isTurnEnding ? 0 : 1])
      if (isTurnEnding) {
        await h.complete('t1', 'aborted')
      }
      expect([isTurnEnding, h.ofType('inbox').map((e) => [e.text, e.key])]).toEqual([isTurnEnding, [[wakeText(isTurnEnding ? 'aborted' : 'stopped', [MESSAGE()]), undefined]]])
      expect(h.calls.filter((c) => c.op === 'submit').length).toBe(1)
    }
  })

  test('idle: a row a stop sent in that the engine refuses is `refused`, and wakes nothing; one still pending through a /clear wakes nothing in the new conversation', async () => {
    const refused = harness({ submitDrops: 'the session was stopped and nobody has sent input since', denyAppend: 'blocked words' })
    await refused.ready()
    const key = { project: 'p1', writer: 'mac/human', seq: 3 }
    expect(await refused.command({ op: 'deliver', key, text: 'blocked words' })).toMatchObject({ ok: true, result: { submitted: true } })
    await refused.settle()
    expect(refused.ofType('delivered').map((e) => [e.key, e.outcome, e.reason])).toEqual([
      [key, 'submitted', undefined],
      [key, 'refused', 'refused by a hook'],
    ])
    expect(refused.ofType('inbox')).toEqual([])
    const h = harness({ submitDrops: 'the session was stopped and nobody has sent input since', holdAppend: true })
    await h.ready()
    await h.command({ op: 'deliver', key, text: 'old words' })
    await h.hook('session.end', {})(h.engine, { reason: 'clear', sessionId: SID }, async () => ({}))
    await h.settle()
    const NEW = '6c000003-0000-4000-8000-00000000006c'
    const NEWSOCK = `/tmp/s/bridge/${NEW}.sock`
    h.setSession(NEW)
    h.timers.filter((t) => t.kind === 'after').at(-1)!.fn()
    await h.settle()
    h.children[1]!.write(hello(NEW, NEWSOCK))
    await h.settle()
    h.appends.shift()!()
    await h.settle()
    expect(h.posts.filter((p) => p.socketPath === NEWSOCK).length).toBeGreaterThan(0)
    expect(h.ofType('inbox')).toEqual([])
  })

  test('idle: a main turn that starts while a row a stop sent in is still pending takes it as a busy delivery: no wake at once; its end wakes the session only if no request of it read the row', async () => {
    for (const isRead of [false, true]) {
      const h = harness({ submitDrops: 'the session was stopped and nobody has sent input since', holdAppend: true })
      await h.ready()
      await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 1 }, text: '[sminos message from human id=m1]\nwords' })
      await h.turn('t1')
      h.appends.shift()!()
      await h.settle()
      expect([isRead, h.ofType('delivered').map((e) => e.outcome), h.ofType('inbox')]).toEqual([isRead, ['submitted', 'entered'], []])
      if (isRead) {
        await h.step({ turnId: 't1', index: 1, model: 'm', messageCount: 3 }, [])
      }
      await h.complete('t1', 'aborted')
      expect([isRead, h.ofType('inbox').map((e) => e.text)]).toEqual([isRead, isRead ? [] : [wakeText('aborted', [MESSAGE('[sminos message from human id=m1]')])]])
    }
  })

  test("a wake says what is unread and where: a message for you, a note, or both, as many as there are, when they went in; then the messages' frame lines", async () => {
    expect(wakeText('answer', [NOTE])).toBe(
      '[sminos bridge]\nA note was added to the conversation while you were finishing your answer, too late for that answer to take it in. It is the user message just before your last answer: read it and act on it now.',
    )
    expect(wakeText('answer', [MESSAGE('[sminos message from human id=m1]')])).toBe(
      '[sminos bridge]\nA message for you was added to the conversation while you were finishing your answer, too late for that answer to take it in. It is the user message just before your last answer: read it and act on it now.\nUnread: [sminos message from human id=m1]',
    )
    expect(wakeText('answer', [NOTE, MESSAGE('[sminos message from human id=m1]')])).toBe(
      '[sminos bridge]\nA message for you and a note were added to the conversation while you were finishing your answer, too late for that answer to take them in. They are the user messages just before your last answer: read them and act on them now.\nUnread: [sminos message from human id=m1]',
    )
    expect(wakeText('aborted', [MESSAGE('[sminos message from human id=m1]'), MESSAGE('[sminos message from human id=m2]'), NOTE, NOTE])).toBe(
      '[sminos bridge]\n2 messages for you and 2 notes were added to the conversation during your turn, which was stopped before you read them. They are the user messages before this message: read them and act on them now.\nUnread: [sminos message from human id=m1] [sminos message from human id=m2]',
    )
    expect(wakeText('stopped', [MESSAGE('[sminos message from human id=m1]')])).toBe(
      '[sminos bridge]\nA message for you was added to the conversation after your turn was stopped. It is the user message before this message: read it and act on it now.\nUnread: [sminos message from human id=m1]',
    )
  })

  test('one wake for a turn that ended with a steer and a delivered message both unread names both: answered (prompt and inbox alike) or stopped', async () => {
    const h = harness({ submitDrops: 'the session was stopped and nobody has sent input since' })
    await h.ready()
    await h.turn('t1')
    await h.command({ op: 'steer', text: 'mind the tests' })
    await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 1 }, text: '[sminos message from human id=m1]\nship it' })
    await h.complete('t1')
    await h.settle()
    const both =
      '[sminos bridge]\nA message for you and a note were added to the conversation while you were finishing your answer, too late for that answer to take them in. They are the user messages just before your last answer: read them and act on them now.\nUnread: [sminos message from human id=m1]'
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual([both])
    expect(h.ofType('inbox').map((e) => e.text)).toEqual([both])
    await h.turn('t2')
    await h.settle()
    await h.command({ op: 'steer', text: 'and the docs' })
    await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 2 }, text: '[sminos message from human id=m2]\nthen merge' })
    await h.complete('t2', 'aborted')
    expect(h.ofType('inbox').map((e) => e.text).at(-1)).toBe(
      '[sminos bridge]\nA message for you and a note were added to the conversation during your turn, which was stopped before you read them. They are the user messages before this message: read them and act on them now.\nUnread: [sminos message from human id=m2]',
    )
  })

  test("a stopped turn's check and the next turn's never take one row both: a row the next turn's check holds is not given again by the stopped turn's, whose wake comes late (an append still pending at its end)", async () => {
    const options: NonNullable<Parameters<typeof harness>[0]> = { holdAppend: true }
    const h = harness(options)
    await h.ready()
    await h.turn('t1')
    const first = '[sminos message from human id=m1]\nfirst words'
    const second = '[sminos message from human id=m2]\nsecond words'
    await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 1 }, text: first })
    h.appends.shift()!()
    await h.settle()
    await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 2 }, text: second })
    // The turn is stopped with the second append still pending: its wake waits for it.
    await h.complete('t1', 'aborted')
    h.setApiConversation([{ role: 'user', content: [{ type: 'text', text: second }] }])
    const release = h.holdApiReads()
    // The next turn's check takes the first row and waits on the conversation.
    await h.turn('t2')
    await h.settle()
    // The second append lands: the stopped turn's check starts, and waits too.
    h.appends.shift()!()
    await h.settle()
    options.holdAppend = false
    release()
    await h.settle()
    const appended = h.calls.filter((c) => c.op === 'append').map((c) => JSON.stringify(c.args))
    expect(appended.filter((a) => a.includes('first words')).length).toBe(2)
    expect(appended.filter((a) => a.includes('second words')).length).toBe(1)
  })

  test('a compaction while a check of delivered rows reads the conversation gives no row again: the summary carries them (the stopped turn\'s check, and the next turn\'s)', async () => {
    const compact = (h: ReturnType<typeof harness>) => h.hook('session.compact', { trigger: 'auto' })(h.engine, { messages: [], trigger: 'auto' }, async () => ({ messages: [] }))
    const words = '[sminos message from human id=m1]\nhandled words'
    // What the check's read answers: the row gone, or (a read before the compaction) still there.
    const cases = [
      ['the stopped turn', []],
      ['the stopped turn', [{ role: 'user', content: [{ type: 'text', text: words }] }]],
      ['the next turn', []],
    ] as const
    for (const [at, read] of cases) {
      const h = harness()
      await h.ready()
      await h.turn('t1')
      await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 1 }, text: words })
      if (at === 'the next turn') {
        await h.complete('t1', 'aborted')
        await h.settle()
      }
      h.setApiConversation([...read])
      const release = h.holdApiReads()
      if (at === 'the stopped turn') {
        await h.complete('t1', 'aborted')
      } else {
        await h.turn('t2')
      }
      await h.settle()
      await compact(h)
      release()
      await h.settle()
      expect([at, read.length, h.calls.filter((c) => c.op === 'append').length]).toEqual([at, read.length, 1])
      // Nor at a later turn's check, which reads the summary (no row verbatim).
      h.setApiConversation([])
      await h.turn('t3')
      await h.settle()
      expect([at, read.length, h.calls.filter((c) => c.op === 'append').length]).toEqual([at, read.length, 1])
    }
  })

  test("a stopped turn whose Esc rewound its delivered row: the row goes in again before any wake, which names it as given after the stop; a row it still holds is named in the stopped turn's wake", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 1 }, text: '[sminos message from human id=m1]\nrewound words' })
    await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 2 }, text: '[sminos message from human id=m2]\nheld words' })
    // The Esc came before the model answered: the conversation lost the first row with the prompt.
    h.setApiConversation([{ role: 'user', content: [{ type: 'text', text: '[sminos message from human id=m2]\nheld words' }] }])
    await h.complete('t1', 'aborted')
    await h.settle()
    expect(h.calls.filter((c) => c.op === 'append').map((c) => JSON.stringify(c.args))).toEqual([
      expect.stringContaining('rewound words'),
      expect.stringContaining('held words'),
      expect.stringContaining('rewound words'),
    ])
    expect(h.ofType('inbox').map((e) => e.text)).toEqual([
      wakeText('aborted', [MESSAGE('[sminos message from human id=m2]')]),
      wakeText('stopped', [MESSAGE('[sminos message from human id=m1]')]),
    ])
    // The row given again is checked at the next turn, and is not given a third time.
    h.setApiConversation(undefined)
    await h.turn('t2')
    await h.settle()
    expect(h.calls.filter((c) => c.op === 'append').length).toBe(3)
  })

  test("every inbox wake names the delivered rows it points at by their frame lines, so no two are one text (the engine drops a peer message identical to its sender's last within 30 s); a text with no frame line is never quoted", async () => {
    const h = harness({ submitDrops: 'the session was stopped and nobody has sent input since' })
    await h.ready()
    const framed = (seq: number) => `[sminos message from human id=m${seq}]\nthe human's words ${seq}`
    // Two messages after one Esc, the second while the first's wake has been sent.
    await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 1 }, text: framed(1) })
    await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 2 }, text: framed(2) })
    // A stopped turn that left three rows unread, two of them texts that open with no frame line.
    await h.turn('t1')
    await h.settle()
    await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 3 }, text: framed(3) })
    await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 4 }, text: 'one line of the human' })
    await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 5 }, text: "[the human's first line]\nand the next" })
    await h.complete('t1', 'aborted')
    // A turn that answered before reading a row, whose wake prompt the stop refuses.
    await h.turn('t2')
    await h.settle()
    await h.command({ op: 'deliver', key: { writer: 'mac/human', seq: 6 }, text: framed(6) })
    await h.complete('t2')
    await h.settle()
    const wakes = h.ofType('inbox').map((e) => e.text as string)
    expect(wakes).toEqual([
      wakeText('stopped', [MESSAGE('[sminos message from human id=m1]')]),
      wakeText('stopped', [MESSAGE('[sminos message from human id=m2]')]),
      wakeText('aborted', [MESSAGE('[sminos message from human id=m3]'), MESSAGE(), MESSAGE()]),
      wakeText('answer', [MESSAGE('[sminos message from human id=m6]')]),
    ])
    expect(wakes.filter((w) => w.includes("the human's") || w.includes('one line of the human'))).toEqual([])
  })

  test('a delivered row a stopped turn left unread wakes the session once through its inbox (the engine refuses the prompt then); one a request read, or a steer, wakes nothing', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 1 }, text: 'unread one' })
    await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 2 }, text: 'unread two' })
    await h.complete('t1', 'aborted')
    expect(h.ofType('inbox').map((e) => [e.text, e.key])).toEqual([[wakeText('aborted', [MESSAGE(), MESSAGE()]), undefined]])
    expect(h.calls.filter((c) => c.op === 'submit')).toEqual([])
    // The rows held, the next turn lets them go; it reads a new one before its Esc.
    await h.turn('t2')
    await h.settle()
    await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 3 }, text: 'read' })
    await h.step({ turnId: 't2', index: 1, model: 'm', messageCount: 4 }, [])
    await h.complete('t2', 'aborted')
    await h.turn('t3')
    await h.settle()
    await h.command({ op: 'steer', text: 'a steer, unread' })
    await h.complete('t3', 'aborted')
    expect(h.ofType('inbox').length).toBe(1)
  })

  test("a turn that answers before reading a delivered row, whose wake the engine refuses for a stop, wakes the session through its inbox; a steer's alone does not", async () => {
    const h = harness({ submitDrops: 'the session was stopped and nobody has sent input since' })
    await h.ready()
    await h.turn('t1')
    await h.command({ op: 'steer', text: 'steer only' })
    await h.complete('t1')
    await h.settle()
    expect(h.ofType('inbox')).toEqual([])
    await h.turn('t2')
    await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 1 }, text: 'delivered, unread' })
    await h.complete('t2')
    await h.settle()
    expect(h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)).toEqual([wakeText('answer', [NOTE]), wakeText('answer', [MESSAGE()])])
    expect(h.ofType('inbox').map((e) => e.text)).toEqual([wakeText('answer', [MESSAGE()])])
  })

  test("a wake queued behind the human's prompt, whose turn read the delivered row before an Esc emptied the queue, sends no inbox frame; one no request read since still does", async () => {
    for (const [isReadMeanwhile, frames] of [
      [true, 0],
      [false, 1],
    ] as const) {
      const h = harness({ holdSubmit: true })
      await h.ready()
      await h.turn('t1')
      await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 1 }, text: 'delivered, unread' })
      await h.complete('t1')
      expect(h.submits.length).toBe(1)
      // The human's prompt runs ahead of the wake; its first request carries the row.
      await h.turn('t2')
      if (isReadMeanwhile) {
        await h.step({ turnId: 't2', index: 0, model: 'm', messageCount: 3 }, [])
      }
      await h.complete('t2', 'aborted')
      h.submits[0]!({ drop: 'the prompt was removed from the queue before it ran' })
      await h.settle()
      expect([isReadMeanwhile, h.ofType('inbox').length]).toEqual([isReadMeanwhile, frames])
    }
  })

  test("a delivery whose append is still pending through an Esc and a /clear wakes nothing when it lands: its turn was the old conversation's", async () => {
    const h = harness({ holdAppend: true })
    await h.ready()
    await h.turn('t1')
    await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 1 }, text: 'old words' })
    await h.complete('t1', 'aborted')
    await h.hook('session.end', {})(h.engine, { reason: 'clear', sessionId: SID }, async () => ({}))
    await h.settle()
    const NEW = '6c000002-0000-4000-8000-00000000006c'
    const NEWSOCK = `/tmp/s/bridge/${NEW}.sock`
    h.setSession(NEW)
    h.timers.filter((t) => t.kind === 'after').at(-1)!.fn()
    await h.settle()
    h.children[1]!.write(hello(NEW, NEWSOCK))
    await h.settle()
    h.appends.shift()!()
    await h.settle()
    expect(h.posts.filter((p) => p.socketPath === NEWSOCK).length).toBeGreaterThan(0)
    expect(h.ofType('inbox')).toEqual([])
    expect(h.calls.filter((c) => c.op === 'submit')).toEqual([])
  })

  test("a compaction lets every delivered row go: one read before an Esc, its words now only in the summary, is not given again (the bridge's own compaction, and the engine's)", async () => {
    const compactions: [string, (h: ReturnType<typeof harness>) => Promise<unknown>][] = [
      [
        'compact command',
        async (h) => {
          await h.command({ op: 'compact' })
          h.compactions[0]!.finish({ messages: [], tokensBefore: 9, tokensAfter: 1 })
        },
      ],
      ['session.compact', async (h) => h.hook('session.compact', { trigger: 'auto' })(h.engine, { messages: [], trigger: 'auto' }, async () => ({ messages: [] }))],
    ]
    for (const [way, compactNow] of compactions) {
      const h = harness()
      await h.ready()
      await h.turn('t1')
      await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 9 }, text: 'read, then compacted' })
      await h.step({ turnId: 't1', index: 1, model: 'm', messageCount: 3 }, [])
      await h.complete('t1', 'aborted')
      await compactNow(h)
      await h.settle()
      h.setApiConversation([{ role: 'user', content: [{ type: 'text', text: 'This session is being continued from a previous conversation…' }] }])
      await h.turn('t2')
      await h.settle()
      expect([way, h.calls.filter((c) => c.op === 'append').length, h.apiReads()]).toEqual([way, 1, 0])
    }
  })

  test("rows given again as a turn starts are each bound to it before the check's first await: a one-request turn that ends while the first replay is pending still wakes once for the second", async () => {
    const options: NonNullable<Parameters<typeof harness>[0]> = { holdAppend: true }
    const h = harness(options)
    await h.ready()
    await h.turn('t1')
    await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 1 }, text: 'first words' })
    await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 2 }, text: 'second words' })
    for (const release of h.appends.splice(0)) {
      release()
    }
    await h.settle()
    await h.complete('t1', 'aborted')
    h.setApiConversation([])
    // The first replay is refused, so only the second can owe the wake.
    options.denyAppend = 'first words'
    await h.turn('t2')
    await h.settle()
    await h.step({ turnId: 't2', index: 0, model: 'm', messageCount: 2 }, [])
    await h.complete('t2')
    const wakes = () => h.calls.filter((c) => c.op === 'submit').map((c) => (c.args as { text: string }).text)
    h.appends.shift()!()
    await h.settle()
    expect(wakes()).toEqual([])
    h.appends.shift()!()
    await h.settle()
    expect(h.calls.filter((c) => c.op === 'append').length).toBe(4)
    expect(wakes()).toEqual([wakeText('answer', [MESSAGE()])])
  })

  test('a /clear while the re-check reads the conversation: nothing of the old conversation is given again, nor kept to be checked in the new one', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.command({ op: 'deliver', key: { writer: 'mac/s1', seq: 1 }, text: 'old words' })
    await h.complete('t1', 'aborted')
    h.setApiConversation([])
    const release = h.holdApiReads()
    await h.turn('t2')
    await h.settle()
    // t1's end checked it before its wake (held then); t2's start checks it again.
    expect(h.apiReads()).toBe(2)
    await h.complete('t2', 'aborted')
    await h.hook('session.end', {})(h.engine, { reason: 'clear', sessionId: SID }, async () => ({}))
    release()
    await h.settle()
    expect(h.calls.filter((c) => c.op === 'append').length).toBe(1)
    await h.turn('t3')
    await h.settle()
    expect(h.apiReads()).toBe(2)
    expect(h.calls.filter((c) => c.op === 'submit')).toEqual([])
  })

  test('a deliver with no key or no text is refused', async () => {
    const h = harness()
    await h.ready()
    expect(await h.command({ op: 'deliver', text: 'x' })).toMatchObject({ ok: false })
    expect(await h.command({ op: 'deliver', key: { writer: 'w', seq: 1 } })).toMatchObject({ ok: false })
    expect(h.calls.length).toBe(0)
  })
})

describe("a delivered prompt's row (G6)", () => {
  const ORIGIN = { kind: 'plugin', name: PLUGIN, asUser: true }
  const promptRow = (text: string, uuid: string, origin: Record<string, unknown> = ORIGIN, agentId?: string) => ({
    door: 'prompt',
    message: { type: 'user', role: 'user', content: [{ type: 'text', text }] },
    extra: { uuid, origin, ...(agentId !== undefined && { agentId }) },
  })

  test('the row this plugin submitted as the human words is named once it is kept: `entered` with its uuid', async () => {
    const h = harness()
    await h.ready()
    const key = { writer: 'hub/m1', seq: 3 }
    const text = '[sminos chat p hub/m1:3 from human → @you]\nship it'
    await h.command({ op: 'deliver', key, text })
    const r = promptRow(text, 'row-entered')
    await h.append(r.door, r.message, r.extra)
    expect(h.ofType('delivered').map((e) => [e.key, e.outcome, e.uuid])).toEqual([
      [key, 'submitted', undefined],
      [key, 'entered', 'row-entered'],
    ])
    // Named once: the same text kept again (a later row) names nothing.
    const again = promptRow(text, 'row-later')
    await h.append(again.door, again.message, again.extra)
    expect(h.ofType('delivered').length).toBe(2)
  })

  test('a context block beside the prompt (the ask mod) does not hide it: the first text block is the prompt', async () => {
    const h = harness()
    await h.ready()
    const key = { writer: 'hub/m1', seq: 4 }
    await h.command({ op: 'deliver', key, text: 'frame\nhello' })
    await h.append(
      'prompt',
      { type: 'user', role: 'user', content: [{ type: 'text', text: 'frame\nhello' }, { type: 'text', text: 'an answer the ask mod held' }] },
      { uuid: 'row-c', origin: ORIGIN },
    )
    expect(h.ofType('delivered').at(-1)).toMatchObject({ key, outcome: 'entered', uuid: 'row-c' })
  })

  test('no guessing: a typed prompt of the same text, another origin, a subagent row, or a rewritten text names nothing', async () => {
    const h = harness()
    await h.ready()
    await h.command({ op: 'deliver', key: { writer: 'hub/m1', seq: 5 }, text: 'continue' })
    for (const r of [
      promptRow('continue', 'typed', { kind: 'composer' }),
      promptRow('continue', 'other-plugin', { kind: 'plugin', name: 'other', asUser: true }),
      promptRow('continue', 'framed', { kind: 'plugin', name: PLUGIN }),
      promptRow('continue', 'in-a-subagent', ORIGIN, 'a1'),
      promptRow('continue, rewritten', 'rewritten'),
    ]) {
      await h.append(r.door, r.message, r.extra)
    }
    await h.append('note', { type: 'user', role: 'user', content: [{ type: 'text', text: 'continue' }] }, { uuid: 'a-note', origin: ORIGIN })
    expect(h.ofType('delivered').map((e) => e.outcome)).toEqual(['submitted'])
  })

  test('two submissions still waiting with the same text: each row names the oldest still waiting (the engine starts them in order)', async () => {
    const h = harness()
    await h.ready()
    const first = { writer: 'hub/m1', seq: 6 }
    const second = { writer: 'hub/m2', seq: 1 }
    await h.command({ op: 'deliver', key: first, text: 'same' })
    await h.command({ op: 'deliver', key: second, text: 'same' })
    const r = promptRow('same', 'row-same')
    await h.append(r.door, r.message, r.extra)
    const again = promptRow('same', 'row-same-2')
    await h.append(again.door, again.message, again.extra)
    expect(h.ofType('delivered').map((e) => [e.key, e.outcome, e.uuid])).toEqual([
      [first, 'submitted', undefined],
      [second, 'submitted', undefined],
      [first, 'entered', 'row-same'],
      [second, 'entered', 'row-same-2'],
    ])
  })

  test('a submission whose words a hook rewrote on their way in is let go, so a later row of the same words names the later one', async () => {
    const h = harness({ holdSubmit: true })
    await h.ready()
    const first = { writer: 'hub/m1', seq: 8 }
    const second = { writer: 'hub/m2', seq: 2 }
    await h.command({ op: 'deliver', key: first, text: 'same' })
    await h.command({ op: 'deliver', key: second, text: 'same' })
    const rewritten = promptRow('same, as a hook left it', 'row-rewritten')
    await h.append(rewritten.door, rewritten.message, rewritten.extra)
    h.submits[0]!({ text: 'same, as a hook left it' })
    await h.settle()
    const r = promptRow('same', 'row-same')
    await h.append(r.door, r.message, r.extra)
    h.submits[1]!({ text: 'same' })
    await h.settle()
    expect(h.ofType('delivered').map((e) => [e.key, e.outcome, e.uuid])).toEqual([
      [first, 'submitted', undefined],
      [second, 'submitted', undefined],
      [second, 'entered', 'row-same'],
    ])
  })

  test('a submission the engine dropped is refused with its reason, and no later row is taken for it', async () => {
    const h = harness({ submitDrops: 'a Stop hook stands' })
    await h.ready()
    const key = { writer: 'hub/m1', seq: 7 }
    await h.command({ op: 'deliver', key, text: 'dropped' })
    await h.settle()
    const r = promptRow('dropped', 'row-d')
    await h.append(r.door, r.message, r.extra)
    expect(h.ofType('delivered').map((e) => [e.outcome, e.reason])).toEqual([
      ['submitted', undefined],
      ['refused', 'a Stop hook stands'],
    ])
  })

  /** Releases the posts after the first in order until one carries a refusal; that post is left held. */
  const untilRefusal = async (h: ReturnType<typeof harness>) => {
    const isRefusal = (e: Record<string, unknown>) => e.type === 'delivered' && e.outcome === 'refused'
    for (let i = 1; !h.posts.slice(0, i + 1).some((p) => p.events.some(isRefusal)); i++) {
      h.posts[i]!.release()
      await h.settle()
    }
    return h.posts.find((p) => p.events.some(isRefusal))!
  }
  /** The poster's retry after a failed post: the gap it posts, answered, then the resync in a post of its own. */
  const retry = async (h: ReturnType<typeof harness>) => {
    h.timers.filter((t) => t.kind === 'after').at(-1)!.fn()
    await h.settle()
    const gap = h.posts.at(-1)!
    gap.release()
    await h.settle()
    return { gap, resync: h.posts.at(-1)! }
  }

  test('a refusal whose post is lost rides every resync, with its reason, until a post that carried it is answered', async () => {
    const h = harness({ hold: true, submitDrops: 'a Stop hook stands' })
    await h.start()
    h.children[0]!.write(hello())
    await h.settle()
    h.posts[0]!.release()
    await h.settle()
    const key = { project: 'p1', writer: 'hub/m1', seq: 8 }
    h.children[0]!.write(line({ id: 'c1', op: 'deliver', key, text: 'dropped' }))
    await h.settle()
    ;(await untilRefusal(h)).fail() // the refusal never reaches the child
    await h.settle()
    let recovery = await retry(h)
    expect([recovery.gap, recovery.resync].map((p) => p.events.map((e) => e.type))).toEqual([['gap'], ['resync']])
    expect(recovery.resync.events[0]!.refused).toEqual([{ key, reason: 'a Stop hook stands' }])
    recovery.resync.fail() // nor does the resync that carried it
    await h.settle()
    recovery = await retry(h)
    expect(recovery.resync.events[0]!.refused).toEqual([{ key, reason: 'a Stop hook stands' }])
    recovery.resync.release() // the child has it now
    await h.settle()
    await h.turn('t9')
    await h.settle()
    h.posts.at(-1)!.fail()
    await h.settle()
    recovery = await retry(h)
    expect(recovery.resync.events[0]).toMatchObject({ type: 'resync', refused: [] })
  })

  test('a refusal whose own post was answered is not carried by a later resync', async () => {
    const h = harness({ hold: true, submitDrops: 'a Stop hook stands' })
    await h.start()
    h.children[0]!.write(hello())
    await h.settle()
    h.posts[0]!.release()
    await h.settle()
    h.children[0]!.write(line({ id: 'c1', op: 'deliver', key: { writer: 'hub/m1', seq: 9 }, text: 'dropped' }))
    await h.settle()
    ;(await untilRefusal(h)).release()
    await h.settle()
    await h.turn('t9')
    await h.settle()
    h.posts.at(-1)!.fail()
    await h.settle()
    expect((await retry(h)).resync.events[0]).toMatchObject({ type: 'resync', refused: [] })
  })
})

describe("why a delivery's prompt waits: a panel in the terminal holds it", () => {
  const PANEL = { isFilled: false, refusal: 'dialog', text: '', cursor: 0 }
  const DIALOG = { status: 'waiting', waitingFor: 'dialog open' }
  const BUSY = { status: 'busy' }
  const holds = (h: ReturnType<typeof harness>) => h.ofType('delivered').filter((e) => e.outcome === 'held').map((e) => [e.key, e.hold])
  const reads = (h: ReturnType<typeof harness>, op: 'fill' | 'info') => h.calls.filter((c) => c.op === op).map((c) => c.args)
  const checks = async (h: ReturnType<typeof harness>, n: number) => {
    for (let i = 0; i < n; i++) {
      await h.fire(HOLD_CHECK_MS)
    }
  }
  const waitingFor = async (h: ReturnType<typeof harness>, key: Record<string, unknown>, text = 'the words') => {
    await h.command({ op: 'deliver', key, text })
    // The first check passes it (it may yet start at once); the second names a panel.
    await checks(h, 2)
  }

  test('with no agent running, the session waiting on an open dialog names the panel, and its end names none', async () => {
    const h = harness({ holdSubmit: true })
    await h.ready()
    const key = { writer: 'hub/m1', seq: 1 }
    h.setDoing(DIALOG)
    await h.command({ op: 'deliver', key, text: 'the words' })
    await checks(h, 1)
    expect(holds(h), 'nothing at the first check').toEqual([])
    await checks(h, 1)
    expect(holds(h)).toEqual([[key, 'panel']])
    await checks(h, 1)
    expect(holds(h), 'named once while it lasts').toEqual([[key, 'panel']])
    h.setDoing({ status: 'idle' })
    await checks(h, 1)
    expect(holds(h)).toEqual([[key, 'panel'], [key, null]])
  })

  test('busy, which a running agent makes the session over a panel: stalled once the prompt has waited STALL_CHECKS checks with no main turn, not before', async () => {
    const h = harness({ holdSubmit: true })
    await h.ready()
    const key = { writer: 'hub/m1', seq: 2 }
    h.setDoing(BUSY)
    await h.command({ op: 'deliver', key, text: 'the words' })
    await checks(h, STALL_CHECKS - 1)
    expect(holds(h), 'not before').toEqual([])
    await checks(h, 1)
    expect(holds(h)).toEqual([[key, 'stalled']])
    expect(STALL_CHECKS * HOLD_CHECK_MS - HOLD_CHECK_MS, 'three seconds at least').toBeGreaterThanOrEqual(3_000)
  })

  test('detection writes nothing: no fill, whatever the session is doing, a panel in the box or not', async () => {
    const h = harness({ holdSubmit: true })
    await h.ready()
    h.setBox(PANEL)
    h.setDoing(BUSY)
    await h.command({ op: 'deliver', key: { writer: 'hub/m1', seq: 3 }, text: 'the words' })
    await checks(h, STALL_CHECKS + 1)
    h.setDoing(DIALOG)
    await checks(h, 2)
    h.setDoing({ status: 'idle' })
    await checks(h, 1)
    expect(reads(h, 'fill')).toEqual([])
    expect(reads(h, 'info').length).toBeGreaterThan(0)
  })

  test("a main turn's start clears every hold named: a second delivery's hold ends when the first one's turn starts", async () => {
    const h = harness({ holdSubmit: true })
    await h.ready()
    const first = { writer: 'hub/m1', seq: 4 }
    const second = { writer: 'hub/m2', seq: 1 }
    h.setDoing(DIALOG)
    await h.command({ op: 'deliver', key: first, text: 'first words' })
    await h.command({ op: 'deliver', key: second, text: 'second words' })
    await checks(h, 2)
    expect(holds(h)).toEqual([[first, 'panel'], [second, 'panel']])
    h.setDoing({ status: 'busy' })
    await h.turn('t-first')
    h.submits[0]!({ text: 'first words' })
    await h.settle()
    expect(holds(h)).toEqual([[first, 'panel'], [second, 'panel'], [first, null], [second, null]])
    // While the turn runs, nothing is checked or named; after it, the second is timed again from nothing.
    await checks(h, STALL_CHECKS)
    await h.complete('t-first')
    await checks(h, STALL_CHECKS - 1)
    expect(holds(h).length).toBe(4)
    await checks(h, 1)
    expect(holds(h).at(-1)).toEqual([second, 'stalled'])
  })

  test('the hold ends with the prompt: once its turn starts the delivery is no longer held, and nothing is read while nothing waits', async () => {
    const h = harness({ holdSubmit: true })
    await h.ready()
    const key = { writer: 'hub/m1', seq: 5 }
    h.setDoing(DIALOG)
    await waitingFor(h, key)
    h.submits[0]!({ text: 'the words' })
    await h.settle()
    expect(holds(h)).toEqual([[key, 'panel'], [key, null]])
    const read = h.calls.length
    await checks(h, 1)
    expect(h.calls.length).toBe(read)
  })

  test('nothing is named while idle, waiting on a permission prompt, a main turn running, or on an engine that reports no state', async () => {
    const h = harness({ holdSubmit: true })
    await h.ready()
    await waitingFor(h, { writer: 'hub/m1', seq: 6 })
    h.setDoing({ status: 'waiting', waitingFor: 'permission prompt' })
    await checks(h, STALL_CHECKS)
    h.setDoing(undefined)
    await checks(h, STALL_CHECKS)
    h.setDoing(DIALOG)
    await h.turn('t-other')
    await checks(h, 2)
    expect(holds(h)).toEqual([])
  })

  test("a read answered after a main turn's start names nothing, and one check runs at a time", async () => {
    const h = harness({ holdSubmit: true })
    await h.ready()
    h.setDoing(DIALOG)
    await h.command({ op: 'deliver', key: { writer: 'hub/m1', seq: 10 }, text: 'the words' })
    await checks(h, 1)
    const release = h.holdInfo()
    await checks(h, 1)
    // The read is out; a second delivery and a timer that fires meanwhile arm no second check.
    await h.command({ op: 'deliver', key: { writer: 'hub/m2', seq: 3 }, text: 'more words' })
    await checks(h, 1)
    expect(reads(h, 'info').length).toBe(2)
    await h.turn('t-started-meanwhile')
    await h.complete('t-started-meanwhile')
    release()
    await h.settle()
    expect(holds(h)).toEqual([])
  })

  test('a read that fails changes nothing: a hold named stays named', async () => {
    const h = harness({ holdSubmit: true })
    await h.ready()
    const key = { writer: 'hub/m1', seq: 7 }
    h.setDoing(DIALOG)
    await waitingFor(h, key)
    h.setInfoFailing(true)
    await checks(h, 2)
    expect(holds(h)).toEqual([[key, 'panel']])
  })

  test("after a /clear the old conversation's prompts are checked no more, and their settling names nothing", async () => {
    const h = harness({ holdSubmit: true })
    await h.ready()
    const key = { writer: 'hub/m1', seq: 8 }
    h.setDoing(DIALOG)
    await waitingFor(h, key)
    expect(holds(h)).toEqual([[key, 'panel']])
    await h.hook('session.end', {})(h.engine, { reason: 'clear', sessionId: SID }, async () => ({}))
    await h.settle()
    const read = reads(h, 'info').length
    await checks(h, 2)
    expect(reads(h, 'info').length).toBe(read)
    h.submits[0]!({ drop: 'the prompt was removed from the queue before it ran' })
    await h.settle()
    expect(holds(h)).toEqual([[key, 'panel']])
  })

  test('a prompt that starts before its first check is never named, nor read for', async () => {
    const h = harness()
    await h.ready()
    h.setDoing(DIALOG)
    await h.command({ op: 'deliver', key: { writer: 'hub/m1', seq: 9 }, text: 'the words' })
    await checks(h, 2)
    expect(holds(h)).toEqual([])
    expect([...reads(h, 'fill'), ...reads(h, 'info')]).toEqual([])
  })
})

describe('a session ← moved to the background host (#682)', () => {
  const NEW = '44ea9e95-efeb-4f5f-8e62-b6952a0beb9f'
  const NEWSOCK = `/tmp/s/bridge/${NEW}.sock`
  const SAID = 'the session moved to the background (← in the terminal)'
  const beat = async (h: ReturnType<typeof harness>) => {
    h.timers.find((t) => t.kind === 'every' && t.ms === HEARTBEAT_MS && !t.cancelled)!.fn()
    await h.settle()
  }
  const moves = (h: ReturnType<typeof harness>) => h.ofType('session').filter((e) => e.phase === 'moved').map(({ type: _t, phase: _p, t: _at, ...rest }) => rest)

  test('the move noticed by a read: the stream says it, a send is refused at once with where the session went, and the successor is said once sminos names it', async () => {
    const h = harness()
    await h.ready()
    await beat(h)
    h.moveAway()
    await beat(h)
    expect(moves(h), 'said once, no successor yet').toEqual([{}])
    const first = await h.command({ op: 'deliver', key: { writer: 'hub/m1', seq: 1 }, text: 'words' })
    expect(first).toMatchObject({ ok: false, code: 'moved', error: SAID })
    expect(first).not.toHaveProperty('successor')
    expect(h.calls.filter((c) => c.op === 'submit'), 'nothing tried in a process with no session').toEqual([])
    expect(h.ofType('delivered'), 'refused as it is asked, the key never taken').toEqual([])
    // sminos names the fork as the session's successor: found at the next look, said on the stream with its bridge.
    h.setWho({ session: NEW, short: NEW.slice(0, 8), alias: 'work-fd' })
    h.addPath(NEWSOCK)
    await h.fire(MOVED_RETRY_MS[0]!)
    await h.settle()
    expect(moves(h)).toEqual([{}, { successor: NEW, alias: 'work-fd' }, { successor: NEW, alias: 'work-fd', socket: NEWSOCK }])
    const second = await h.command({ op: 'deliver', key: { writer: 'hub/m1', seq: 2 }, text: 'words' })
    expect(second).toMatchObject({ ok: false, code: 'moved', successor: NEW, error: `${SAID}; it continues as work-fd (44ea9e95)` })
    // Nothing more is read where no session is: the heartbeat lists no agents now.
    const lists = h.agentLists()
    await beat(h)
    expect(h.agentLists()).toBe(lists)
  })

  test('a send that meets the move before any read noticed it is refused as the move, with the engine’s words nowhere', async () => {
    const h = harness()
    await h.ready()
    await beat(h)
    h.moveAway()
    const key = { writer: 'hub/m1', seq: 3 }
    await h.command({ op: 'deliver', key, text: 'words' })
    await h.settle()
    expect(h.ofType('delivered').map((e) => [e.outcome, e.reason, e.code])).toEqual([
      ['submitted', undefined, undefined],
      ['refused', SAID, 'moved'],
    ])
    expect(moves(h)).toEqual([{}])
  })

  test('a send submitted just before the move, whose prompt the engine never answers, ends refused as the move, once', async () => {
    const h = harness({ holdSubmit: true })
    await h.ready()
    await beat(h)
    const key = { writer: 'hub/m1', seq: 5 }
    await h.command({ op: 'deliver', key, text: 'words' })
    h.moveAway()
    await beat(h)
    const fates = () => h.ofType('delivered').filter((e) => e.outcome !== 'submitted').map((e) => [e.key, e.outcome, e.code])
    expect(fates()).toEqual([[key, 'refused', 'moved']])
    // Late answers name nothing more: the prompt's drop, or its row.
    h.submits[0]!({ drop: 'the prompt was removed from the queue before it ran' })
    await h.settle()
    await h.append('prompt', { type: 'user', role: 'user', content: [{ type: 'text', text: 'words' }] }, { uuid: 'row-late', origin: { kind: 'plugin', name: PLUGIN, asUser: true } })
    expect(fates()).toEqual([[key, 'refused', 'moved']])
  })

  test("a row whose append breaks after the move may be in: unconfirmed, never `moved`, which has it sent again to the successor", async () => {
    const options: NonNullable<Parameters<typeof harness>[0]> = { submitDrops: 'the session was stopped and nobody has sent input since', holdAppend: true }
    const h = harness(options)
    await h.ready()
    await beat(h)
    const key = { writer: 'hub/m1', seq: 11 }
    await h.command({ op: 'deliver', key, text: 'words' })
    await h.settle()
    h.moveAway()
    await beat(h)
    expect(moves(h)).toEqual([{}])
    options.effectBreaks = true
    h.appends.shift()!()
    await h.settle()
    expect(h.ofType('delivered').at(-1)).toMatchObject({ key, outcome: 'refused', code: 'unconfirmed' })
  })

  test('a resync carries the move, so a child taking over keeps where the session went', async () => {
    const h = harness()
    await h.ready()
    await beat(h)
    h.moveAway()
    h.setWho({ session: NEW, short: NEW.slice(0, 8), alias: 'work-fd' })
    h.addPath(NEWSOCK)
    await beat(h)
    await h.settle()
    expect(resyncEvents()[0]).toMatchObject({ type: 'resync', sessionInfo: { moved: { successor: NEW, alias: 'work-fd', socket: NEWSOCK } } })
  })

  test("a successor named before its bridge answers is kept at once; its socket is checked apart, and said once it answers, no send held for it", async () => {
    const h = harness()
    await h.ready()
    await beat(h)
    h.setWho({ session: NEW, short: NEW.slice(0, 8), alias: 'work-fd' })
    h.moveAway()
    await beat(h)
    await h.settle()
    expect(moves(h)).toEqual([{}, { successor: NEW, alias: 'work-fd' }])
    expect(await h.command({ op: 'deliver', key: { writer: 'hub/m1', seq: 6 }, text: 'words' })).toMatchObject({ ok: false, code: 'moved', successor: NEW })
    const looks = h.calls.filter((c) => c.op === 'run').length
    await h.fire(MOVED_SOCKET_MS[0]!)
    expect(moves(h).length, 'still no socket: said nothing new').toBe(2)
    h.addPath(NEWSOCK)
    await h.fire(MOVED_SOCKET_MS[1]!)
    await h.settle()
    expect(moves(h).at(-1)).toEqual({ successor: NEW, alias: 'work-fd', socket: NEWSOCK })
    expect(h.calls.filter((c) => c.op === 'run').length, 'the successor is not looked up again').toBe(looks)
  })

  test('a send during a lookup’s backoff starts no lookup and arms no second wait', async () => {
    const h = harness()
    await h.ready()
    await beat(h)
    h.moveAway()
    await beat(h)
    await h.settle()
    const looks = () => h.calls.filter((c) => c.op === 'run' && (c.args as string[]).includes('--thread')).length
    const armed = () => h.timers.filter((t) => t.kind === 'after' && MOVED_RETRY_MS.includes(t.ms) && !t.cancelled).length
    expect([looks(), armed()]).toEqual([1, 1])
    await h.command({ op: 'deliver', key: { writer: 'hub/m1', seq: 7 }, text: 'words' })
    await h.command({ op: 'deliver', key: { writer: 'hub/m1', seq: 8 }, text: 'words' })
    expect([looks(), armed()]).toEqual([1, 1])
  })

  test('a successor sminos never names: each look is bounded, tried again after its waits, and again at each send after them', async () => {
    const h = harness()
    await h.ready()
    await beat(h)
    h.moveAway()
    await beat(h)
    const looks = () => h.calls.filter((c) => c.op === 'run' && (c.args as string[]).includes('--thread')).length
    expect(looks()).toBe(1)
    for (const wait of MOVED_RETRY_MS) {
      await h.fire(wait)
      await h.settle()
    }
    expect(looks()).toBe(1 + MOVED_RETRY_MS.length)
    await h.command({ op: 'deliver', key: { writer: 'hub/m1', seq: 4 }, text: 'words' })
    expect(looks()).toBe(2 + MOVED_RETRY_MS.length)
    expect(moves(h)).toEqual([{}])
  })
})

describe('agents the module did not see spawn ($.agent.list())', () => {
  const listed = (id: string, status: string, extra: Record<string, unknown> = {}) => ({ id, description: `task ${id}`, type: 'general-purpose', status, ...extra })

  test("at load the agent state is seeded from the list, so the first resync carries every agent with what the list gives and no more, the list's word (status) with it", async () => {
    const h = harness({
      messages: [{}],
      agents: [
        listed('a1', 'running', { name: 'scout' }),
        listed('a2', 'completed'),
        listed('a3', 'idle', { parentId: 'a1' }),
        listed('a4', 'killed'),
        listed('a5', 'waiting', { spawnedBy: 'other', teammateId: 'x@t' }),
      ],
    })
    await h.ready()
    expect(h.events().map((e) => e.type)).toEqual(['session', 'resync'])
    expect(h.events()[1]!.agents).toEqual([
      { agentId: 'a1', parentAgentId: null, subagentType: 'general-purpose', description: 'task a1', name: 'scout', status: 'running', running: true },
      { agentId: 'a2', parentAgentId: null, subagentType: 'general-purpose', description: 'task a2', status: 'completed', agentType: 'general-purpose', running: false },
      { agentId: 'a3', parentAgentId: 'a1', subagentType: 'general-purpose', description: 'task a3', status: 'idle', running: true },
      { agentId: 'a4', parentAgentId: null, subagentType: 'general-purpose', description: 'task a4', status: 'killed', agentType: 'general-purpose', running: false },
      { agentId: 'a5', parentAgentId: null, subagentType: 'general-purpose', description: 'task a5', status: 'waiting', running: true },
    ])
  })

  test('refreshed while an agent runs, often enough for its status to reach the plane within a second: its end is a stop, a new one a spawn', async () => {
    expect(AGENTS_REFRESH_MS).toBeLessThanOrEqual(500)
    const h = harness({ messages: [{}], agents: [listed('a1', 'running')] })
    await h.ready()
    h.setAgents([listed('a1', 'running'), listed('fork1', 'running', { type: 'fork' })])
    await h.fire(AGENTS_REFRESH_MS)
    expect(h.ofType('agent')).toEqual([expect.objectContaining({ phase: 'spawn', agentId: 'fork1', subagentType: 'fork', parentAgentId: null, description: 'task fork1' })])
    h.setAgents([listed('a1', 'completed'), listed('fork1', 'running', { type: 'fork' })])
    await h.fire(AGENTS_REFRESH_MS)
    expect(h.ofType('agent').slice(1)).toEqual([expect.objectContaining({ phase: 'stop', agentId: 'a1', agentType: 'general-purpose', status: 'completed' })])
    // Only a finished agent leaves the list.
    h.setAgents([listed('a1', 'completed')])
    await h.fire(AGENTS_REFRESH_MS)
    expect(h.ofType('agent').slice(2)).toEqual([expect.objectContaining({ phase: 'stop', agentId: 'fork1' })])
    // None runs now: the list is no longer read until one does.
    const reads = h.agentLists()
    await h.fire(AGENTS_REFRESH_MS)
    expect(h.agentLists()).toBe(reads)
    expect(h.timers.some((t) => t.kind === 'after' && t.ms === AGENTS_REFRESH_MS && !t.cancelled)).toBe(false)
  })

  test('an agent the spawn hook reported is not spawned twice, though the list names it while the hook still runs', async () => {
    const h = harness()
    await h.ready()
    const spawn = { tool_use_id: 'tu1', prompt: 'p', description: 'scout', subagentType: 'Explore', background: false }
    await h.hook('agent.spawn', spawn)(h.engine, spawn, async () => {
      // The engine started it: the list names it before the hook has said so.
      h.setAgents([listed('a9', 'running', { type: 'Explore', description: 'scout' })])
      h.timers.find((t) => t.kind === 'every')!.fn()
      await h.settle()
      return { model: 'claude-haiku', agentId: 'a9' }
    })
    await h.settle()
    await h.fire(AGENTS_REFRESH_MS)
    expect(h.ofType('agent')).toEqual([expect.objectContaining({ phase: 'spawn', agentId: 'a9', background: false, model: 'claude-haiku', toolUseId: 'tu1' })])
  })

  test("the list's stop and the engine's SubagentStop say it once; an agent no list names (a workflow's) is not stopped by the refresh", async () => {
    const h = harness()
    await h.ready()
    for (const [agentId, tu] of [
      ['a9', 'tu1'],
      ['wf1', 'tu2'],
    ] as const) {
      const spawn = { tool_use_id: tu, prompt: 'p', description: 'd', subagentType: 'Explore', background: true }
      await h.hook('agent.spawn', spawn)(h.engine, spawn, async () => ({ model: 'm', agentId }))
    }
    h.setAgents([listed('a9', 'running')])
    await h.fire(AGENTS_REFRESH_MS)
    h.setAgents([listed('a9', 'failed')])
    await h.fire(AGENTS_REFRESH_MS)
    await h.hook('classic.SubagentStop', { hook_event_name: 'SubagentStop' })(h.engine, { hook_event_name: 'SubagentStop', agent_id: 'a9', agent_type: 'Explore' }, async () => ({}))
    await h.settle()
    expect(h.ofType('agent').map((e) => [e.phase, e.agentId, e.status])).toEqual([
      ['spawn', 'a9', undefined],
      ['spawn', 'wf1', undefined],
      ['stop', 'a9', 'failed'],
    ])
  })

  test("a stop the list says carries the list's word, so a killed agent reads as killed; one that left the list has none", async () => {
    const h = harness({ messages: [{}], agents: [listed('k1', 'running'), listed('k2', 'running')] })
    await h.ready()
    h.setAgents([listed('k1', 'killed')])
    await h.fire(AGENTS_REFRESH_MS)
    const stops = h.ofType('agent').filter((e) => e.phase === 'stop')
    expect(stops.map((e) => [e.agentId, e.status])).toEqual([
      ['k1', 'killed'],
      ['k2', undefined],
    ])
  })

  test('an agent that starts while none runs is learned at the heartbeat, or at once when its loop starts a turn', async () => {
    const h = harness()
    await h.ready()
    h.setAgents([listed('k1', 'running', { type: 'fork' })])
    h.timers.find((t) => t.kind === 'every')!.fn()
    await h.settle()
    expect(h.ofType('agent').map((e) => [e.phase, e.agentId])).toEqual([['spawn', 'k1']])
    h.setAgents([listed('k1', 'running', { type: 'fork' }), listed('k2', 'running', { type: 'fork' })])
    await h.turn('t-k2', 'k2')
    await h.settle()
    expect(h.ofType('agent').map((e) => [e.phase, e.agentId])).toEqual([
      ['spawn', 'k1'],
      ['spawn', 'k2'],
    ])
  })

  test("after a /clear, the agents of the conversation before it are not seeded into the new session's state", async () => {
    const h = harness({ messages: [{}], agents: [listed('old1', 'completed'), listed('old2', 'running')] })
    await h.ready()
    await h.hook('session.end', {})(h.engine, { reason: 'clear', sessionId: SID }, async () => ({}))
    await h.settle()
    const NEW = '6c000002-0000-4000-8000-00000000006c'
    const NEWSOCK = `/tmp/s/bridge/${NEW}.sock`
    h.setSession(NEW)
    h.timers.filter((t) => t.kind === 'after' && t.ms !== AGENTS_REFRESH_MS && !t.cancelled).at(-1)!.fn()
    await h.settle()
    h.children[1]!.write(hello(NEW, NEWSOCK))
    await h.settle()
    h.timers.find((t) => t.kind === 'every' && !t.cancelled)!.fn()
    await h.settle()
    const toNew = h.posts.filter((p) => p.socketPath === NEWSOCK).flatMap((p) => p.events)
    expect(toNew.find((e) => e.type === 'resync')!.agents).toEqual([])
    expect(toNew.filter((e) => e.type === 'agent')).toEqual([])
  })

  test('a list that cannot be read changes nothing', async () => {
    const h = harness({ messages: [{}] })
    ;(h.engine as unknown as { agent: { list: () => Promise<unknown> } }).agent.list = async () => {
      throw new Error('no list')
    }
    await h.ready()
    expect(h.events()[1]!.agents).toEqual([])
  })

  /** From here, each read of the list waits until the test answers it (or fails it, `null`), in any order. */
  const holdLists = (h: ReturnType<typeof harness>) => {
    const reads: ((agents: Record<string, unknown>[] | null) => void)[] = []
    ;(h.engine as unknown as { agent: { list: () => Promise<unknown> } }).agent.list = () =>
      new Promise((resolve, reject) => reads.push((agents) => (agents === null ? reject(new Error('no list')) : resolve(agents))))
    return reads
  }

  /**
   * A /clear, with `before` answering the reads begun before it (the /clear's
   * own among them); then the new session's child, and a read in the new
   * conversation that lists `then`. What reached the new child.
   */
  const clearWith = async (
    h: ReturnType<typeof harness>,
    reads: ReturnType<typeof holdLists>,
    before: () => Promise<void>,
    then: Record<string, unknown>[],
    after: () => Promise<void> = async () => undefined,
  ) => {
    await h.hook('session.end', {})(h.engine, { reason: 'clear', sessionId: SID }, async () => ({}))
    await h.settle()
    await before()
    const NEW = '6c000002-0000-4000-8000-00000000006c'
    const NEWSOCK = `/tmp/s/bridge/${NEW}.sock`
    h.setSession(NEW)
    h.timers.filter((t) => t.kind === 'after' && t.ms !== AGENTS_REFRESH_MS && !t.cancelled).at(-1)!.fn()
    await h.settle()
    h.children[1]!.write(hello(NEW, NEWSOCK))
    await h.settle()
    h.timers.find((t) => t.kind === 'every' && !t.cancelled)!.fn()
    await h.settle()
    reads.at(-1)!(then)
    await h.settle()
    await after()
    return h.posts.filter((p) => p.socketPath === NEWSOCK).flatMap((p) => p.events)
  }

  test('reads that overlap: an older list answered after a newer one changes nothing, so a running agent is not stopped', async () => {
    const h = harness({ messages: [{}], agents: [listed('a1', 'running')] })
    await h.ready()
    const reads = holdLists(h)
    h.timers.find((t) => t.kind === 'every')!.fn() // the heartbeat's read, begun first
    await h.settle()
    await h.fire(AGENTS_REFRESH_MS) // the timer's, begun after it
    expect(reads.length).toBe(2)
    reads[1]!([listed('a1', 'running')])
    await h.settle()
    reads[0]!([]) // older, and answered last: a1 gone from it
    await h.settle()
    expect(h.ofType('agent')).toEqual([])
    const later = reads.length
    await h.fire(AGENTS_REFRESH_MS)
    reads[later]!([listed('a1', 'completed')])
    await h.settle()
    expect(h.ofType('agent').map((e) => [e.phase, e.agentId])).toEqual([['stop', 'a1']])
  })

  test("a read begun before a /clear and answered after it does not bring the old conversation's agents into the new one", async () => {
    const h = harness({ messages: [{}] })
    await h.ready()
    const reads = holdLists(h)
    h.timers.find((t) => t.kind === 'every')!.fn() // a read in flight, before the /clear
    await h.settle()
    const toNew = await clearWith(
      h,
      reads,
      async () => {
        expect(reads.length).toBe(2) // and the one the /clear makes, which fails here, and fails again
        reads[0]!([listed('old9', 'running')]) // an agent of the old conversation nobody knew yet
        reads[1]!(null)
        await h.settle()
        reads[2]!(null)
        await h.settle()
      },
      // The engine's list goes on naming it: a read in the new conversation still does not take it.
      [listed('old9', 'running'), listed('new1', 'running', { type: 'fork' })],
    )
    expect(toNew.find((e) => e.type === 'resync')!.agents).toEqual([])
    expect(toNew.filter((e) => e.type === 'agent').map((e) => [e.phase, e.agentId])).toEqual([['spawn', 'new1']])
  })

  test("at a /clear the list is read once more: an old agent nobody knew is not the new conversation's either", async () => {
    const h = harness({ messages: [{}] })
    await h.ready()
    const reads = holdLists(h)
    const toNew = await clearWith(
      h,
      reads,
      async () => {
        expect(reads.length).toBe(1)
        reads[0]!([listed('old8', 'running')])
        await h.settle()
      },
      [listed('old8', 'running'), listed('new2', 'running', { type: 'fork' })],
    )
    expect(toNew.filter((e) => e.type === 'agent').map((e) => [e.phase, e.agentId])).toEqual([['spawn', 'new2']])
  })

  test('a read outstanding at a /clear and answered last, after a new read: the new read waits for it, so it seeds nothing it names', async () => {
    const h = harness({ messages: [{}] })
    await h.ready()
    const reads = holdLists(h)
    h.timers.find((t) => t.kind === 'every')!.fn() // outstanding at the /clear
    await h.settle()
    const toNew = await clearWith(
      h,
      reads,
      async () => {
        // The /clear's own read fails, and so does its retry.
        reads[1]!(null)
        await h.settle()
        reads[2]!(null)
        await h.settle()
      },
      [listed('old9', 'running'), listed('new1', 'running', { type: 'fork' })],
      async () => {
        expect(h.posts.flatMap((p) => p.events).filter((e) => e.type === 'agent')).toEqual([]) // still waiting
        reads[0]!([listed('old9', 'running')]) // the old conversation's answer, last of all
        await h.settle()
      },
    )
    expect(toNew.find((e) => e.type === 'resync')!.agents).toEqual([])
    expect(toNew.filter((e) => e.type === 'agent').map((e) => [e.phase, e.agentId])).toEqual([['spawn', 'new1']])
  })

  test("a /clear's own read that fails once is tried again", async () => {
    const h = harness({ messages: [{}] })
    await h.ready()
    const reads = holdLists(h)
    const toNew = await clearWith(
      h,
      reads,
      async () => {
        reads[0]!(null)
        await h.settle()
        expect(reads.length).toBe(2)
        reads[1]!([listed('old7', 'running')])
        await h.settle()
      },
      [listed('old7', 'running'), listed('new3', 'running', { type: 'fork' })],
    )
    expect(toNew.filter((e) => e.type === 'agent').map((e) => [e.phase, e.agentId])).toEqual([['spawn', 'new3']])
  })

  /**
   * A /clear whose own read fails, and whose retry is answered (`[old7,
   * fork1]`) only after the new conversation has started its fork `fork1`:
   * `race` orders the fork's first turn and that answer. What reached the new
   * child.
   */
  const retryRace = async (race: (h: ReturnType<typeof harness>, reads: ReturnType<typeof holdLists>, retry: () => Promise<void>) => Promise<void>) => {
    const h = harness({ messages: [{}] })
    await h.ready()
    const reads = holdLists(h)
    const both = [listed('old7', 'running'), listed('fork1', 'running', { type: 'fork' })]
    const retry = async () => {
      reads[1]!(both)
      await h.settle()
    }
    const toNew = await clearWith(
      h,
      reads,
      async () => {
        reads[0]!(null) // the /clear's own read fails; its retry (reads[1]) is not answered yet
        await h.settle()
        expect(reads.length).toBe(2)
      },
      both, // the new conversation's heartbeat read, waiting on the retry
      async () => {
        await race(h, reads, retry)
        // Every read since is answered with the list as it stands.
        for (let i = 3; i < reads.length; i++) {
          reads[i]!(both)
          await h.settle()
        }
      },
    )
    return toNew.filter((e) => e.type === 'agent').map((e) => [e.phase, e.agentId])
  }

  test("a /clear's retry answered after the new conversation's fork started its turn does not hide the fork", async () => {
    const agents = await retryRace(async (h, _reads, retry) => {
      await h.turn('t-f', 'fork1')
      await h.settle()
      await retry()
    })
    expect(agents).toEqual([['spawn', 'fork1']])
  })

  test("a /clear's retry that names the new conversation's fork before its turn starts sets it aside only until that turn", async () => {
    const agents = await retryRace(async (h, _reads, retry) => {
      await retry()
      await h.turn('t-f', 'fork1')
      await h.settle()
    })
    expect(agents).toEqual([['spawn', 'fork1']])
  })

  test("a /clear's retry answered while the new conversation's spawn hook runs: the agent it spawns is that hook's, and the list may end it", async () => {
    const h = harness({ messages: [{}] })
    await h.ready()
    const reads = holdLists(h)
    const toNew = await clearWith(
      h,
      reads,
      async () => {
        reads[0]!(null)
        await h.settle()
      },
      [],
      async () => {
        const spawn = { tool_use_id: 'tu9', prompt: 'p', description: 'scout', subagentType: 'Explore', background: true }
        await h.hook('agent.spawn', spawn)(h.engine, spawn, async () => {
          reads[1]!([listed('old7', 'running'), listed('s9', 'running', { type: 'Explore' })])
          await h.settle()
          return { model: 'claude-haiku', agentId: 's9' }
        })
        await h.settle()
        await h.fire(AGENTS_REFRESH_MS)
        reads.at(-1)!([listed('old7', 'running'), listed('s9', 'completed', { type: 'Explore' })])
        await h.settle()
      },
    )
    expect(toNew.filter((e) => e.type === 'agent').map((e) => [e.phase, e.agentId])).toEqual([
      ['spawn', 's9'],
      ['stop', 's9'],
    ])
  })
})

describe('streaming per content block', () => {
  test("each response row names its block by the row's type and the order of the step's block starts, not its own position; the resync carries a named block with its row's uuid until the step ends", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const chunks = [
      { kind: 'thinking', index: 0, text: 'hm' },
      { kind: 'text', index: 1, text: 'Hi' },
      { kind: 'tool', index: 2, id: 'toolu_9', name: 'Bash' },
      { kind: 'input', index: 2, json: '{"c' },
    ]
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, chunks, async () => {
      await h.settle()
      await h.responseRow({ type: 'thinking', thinking: 'hm', signature: 's' }, { uuid: 'r-think' })
      const named = h.ofType('block-row')[0]!
      // A new child mid-step gets every block of the open request, the named one
      // still carrying its text, marked with the row that named it and when.
      h.children[0]!.write(hello())
      await h.settle()
      const resync = h.ofType('resync').at(-1)!
      // It declares that it keeps named blocks, so the child's snapshot may say so.
      expect(resync).toMatchObject({ type: 'resync', namedBlocks: true })
      expect(resync.streaming).toEqual([
        {
          turnId: 't1',
          agentId: null,
          step: 0,
          model: 'm',
          upTo: 3,
          blocks: [
            { index: 0, kind: 'thinking', text: 'hm', upTo: 0, uuid: 'r-think', namedAt: named.t },
            { index: 1, kind: 'text', text: 'Hi', upTo: 1 },
            { index: 2, kind: 'tool', text: '{"c', upTo: 3, id: 'toolu_9', name: 'Bash' },
          ],
          // The blocks a row settled, so a child that takes this over ignores their late chunks.
          settled: [0],
        },
      ])
      // The tool's row before the text's: the tool by its call id, the text by kind.
      await h.responseRow({ type: 'tool_use', id: 'toolu_9', name: 'Bash', input: {} }, { uuid: 'r-tool' })
      await h.responseRow({ type: 'text', text: 'Hi' }, { uuid: 'r-text' })
    })
    expect(h.ofType('block-row')).toEqual([
      expect.objectContaining({ uuid: 'r-think', turnId: 't1', agentId: null, step: 0, index: 0 }),
      expect.objectContaining({ uuid: 'r-tool', turnId: 't1', agentId: null, step: 0, index: 2 }),
      expect.objectContaining({ uuid: 'r-text', turnId: 't1', agentId: null, step: 0, index: 1 }),
    ])
    // Its step over, the request and its named blocks are in no later resync.
    h.children[0]!.write(hello())
    await h.settle()
    expect(h.ofType('resync').at(-1)!.streaming).toEqual([])
  })

  test("a subagent's rows are matched in its own loop", async () => {
    const h = harness()
    await h.ready()
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: 'main' }], async () => {
      await h.step({ turnId: 'ts', index: 3, model: 'm', messageCount: 1, agentId: 'a7' }, [{ kind: 'text', index: 0, text: 'sub' }], async () => {
        await h.responseRow({ type: 'text', text: 'sub' }, { uuid: 'r-sub', agentId: 'a7' })
      })
    })
    expect(h.ofType('block-row')).toEqual([expect.objectContaining({ uuid: 'r-sub', turnId: 'ts', agentId: 'a7', step: 3, index: 0 })])
  })

  test('a row whose block never streamed names none', async () => {
    const h = harness()
    await h.ready()
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: 'a' }], async () => {
      await h.responseRow({ type: 'server_tool_use', id: 'srv_1', name: 'web_search' })
      await h.responseRow({ type: 'text', text: 'a' }, { uuid: 'r-1' })
      await h.responseRow({ type: 'text', text: 'b' }, { uuid: 'r-2' })
    })
    expect(h.ofType('block-row').map((e) => e.uuid)).toEqual(['r-1'])
  })
})

describe("a post fits the engine's limit", () => {
  /** Letters a..z in turn, `size` of each: a tail of them shows where it was cut. */
  const pieces = (n: number, size: number) => Array.from({ length: n }, (_, i) => String.fromCharCode(97 + (i % 26)).repeat(size))
  type Shown = { agentId: string | null; blocks: Record<string, unknown>[] }

  test('a tool input streaming 5,000,000 characters, then a new child: every post fits; the resync, alone in its post, carries the last BLOCK_TAIL characters marked truncated; no gap, no second resync', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const json = pieces(5_000, 1_000)
    const whole = json.join('')
    const chunks = [{ kind: 'tool', index: 0, id: 'toolu_big', name: 'Write' }, ...json.map((j) => ({ kind: 'input', index: 0, json: j }))]
    let resynced = 0
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, chunks, async () => {
      await h.settle()
      // The child is killed mid-stream; its successor says hello.
      const timers = h.timers.length
      h.children[0]!.end()
      await h.settle()
      h.timers[timers]!.fn()
      await h.settle()
      const before = h.posts.length
      h.children[1]!.write(hello())
      await h.settle()
      const resyncs = h.posts.slice(before).filter((p) => p.events.some((e) => e.type === 'resync'))
      resynced = resyncs.length
      expect(resyncs.map((p) => p.events.length)).toEqual([1])
      const streaming = resyncs[0]!.events[0]!.streaming as Shown[]
      expect(streaming.map((m) => m.blocks.length)).toEqual([1])
      const block = streaming[0]!.blocks[0]!
      const { text: _text, ...rest } = block
      expect(rest).toEqual({ index: 0, kind: 'tool', id: 'toolu_big', name: 'Write', upTo: 5_000, truncated: true })
      // Compared, not diffed: a failure's report would carry the strings whole.
      expect((block.text as string).length).toBe(BLOCK_TAIL)
      expect(block.text === whole.slice(-BLOCK_TAIL)).toBe(true)
    })
    expect(resynced).toBe(1)
    expect(h.posts.filter((p) => p.size > ENGINE_BODY_MAX).map((p) => p.size)).toEqual([])
    expect(h.ofType('gap')).toEqual([])
    // The ready's resync and the successor's, no other.
    expect(h.ofType('resync').length).toBe(2)
    // Chunk events stay whole: a subscriber that streamed from the start holds every character.
    const streamed = h
      .ofType('chunk')
      .map((e) => (e.chunk as { json?: string }).json ?? '')
      .join('')
    expect(streamed === whole).toBe(true)
  })

  test('a resync past RESYNC_MAX drops streaming messages oldest first, and says so', async () => {
    const h = harness()
    await h.ready()
    // Three loops streaming at once, each 25 blocks cut to their tail: about 1.6 M characters a message.
    const blocks = (letter: string) => Array.from({ length: 25 }, (_, i) => ({ kind: 'text', index: i, text: letter.repeat(70_000) }))
    let resync: Record<string, unknown> | undefined
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, blocks('a'), async () => {
      await h.step({ turnId: 'ts', index: 0, model: 'm', messageCount: 1, agentId: 'a7' }, blocks('b'), async () => {
        await h.step({ turnId: 'tu', index: 0, model: 'm', messageCount: 1, agentId: 'a8' }, blocks('c'), async () => {
          await h.settle()
          h.children[0]!.write(hello())
          await h.settle()
          resync = h.ofType('resync').at(-1)
        })
      })
    })
    expect(resync?.truncated).toBe(true)
    const streaming = resync!.streaming as Shown[]
    expect(streaming.map((m) => m.agentId)).toEqual(['a7', 'a8'])
    expect(streaming.flatMap((m) => m.blocks).map((b) => [b.truncated, (b.text as string).length])).toEqual(Array(50).fill([true, BLOCK_TAIL]))
    expect(JSON.stringify(resync).length).toBeLessThanOrEqual(RESYNC_MAX)
    expect(h.posts.filter((p) => p.size > ENGINE_BODY_MAX).map((p) => p.size)).toEqual([])
    expect(h.ofType('gap')).toEqual([])
  })

  test('a block of exactly BLOCK_TAIL UTF-16 units is whole; one unit more is cut to its last BLOCK_TAIL', async () => {
    const h = harness()
    await h.ready()
    let resync: Record<string, unknown> | undefined
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: 'x'.repeat(BLOCK_TAIL) }, { kind: 'text', index: 1, text: `y${'x'.repeat(BLOCK_TAIL)}` }], async () => {
      h.children[0]!.write(hello())
      await h.settle()
      resync = h.ofType('resync').at(-1)
    })
    const [exact, over] = (resync!.streaming as Shown[])[0]!.blocks
    expect([exact!.truncated, (exact!.text as string).length]).toEqual([undefined, BLOCK_TAIL])
    expect([over!.truncated, (over!.text as string).length, (over!.text as string).startsWith('y')]).toEqual([true, BLOCK_TAIL, false])
  })

  test("a cut that would split a surrogate pair drops the pair's lone half: the tail is BLOCK_TAIL - 1 units and starts on a whole character", async () => {
    const h = harness()
    await h.ready()
    // One unit of 'x', then astral characters: the last BLOCK_TAIL units begin on a low surrogate.
    const text = `x${'😀'.repeat(BLOCK_TAIL / 2)}z`
    let resync: Record<string, unknown> | undefined
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text }], async () => {
      h.children[0]!.write(hello())
      await h.settle()
      resync = h.ofType('resync').at(-1)
    })
    const block = (resync!.streaming as Shown[])[0]!.blocks[0]!
    const tail = block.text as string
    expect(tail.length).toBe(BLOCK_TAIL - 1)
    expect(tail.charCodeAt(0)).toBe(0xd83d)
    expect(tail === text.slice(-(BLOCK_TAIL - 1))).toBe(true)
  })

  test('the bound counts UTF-16 units, as the engine measures a body: astral text is cut at half as many characters (the child counts code points, bridge_order pins it)', async () => {
    const h = harness()
    await h.ready()
    const text = '😀'.repeat(40_000)
    let resync: Record<string, unknown> | undefined
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text }], async () => {
      h.children[0]!.write(hello())
      await h.settle()
      resync = h.ofType('resync').at(-1)
    })
    const block = (resync!.streaming as Shown[])[0]!.blocks[0]!
    expect([block.truncated, (block.text as string).length, [...(block.text as string)].length]).toEqual([true, BLOCK_TAIL, BLOCK_TAIL / 2])
  })

  test('a resync under RESYNC_MAX is whole and says nothing of truncation', async () => {
    const h = harness()
    await h.ready()
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: 'short' }], async () => {
      h.children[0]!.write(hello())
      await h.settle()
    })
    const resync = h.ofType('resync').at(-1)!
    expect('truncated' in resync).toBe(false)
    expect((resync.streaming as Shown[])[0]!.blocks).toEqual([{ index: 0, kind: 'text', text: 'short', upTo: 0 }])
  })

  test("a resync whose pending requests alone pass RESYNC_MAX shortens the permissions' inputs, largest first, each marked truncated: every request keeps its id and tool, and the post fits", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    // 65 Write permissions pending, each input at the per-string cap.
    const content = 'w'.repeat(TEXT_CAP)
    for (let i = 0; i < 65; i++) {
      const input = { file_path: `/w/f${i}`, content }
      await h.called(`toolu_w${i}`, 'Write', input)
      void h.permission('Write', input)
      await h.settle()
    }
    expect(h.ofType('raised').length).toBe(65)
    h.children[0]!.write(hello())
    await h.settle()
    const resync = h.ofType('resync').at(-1)!
    expect(resync.truncated).toBe(true)
    expect(JSON.stringify(resync).length).toBeLessThanOrEqual(RESYNC_MAX)
    const pending = resync.pending as { request: string; tool: string; input: { file_path: string; content: string }; truncated?: boolean }[]
    expect(pending.map((p) => [p.request, p.tool, p.input.file_path])).toEqual(Array.from({ length: 65 }, (_, i) => [`toolu_w${i}`, 'Write', `/w/f${i}`]))
    const shortened = pending.filter((p) => p.input.content.length < TEXT_CAP)
    expect(shortened.length).toBeGreaterThan(0)
    expect(shortened.length).toBeLessThan(65)
    expect(shortened.every((p) => p.truncated === true && p.input.content.length === RESYNC_INPUT_CAP)).toBe(true)
    expect(h.posts.filter((p) => p.size > ENGINE_BODY_MAX).map((p) => p.size)).toEqual([])
    expect(h.ofType('gap')).toEqual([])
  })

  test('a shortened input never ends inside a surrogate pair, in a resync as in a raise past TEXT_CAP: each string stays well-formed, so it has a canonical form to seal', async () => {
    // A lone surrogate: a high one with no low after it, or a low one with no high before it.
    const lone = /[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/
    const h = harness()
    await h.ready()
    await h.turn('t1')
    // 65 Write permissions, each a well-formed 65,535-unit string: inside TEXT_CAP, so raised whole.
    const content = 'x' + '😀'.repeat((TEXT_CAP - 2) / 2)
    for (let i = 0; i < 65; i++) {
      const input = { file_path: `/w/f${i}`, content }
      await h.called(`toolu_w${i}`, 'Write', input)
      void h.permission('Write', input)
      await h.settle()
    }
    // And one past TEXT_CAP, cut as it is raised: its 65,536th unit is a high surrogate.
    const long = { file_path: '/w/long', content: 'x' + '😀'.repeat(TEXT_CAP / 2) }
    await h.called('toolu_long', 'Write', long)
    void h.permission('Write', long)
    await h.settle()
    const raisedLong = h.ofType('raised').find((e) => e.request === 'toolu_long')!
    const cut = (raisedLong.input as { content: string }).content
    expect([raisedLong.truncated, cut.length, lone.test(cut)]).toEqual([true, TEXT_CAP - 1, false])
    h.children[0]!.write(hello())
    await h.settle()
    const resync = h.ofType('resync').at(-1)!
    expect(resync.truncated).toBe(true)
    const pending = resync.pending as { request: string; input: { content: string }; truncated?: boolean }[]
    const shortened = pending.filter((p) => p.input.content.length < TEXT_CAP - 1)
    expect(shortened.length).toBeGreaterThan(0)
    expect(shortened.map((p) => [p.truncated, p.input.content.length, lone.test(p.input.content)])).toEqual(
      shortened.map(() => [true, RESYNC_INPUT_CAP - 1, false]),
    )
  })

  test("a question's input is kept whole when a resync is shortened: its answers are matched against it", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const content = 'w'.repeat(TEXT_CAP)
    for (let i = 0; i < 64; i++) {
      const input = { file_path: `/w/f${i}`, content }
      await h.called(`toolu_w${i}`, 'Write', input)
      void h.permission('Write', input)
      await h.settle()
    }
    const question = 'q'.repeat(TEXT_CAP)
    const ask = { questions: [{ question, header: 'H', options: [{ label: 'a' }, { label: 'b' }], multiSelect: false }] }
    await h.called('toolu_q', 'AskUserQuestion', ask)
    void h.permission('AskUserQuestion', ask)
    await h.settle()
    h.children[0]!.write(hello())
    await h.settle()
    const resync = h.ofType('resync').at(-1)!
    expect(JSON.stringify(resync).length).toBeLessThanOrEqual(RESYNC_MAX)
    const asked = (resync.pending as { request: string; input: typeof ask; truncated?: boolean }[]).find((p) => p.request === 'toolu_q')!
    expect(asked.input.questions[0]!.question === question).toBe(true)
    expect(asked.truncated).toBeUndefined()
  })

  test('a resync whose whole questions alone pass RESYNC_MAX sends them ahead whole, each as its own raised, and names them: every post fits, every question reaches the new child once, no gap, no second resync', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    // 65 questions pending, each near TEXT_CAP: about 4.3 M characters of inputs that cannot be shortened.
    const asks = Array.from({ length: 65 }, (_, i) => ({
      questions: [{ question: `q${i} ${'q'.repeat(TEXT_CAP - 8)}`, header: 'H', options: [{ label: 'a' }, { label: 'b' }], multiSelect: false }],
    }))
    for (let i = 0; i < asks.length; i++) {
      await h.called(`toolu_q${i}`, 'AskUserQuestion', asks[i]!)
      void h.permission('AskUserQuestion', asks[i]!)
      await h.settle()
    }
    expect(h.ofType('raised').length).toBe(65)
    // A new child says hello: its start, then the resync.
    const before = h.posts.length
    h.children[0]!.write(hello())
    await h.settle()
    const posts = h.posts.slice(before)
    expect(h.posts.filter((p) => p.size > ENGINE_BODY_MAX).map((p) => p.size)).toEqual([])
    expect(h.ofType('gap')).toEqual([])
    const at = posts.findIndex((p) => p.events.some((e) => e.type === 'resync'))
    expect(posts.filter((p) => p.events.some((e) => e.type === 'resync')).map((p) => p.events.length)).toEqual([1])
    expect(at).toBe(posts.length - 1)
    const resync = posts[at]!.events[0]!
    expect(JSON.stringify(resync).length).toBeLessThanOrEqual(RESYNC_MAX)
    expect(resync.truncated).toBe(true)
    // Ahead of it, after the start: the questions it does not carry, each whole, in the order raised.
    const ahead = posts.slice(0, at).flatMap((p) => p.events).filter((e) => e.type === 'raised')
    expect(ahead.length).toBeGreaterThan(0)
    expect(resync.pendingAhead).toEqual(ahead.map((e) => e.request))
    const carried = resync.pending as { request: string; input: unknown; truncated?: boolean }[]
    const ids = [...carried.map((p) => p.request), ...ahead.map((e) => e.request as string)].sort()
    expect(ids).toEqual(asks.map((_, i) => `toolu_q${i}`).sort())
    // Compared, not diffed: a failure's report would carry the strings whole.
    const whole = (request: unknown, input: unknown) => JSON.stringify(input) === JSON.stringify(asks[Number(String(request).slice('toolu_q'.length))])
    expect([...carried.map((p) => whole(p.request, p.input)), ...ahead.map((e) => whole(e.request, e.input))].every(Boolean)).toBe(true)
    expect([...carried, ...ahead].some((p) => p.truncated === true)).toBe(false)
    // The ready's resync and the new child's, no other: nothing was refused and sent again.
    expect(h.ofType('resync').length).toBe(2)
  })

  test('a resync that fits sends nothing ahead and names nothing', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const ask = { questions: [{ question: 'Which?', header: 'H', options: [{ label: 'a' }, { label: 'b' }], multiSelect: false }] }
    await h.called('toolu_q', 'AskUserQuestion', ask)
    void h.permission('AskUserQuestion', ask)
    await h.settle()
    const before = h.posts.length
    h.children[0]!.write(hello())
    await h.settle()
    const events = h.posts.slice(before).flatMap((p) => p.events)
    expect(events.map((e) => e.type)).toEqual(['session', 'resync'])
    expect('pendingAhead' in events[1]!).toBe(false)
  })

  test('what queued while a post was in flight goes in posts that each fit, in order, nothing lost', async () => {
    const h = harness({ hold: true })
    const releaseAll = async () => {
      for (let i = 0; i < h.posts.length; i++) {
        h.posts[i]!.release()
        await h.settle()
      }
    }
    await h.ready()
    await releaseAll()
    const held = h.posts.length
    // A post in flight; behind it, 6 M characters of chunks.
    await h.hook('turn.start', { turnId: 't1' })(h.engine, { turnId: 't1', text: '' }, async () => ({ turnId: 't1' }))
    await h.settle()
    const text = pieces(100, 60_000)
    const e = { turnId: 't1', index: 0, model: 'm', messageCount: 1 }
    const gen = h.hook('turn.step', e)(h.engine, e, () => {
      const g = (async function* () {
        for (const t of text) {
          yield { kind: 'text', index: 0, text: t }
        }
        return { turnId: 't1', index: 0, answer: '', toolUses: [], stopReason: 'end_turn', usage: null }
      })() as AsyncGenerator<unknown, unknown> & { result: Promise<unknown> }
      g.result = Promise.resolve({ turnId: 't1', index: 0, stopReason: 'end_turn', usage: null })
      return g
    }) as AsyncGenerator<unknown, unknown>
    for (let r = await gen.next(); !r.done; r = await gen.next()) {
      // the stream passes on
    }
    await h.settle()
    await releaseAll()
    expect(h.posts.filter((p) => p.size > ENGINE_BODY_MAX).map((p) => p.size)).toEqual([])
    expect(h.posts.length).toBeGreaterThan(held + 2)
    expect(h.ofType('gap')).toEqual([])
    expect(h.ofType('chunk').map((c) => c.chunkIndex)).toEqual(text.map((_, i) => i))
  })
})

describe('requests from outside: a permission prompt', () => {
  const INPUT = { command: 'rm -rf /tmp/x', description: 'clean' }
  const REFUSED = "The user doesn't want to proceed with this tool use. The tool use was rejected."
  /** A main turn running, a call the engine put to the dialog, and its PermissionRequest raised: the hook polling. */
  const raised = async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.called('toolu_1', 'Bash', INPUT)
    const answer = h.permission('Bash', INPUT)
    const poll = await h.nextPoll()
    return { h, answer, poll }
  }
  /** A raised request whose poll handed out `decision` from `by`; the hook's answer awaited. */
  const handedOut = async (decision: Record<string, unknown>, by = 'cli') => {
    const { h, answer, poll } = await raised()
    poll.respond(200, { decision, by })
    await answer
    return h
  }

  test('raised under the tool-use id the check named, before any answer; the hook long-polls the child under the fetch bound', async () => {
    const { h, poll } = await raised()
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_1', tool: 'Bash', input: INPUT, agentId: null })])
    expect(h.ofType('raised')[0]).not.toHaveProperty('deadline')
    expect(pollOf(poll.url)).toBe('http://bridge/requests/toolu_1/wait?ms=20000')
    expect(poll.socketPath).toBe(SOCK)
  })

  test('each raise is an appearance of its own, the same across a resync; the poll and an answer relayed for it are held to it', async () => {
    const { h } = await raised()
    await h.called('toolu_1', 'Bash', INPUT)
    void h.permission('Bash', INPUT)
    const poll = await h.nextPoll()
    const [first, second] = h.ofType('raised').map((e) => String(e.appearance))
    expect(first).toMatch(/^[A-Za-z0-9_-]{22}$/)
    expect(second).toMatch(/^[A-Za-z0-9_-]{22}$/)
    expect(second).not.toBe(first)
    expect(poll.url).toContain(`&appearance=${second}`)
    expect((resyncEvents().at(-1)!.pending as Record<string, unknown>[])[0]).toMatchObject({ request: 'toolu_1', appearance: second })
    onAskNote({ kind: 'open', id: 'toolu_ask', questions: [{ question: 'Which?', header: 'W', multiSelect: false, options: [] }] })
    for (const body of [{ op: 'answer', answers: { 'Which?': 'A' } }, { op: 'dismiss' }]) {
      expect(await h.command({ ...body, request: 'toolu_ask', by: 'm-1', appearance: first })).toMatchObject({ ok: false, code: 'appearance' })
    }
  })

  test('a held poll that ran out is renewed', async () => {
    const { h, poll } = await raised()
    poll.respond(204)
    expect((await h.nextPoll()).url).toBe(poll.url)
  })

  test("a decision handed out is the hook's answer; the engine's record that a hook decided this call settles it as the decider's, at once", async () => {
    const { h, answer, poll } = await raised()
    poll.respond(200, { decision: { behavior: 'allow' }, by: 'cli' })
    expect(await answer).toEqual({ decision: { behavior: 'allow' } })
    expect(h.ofType('settled')).toEqual([])
    await h.recorded('toolu_1', 'hook')
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', winner: 'other', outcome: 'allow', by: 'cli' })])
    // Once: the call's result, its end, and the turn's end settle nothing more.
    await h.resultRow('toolu_1', 'done')
    await h.fire(RECORD_WAIT_MS)
    await h.complete('t1')
    expect(h.ofType('settled').length).toBe(1)
  })

  test("a deny from the web carries its message, and the member's id as who answered", async () => {
    const { h, answer, poll } = await raised()
    poll.respond(200, { decision: { behavior: 'deny', message: 'not there' }, by: 'm-1' })
    expect(await answer).toEqual({ decision: { behavior: 'deny', message: 'not there' } })
    await h.recorded('toolu_1', 'hook', 'reject')
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', winner: 'web', outcome: 'deny', by: 'm-1', appearance: h.ofType('raised')[0]!.appearance })])
  })

  test("a deny without a message reads as the human's", async () => {
    const { answer, poll } = await raised()
    poll.respond(200, { decision: { behavior: 'deny' }, by: 'cli' })
    expect(await answer).toEqual({ decision: { behavior: 'deny', message: 'The human denied this request.' } })
  })

  test("an allow hands no input back, however long the call (the raise carried it cut): the engine runs its own", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const WRITE = { file_path: '/w/big.txt', content: 'x'.repeat(TEXT_CAP + 10) }
    await h.called('toolu_w', 'Write', WRITE)
    const answer = h.permission('Write', WRITE)
    const poll = await h.nextPoll()
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_w', tool: 'Write', truncated: true })])
    poll.respond(200, { decision: { behavior: 'allow' }, by: 'm-1' })
    expect(await answer).toEqual({ decision: { behavior: 'allow' } })
  })

  test("the person at the dialog deciding: the terminal's, with what they chose, even with a decision handed out (it lost the race)", async () => {
    const h = await handedOut({ behavior: 'allow' })
    await h.recorded('toolu_1', 'user_temporary')
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', winner: 'terminal', outcome: 'allow', by: 'terminal' })])
    const second = await handedOut({ behavior: 'deny' })
    await second.recorded('toolu_1', 'user_permanent')
    expect(second.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', winner: 'terminal', outcome: 'allow', by: 'terminal' })])
  })

  test("the terminal answering first ends the poll with no answer; its refusal is the terminal's deny", async () => {
    const { h, answer, poll } = await raised()
    poll.respond(410, { reason: 'terminal' })
    expect(await answer).toEqual({})
    expect(h.ofType('settled')).toEqual([])
    await h.recorded('toolu_1', 'user_reject', 'reject')
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', winner: 'terminal', outcome: 'deny', by: 'terminal' })])
  })

  test('a turn the person interrupted at the dialog (user_abort): withdrawn', async () => {
    const { h, poll } = await raised()
    await h.recorded('toolu_1', 'user_abort', 'reject')
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', winner: 'other', outcome: 'withdrawn', by: 'bridge' })])
    poll.respond(410, { reason: 'settled' })
  })

  test("a hook's decision with none of the bridge's handed out (another plugin's hook decided): withdrawn, and said so in the debug log", async () => {
    const { h, poll } = await raised()
    await h.recorded('toolu_1', 'hook')
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', outcome: 'withdrawn', by: 'bridge' })])
    expect(h.logs.join('\n')).toContain('toolu_1')
    poll.respond(410, { reason: 'settled' })
  })

  test("a hook's decision other than the one handed out: withdrawn, not credited to the decider", async () => {
    const h = await handedOut({ behavior: 'allow' })
    await h.recorded('toolu_1', 'hook', 'reject')
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', outcome: 'withdrawn', by: 'bridge' })])
  })

  test("records of other calls (rules, mode) settle nothing", async () => {
    const { h, poll } = await raised()
    await h.recorded('toolu_other', 'config')
    await h.recorded('toolu_other', 'hook')
    expect(h.ofType('settled')).toEqual([])
    poll.respond(410, { reason: 'settled' })
  })

  test('no record by the call\'s result: the transcript\'s mark of a hook\'s decision for this call says the decider\'s', async () => {
    const h = await handedOut({ behavior: 'allow' })
    h.files['/t'] = [
      JSON.stringify({ type: 'attachment', uuid: 'm1', attachment: { type: 'hook_permission_decision', decision: 'allow', toolUseID: 'toolu_1', hookEvent: 'PermissionRequest' } }),
      JSON.stringify({ type: 'user', uuid: 'r1', message: { content: [{ type: 'tool_result', tool_use_id: 'toolu_1', content: 'done' }] } }),
      '',
    ].join('\n')
    await h.resultRow('toolu_1', 'done', false, undefined, 'r1')
    expect(h.ofType('settled')).toEqual([])
    await h.fire(RECORD_WAIT_MS)
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', winner: 'other', outcome: 'allow', by: 'cli' })])
  })

  test("no record, and no mark for this call beside its result: the terminal's, with what the result shows; another call's mark does not count", async () => {
    const h = await handedOut({ behavior: 'allow' })
    h.files['/t'] = [
      JSON.stringify({ type: 'attachment', uuid: 'm0', attachment: { type: 'hook_permission_decision', decision: 'allow', toolUseID: 'toolu_0', hookEvent: 'PermissionRequest' } }),
      JSON.stringify({ type: 'user', uuid: 'r1', message: { content: [{ type: 'tool_result', tool_use_id: 'toolu_1', content: REFUSED, is_error: true }] } }),
    ].join('\n')
    await h.resultRow('toolu_1', REFUSED, true, undefined, 'r1')
    await h.fire(RECORD_WAIT_MS)
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', winner: 'terminal', outcome: 'deny', by: 'terminal' })])
  })

  test('no record, and the result not yet in the transcript: read again until it is; never found, withdrawn', async () => {
    const h = await handedOut({ behavior: 'allow' })
    h.files['/t'] = ''
    await h.resultRow('toolu_1', 'done', false, undefined, 'r1')
    await h.fire(RECORD_WAIT_MS)
    expect(h.ofType('settled')).toEqual([])
    h.files['/t'] = JSON.stringify({ type: 'user', uuid: 'r1', message: { content: [] } })
    await h.fire(TRANSCRIPT_RETRY_MS)
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', by: 'terminal', outcome: 'allow' })])
    const lost = await handedOut({ behavior: 'allow' })
    lost.files['/t'] = ''
    await lost.resultRow('toolu_1', 'done', false, undefined, 'r9')
    await lost.fire(RECORD_WAIT_MS)
    for (let i = 0; i < 10; i++) {
      await lost.fire(TRANSCRIPT_RETRY_MS)
    }
    expect(lost.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', outcome: 'withdrawn', by: 'bridge' })])
  })

  test('the settings hooks beneath deciding: nothing is raised, their answer stands', async () => {
    const h = harness()
    await h.ready()
    await h.called('toolu_1', 'Bash', INPUT)
    expect(await h.permission('Bash', INPUT, undefined, { decision: { behavior: 'deny', message: 'policy' } })).toEqual({ decision: { behavior: 'deny', message: 'policy' } })
    expect(h.ofType('raised')).toEqual([])
    expect(h.polls).toEqual([])
  })

  test('two identical calls, the first decided beneath: the second is raised under its own id, and answered from outside', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.called('toolu_1', 'Bash', INPUT)
    await h.permission('Bash', INPUT, undefined, { decision: { behavior: 'allow' } })
    await h.called('toolu_2', 'Bash', INPUT)
    const answer = h.permission('Bash', INPUT)
    const poll = await h.nextPoll()
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_2' })])
    expect(pollOf(poll.url)).toBe('http://bridge/requests/toolu_2/wait?ms=20000')
    poll.respond(200, { decision: { behavior: 'allow' }, by: 'cli' })
    await answer
    await h.recorded('toolu_2', 'hook')
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_2', by: 'cli' })])
  })

  test('a call the engine decided with no dialog (its mode) leaves no check for a later identical call to take', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.called('toolu_1', 'Bash', INPUT)
    await h.recorded('toolu_1', 'config')
    await h.called('toolu_2', 'Bash', INPUT)
    void h.permission('Bash', INPUT)
    ;(await h.nextPoll()).respond(410, { reason: 'settled' })
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_2' })])
  })

  test('answered at the dialog while the settings hooks beneath still ran: nothing is raised', async () => {
    const h = harness()
    await h.ready()
    await h.called('toolu_1', 'Bash', INPUT)
    let beneath: (v: Record<string, unknown>) => void = () => undefined
    const answer = h.hook('classic.PermissionRequest', { hook_event_name: 'PermissionRequest' })(
      h.engine,
      { hook_event_name: 'PermissionRequest', tool_name: 'Bash', tool_input: INPUT, session_id: SID, transcript_path: '/t', cwd: '/w' },
      Object.assign(() => new Promise((resolve) => (beneath = resolve)), { signal: new AbortController().signal }),
    )
    await h.settle()
    await h.recorded('toolu_1', 'user_temporary')
    beneath({})
    expect(await answer).toEqual({})
    expect(h.ofType('raised')).toEqual([])
    expect(h.ofType('settled')).toEqual([])
  })

  test("answered at the dialog while the hook reads the clock, after the hooks beneath: still nothing is raised", async () => {
    const h = harness()
    await h.ready()
    await h.called('toolu_1', 'Bash', INPUT)
    const release = h.holdClock()
    const answer = h.permission('Bash', INPUT)
    await h.settle()
    await h.recorded('toolu_1', 'user_temporary')
    release()
    expect(await answer).toEqual({})
    await h.settle()
    expect(h.ofType('raised')).toEqual([])
    expect(h.polls).toEqual([])
  })

  test('a turn that ends with the request unanswered withdraws it, and the poll ends there', async () => {
    const { h, answer, poll } = await raised()
    await h.complete('t1', 'aborted')
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', winner: 'other', outcome: 'withdrawn', by: 'bridge' })])
    poll.respond(410, { reason: 'settled' })
    expect(await answer).toEqual({})
  })

  test("the bridge's interrupt with the dialog open: a withdrawal, whatever the record or the result says", async () => {
    const { h, poll } = await raised()
    await h.command({ op: 'interrupt' })
    await h.recorded('toolu_1', 'user_reject', 'reject')
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', outcome: 'withdrawn', by: 'bridge' })])
    poll.respond(410, { reason: 'settled' })
  })

  test('the session ending withdraws every request still pending', async () => {
    const { h, poll } = await raised()
    await h.hook('session.end')(h.engine, { reason: 'other' }, async () => ({}))
    await h.settle()
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', outcome: 'withdrawn', by: 'bridge' })])
    poll.respond(410, { reason: 'settled' })
  })

  test("a permission for a call the bridge did not see is the terminal's: nothing is raised, and the debug log says why", async () => {
    const h = harness()
    await h.ready()
    // No check named it, or one did whose call this module never saw (it began before a reload).
    expect(await h.permission('Bash', INPUT)).toEqual({})
    await h.check('toolu_9', 'Bash', INPUT)
    expect(await h.permission('Bash', INPUT)).toEqual({})
    expect(h.ofType('raised')).toEqual([])
    expect(h.polls).toEqual([])
    expect(h.logs.filter((l) => l.includes('did not see')).length).toBe(2)
  })

  test('a question no check named still raises a request, under an id of its own', async () => {
    const h = harness()
    await h.ready()
    void h.permission('AskUserQuestion', { questions: [{ question: 'Which?', header: 'Q', multiSelect: false, options: [] }] })
    const poll = await h.nextPoll()
    const id = String(h.ofType('raised')[0]?.request)
    expect(id).toMatch(/^request-/)
    expect(pollOf(poll.url)).toBe(`http://bridge/requests/${id}/wait?ms=20000`)
    poll.respond(410, { reason: 'settled' })
  })

  test('a resync carries the pending requests and the recent settlements', async () => {
    const { h, answer, poll } = await raised()
    await h.called('toolu_2', 'Bash', { command: 'ls' })
    void h.permission('Bash', { command: 'ls' })
    const second = await h.nextPoll()
    poll.respond(410, { reason: 'terminal' })
    await answer
    await h.recorded('toolu_1', 'user_reject', 'reject')
    h.children[0]!.write(hello())
    await h.settle()
    const resync = h.ofType('resync').at(-1)!
    expect(resync).toMatchObject({
      type: 'resync',
      pending: [expect.objectContaining({ request: 'toolu_2', tool: 'Bash', input: { command: 'ls' }, agentId: null })],
      settled: [expect.objectContaining({ request: 'toolu_1', winner: 'terminal', outcome: 'deny', by: 'terminal' })],
    })
    second.respond(410, { reason: 'settled' })
  })
})

describe('requests from outside: subagents', () => {
  const INPUT = { command: 'make' }
  const spawn = (h: ReturnType<typeof harness>, agentId: string, background: boolean) =>
    h.hook('agent.spawn', { tool_use_id: 'tu' })(h.engine, { tool_use_id: 'tu', subagentType: 'general-purpose', description: 'd', background }, async () => ({ agentId, model: 'm' }))

  test("a background subagent's request: raised with its deadline, polled only until it, then left to the terminal, whose record settles it", async () => {
    const h = harness()
    await h.ready()
    await spawn(h, 'a9', true)
    await h.turn('ts', 'a9')
    await h.called('toolu_b', 'Bash', INPUT, 'a9')
    const answer = h.permission('Bash', INPUT, 'a9')
    const poll = await h.nextPoll()
    expect(h.ofType('raised')[0]).toMatchObject({ request: 'toolu_b', agentId: 'a9', deadline: h.now() + BACKGROUND_WINDOW_MS })
    expect(pollOf(poll.url)).toBe(`http://bridge/requests/toolu_b/wait?ms=${BACKGROUND_WINDOW_MS}`)
    h.advance(1_000)
    poll.respond(204)
    expect(pollOf((await h.nextPoll()).url)).toBe(`http://bridge/requests/toolu_b/wait?ms=${BACKGROUND_WINDOW_MS - 1_000}`)
    h.advance(BACKGROUND_WINDOW_MS)
    h.polls.at(-1)!.respond(204)
    expect(await answer).toEqual({})
    // The dialog is the terminal's now: no more polls; the engine's record says what it did.
    await h.settle()
    expect(h.polls.length).toBe(2)
    expect(h.ofType('settled')).toEqual([])
    await h.recorded('toolu_b', 'user_temporary')
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_b', winner: 'terminal', outcome: 'allow', by: 'terminal' })])
  })

  test("with no record, a subagent's result is read from its own transcript", async () => {
    const h = harness()
    await h.ready()
    await spawn(h, 'a9', true)
    await h.called('toolu_b', 'Bash', INPUT, 'a9')
    const answer = h.permission('Bash', INPUT, 'a9')
    ;(await h.nextPoll()).respond(200, { decision: { behavior: 'allow' }, by: 'cli' })
    await answer
    h.files['/t/subagents/agent-a9.jsonl'] = [
      JSON.stringify({ type: 'attachment', uuid: 'm1', attachment: { type: 'hook_permission_decision', decision: 'allow', toolUseID: 'toolu_b' } }),
      JSON.stringify({ type: 'user', uuid: 'r1' }),
    ].join('\n')
    await h.resultRow('toolu_b', 'built', false, 'a9', 'r1')
    await h.fire(RECORD_WAIT_MS)
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_b', by: 'cli', outcome: 'allow' })])
  })

  test('a subagent the bridge does not know of is bounded the same way; a foreground one is not', async () => {
    const h = harness()
    await h.ready()
    await h.called('toolu_u', 'Bash', INPUT, 'a-unknown')
    void h.permission('Bash', INPUT, 'a-unknown')
    ;(await h.nextPoll()).respond(410, { reason: 'settled' })
    expect(h.ofType('raised')[0]).toHaveProperty('deadline')
    await h.turn('t1')
    await spawn(h, 'a5', false)
    await h.called('toolu_f', 'Bash', INPUT, 'a5')
    void h.permission('Bash', INPUT, 'a5')
    ;(await h.nextPoll()).respond(410, { reason: 'settled' })
    expect(h.ofType('raised')[1]).toMatchObject({ request: 'toolu_f', agentId: 'a5' })
    expect(h.ofType('raised')[1]).not.toHaveProperty('deadline')
  })
})

describe('requests from outside: a secrets guard that restores handles in tool.call', () => {
  // Fake: never a real secret.
  const HANDLE = '[secret:API_KEY]'
  const VALUE = 'sk-fake-0123456789abcdef'
  const MODEL = { command: `curl -H "Authorization: Bearer ${HANDLE}" https://api.example`, description: 'probe' }
  const RESTORED = { ...MODEL, command: MODEL.command.replaceAll(HANDLE, VALUE) }
  type Next = (e: Record<string, unknown>) => Promise<Record<string, unknown>>
  /**
   * devcloud's tool.call hook (devcloud/hooks/mods/secrets.tsx): the handle's
   * bytes into the call before `next`, every string of the result record
   * scrubbed after it. It answers `{ result, context }` when it scrubbed
   * something (no `text`: core sets that, never a hook's own result), and
   * `ran` itself otherwise.
   */
  const guard = async (e: Record<string, unknown>, next: Next) => {
    const ran = await next({ ...e, command: String(e.command).replaceAll(HANDLE, VALUE) })
    const record = ran.result as Record<string, unknown>
    const result = Object.fromEntries(Object.entries(record).map(([k, v]) => [k, typeof v === 'string' ? v.replaceAll(VALUE, HANDLE) : v]))
    return Object.entries(result).some(([k, v]) => v !== record[k]) ? { result, context: ran.context } : ran
  }
  /**
   * The engine beneath every tool.call hook: its check and its dialog's
   * PermissionRequest get the call as the hooks above handed it down (the
   * check's input is pinned: no hook can hand it the handles); an allow runs
   * the call, whose output echoes the command.
   */
  const engine = (h: ReturnType<typeof harness>, seen: unknown[], answers: unknown[]) => async (e: Record<string, unknown>) => {
    const input = { command: e.command, description: e.description }
    seen.push(input)
    await h.check('toolu_s', 'Bash', input)
    const answer = await h.permission('Bash', input)
    answers.push(answer)
    const text = (answer.decision as { behavior?: string } | undefined)?.behavior === 'allow' ? `ran: ${String(e.command)}` : 'refused'
    // Core's shape: the result record and the text it renders.
    return { result: { stdout: text, stderr: '', interrupted: false }, text }
  }
  const bridge = (h: ReturnType<typeof harness>) => (e: Record<string, unknown>, next: Next) => h.hook('tool.call', { tool: 'Bash' })(h.engine, e, next) as Promise<Record<string, unknown>>
  const CALL = { tool: 'Bash', tool_use_id: 'toolu_s', ...MODEL }
  const posted = (h: ReturnType<typeof harness>) => JSON.stringify(h.posts.map((p) => p.events))

  test("the guard beneath the bridge (sminos seated outside it): the raise, a resync's pending and the call's events carry the handle, while the engine decides and runs the restored call", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const seen: unknown[] = []
    const answers: unknown[] = []
    const ran = bridge(h)(CALL, (e) => guard(e, engine(h, seen, answers)))
    const poll = await h.nextPoll()
    expect(seen).toEqual([RESTORED])
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_s', tool: 'Bash', input: MODEL })])
    h.children[0]!.write(hello())
    await h.settle()
    expect(h.ofType('resync').at(-1)).toMatchObject({ pending: [expect.objectContaining({ request: 'toolu_s', input: MODEL })] })
    poll.respond(200, { decision: { behavior: 'allow' }, by: 'm-1' })
    // The allow hands no input back: the engine runs its own, restored.
    // The guard beneath scrubbed the result: the bridge's return is its `{ result, context }`, no text.
    expect(await ran).toEqual({ result: { stdout: `ran: ${MODEL.command}`, stderr: '', interrupted: false }, context: undefined })
    expect(answers).toEqual([{ decision: { behavior: 'allow' } }])
    // The call event carries the handle, and so does the result event's text, drawn from the scrubbed record.
    expect(h.ofType('tool').flatMap((e) => (e.input === undefined ? [] : [e.input]))).toEqual([MODEL])
    const result = h.ofType('tool').find((e) => e.phase === 'result')
    expect(typeof result?.text).toBe('string')
    expect(JSON.parse(String(result?.text))).toEqual({ stdout: `ran: ${MODEL.command}`, stderr: '', interrupted: false })
    expect(posted(h)).toContain(HANDLE)
    expect(posted(h)).not.toContain(VALUE)
  })

  test("the guard beneath restored the call: the engine's suggestions, made from the restored call, are not raised, and no restored value reaches the raise or a resync", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    // What the engine suggests for the call it holds: the restored command, whole.
    const SUGGESTED = [{ type: 'addRules', rules: [{ toolName: 'Bash', ruleContent: RESTORED.command }], behavior: 'allow', destination: 'localSettings' }]
    const suggesting = async (e: Record<string, unknown>) => {
      const input = { command: e.command, description: e.description }
      await h.check('toolu_s', 'Bash', input)
      const answer = await h.permission('Bash', input, undefined, {}, SUGGESTED)
      const text = (answer.decision as { behavior?: string } | undefined)?.behavior === 'allow' ? 'ran' : 'refused'
      return { result: { stdout: text, stderr: '', interrupted: false }, text }
    }
    const ran = bridge(h)(CALL, (e) => guard(e, suggesting))
    const poll = await h.nextPoll()
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_s', input: MODEL })])
    expect(h.ofType('raised')[0]).not.toHaveProperty('suggestions')
    h.children[0]!.write(hello())
    await h.settle()
    const pending = (h.ofType('resync').at(-1)?.pending ?? []) as Record<string, unknown>[]
    expect(pending).toEqual([expect.objectContaining({ request: 'toolu_s', input: MODEL })])
    expect(pending[0]).not.toHaveProperty('suggestions')
    poll.respond(200, { decision: { behavior: 'allow' }, by: 'm-1' })
    await ran
    expect(posted(h)).not.toContain(VALUE)
  })

  test('a hook beneath answering content blocks (text and an image): the result event draws the text blocks, none of the image data', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const IMAGE = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk'
    const answer = [
      { type: 'text', text: 'the picture:' },
      { type: 'image', source: { type: 'base64', media_type: 'image/png', data: IMAGE } },
    ]
    await bridge(h)(CALL, async () => ({ result: answer, context: undefined }))
    await h.settle()
    const result = h.ofType('tool').find((e) => e.phase === 'result')
    expect(result?.text).toBe('the picture:')
    expect(posted(h)).not.toContain(IMAGE)
  })

  test('the guard outside the bridge (no prependPlugins): the bridge is handed the restored call, so its raise carries the value, as its call event and result do', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const seen: unknown[] = []
    const ran = guard(CALL, (e) => bridge(h)(e, engine(h, seen, [])))
    const poll = await h.nextPoll()
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_s', input: RESTORED })])
    poll.respond(200, { decision: { behavior: 'allow' }, by: 'm-1' })
    await ran
    expect(h.ofType('tool').map((e) => e.input ?? e.text)).toEqual([RESTORED, `ran: ${RESTORED.command}`])
  })
})

describe('requests from outside: a plan', () => {
  /** ExitPlanMode's input as the engine hands it on, its plan (read from the plan file) past the cap a raise holds a string to. */
  const PLAN = `# Plan\n\n${'- a step of the plan, long enough to count\n'.repeat(2_000)}`
  const INPUT = { plan: PLAN, planFilePath: '/h/.claude/plans/p.md' }
  /** A plan put to the dialog, the call as the bridge's tool.call hook saw it `shown`, the engine's `input`: the hook polling. */
  const raised = async (shown: Record<string, unknown>, input: Record<string, unknown>) => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.called('toolu_p', 'ExitPlanMode', shown, undefined, input)
    const answer = h.permission('ExitPlanMode', input)
    const poll = await h.nextPoll()
    return { h, answer, poll }
  }

  test('allowed from outside: the allow carries the whole input, though the raise carried the plan cut (the engine drops a bare allow of ExitPlanMode, and the dialog stays)', async () => {
    const { h, answer, poll } = await raised(INPUT, INPUT)
    const r = h.ofType('raised')[0]
    expect(r).toMatchObject({ request: 'toolu_p', tool: 'ExitPlanMode', truncated: true })
    expect((r?.input as { plan: string }).plan).toBe(PLAN.slice(0, TEXT_CAP))
    poll.respond(200, { decision: { behavior: 'allow' }, by: 'm-1' })
    const decision = (await answer).decision as { updatedInput?: { plan?: string } }
    expect(decision).toEqual({ behavior: 'allow', updatedInput: INPUT })
    expect(decision.updatedInput?.plan?.length).toBe(PLAN.length)
    await h.recorded('toolu_p', 'hook', 'accept', 'ExitPlanMode')
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_p', winner: 'web', outcome: 'allow', by: 'm-1' })])
  })

  test("the input handed back is the engine's, not the call the raise shows: what a hook beneath restored goes to the engine alone", async () => {
    // Fake: never a real secret.
    const SHOWN = { plan: 'Deploy with [secret:API_KEY].' }
    const RESTORED = { plan: 'Deploy with sk-fake-0123456789abcdef.' }
    const { h, answer, poll } = await raised(SHOWN, RESTORED)
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_p', input: SHOWN })])
    poll.respond(200, { decision: { behavior: 'allow' }, by: 'm-1' })
    expect(await answer).toEqual({ decision: { behavior: 'allow', updatedInput: RESTORED } })
    await h.recorded('toolu_p', 'hook', 'accept', 'ExitPlanMode')
    expect(JSON.stringify(h.posts.map((p) => p.events))).not.toContain('redacted')
  })

  test('a scoped allow keeps the whole input the plan needs, and adds the rules', async () => {
    const RULES = [{ type: 'addRules', rules: [{ toolName: 'Bash', ruleContent: 'npm test' }], behavior: 'allow', destination: 'session' }]
    const { h, answer, poll } = await raised(INPUT, INPUT)
    poll.respond(200, { decision: { behavior: 'allow', updatedPermissions: RULES }, by: 'm-1' })
    expect(await answer).toEqual({ decision: { behavior: 'allow', updatedInput: INPUT, updatedPermissions: RULES } })
    await h.recorded('toolu_p', 'hook', 'accept', 'ExitPlanMode')
  })
})

describe("requests from outside: the engine's suggestions and a scoped allow (MW3)", () => {
  const INPUT = { command: 'npm test', description: 'test' }
  const SESSION_RULE = { type: 'addRules', rules: [{ toolName: 'Bash', ruleContent: 'npm test' }], behavior: 'allow', destination: 'session' }
  const LOCAL_RULE = { ...SESSION_RULE, destination: 'localSettings' }
  const DIRECTORY = { type: 'addDirectories', directories: ['/w/other'], destination: 'session' }
  /** UTF-8 bytes of a text. */
  const utf8 = (text: string) => new TextEncoder().encode(text).length
  /**
   * A rule suggestion whose canonical JSON (keys sorted, no whitespace) is
   * exactly `bytes` of UTF-8, most of it three-byte characters, so a bound
   * counted in UTF-16 units would admit what the byte bound refuses.
   */
  const sized = (bytes: number, toolName = 'Bash') => {
    const canonical = (content: string) => `{"behavior":"allow","destination":"session","rules":[{"ruleContent":"${content}","toolName":"${toolName}"}],"type":"addRules"}`
    const room = bytes - utf8(canonical(''))
    const content = '가'.repeat(Math.floor(room / 3)) + 'a'.repeat(room % 3)
    expect(utf8(canonical(content))).toBe(bytes)
    return { type: 'addRules', rules: [{ toolName, ruleContent: content }], behavior: 'allow', destination: 'session' }
  }
  /** A call put to the dialog, the engine's PermissionRequest carrying `suggestions`: the hook polling. */
  const raisedWith = async (suggestions: unknown, input: Record<string, unknown> = INPUT) => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.called('toolu_1', 'Bash', input)
    const answer = h.permission('Bash', input, undefined, {}, suggestions)
    const poll = await h.nextPoll()
    return { h, answer, poll }
  }

  test("carried verbatim when the engine's input is exactly the call this module saw: in the raise, and in a resync's pending", async () => {
    const { h } = await raisedWith([SESSION_RULE, LOCAL_RULE, DIRECTORY])
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_1', input: INPUT, suggestions: [SESSION_RULE, LOCAL_RULE, DIRECTORY] })])
    h.children[0]!.write(hello())
    await h.settle()
    expect(h.ofType('resync').at(-1)).toMatchObject({ pending: [expect.objectContaining({ request: 'toolu_1', suggestions: [SESSION_RULE, LOCAL_RULE, DIRECTORY] })] })
  })

  test('the same input with its keys in another order is the same call', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.called('toolu_1', 'Bash', INPUT)
    void h.permission('Bash', { description: INPUT.description, command: INPUT.command }, undefined, {}, [SESSION_RULE])
    await h.nextPoll()
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_1', suggestions: [SESSION_RULE] })])
  })

  test('none suggested: the raise has no suggestions field', async () => {
    const { h } = await raisedWith(undefined)
    expect(h.ofType('raised')).toHaveLength(1)
    expect(h.ofType('raised')[0]).not.toHaveProperty('suggestions')
  })

  test('the bound, both sides: eight of 2,048 bytes each are carried; a ninth, or one of 2,049 bytes, leaves the list out whole, and the request is still raised', async () => {
    const eight = Array.from({ length: 8 }, () => sized(2_048))
    const carried = await raisedWith(eight)
    expect(carried.h.ofType('raised')[0]?.suggestions).toEqual(eight)
    for (const over of [[...eight, SESSION_RULE], [SESSION_RULE, sized(2_049)]]) {
      const { h, poll } = await raisedWith(over)
      expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_1', input: INPUT })])
      expect(h.ofType('raised')[0]).not.toHaveProperty('suggestions')
      expect(pollOf(poll.url)).toBe('http://bridge/requests/toolu_1/wait?ms=20000')
    }
  })

  test('a list with no canonical form (a lone surrogate), an entry that is not an object, or no list at all is left out whole', async () => {
    for (const bad of [[{ ...SESSION_RULE, rules: [{ toolName: 'Bash', ruleContent: 'npm \ud800' }] }], [SESSION_RULE, 'addRules'], [SESSION_RULE, [SESSION_RULE]], SESSION_RULE]) {
      const { h } = await raisedWith(bad)
      expect(h.ofType('raised')).toHaveLength(1)
      expect(h.ofType('raised')[0]).not.toHaveProperty('suggestions')
    }
  })

  test("a call whose input the raise cut is raised without suggestions: what the raise shows is not the engine's input", async () => {
    const long = { command: `echo ${'x'.repeat(TEXT_CAP)}`, description: 'long' }
    const { h } = await raisedWith([SESSION_RULE], long)
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_1', truncated: true })])
    expect(h.ofType('raised')[0]).not.toHaveProperty('suggestions')
  })

  test("a call a hook beneath rewrote is raised without suggestions: the engine's were made for its call, not the one shown", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const REWRITTEN = { ...INPUT, command: 'npm test --ci' }
    await h.called('toolu_1', 'Bash', INPUT, undefined, REWRITTEN)
    void h.permission('Bash', REWRITTEN, undefined, {}, [{ ...SESSION_RULE, rules: [{ toolName: 'Bash', ruleContent: 'npm test --ci' }] }])
    await h.nextPoll()
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_1', input: INPUT })])
    expect(h.ofType('raised')[0]).not.toHaveProperty('suggestions')
  })

  test('a scoped allow: the engine gets the allow with the rules and no input, which would have it ask again', async () => {
    const { h, answer, poll } = await raisedWith([SESSION_RULE, DIRECTORY])
    poll.respond(200, { decision: { behavior: 'allow', updatedPermissions: [DIRECTORY] }, by: 'm-1' })
    expect(await answer).toEqual({ decision: { behavior: 'allow', updatedPermissions: [DIRECTORY] } })
    await h.recorded('toolu_1', 'hook')
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_1', winner: 'web', outcome: 'allow', by: 'm-1' })])
  })

  test('a deny is a deny: rules handed out with one are not passed on', async () => {
    const { answer, poll } = await raisedWith([SESSION_RULE])
    poll.respond(200, { decision: { behavior: 'deny', message: 'no', updatedPermissions: [SESSION_RULE] }, by: 'm-1' })
    expect(await answer).toEqual({ decision: { behavior: 'deny', message: 'no' } })
  })
})

describe('requests from outside: questions', () => {
  const FRUIT = { question: 'Which fruit?', header: 'Fruit', multiSelect: false, options: [{ label: 'Apple', description: 'a' }, { label: 'Mango', description: 'm' }] }
  const answered = (label: string) => `Your questions have been answered: "Which fruit?"="${label}". You can now continue with these answers in mind.`
  /** The ask mod's dialog for a question, its PermissionRequest polling. */
  const asked = async (id = 'toolu_plugin_1') => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.check(id, 'AskUserQuestion', { questions: [FRUIT] })
    const answer = h.permission('AskUserQuestion', { questions: [FRUIT] })
    const poll = await h.nextPoll()
    return { h, answer, poll }
  }

  test("answered from outside: the allow carries the dialog's own questions with the answers; the record of the hook's decision settles it as answered", async () => {
    const { h, answer, poll } = await asked()
    poll.respond(200, { decision: { behavior: 'allow', updatedInput: { answers: { 'Which fruit?': 'Mango' } } }, by: 'cli' })
    expect(await answer).toEqual({ decision: { behavior: 'allow', updatedInput: { questions: [FRUIT], answers: { 'Which fruit?': 'Mango' } } } })
    await h.recorded('toolu_plugin_1', 'hook', 'accept', 'AskUserQuestion')
    onAskNote({ kind: 'dialog', toolUseId: 'toolu_plugin_1', isError: false, text: answered('Mango') })
    await h.fire(RECORD_WAIT_MS)
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_plugin_1', winner: 'other', outcome: 'answered', by: 'cli' })])
  })

  test('the same answer given in the terminal first: the terminal\'s, though the answers match', async () => {
    const { h, answer, poll } = await asked()
    poll.respond(200, { decision: { behavior: 'allow', updatedInput: { answers: { 'Which fruit?': 'Mango' } } }, by: 'cli' })
    await answer
    await h.recorded('toolu_plugin_1', 'user_temporary', 'accept', 'AskUserQuestion')
    onAskNote({ kind: 'dialog', toolUseId: 'toolu_plugin_1', isError: false, text: answered('Mango') })
    await h.settle()
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_plugin_1', winner: 'terminal', outcome: 'answered', by: 'terminal' })])
  })

  test('declined in the terminal: its deny', async () => {
    const { h, answer, poll } = await asked()
    poll.respond(410, { reason: 'terminal' })
    await answer
    await h.recorded('toolu_plugin_1', 'user_reject', 'reject', 'AskUserQuestion')
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_plugin_1', winner: 'terminal', outcome: 'deny', by: 'terminal' })])
  })

  test('a dialog that settled with no record of who decided it: withdrawn (the dialog keeps no transcript rows to read)', async () => {
    const { h, answer, poll } = await asked()
    poll.respond(200, { decision: { behavior: 'allow', updatedInput: { answers: { 'Which fruit?': 'Mango' } } }, by: 'cli' })
    await answer
    onAskNote({ kind: 'dialog', toolUseId: 'toolu_plugin_1', isError: false, text: answered('Mango') })
    await h.settle()
    expect(h.ofType('settled')).toEqual([])
    await h.fire(RECORD_WAIT_MS)
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_plugin_1', outcome: 'withdrawn', by: 'bridge' })])
  })

  test('an async question: raised as it opens, answered through the ask mod, settled as it is answered, withdrawn when dismissed or forgotten', async () => {
    const h = harness()
    await h.ready()
    onAskNote({ kind: 'open', id: 'toolu_a1', questions: [FRUIT] })
    await h.settle()
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_a1', tool: ASK_TOOL, input: { questions: [FRUIT] }, agentId: null, async: true })])
    // No ask of the ask mod's: the answer is refused there, and said so.
    expect(await h.command({ op: 'answer', request: 'toolu_a1', answers: { 'Which fruit?': 'Apple' }, by: 'cli' })).toMatchObject({ ok: false })
    onAskNote({ kind: 'answered', id: 'toolu_a1', by: 'cli' })
    await h.settle()
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_a1', winner: 'other', outcome: 'answered', by: 'cli' })])
    onAskNote({ kind: 'open', id: 'toolu_a2', questions: [FRUIT] })
    onAskNote({ kind: 'forgotten', ids: ['toolu_a2'] })
    await h.settle()
    expect(h.ofType('settled').at(-1)).toMatchObject({ request: 'toolu_a2', outcome: 'withdrawn', by: 'bridge' })
    onAskNote({ kind: 'open', id: 'toolu_a4', questions: [FRUIT] })
    onAskNote({ kind: 'dismissed', id: 'toolu_a4' })
    await h.settle()
    expect(h.ofType('settled').at(-1)).toMatchObject({ request: 'toolu_a4', winner: 'terminal', outcome: 'withdrawn', by: 'terminal' })
    // Dismissed from outside: withdrawn by whoever dismissed it (a member on the web, the CLI).
    onAskNote({ kind: 'open', id: 'toolu_a5', questions: [FRUIT] })
    // No ask of the ask mod's: the dismissal is refused there, and said so.
    expect(await h.command({ op: 'dismiss', request: 'toolu_a5', by: 'm-7' })).toMatchObject({ ok: false })
    onAskNote({ kind: 'dismissed', id: 'toolu_a5', by: 'm-7' })
    onAskNote({ kind: 'open', id: 'toolu_a6', questions: [FRUIT] })
    onAskNote({ kind: 'dismissed', id: 'toolu_a6', by: 'cli' })
    await h.settle()
    expect(h.ofType('settled').slice(-2)).toEqual([
      expect.objectContaining({ request: 'toolu_a5', winner: 'web', outcome: 'withdrawn', by: 'm-7' }),
      expect.objectContaining({ request: 'toolu_a6', winner: 'other', outcome: 'withdrawn', by: 'cli' }),
    ])
    // An async question does not end with a turn.
    onAskNote({ kind: 'open', id: 'toolu_a3', questions: [FRUIT] })
    await h.turn('t9')
    await h.complete('t9')
    expect(h.ofType('settled').map((e) => e.request)).not.toContain('toolu_a3')
  })

  /** The ask mod's hooks, registered apart from the harness's, its state cleared. */
  const askHooks = () => {
    resetAsk()
    const hooks: { event: string; matcher?: Record<string, unknown>; handler: (...args: unknown[]) => Promise<unknown> }[] = []
    registerAsk(((event: string, ...rest: unknown[]) => {
      hooks.push({ event, matcher: rest.length > 1 ? (rest[0] as Record<string, unknown>) : undefined, handler: rest.at(-1) as (typeof hooks)[number]['handler'] })
      return { catch: () => {} }
    }) as unknown as On)
    return hooks
  }

  test("an async question open before the bridge started (a reloaded module's, taken up from the last) is pending in its first resync", async () => {
    const asked = askHooks().find((x) => x.event === 'tool.call' && x.matcher?.tool === ASK_TOOL)
    await asked?.handler({ ui: { invalidate: () => {}, notify: async () => ({ isSent: true, channel: 'terminal_bell' }) } }, { tool: ASK_TOOL, tool_use_id: 'toolu_r1', questions: [FRUIT], async: true }, async () => ({}))
    const h = harness()
    await h.ready()
    expect(h.ofType('resync')[0]).toMatchObject({ pending: [expect.objectContaining({ request: 'toolu_r1', tool: ASK_TOOL, input: { questions: [FRUIT] }, async: true })] })
    resetAsk()
  })

  test("op dismiss: an async question closed unanswered by the ask mod's own dismissal, quiet, settled withdrawn by whoever dismissed it; one that is not a pending async question is refused", async () => {
    const hooks = askHooks()
    const submitted: string[] = []
    const context: unknown[] = []
    // The ask mod serving the session: its session.start keeps the `$` an answer or a dismissal from outside is delivered through.
    const ask$ = {
      env: { get: async () => undefined },
      state: { get: async () => ({ value: undefined, version: 0 }), set: async () => ({ isSet: true }) },
      tool: { list: async () => [{ name: 'AskUserQuestion', description: 'd' }], register: async () => ({}) },
      prompt: { submit: async ({ text }: { text: string }) => (submitted.push(text), {}) },
      ui: { invalidate: () => {}, toast: () => {}, log: () => {}, notify: async () => ({ isSent: true, channel: 'terminal_bell' }) },
    }
    await hooks.find((x) => x.event === 'session.start')?.handler(ask$, {}, async () => ({}))
    const h = harness()
    await h.ready()
    const ask = (id: string) => hooks.find((x) => x.event === 'tool.call' && x.matcher?.tool === ASK_TOOL)?.handler(ask$, { tool: ASK_TOOL, tool_use_id: id, questions: [FRUIT], async: true }, async () => ({}))
    await ask('toolu_d1')
    await h.settle()
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_d1', tool: ASK_TOOL, async: true })])
    expect(await h.command({ op: 'dismiss', request: 'toolu_d1' })).toMatchObject({ ok: false, error: 'dismiss needs request and by' })
    const done = await h.command({ op: 'dismiss', request: 'toolu_d1', by: 'm-7' })
    expect(done).toEqual(expect.objectContaining({ ok: true, result: { dismissed: true } }))
    await h.settle()
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_d1', winner: 'web', outcome: 'withdrawn', by: 'm-7' })])
    // The settlement goes out ahead of the op's answer: a client told the dismissal was taken finds it settled.
    expect(h.events().findIndex((e) => e.type === 'settled')).toBeLessThan(h.events().findIndex((e) => e.type === 'result' && e.id === done.id))
    expect(asyncAsks()).toEqual([expect.objectContaining({ id: 'toolu_d1', status: 'answered', answer: DISMISSED })])
    // Quiet: no prompt wakes the idle session; the dismissal rides the human's next prompt, in the delivery's form.
    expect(submitted).toEqual([])
    const prompted = (await hooks.find((x) => x.event === 'prompt.submit')?.handler(ask$, { text: 'go on' }, async (e: unknown) => (context.push(e), {}))) as { context?: unknown } | undefined
    expect([prompted?.context, ...context.map((e) => (e as { context?: unknown }).context)].flat().filter((c) => c !== undefined)).toEqual([deliveryText('toolu_d1', DISMISSED)])
    // Settled: a second dismissal, or an answer, finds no pending question.
    expect(await h.command({ op: 'dismiss', request: 'toolu_d1', by: 'm-7' })).toMatchObject({ ok: false, error: 'no async question toolu_d1 is pending' })
    expect(await h.command({ op: 'answer', request: 'toolu_d1', answers: { 'Which fruit?': 'Apple' }, by: 'm-7' })).toMatchObject({ ok: false, error: 'no async question toolu_d1 is pending' })
    expect(await h.command({ op: 'dismiss', request: 'toolu_none', by: 'm-7' })).toMatchObject({ ok: false, error: 'no async question toolu_none is pending' })
    // A permission prompt is no async question: it is allowed or denied.
    await h.turn('t1')
    await h.called('toolu_p1', 'Bash', { command: 'make' })
    void h.permission('Bash', { command: 'make' })
    await h.nextPoll()
    expect(h.ofType('raised').at(-1)).toMatchObject({ request: 'toolu_p1', tool: 'Bash' })
    expect(await h.command({ op: 'dismiss', request: 'toolu_p1', by: 'm-7' })).toMatchObject({ ok: false, error: 'no async question toolu_p1 is pending' })
    expect(h.ofType('settled').map((e) => e.request)).toEqual(['toolu_d1'])
    resetAsk()
  })

  test("a resumed session's open async asks, read back from its transcript before the bridge started, are pending in its first resync, once; an answered one is not", async () => {
    const rebuild = askHooks().find((x) => x.event === 'classic.SessionStart')
    const call = (uuid: string, parentUuid: string | null, id: string) => ({
      type: 'assistant',
      uuid,
      parentUuid,
      message: { id: `msg_${id}`, role: 'assistant', content: [{ type: 'tool_use', id, name: ASK_TOOL, input: { questions: [FRUIT], async: true } }] },
    })
    const result = (uuid: string, parentUuid: string, id: string) => ({ type: 'user', uuid, parentUuid, message: { role: 'user', content: [{ type: 'tool_result', tool_use_id: id, content: ASYNC_RESULT }] } })
    const transcript = [
      call('a1', null, 'toolu_done'),
      result('u1', 'a1', 'toolu_done'),
      { type: 'user', uuid: 'u2', parentUuid: 'u1', message: { role: 'user', content: `The doperpowers plugin sent a message:\n${deliveryText('toolu_done', answered('Apple'))}` } },
      call('a2', 'u2', 'toolu_open'),
      result('u3', 'a2', 'toolu_open'),
    ]
      .map((row) => JSON.stringify(row))
      .join('\n')
    const h = harness({ messages: [{}] })
    // The engine runs the SessionStart hooks, where the ask mod reads the asks
    // back, while the plugin's session.start still waits on its tool
    // registrations (live, 2.1.303): its notes come before the bridge started.
    await rebuild?.handler(
      { fs: { stat: async () => ({ size: transcript.length }), read: async () => transcript }, ui: { invalidate: () => {} } },
      { hook_event_name: 'SessionStart', source: 'resume', session_id: SID, transcript_path: '/p/resumed.jsonl', cwd: '/w' },
      async () => ({}),
    )
    await h.ready()
    expect(h.ofType('resync')[0]?.pending).toEqual([expect.objectContaining({ request: 'toolu_open', tool: ASK_TOOL, input: { questions: [FRUIT] }, agentId: null, async: true })])
    // A note that comes after the start (a rebuild slower than it) raises nothing twice.
    onAskNote({ kind: 'open', id: 'toolu_open', questions: [FRUIT] })
    await h.settle()
    expect(h.ofType('raised')).toEqual([])
    resetAsk()
  })

  test("the ask mod's blocking question: raised under its dialog with the outer call's toolUseId; the dialog's own call and result are not posted", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const fromPlugin = <T extends object>(fn: T) => Object.assign(fn, { origin: { kind: 'tool', plugin: PLUGIN } })
    let endOuter: (v: Record<string, unknown>) => void = () => undefined
    const outer = h.hook('tool.call', { tool: ASK_TOOL })(
      h.engine,
      { tool: ASK_TOOL, tool_use_id: 'toolu_01outer', questions: [FRUIT] },
      Object.assign(() => new Promise((resolve) => (endOuter = resolve)), { origin: { kind: 'engine', plugin: 'engine' } }),
    )
    await h.settle()
    // The dialog the ask mod opens inside its call: one question, its token as the header.
    let endDialog: (v: Record<string, unknown>) => void = () => undefined
    const dialog = h.hook('tool.call', { tool: 'AskUserQuestion' })(
      h.engine,
      { tool: 'AskUserQuestion', tool_use_id: 'toolu_plugin_1', questions: [{ ...FRUIT, header: 'ask-1' }] },
      fromPlugin(() => new Promise((resolve) => (endDialog = resolve))),
    )
    await h.check('toolu_plugin_1', 'AskUserQuestion', { questions: [FRUIT] })
    const answer = h.permission('AskUserQuestion', { questions: [FRUIT] })
    const poll = await h.nextPoll()
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_plugin_1', toolUseId: 'toolu_01outer', tool: 'AskUserQuestion', input: { questions: [FRUIT] } })])
    poll.respond(200, { decision: { behavior: 'allow', updatedInput: { answers: { 'Which fruit?': 'Mango' } } }, by: 'm-7' })
    await answer
    endDialog({ text: answered('Mango') })
    await dialog
    endOuter({ text: answered('Mango') })
    await outer
    await h.recorded('toolu_plugin_1', 'hook', 'accept', 'AskUserQuestion')
    await h.settle()
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_plugin_1', winner: 'web', by: 'm-7' })])
    expect(h.ofType('tool').map((e) => [e.phase, e.toolUseId])).toEqual([['call', 'toolu_01outer'], ['result', 'toolu_01outer']])
  })

  test("two running asks sharing the dialog's first question: the pairing is ambiguous, so no toolUseId; the dialog's call and result still not posted", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    const ends: ((v: Record<string, unknown>) => void)[] = []
    const outers = ['toolu_01a', 'toolu_01b'].map((id) =>
      h.hook('tool.call', { tool: ASK_TOOL })(
        h.engine,
        { tool: ASK_TOOL, tool_use_id: id, questions: [FRUIT] },
        Object.assign(() => new Promise((resolve) => ends.push(resolve)), { origin: { kind: 'engine', plugin: 'engine' } }),
      ),
    )
    await h.settle()
    let endDialog: (v: Record<string, unknown>) => void = () => undefined
    const dialog = h.hook('tool.call', { tool: 'AskUserQuestion' })(
      h.engine,
      { tool: 'AskUserQuestion', tool_use_id: 'toolu_plugin_2', questions: [{ ...FRUIT, header: 'ask-1' }] },
      Object.assign(() => new Promise((resolve) => (endDialog = resolve)), { origin: { kind: 'tool', plugin: PLUGIN } }),
    )
    await h.check('toolu_plugin_2', 'AskUserQuestion', { questions: [FRUIT] })
    void h.permission('AskUserQuestion', { questions: [FRUIT] })
    const poll = await h.nextPoll()
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_plugin_2' })])
    expect(h.ofType('raised')[0]).not.toHaveProperty('toolUseId')
    poll.respond(410, { reason: 'settled' })
    endDialog({ text: answered('Apple') })
    await dialog
    ends.forEach((end) => end({ text: answered('Apple') }))
    await Promise.all(outers)
    await h.settle()
    expect(h.ofType('tool').map((e) => e.toolUseId)).toEqual(['toolu_01a', 'toolu_01b', 'toolu_01a', 'toolu_01b'])
  })

  test('a question raised under its own call carries no toolUseId', async () => {
    const { h, poll } = await asked('toolu_01native')
    expect(h.ofType('raised')[0]).toMatchObject({ request: 'toolu_01native' })
    expect(h.ofType('raised')[0]).not.toHaveProperty('toolUseId')
    poll.respond(410, { reason: 'settled' })
  })

  test("an async question opened in the terminal, its dialog answered from outside: settled with the dialog's winner", async () => {
    const { h, answer, poll } = await asked('toolu_plugin_9')
    onAskNote({ kind: 'open', id: 'toolu_a1', questions: [FRUIT] })
    poll.respond(200, { decision: { behavior: 'allow', updatedInput: { answers: { 'Which fruit?': 'Mango' } } }, by: 'm-7' })
    await answer
    await h.recorded('toolu_plugin_9', 'hook', 'accept', 'AskUserQuestion')
    onAskNote({ kind: 'answered', id: 'toolu_a1', dialog: 'toolu_plugin_9' })
    await h.settle()
    expect(h.ofType('settled')).toEqual([
      expect.objectContaining({ request: 'toolu_plugin_9', winner: 'web', outcome: 'answered', by: 'm-7' }),
      expect.objectContaining({ request: 'toolu_a1', winner: 'web', outcome: 'answered', by: 'm-7' }),
    ])
  })

  test("an async question's dialog answered in the terminal, its note before the record: settled with the terminal once the dialog is", async () => {
    const { h, answer, poll } = await asked('toolu_plugin_9')
    onAskNote({ kind: 'open', id: 'toolu_a1', questions: [FRUIT] })
    poll.respond(410, { reason: 'terminal' })
    await answer
    onAskNote({ kind: 'answered', id: 'toolu_a1', dialog: 'toolu_plugin_9' })
    await h.settle()
    expect(h.ofType('settled')).toEqual([])
    await h.recorded('toolu_plugin_9', 'user_temporary', 'accept', 'AskUserQuestion')
    expect(h.ofType('settled')).toEqual([
      expect.objectContaining({ request: 'toolu_plugin_9', by: 'terminal' }),
      expect.objectContaining({ request: 'toolu_a1', winner: 'terminal', outcome: 'answered', by: 'terminal' }),
    ])
  })

  test("an async question's dialog answered in the terminal while its settings hooks still ran: no dialog request, and the question is the terminal's", async () => {
    const h = harness()
    await h.ready()
    onAskNote({ kind: 'open', id: 'toolu_a1', questions: [FRUIT] })
    await h.check('toolu_plugin_9', 'AskUserQuestion', { questions: [FRUIT] })
    let beneath: (v: Record<string, unknown>) => void = () => undefined
    const answer = h.hook('classic.PermissionRequest', { hook_event_name: 'PermissionRequest' })(
      h.engine,
      { hook_event_name: 'PermissionRequest', tool_name: 'AskUserQuestion', tool_input: { questions: [FRUIT] }, session_id: SID, transcript_path: '/t', cwd: '/w' },
      Object.assign(() => new Promise((resolve) => (beneath = resolve)), { signal: new AbortController().signal }),
    )
    await h.settle()
    await h.recorded('toolu_plugin_9', 'user_temporary', 'accept', 'AskUserQuestion')
    beneath({})
    expect(await answer).toEqual({})
    onAskNote({ kind: 'answered', id: 'toolu_a1', dialog: 'toolu_plugin_9' })
    await h.settle()
    expect(h.ofType('raised').map((e) => e.request)).toEqual(['toolu_a1'])
    expect(h.ofType('settled')).toEqual([expect.objectContaining({ request: 'toolu_a1', winner: 'terminal', outcome: 'answered', by: 'terminal' })])
  })
})

describe('the export to the host', () => {
  const FRUIT = { question: 'Which fruit?', header: 'Fruit', multiSelect: false, options: [{ label: 'Apple', description: 'a' }, { label: 'Mango', description: 'm' }] }
  const WAITING = 'Your questions are waiting for the human.'
  const askUse = (id: string, isAsync: boolean) => ({ type: 'tool_use', id, name: ASK_TOOL, input: { questions: [FRUIT], async: isAsync } })
  /** The ask tool's result row, as the engine keeps it. */
  const askResult = (h: ReturnType<typeof harness>, id: string, uuid: string) =>
    h.append('tool-result', { type: 'user', role: 'user', content: [{ type: 'tool_result', tool_use_id: id, content: WAITING }] }, { uuid, origin: { kind: 'tool', tool: ASK_TOOL } })

  test("a main-loop text row that may hold a mark goes to the child whole, as the transcript keeps it, keyed by the row's uuid", async () => {
    const h = harness()
    await h.ready()
    const text = 'Reading.\n<message>done with the parser</message>\nAnd `<message>a literal</message>`.'
    await h.responseRow({ type: 'text', text }, { uuid: 'r-m' })
    expect(h.ofType('export')).toEqual([
      expect.objectContaining({ type: 'export', records: [{ type: 'assistant', uuid: 'r-m', message: { content: [{ type: 'text', text }] } }] }),
    ])
  })

  test("every alias of the mark, and the form the streaming hook draws, may hold one; the child's parser decides", async () => {
    const h = harness()
    await h.ready()
    await h.responseRow({ type: 'text', text: 'note <insight>this</insight>' }, { uuid: 'r-alias' })
    await h.responseRow({ type: 'text', text: '\x1b[1;32mmessage\x1b[0m drawn' }, { uuid: 'r-drawn' })
    expect(h.ofType('export').map((e) => (e.records as { uuid: string }[])[0]!.uuid)).toEqual(['r-alias', 'r-drawn'])
  })

  test("a row with no mark, a thinking row, and a subagent's row are not exported (the Stop hook reads the main chain only)", async () => {
    const h = harness()
    await h.ready()
    await h.responseRow({ type: 'text', text: 'plain working text' })
    await h.responseRow({ type: 'thinking', thinking: '<message>thought</message>', signature: 's' })
    await h.responseRow({ type: 'text', text: '<message>from a subagent</message>' }, { agentId: 'a7' })
    expect(h.ofType('export')).toEqual([])
  })

  test("a text past the events' cap is left to the Stop hook's export, which reads it whole, and said so in the debug log", async () => {
    const h = harness()
    await h.ready()
    await h.responseRow({ type: 'text', text: `<message>${'x'.repeat(TEXT_CAP)}</message>` }, { uuid: 'r-long' })
    expect(h.ofType('export')).toEqual([])
    expect(h.logs.some((l) => l.includes('r-long'))).toBe(true)
  })

  test('an async ask goes with its result, both rows in one export, whichever row the engine keeps first', async () => {
    const h = harness()
    await h.ready()
    await h.responseRow(askUse('toolu_q1', true), { uuid: 'r-use1' })
    expect(h.ofType('export')).toEqual([])
    await askResult(h, 'toolu_q1', 'r-res1')
    await askResult(h, 'toolu_q2', 'r-res2')
    await h.responseRow(askUse('toolu_q2', true), { uuid: 'r-use2' })
    const result = (id: string, uuid: string) => ({ type: 'user', uuid, message: { content: [{ type: 'tool_result', tool_use_id: id, content: WAITING }] } })
    expect(h.ofType('export').map((e) => e.records)).toEqual([
      [{ type: 'assistant', uuid: 'r-use1', message: { content: [askUse('toolu_q1', true)] } }, result('toolu_q1', 'r-res1')],
      [{ type: 'assistant', uuid: 'r-use2', message: { content: [askUse('toolu_q2', true)] } }, result('toolu_q2', 'r-res2')],
    ])
  })

  test("MAWS's ask goes the same way when it does not wait (blocking false), and not when it does", async () => {
    const h = harness()
    await h.ready()
    const PROCEED = { id: 'q1', question: 'Proceed?', modality: 'choice', options: [{ label: 'Yes' }, { label: 'No' }] }
    const mawsUse = (id: string, blocking?: boolean) => ({ type: 'tool_use', id, name: 'mcp__maws__ask', input: { questions: [PROCEED], ...(blocking !== undefined && { blocking }) } })
    const mawsResult = (id: string, text: string) => ({ type: 'tool_result', tool_use_id: id, content: [{ type: 'text', text }] })
    const asked = (id: string) => JSON.stringify({ status: 'asked', askId: id }, null, 2)
    const answered = (id: string) => JSON.stringify({ status: 'answered', askId: id, answers: [] }, null, 2)
    const keep = (id: string, uuid: string, text: string) =>
      h.append('tool-result', { type: 'user', role: 'user', content: [mawsResult(id, text)] }, { uuid, origin: { kind: 'tool', tool: 'mcp__maws__ask' } })
    await keep('toolu_m1', 'r-mres1', asked('toolu_m1'))
    await h.responseRow(mawsUse('toolu_m1', false), { uuid: 'r-muse1' })
    await h.responseRow(mawsUse('toolu_m2'), { uuid: 'r-muse2' })
    await keep('toolu_m2', 'r-mres2', answered('toolu_m2'))
    await h.responseRow(mawsUse('toolu_m3', true), { uuid: 'r-muse3' })
    await keep('toolu_m3', 'r-mres3', answered('toolu_m3'))
    expect(h.ofType('export').map((e) => e.records)).toEqual([
      [
        { type: 'assistant', uuid: 'r-muse1', message: { content: [mawsUse('toolu_m1', false)] } },
        { type: 'user', uuid: 'r-mres1', message: { content: [mawsResult('toolu_m1', asked('toolu_m1'))] } },
      ],
    ])
  })

  // The message tools, by value: the to-human plugin's, and MAWS's in a MAWS launch.
  const MESSAGE_TOOL = 'mcp__to-human__message'
  const MAWS_MESSAGE_TOOL = 'mcp__maws__message'
  const messageUse = (id: string, name: string, text: string) => ({ type: 'tool_use', id, name, input: { text } })
  const messageResult = (id: string, isError = false) => ({ type: 'tool_result', tool_use_id: id, content: isError ? 'refused' : 'sent', ...(isError && { is_error: true }) })
  /** A message tool's result row, as the engine keeps it. */
  const keepMessageResult = (h: ReturnType<typeof harness>, id: string, uuid: string, tool = MESSAGE_TOOL, isError = false) =>
    h.append('tool-result', { type: 'user', role: 'user', content: [messageResult(id, isError)] }, { uuid, origin: { kind: 'tool', tool } })

  test("a message tool's call goes with its result, both rows in one export, under either tool's name, whichever row the engine keeps first; the child judges a refused one", async () => {
    const h = harness()
    await h.ready()
    await h.responseRow(messageUse('toolu_t1', MESSAGE_TOOL, 'Approve the dialog.'), { uuid: 'r-t1' })
    expect(h.ofType('export')).toEqual([])
    await keepMessageResult(h, 'toolu_t1', 'r-t1res')
    await keepMessageResult(h, 'toolu_t2', 'r-t2res', MAWS_MESSAGE_TOOL)
    await h.responseRow(messageUse('toolu_t2', MAWS_MESSAGE_TOOL, 'Built.'), { uuid: 'r-t2' })
    await h.responseRow(messageUse('toolu_t3', MESSAGE_TOOL, 'from a subagent'), { uuid: 'r-t3' })
    await keepMessageResult(h, 'toolu_t3', 'r-t3res', MESSAGE_TOOL, true)
    const use = (id: string, name: string, text: string, uuid: string) => ({ type: 'assistant', uuid, message: { content: [messageUse(id, name, text)] } })
    const result = (id: string, uuid: string, isError = false) => ({ type: 'user', uuid, message: { content: [messageResult(id, isError)] } })
    expect(h.ofType('export').map((e) => e.records)).toEqual([
      [use('toolu_t1', MESSAGE_TOOL, 'Approve the dialog.', 'r-t1'), result('toolu_t1', 'r-t1res')],
      [use('toolu_t2', MAWS_MESSAGE_TOOL, 'Built.', 'r-t2'), result('toolu_t2', 'r-t2res')],
      [use('toolu_t3', MESSAGE_TOOL, 'from a subagent', 'r-t3'), result('toolu_t3', 'r-t3res', true)],
    ])
  })

  for (const tool of [MESSAGE_TOOL, MAWS_MESSAGE_TOOL]) {
  test(`${tool}: what the main loop keeps after a message call waits for the call's result, so the log keeps the transcript's order`, async () => {
    const h = harness()
    await h.ready()
    const span = (uuid: string, text: string) => ({ type: 'assistant', uuid, message: { content: [{ type: 'text', text }] } })
    const use = (id: string, text: string, uuid: string) => ({ type: 'assistant', uuid, message: { content: [messageUse(id, tool, text)] } })
    const result = (id: string, uuid: string, isError = false) => ({ type: 'user', uuid, message: { content: [messageResult(id, isError)] } })
    await h.responseRow({ type: 'text', text: '<message>before</message>' }, { uuid: 'r-0' })
    await h.responseRow(messageUse('toolu_a', tool, 'A'), { uuid: 'r-a' })
    await h.responseRow({ type: 'text', text: '<message>B</message>' }, { uuid: 'r-b' })
    await h.responseRow(messageUse('toolu_c', tool, 'C'), { uuid: 'r-c' })
    await h.responseRow({ type: 'text', text: '<message>D</message>' }, { uuid: 'r-d' })
    expect(h.ofType('export').map((e) => e.records)).toEqual([[span('r-0', '<message>before</message>')]])
    // C's result first: it waits behind A, as do B and D.
    await keepMessageResult(h, 'toolu_c', 'r-cres', tool)
    expect(h.ofType('export').map((e) => e.records)).toHaveLength(1)
    // A refused: its pair goes (the child logs nothing for it), and the rest after it, in order.
    await keepMessageResult(h, 'toolu_a', 'r-ares', tool, true)
    await h.responseRow({ type: 'text', text: '<message>E</message>' }, { uuid: 'r-e' })
    expect(h.ofType('export').map((e) => e.records)).toEqual([
      [span('r-0', '<message>before</message>')],
      [use('toolu_a', 'A', 'r-a'), result('toolu_a', 'r-ares', true)],
      [span('r-b', '<message>B</message>')],
      [use('toolu_c', 'C', 'r-c'), result('toolu_c', 'r-cres')],
      [span('r-d', '<message>D</message>')],
      [span('r-e', '<message>E</message>')],
    ])
  })

  test(`${tool}: a row holding a message call and a mark goes whole with the call's result, so the child reads its blocks in order`, async () => {
    const h = harness()
    await h.ready()
    const blocks = [{ type: 'text', text: '<message>first</message>' }, messageUse('toolu_r', tool, 'R'), { type: 'text', text: '<message>after</message>' }]
    await h.append('response', { type: 'assistant', role: 'assistant', content: blocks }, { uuid: 'r-row', origin: { kind: 'model', model: 'm' } })
    expect(h.ofType('export')).toEqual([])
    await keepMessageResult(h, 'toolu_r', 'r-rres', tool)
    expect(h.ofType('export').map((e) => e.records)).toEqual([
      [{ type: 'assistant', uuid: 'r-row', message: { content: blocks } }, { type: 'user', uuid: 'r-rres', message: { content: [messageResult('toolu_r')] } }],
    ])
  })

  for (const order of [['toolu_x', 'toolu_y'], ['toolu_y', 'toolu_x']]) {
    test(`${tool}: a row holding two message calls and a mark waits for both calls' results, then goes once with both (results ${order.join(' then ')})`, async () => {
      const h = harness()
      await h.ready()
      const blocks = [messageUse('toolu_x', tool, 'X'), messageUse('toolu_y', tool, 'Y'), { type: 'text', text: '<message>after both</message>' }]
      await h.append('response', { type: 'assistant', role: 'assistant', content: blocks }, { uuid: 'r-two', origin: { kind: 'model', model: 'm' } })
      await h.responseRow({ type: 'text', text: '<message>next row</message>' }, { uuid: 'r-next' })
      await keepMessageResult(h, order[0]!, `r-${order[0]}`, tool)
      expect(h.ofType('export')).toEqual([])
      await keepMessageResult(h, order[1]!, `r-${order[1]}`, tool)
      const result = (id: string) => ({ type: 'user', uuid: `r-${id}`, message: { content: [messageResult(id)] } })
      expect(h.ofType('export').map((e) => e.records)).toEqual([
        [{ type: 'assistant', uuid: 'r-two', message: { content: blocks } }, result(order[0]!), result(order[1]!)],
        [{ type: 'assistant', uuid: 'r-next', message: { content: [{ type: 'text', text: '<message>next row</message>' }] } }],
      ])
    })
  }
  }

  test('a subagent relayed message (to-human.relayed) exports live in transcript order, respects TEXT_CAP, and ignores other plugin notices (to-human.reply)', async () => {
    const h = harness()
    await h.ready()
    const data = { from: 'Fix the parser', agentId: 'agent-1', type: 'general-purpose' }
    const text = 'From subagent "Fix the parser":\n\nThe tests pass.'
    // Held behind an unsettled message call, so order is preserved.
    await h.responseRow(messageUse('toolu_m1', MESSAGE_TOOL, 'Checking.'), { uuid: 'r-m1' })
    await h.append(
      'note',
      { type: 'system', name: 'to-human.relayed', content: [{ type: 'text', text }], data },
      { uuid: 'r-rel1', origin: { kind: 'plugin', name: 'to-human' } },
    )
    // A reply notice or another plugin's notice is not exported.
    await h.append(
      'note',
      { type: 'system', name: 'to-human.reply', content: [{ type: 'text', text: 'You replied to subagent "Fix the parser":\n\nGreat.' }], data: { to: 'Fix the parser', agentId: 'agent-1', replyTo: 'r-rel1' } },
      { uuid: 'r-rep1', origin: { kind: 'plugin', name: 'to-human' } },
    )
    await h.append(
      'note',
      { type: 'system', name: 'to-human.relayed', content: [{ type: 'text', text: 'Spoofed' }], data },
      { uuid: 'r-spoof', origin: { kind: 'plugin', name: 'other' } },
    )
    expect(h.ofType('export')).toEqual([])
    await keepMessageResult(h, 'toolu_m1', 'r-m1res', MESSAGE_TOOL)
    expect(h.ofType('export').map((e) => e.records)).toEqual([
      [
        { type: 'assistant', uuid: 'r-m1', message: { content: [messageUse('toolu_m1', MESSAGE_TOOL, 'Checking.')] } },
        { type: 'user', uuid: 'r-m1res', message: { content: [messageResult('toolu_m1')] } },
      ],
      [
        { type: 'system', subtype: 'informational', uuid: 'r-rel1', content: text, pluginRow: { plugin: 'to-human', name: 'to-human.relayed', data } },
      ],
    ])
    // A relayed message past TEXT_CAP is left to the Stop hook.
    await h.append(
      'note',
      { type: 'system', name: 'to-human.relayed', content: [{ type: 'text', text: 'x'.repeat(70_000) }], data },
      { uuid: 'r-long', origin: { kind: 'plugin', name: 'to-human' } },
    )
    expect(h.ofType('export')).toHaveLength(2)
  })

  test('a message call whose result the bridge never sees holds a bounded number of exports, then lets them go in order, its row first with the results it has', async () => {
    const h = harness()
    await h.ready()
    await h.responseRow(messageUse('toolu_lost', MESSAGE_TOOL, 'its result was refused beneath'), { uuid: 'r-lost' })
    for (let i = 0; i < 51; i++) {
      await h.responseRow({ type: 'text', text: `<message>${i}</message>` }, { uuid: `r-${i}` })
    }
    expect(h.ofType('export').map((e) => (e.records as { uuid: string }[]).map((r) => r.uuid))).toEqual([['r-lost'], ...Array.from({ length: 51 }, (_, i) => [`r-${i}`])])
    expect(h.logs.some((l) => l.includes('toolu_lost') && l.includes('Stop hook'))).toBe(true)
    await h.responseRow({ type: 'text', text: '<message>later</message>' }, { uuid: 'r-later' })
    expect(h.ofType('export').map((e) => (e.records as { uuid: string }[])[0]!.uuid).at(-1)).toBe('r-later')
  })

  test('a message call whose result the bridge never sees, followed only by message calls, holds at most the bound, then the queue flows in order', async () => {
    const h = harness()
    await h.ready()
    await h.responseRow(messageUse('toolu_missed', MESSAGE_TOOL, 'its result was refused beneath'), { uuid: 'r-missed' })
    for (let i = 0; i < 60; i++) {
      await h.responseRow(messageUse(`toolu_m${i}`, i % 2 === 0 ? MESSAGE_TOOL : MAWS_MESSAGE_TOOL, `message ${i}`), { uuid: `r-m${i}` })
      await keepMessageResult(h, `toolu_m${i}`, `r-m${i}res`, i % 2 === 0 ? MESSAGE_TOOL : MAWS_MESSAGE_TOOL)
    }
    const uuids = h.ofType('export').map((e) => (e.records as { uuid: string }[]).map((r) => r.uuid))
    expect(uuids).toEqual([['r-missed'], ...Array.from({ length: 60 }, (_, i) => [`r-m${i}`, `r-m${i}res`])])
    expect(h.logs.some((l) => l.includes('r-missed') && l.includes('toolu_missed') && l.includes('Stop hook'))).toBe(true)
  })

  test("a message past the events' cap holds nothing after it: it is the Stop hook's, the exception the design allows", async () => {
    const h = harness()
    await h.ready()
    await h.responseRow(messageUse('toolu_big', MESSAGE_TOOL, 'x'.repeat(TEXT_CAP + 1)), { uuid: 'r-big' })
    await h.responseRow({ type: 'text', text: '<message>after the long one</message>' }, { uuid: 'r-next' })
    expect(h.ofType('export').map((e) => (e.records as { uuid: string }[])[0]!.uuid)).toEqual(['r-next'])
  })

  test("a message past the events' cap is left to the Stop hook's export, in either row order, and said so in the debug log", async () => {
    const h = harness()
    await h.ready()
    const long = 'x'.repeat(TEXT_CAP + 1)
    await h.responseRow(messageUse('toolu_l1', MESSAGE_TOOL, long), { uuid: 'r-l1' })
    await keepMessageResult(h, 'toolu_l1', 'r-l1res')
    await keepMessageResult(h, 'toolu_l2', 'r-l2res', MAWS_MESSAGE_TOOL)
    await h.responseRow(messageUse('toolu_l2', MAWS_MESSAGE_TOOL, long), { uuid: 'r-l2' })
    expect(h.ofType('export')).toEqual([])
    expect(['r-l1', 'r-l2'].map((u) => h.logs.some((l) => l.includes(u) && l.includes('Stop hook')))).toEqual([true, true])
  })

  test("a message call whose result never came, and a message tool's call in a subagent, are not exported", async () => {
    const h = harness()
    await h.ready()
    await h.responseRow(messageUse('toolu_open', MESSAGE_TOOL, 'still running'), { uuid: 'r-open' })
    await h.responseRow(messageUse('toolu_sub', MESSAGE_TOOL, 'from a subagent'), { uuid: 'r-sub', agentId: 'a7' })
    await h.append('tool-result', { type: 'user', role: 'user', content: [messageResult('toolu_sub', true)] }, { uuid: 'r-subres', agentId: 'a7', origin: { kind: 'tool', tool: MESSAGE_TOOL } })
    expect(h.ofType('export')).toEqual([])
  })

  test("a blocking ask, an async one whose result never came, and another tool's result are not exported", async () => {
    const h = harness()
    await h.ready()
    await h.responseRow(askUse('toolu_b', false), { uuid: 'r-b' })
    await askResult(h, 'toolu_b', 'r-bres')
    await h.responseRow(askUse('toolu_open', true), { uuid: 'r-open' })
    await h.resultRow('toolu_bash', 'a Bash result')
    expect(h.ofType('export')).toEqual([])
  })

  // An answer's rows as the engine hands them to session.append: a prompt
  // row's text as kept, an attachment's as rendered (live, 2.1.300–302).
  const PLUGIN_PROMPT = `The ${PLUGIN} plugin sent a message:\n`
  const PLUGIN_FRAMING = "\n\nThis is how Claude Code surfaces a prompt a plugin submits between turns — it starts this turn in the user's place. Address the message above."
  const answer = (id: string) => deliveryText(id, 'The user answered: "Which fruit?"="Mango".')
  const steer = (id: string) =>
    `[MAWS ask ${id}] The user answered the questions you asked:\n1. Proceed? — Yes\n\`\`\`json\n${JSON.stringify({ status: 'answered', askId: id, answers: [] }, null, 2)}\n\`\`\``
  const midTurn = (prompt: string) =>
    `<system-reminder>\nThe user sent a new message while you were working:\n${prompt}\n\nThis is how Claude Code surfaces messages the user sends mid-turn — within the running turn, often alongside the next tool result, rather than as a separate conversation turn. Address the message above as you continue this turn.\n</system-reminder>`
  const prompt = (h: ReturnType<typeof harness>, text: string, uuid: string, origin: Record<string, unknown>, agentId?: string) =>
    h.append('prompt', { type: 'user', role: 'user', content: [{ type: 'text', text }] }, { uuid, origin, agentId })
  const context = (h: ReturnType<typeof harness>, text: string, uuid: string, name = 'hook_additional_context') =>
    h.append('hook-context', { type: 'attachment', name, role: 'user', isMeta: true, content: [{ type: 'text', text }] }, { uuid, origin: { kind: 'plugin', event: 'tool.call' } })
  const queued = (h: ReturnType<typeof harness>, text: string, uuid: string, render = midTurn) =>
    h.append('delivery', { type: 'attachment', name: 'queued_command', role: 'user', isMeta: true, content: [{ type: 'text', text: render(text) }] }, { uuid, origin: { kind: 'composer' } })
  const contextOf = (...entries: string[]) => `<system-reminder>\ntool.call hook additional context: ${entries.join('\n')}\n</system-reminder>`
  const exported = (h: ReturnType<typeof harness>) => h.ofType('export').map((e) => e.records)

  test("each row that may answer an ask goes to the child as it is kept, in the transcript's shape: the plugin's answer as a prompt or as context, MAWS's steer as a prompt or taken mid-turn", async () => {
    const h = harness()
    await h.ready()
    const submitted = `${PLUGIN_PROMPT}${answer('toolu_a1')}${PLUGIN_FRAMING}`
    await prompt(h, submitted, 'r-plugin', { kind: 'plugin', name: PLUGIN })
    await context(h, contextOf("another hook's line", answer('toolu_a2'), answer('toolu_a3')), 'r-context')
    await prompt(h, steer('toolu_m1'), 'r-steer', { kind: 'composer' })
    await queued(h, steer('toolu_m2'), 'r-queued')
    expect(exported(h)).toEqual([
      [{ type: 'user', uuid: 'r-plugin', origin: { kind: 'plugin', name: PLUGIN }, message: { content: [{ type: 'text', text: submitted }] } }],
      [{ type: 'attachment', uuid: 'r-context', attachment: { type: 'hook_additional_context', content: [`another hook's line\n${answer('toolu_a2')}\n${answer('toolu_a3')}`] } }],
      [{ type: 'user', uuid: 'r-steer', origin: { kind: 'human' }, message: { content: [{ type: 'text', text: steer('toolu_m1') }] } }],
      [{ type: 'attachment', uuid: 'r-queued', attachment: { type: 'queued_command', commandMode: 'prompt', prompt: steer('toolu_m2'), origin: { kind: 'human' } } }],
    ])
  })

  test('a mid-turn message that quotes a steer goes whole, never cut down to the steer it quotes: the child reads it as the human wrote it', async () => {
    const h = harness()
    await h.ready()
    const quoting = `Is this what MAWS sent?\n${steer('toolu_m5')}\nIt looks wrong to me.`
    await queued(h, quoting, 'r-quote')
    expect(exported(h)).toEqual([[{ type: 'attachment', uuid: 'r-quote', attachment: { type: 'queued_command', commandMode: 'prompt', prompt: quoting, origin: { kind: 'human' } } }]])
  })

  test("an attachment the engine's exact framing does not give back, or whose rendering holds an escape, is the Stop hook's, said in the debug log", async () => {
    const h = harness()
    await h.ready()
    // The engine writes `&lt;` for a system-reminder tag in a hook's context
    // (its ROe), in another sender's prompt and in an id'd reminder; a literal
    // one the human typed reads the same.
    await context(h, contextOf(deliveryText('toolu_a4', 'The user answered: "How?"="wrap it in &lt;system-reminder> tags".')), 'r-escaped')
    await queued(h, steer('toolu_m6').replace('Yes', 'Yes &lt;/system-reminder&gt;'), 'r-qescaped')
    await queued(h, steer('toolu_m7'), 'r-idwrapped', (p) => `<system-reminder id="0123456789abcdef">\n${p}\n</system-reminder id="0123456789abcdef">`)
    await context(h, answer('toolu_a5'), 'r-bare')
    expect(exported(h)).toEqual([])
    expect(['r-escaped', 'r-qescaped', 'r-idwrapped', 'r-bare'].map((u) => h.logs.some((l) => l.includes(u) && l.includes('Stop hook')))).toEqual([true, true, true, true])
  })

  test("an unrelated prompt or attachment, a subagent's answer, and an answer past the events' cap are not exported", async () => {
    const h = harness()
    await h.ready()
    await prompt(h, 'go on with the parser', 'r-go', { kind: 'composer' })
    await context(h, '<system-reminder>\nUserPromptSubmit hook additional context: the branch is main\n</system-reminder>', 'r-ctx')
    await context(h, answer('toolu_a1'), 'r-other', 'hook_success')
    await queued(h, 'and also the lexer', 'r-midturn')
    await prompt(h, steer('toolu_m3'), 'r-sub', { kind: 'composer' }, 'a7')
    await prompt(h, steer('toolu_m4') + 'x'.repeat(TEXT_CAP), 'r-long', { kind: 'composer' })
    expect(h.ofType('export')).toEqual([])
    expect(h.logs.some((l) => l.includes('r-long'))).toBe(true)
  })
})

describe('row notices and the cut', () => {
  const notices = (h: ReturnType<typeof harness>) =>
    h.events().filter((e) => e.type === 'block-row' || e.type === 'row-seen').map((e) => `${String(e.type)}:${String(e.uuid)}`)

  test("every row is noticed once it is written (its append resolved), once: a response row by its block-row, any other by row-seen, with its loop and door", async () => {
    const h = harness()
    await h.ready()
    let posted: string[] = []
    const next = async (inner: Record<string, unknown>) => {
      await h.settle()
      posted = notices(h)
      return { message: inner.message, uuid: inner.uuid }
    }
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: 'Hi' }], async () => {
      await h.append('response', { type: 'assistant', role: 'assistant', content: [{ type: 'text', text: 'Hi' }] }, { uuid: 'r-text', origin: { kind: 'model', model: 'm' }, next })
      expect(posted).toEqual([])
      expect(notices(h)).toEqual(['block-row:r-text'])
    })
    await h.append('tool-result', { type: 'user', role: 'user', content: [{ type: 'tool_result', tool_use_id: 'toolu_1', content: 'ok' }] }, { uuid: 'r-res', next })
    expect(posted).toEqual(['block-row:r-text'])
    await h.append('attachment', { type: 'attachment', name: 'nested_memory', role: 'user', content: [] }, { uuid: 'r-att', agentId: 'a7' })
    await h.append('prompt', { type: 'user', role: 'user', content: [{ type: 'text', text: 'go' }] }, { uuid: 'r-prompt' })
    expect(notices(h)).toEqual(['block-row:r-text', 'row-seen:r-res', 'row-seen:r-att', 'row-seen:r-prompt'])
    expect(h.ofType('row-seen')).toEqual([
      expect.objectContaining({ uuid: 'r-res', agentId: null, door: 'tool-result' }),
      expect.objectContaining({ uuid: 'r-att', agentId: 'a7', door: 'attachment' }),
      expect.objectContaining({ uuid: 'r-prompt', agentId: null, door: 'prompt' }),
    ])
  })

  test("notice order is write order: an append the engine began first but wrote second is noticed second (2.1.300: a session's first prompt, written after the attachments announced after it)", async () => {
    const h = harness()
    await h.ready()
    let writePrompt: () => void = () => undefined
    const prompt = h.append('prompt', { type: 'user', role: 'user', content: [{ type: 'text', text: 'go' }] }, {
      uuid: 'r-prompt',
      next: (inner) => new Promise((resolve) => (writePrompt = () => resolve({ message: inner.message, uuid: inner.uuid }))),
    })
    await h.append('attachment', { type: 'attachment', name: 'environment', role: 'user', content: [] }, { uuid: 'r-env' })
    writePrompt()
    await prompt
    await h.settle()
    expect(notices(h)).toEqual(['row-seen:r-env', 'row-seen:r-prompt'])
  })

  test("a step's end follows every block-row of its step: one the engine appends after the request's result (a refusal or truncation row it withheld) holds the end until it is named", async () => {
    const h = harness()
    await h.ready()
    const order = () => h.events().filter((e) => e.type === 'block-row' || (e.type === 'step' && e.phase === 'end')).map((e) => `${String(e.type)}:${String(e.step)}`)
    // The usual path: the row is appended while the request streams.
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: 'a' }], async () => {
      await h.responseRow({ type: 'text', text: 'a' }, { uuid: 'r-a' })
    })
    expect(order()).toEqual(['block-row:0', 'step:0'])
    // A row withheld until the stream is done.
    await h.step({ turnId: 't1', index: 1, model: 'm', messageCount: 3 }, [{ kind: 'text', index: 0, text: 'b' }, { kind: 'tool', index: 1, id: 'toolu_1', name: 'Bash' }], async () => {
      await h.responseRow({ type: 'text', text: 'b' }, { uuid: 'r-b' })
    })
    expect(order()).toEqual(['block-row:0', 'step:0', 'block-row:1'])
    await h.responseRow({ type: 'tool_use', id: 'toolu_1', name: 'Bash', input: {} }, { uuid: 'r-tool' })
    expect(order()).toEqual(['block-row:0', 'step:0', 'block-row:1', 'block-row:1', 'step:1'])
  })

  test("a step's held end goes out after STEP_END_WAIT_MS with a block whose row never came, or before the loop's next request, whichever is first", async () => {
    const h = harness()
    await h.ready()
    const ends = () => h.ofType('step').map((e) => `${String(e.phase)}:${String(e.step)}`)
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: 'cut short' }])
    expect(ends()).toEqual(['start:0'])
    await h.fire(STEP_END_WAIT_MS)
    expect(ends()).toEqual(['start:0', 'end:0'])
    // Its block, with no row, is in no later resync.
    h.children[0]!.end()
    await h.settle()
    h.timers.find((t) => t.kind === 'after' && t.ms === 0 && !t.cancelled)!.fn()
    await h.settle()
    h.children[1]!.write(hello(SID, SOCK, undefined, 'n1'))
    await h.settle()
    expect(h.ofType('resync').at(-1)!.streaming).toEqual([])
    await h.step({ turnId: 't1', index: 1, model: 'm', messageCount: 3 }, [{ kind: 'text', index: 0, text: 'again' }])
    await h.step({ turnId: 't1', index: 2, model: 'm', messageCount: 5 }, [])
    expect(ends()).toEqual(['start:0', 'end:0', 'start:1', 'end:1', 'start:2', 'end:2'])
    await h.fire(STEP_END_WAIT_MS)
    expect(ends()).toEqual(['start:0', 'end:0', 'start:1', 'end:1', 'start:2', 'end:2'])
  })

  test("once a step's end is out, its pairing is closed: a row of it that comes later is named by row-seen, after a timed-out hold or an end the turn's completion released", async () => {
    const h = harness()
    await h.ready()
    const named = () => h.events().filter((e) => e.type === 'block-row' || e.type === 'row-seen' || (e.type === 'step' && e.phase === 'end')).map((e) => `${String(e.type)}:${String(e.uuid ?? e.step)}`)
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: 'late' }])
    await h.fire(STEP_END_WAIT_MS)
    await h.responseRow({ type: 'text', text: 'late' }, { uuid: 'late-row' })
    expect(named()).toEqual(['step:0', 'row-seen:late-row'])
    await h.step({ turnId: 't1', index: 1, model: 'm', messageCount: 3 }, [{ kind: 'text', index: 0, text: 'ended' }])
    await h.complete('t1')
    await h.responseRow({ type: 'text', text: 'ended' }, { uuid: 'after-turn' })
    expect(named()).toEqual(['step:0', 'row-seen:late-row', 'step:1', 'row-seen:after-turn'])
  })

  test('a response row whose block never streamed (a server tool) is noticed by row-seen; a queue record, no row of the conversation, by none', async () => {
    const h = harness()
    await h.ready()
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: 'a' }], async () => {
      await h.responseRow({ type: 'server_tool_use', id: 'srv_1', name: 'web_search' }, { uuid: 'r-srv' })
      await h.responseRow({ type: 'text', text: 'a' }, { uuid: 'r-a' })
    })
    await h.append('queue', { type: 'user', role: 'user', content: [{ type: 'text', text: 'later' }] }, { uuid: 'q-1' })
    expect(notices(h)).toEqual(['row-seen:r-srv', 'block-row:r-a'])
  })

  test("a hook's success with nothing to say, which the engine raises but never writes to the transcript, is named by none; one with text is", async () => {
    const h = harness()
    await h.ready()
    await h.append('hook-context', { type: 'attachment', name: 'hook_success', role: 'user', content: [] }, { uuid: 'r-empty' })
    await h.append('hook-context', { type: 'attachment', name: 'hook_success', role: 'user', content: [{ type: 'text', text: ' ' }] }, { uuid: 'r-blank' })
    await h.append('hook-context', { type: 'attachment', name: 'hook_success', role: 'user', content: [{ type: 'text', text: 'context' }] }, { uuid: 'r-said' })
    await h.append('hook-context', { type: 'attachment', name: 'hook_permission_decision', role: 'user', content: [] }, { uuid: 'r-mark' })
    expect(notices(h)).toEqual(['row-seen:r-said', 'row-seen:r-mark'])
  })

  test("another plugin's own append (door note), which a hook beneath may refuse, is noticed once it is kept, and never when refused", async () => {
    const h = harness()
    await h.ready()
    let before: string[] = []
    await h.append('note', { type: 'user', role: 'user', content: [{ type: 'text', text: 'n' }] }, {
      uuid: 'r-note',
      next: async (inner) => {
        await h.settle()
        before = notices(h)
        return { message: inner.message, uuid: inner.uuid }
      },
    })
    await h.append('note', { type: 'user', role: 'user', content: [{ type: 'text', text: 'm' }] }, { uuid: 'r-refused', next: async () => ({ deny: 'no' }) })
    expect(before).toEqual([])
    expect(notices(h)).toEqual(['row-seen:r-note'])
  })

  test("the bridge's own steer row, which its hook does not see, is noticed from the append's returned uuid", async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.command({ op: 'steer', text: 'also print the date' })
    expect(h.ofType('row-seen')).toEqual([expect.objectContaining({ uuid: 'row-1', agentId: null, door: 'note' })])
  })

  test("every resync carries the cut, each loop's last notice (main null when the loop had no rows); a /clear starts it anew", async () => {
    const h = harness()
    await h.ready()
    expect(h.ofType('resync')[0]).toMatchObject({ cut: { main: null } })
    await h.append('prompt', { type: 'user', role: 'user', content: [{ type: 'text', text: 'go' }] }, { uuid: 'r-1' })
    await h.append('attachment', { type: 'attachment', name: 'x', role: 'user', content: [] }, { uuid: 'r-sub', agentId: 'a7' })
    await h.append('tool-result', { type: 'user', role: 'user', content: [{ type: 'tool_result', tool_use_id: 't', content: 'ok' }] }, { uuid: 'r-2' })
    h.children[0]!.write(hello())
    await h.settle()
    expect(h.ofType('resync').at(-1)).toMatchObject({ cut: { main: 'r-2', a7: 'r-sub' } })
    h.setSession('5b000002-0000-4000-8000-00000000005b')
    await h.hook('session.end')(h.engine, { reason: 'clear' }, async () => undefined)
    for (let i = 0; i < 5; i++) {
      await h.fire(100)
    }
    h.children.at(-1)!.write(hello('5b000002-0000-4000-8000-00000000005b', '/tmp/s/bridge/5b000002-0000-4000-8000-00000000005b.sock'))
    await h.settle()
    expect(h.ofType('resync').at(-1)).toMatchObject({ cut: { main: null } })
    expect(Object.keys(h.ofType('resync').at(-1)!.cut as object)).toEqual(['main'])
  })
})

describe("a compaction's rows, which no session.append raises", () => {
  const notices = (h: ReturnType<typeof harness>) =>
    h.events().filter((e) => e.type === 'block-row' || e.type === 'row-seen').map((e) => `${String(e.type)}:${String(e.uuid)}`)
  const prompt = (h: ReturnType<typeof harness>, uuid: string) =>
    h.append('prompt', { type: 'user', role: 'user', content: [{ type: 'text', text: 'go' }] }, { uuid })
  /** A compaction's result as the engine hands it (2.1.301): its summary first, carrying the summary row's uuid as its handle. */
  const result = (summary: string) => ({ messages: [{ role: 'user' as const, text: 'This session is being continued…', toolUses: [], handle: summary }], tokensBefore: 900, tokensAfter: 100 })
  /** The poster's reads of the transcript, each a poll apart. */
  const poll = (h: ReturnType<typeof harness>) => h.fire(ROWS_POLL_MS)

  test("the bridge's compaction: the rows past the cut that no notice named are each named by row-seen (door compaction), in disk order, once its summary row is on disk and a poll later; ahead of its end and of anything later, which waits", async () => {
    const h = harness()
    await h.ready()
    await prompt(h, 'p0')
    h.disk.main = ['p0']
    const r = await h.command({ op: 'compact' })
    h.compactions[0]!.finish(result('sum'))
    await h.settle()
    // The next turn's prompt, named meanwhile: behind the compaction's rows.
    await prompt(h, 'p1')
    expect(h.rowReads[0]).toEqual({ loop: 'main', after: 'p0', socketPath: SOCK })
    expect(notices(h)).toEqual(['row-seen:p0'])
    expect(h.ofType('compact').map((e) => e.phase)).toEqual(['start'])
    h.disk.main = ['p0', 'bound', 'sum']
    await poll(h)
    expect(notices(h)).toEqual(['row-seen:p0'])
    // A poll later the batch is whole; p1, named already, is no compaction row.
    h.disk.main = ['p0', 'bound', 'sum', 'env', 'model', 'p1']
    await poll(h)
    const order = h.events().filter((e) => e.type === 'row-seen' || e.type === 'compact').map((e) => (e.type === 'compact' ? `compact:${String(e.phase)}` : String(e.uuid)))
    expect(order).toEqual(['p0', 'compact:start', 'bound', 'sum', 'env', 'model', 'compact:end', 'p1'])
    expect(h.ofType('row-seen').slice(1, 5)).toEqual(['bound', 'sum', 'env', 'model'].map((uuid) => expect.objectContaining({ uuid, agentId: null, door: 'compaction' })))
    expect(h.ofType('compact').at(-1)).toMatchObject({ phase: 'end', id: r.id, tokensAfter: 100 })
    // The cut is the last notice in the stream's order: p1's.
    h.children[0]!.write(hello())
    await h.settle()
    expect(h.ofType('resync').at(-1)).toMatchObject({ cut: { main: 'p1' } })
  })

  test("with nothing after it, the cut moves to the compaction's last row; a row named again later is not named twice", async () => {
    const h = harness()
    await h.ready()
    await prompt(h, 'p0')
    h.disk.main = ['p0', 'bound', 'sum', 'env']
    await h.command({ op: 'compact' })
    h.compactions[0]!.finish(result('sum'))
    await h.settle()
    await poll(h)
    expect(notices(h)).toEqual(['row-seen:p0', 'row-seen:bound', 'row-seen:sum', 'row-seen:env'])
    h.children[0]!.write(hello())
    await h.settle()
    expect(h.ofType('resync').at(-1)).toMatchObject({ cut: { main: 'env' } })
    // A second compaction reads past the first's last row.
    h.disk.main.push('bound2', 'sum2')
    await h.command({ op: 'compact' })
    h.compactions[1]!.finish(result('sum2'))
    await h.settle()
    await poll(h)
    expect(h.rowReads.at(-1)).toMatchObject({ after: 'env' })
    expect(notices(h).slice(4)).toEqual(['row-seen:bound2', 'row-seen:sum2'])
  })

  test("a compaction this plugin did not start (the person's /compact, through session.compact) is named the same way, a subagent's in its own loop; a precompute, a skipped one, and one whose rows the engine raised (an auto compaction's) read nothing or name nothing more", async () => {
    const h = harness()
    await h.ready()
    await prompt(h, 'p0')
    const compact = (e: Record<string, unknown>, answer: Record<string, unknown>) =>
      h.hook('session.compact', { trigger: e.trigger })(h.engine, { messages: [], ...e }, async () => answer) as Promise<Record<string, unknown>>
    h.disk.main = ['p0', 'bound', 'sum', 'caveat', 'cmd', 'stdout', 'env']
    expect(await compact({ trigger: 'manual' }, result('sum'))).toEqual(result('sum'))
    await h.settle()
    await poll(h)
    expect(notices(h)).toEqual(['row-seen:p0', 'row-seen:bound', 'row-seen:sum', 'row-seen:caveat', 'row-seen:cmd', 'row-seen:stdout', 'row-seen:env'])
    const reads = h.rowReads.length
    await compact({ trigger: 'precompute' }, result('pre'))
    await compact({ trigger: 'manual' }, { skip: 'a hook said no' })
    await h.settle()
    await poll(h)
    expect(h.rowReads.length).toBe(reads)
    // An auto compaction: the engine raises its rows, each named by its append.
    await compact({ trigger: 'auto' }, result('sum3'))
    await h.append('compaction', { type: 'system', name: 'compact_boundary', content: [] }, { uuid: 'bound3' })
    await h.append('compaction', { type: 'user', role: 'user', content: [{ type: 'text', text: 'summary' }] }, { uuid: 'sum3' })
    h.disk.main.push('bound3', 'sum3')
    await poll(h)
    await poll(h)
    expect(notices(h).slice(7)).toEqual(['row-seen:bound3', 'row-seen:sum3'])
    expect(h.ofType('row-seen').slice(7).map((e) => e.door)).toEqual(['compaction', 'compaction'])
    // A subagent's loop: its own cut, its own transcript, its id.
    await h.append('attachment', { type: 'attachment', name: 'x', role: 'user', content: [] }, { uuid: 's0', agentId: 'a7' })
    h.disk.a7 = ['s0', 's-bound', 's-sum']
    await compact({ trigger: 'auto', agentId: 'a7' }, result('s-sum'))
    await h.settle()
    await poll(h)
    expect(h.rowReads.at(-1)).toMatchObject({ loop: 'a7', after: 's0' })
    expect(h.ofType('row-seen').slice(-2)).toEqual(['s-bound', 's-sum'].map((uuid) => expect.objectContaining({ uuid, agentId: 'a7', door: 'compaction' })))
  })

  test("another plugin's compaction (doperpowers' compact tool, its $.session.compact) reaches the bridge through its session.compact hook, and is named ahead of the resume prompt that plugin submits after it", async () => {
    const h = harness()
    await h.ready()
    await prompt(h, 'p0')
    h.disk.main = ['p0']
    // The compact mod's call raises session.compact through every plugin's
    // hooks but its own: the bridge, sminos's, sees it as it sees /compact.
    const fromDoperpowers = Object.assign(async () => result('sum'), { origin: { kind: 'tool', plugin: 'doperpowers' } })
    expect(await h.hook('session.compact', { trigger: 'manual' })(h.engine, { trigger: 'manual', messages: [] }, fromDoperpowers)).toEqual(result('sum'))
    await prompt(h, 'resume')
    h.disk.main = ['p0', 'bound', 'sum', 'env', 'resume']
    await poll(h)
    await poll(h)
    expect(notices(h)).toEqual(['row-seen:p0', 'row-seen:bound', 'row-seen:sum', 'row-seen:env', 'row-seen:resume'])
  })

  test('rows not on disk within ROWS_POLLS reads are left unnamed, and what the hold kept goes out; with no cut yet nothing is held', async () => {
    const h = harness()
    await h.start()
    // Before the first hello, the main loop of a reloaded session has no cut: nothing to read past.
    compacted(null, result('early').messages)
    h.children[0]!.write(hello())
    await h.settle()
    await prompt(h, 'p0')
    // A result whose summary has no handle (a hook answered with messages of its own): nothing says when its rows are in.
    const built = [{ role: 'user' as const, text: 'a summary of its own', toolUses: [] }]
    compacted(null, built)
    await h.settle()
    expect(h.rowReads.length).toBe(0)
    h.disk.main = ['p0']
    compacted(null, result('sum').messages)
    await prompt(h, 'p1')
    for (let i = 0; i < ROWS_POLLS; i++) {
      await poll(h)
    }
    expect(h.rowReads.length).toBe(ROWS_POLLS)
    expect(notices(h)).toEqual(['row-seen:p0', 'row-seen:p1'])
  })

  test("a hello during the hold: the new child's resync comes first, then the compaction's rows while the cut is still where they begin; a later notice that moved the cut drops them (the resync's cut covers them)", async () => {
    const h = harness()
    await h.ready()
    await prompt(h, 'p0')
    h.disk.main = ['p0']
    compacted(null, result('sum').messages)
    await h.settle()
    h.children[0]!.write(hello())
    await h.settle()
    h.disk.main = ['p0', 'bound', 'sum']
    await poll(h)
    await poll(h)
    const tail = h.events().slice(-4).map((e) => `${e.type}${e.uuid === undefined ? '' : `:${String(e.uuid)}`}`)
    expect(tail).toEqual(['session', 'resync', 'row-seen:bound', 'row-seen:sum'])
    // Again, with a later row named before the hello: its cut covers the compaction's rows.
    h.disk.main.push('bound2', 'sum2', 'p2')
    compacted(null, result('sum2').messages)
    await prompt(h, 'p2')
    h.children[0]!.write(hello())
    await h.settle()
    await poll(h)
    await poll(h)
    expect(h.ofType('resync').at(-1)).toMatchObject({ cut: { main: 'p2' } })
    expect(notices(h).slice(-1)).toEqual(['row-seen:sum'])
    expect(h.events().at(-1)).toMatchObject({ type: 'resync' })
  })

  test('with the poster behind, two compactions and a response row between them all on disk before the first hold runs: each hold names only the rows before the first a notice queued behind it names', async () => {
    const h = harness({ hold: true })
    await h.ready()
    // The hello's post is held: everything after it queues.
    await prompt(h, 'p0')
    compacted(null, result('s1').messages)
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: 'Hi' }], async () => {
      await h.responseRow({ type: 'text', text: 'Hi' }, { uuid: 'r' })
    })
    compacted(null, result('s2').messages)
    h.disk.main = ['p0', 'b1', 's1', 'r', 'b2', 's2']
    for (let i = 0; i < 10; i++) {
      h.posts.forEach((p) => p.release())
      await poll(h)
    }
    expect(notices(h)).toEqual(['row-seen:p0', 'row-seen:b1', 'row-seen:s1', 'block-row:r', 'row-seen:b2', 'row-seen:s2'])
    h.children[0]!.write(hello())
    await h.settle()
    // The session's start is answered; the resync follows in a post of its own.
    h.posts.forEach((p) => p.release())
    await h.settle()
    expect(h.ofType('resync').at(-1)).toMatchObject({ cut: { main: 's2' } })
  })

  test("a row named before the hold stays named whatever traffic comes before or after it (another loop's, or the loop's own queued behind the hold): the compaction's rows are named once, and no row twice", async () => {
    const h = harness()
    await h.ready()
    await prompt(h, 'p0')
    // Named before the hold, though the engine wrote it past the cut (its write order).
    await prompt(h, 'a')
    // A subagent's notices, more than any bound keeps, before the hold.
    for (let i = 0; i < 1_001; i++) {
      await h.append('attachment', { type: 'attachment', name: 'x', role: 'user', content: [] }, { uuid: `s${i}`, agentId: 'a7' })
    }
    await prompt(h, 'z')
    h.disk.main = ['p0', 'z', 'a', 'bound', 'sum', 'm0', 'm1']
    compacted(null, result('sum').messages)
    // The loop's own notices queued behind the hold, more than its bound keeps; the first two are on disk.
    const later = Array.from({ length: 202 }, (_, i) => `m${i}`)
    for (const uuid of later) {
      await prompt(h, uuid)
    }
    await poll(h)
    await poll(h)
    const main = h.ofType('row-seen').filter((e) => e.agentId === null).map((e) => String(e.uuid))
    expect(main).toEqual(['p0', 'a', 'z', 'bound', 'sum', ...later])
    expect(h.ofType('row-seen').filter((e) => e.door === 'compaction').map((e) => e.uuid)).toEqual(['bound', 'sum'])
  })

  test("two compactions with nothing of their loop named between them share an anchor: the second reads past the first's rows, and the cut moves to its own last row", async () => {
    const h = harness()
    await h.ready()
    await prompt(h, 'p0')
    h.disk.main = ['p0']
    compacted(null, result('s1').messages)
    compacted(null, result('s2').messages)
    h.disk.main.push('b1', 's1')
    await poll(h)
    await poll(h)
    expect(notices(h)).toEqual(['row-seen:p0', 'row-seen:b1', 'row-seen:s1'])
    h.disk.main.push('b2', 's2')
    await poll(h)
    await poll(h)
    expect(notices(h)).toEqual(['row-seen:p0', 'row-seen:b1', 'row-seen:s1', 'row-seen:b2', 'row-seen:s2'])
    h.children[0]!.write(hello())
    await h.settle()
    expect(h.ofType('resync').at(-1)).toMatchObject({ cut: { main: 's2' } })
    expect(h.rowReads.at(-1)).toMatchObject({ after: 's1' })
  })

  test("two holds at a subagent's cut with a notice of it queued behind them: the rows the first names count as named for the second, though the cut is that notice's and the subagent stopped in between", async () => {
    const h = harness({ hold: true })
    await h.ready()
    const attachment = (uuid: string) => h.append('attachment', { type: 'attachment', name: 'x', role: 'user', content: [] }, { uuid, agentId: 'a7' })
    await attachment('q0')
    compacted('a7', result('s1').messages)
    compacted('a7', result('s2').messages)
    await attachment('r')
    h.disk.a7 = ['q0', 'b1', 's1', 'b2', 's2', 'r']
    // The hello's post, then q0's; the first hold runs, and the post of what it named is held.
    h.posts[0]!.release()
    await h.settle()
    h.posts[1]!.release()
    await poll(h)
    await poll(h)
    expect(h.posts).toHaveLength(3)
    await h.hook('classic.SubagentStop', { hook_event_name: 'SubagentStop' })(h.engine, { hook_event_name: 'SubagentStop', agent_id: 'a7', agent_type: 'Explore' }, async () => ({}))
    for (let i = 0; i < 6; i++) {
      h.posts.forEach((p) => p.release())
      await poll(h)
    }
    expect(notices(h)).toEqual(['row-seen:q0', 'row-seen:b1', 'row-seen:s1', 'row-seen:b2', 'row-seen:s2', 'row-seen:r'])
  })
})

describe('the seed: each loop cut at load', () => {
  /** A module loaded into a session that already had its conversation (a reload, a resume). */
  const RELOADED = { messages: [{ role: 'user', text: 'earlier' }] }
  const notices = (h: ReturnType<typeof harness>) =>
    h.events().filter((e) => e.type === 'block-row' || e.type === 'row-seen').map((e) => `${String(e.type)}:${String(e.uuid)}`)
  const streamed = (h: ReturnType<typeof harness>, turnId: string) => h.events().filter((e) => (e.type === 'chunk' || e.type === 'step') && e.turnId === turnId)
  /** A model request whose chunks come as the test releases them, with its hook's iteration running meanwhile. */
  const openStep = (h: ReturnType<typeof harness>, e: Record<string, unknown>) => {
    const queued: Record<string, unknown>[] = []
    let wake: (() => void) | undefined
    let isDone = false
    const result = { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'end_turn', usage: null }
    const next = () => {
      const g = (async function* () {
        for (;;) {
          const c = queued.shift()
          if (c !== undefined) {
            yield c
            continue
          }
          if (isDone) {
            return result
          }
          await new Promise<void>((resolve) => (wake = resolve))
        }
      })() as AsyncGenerator<Record<string, unknown>, unknown> & { result: Promise<unknown> }
      g.result = Promise.resolve(result)
      return g
    }
    const gen = h.hook('turn.step', e)(h.engine, e, next) as AsyncGenerator<Record<string, unknown>, unknown>
    const drained = (async () => {
      for (;;) {
        if ((await gen.next()).done) {
          return
        }
      }
    })()
    return {
      chunk: async (c: Record<string, unknown>) => {
        queued.push(c)
        wake?.()
        await h.settle()
      },
      end: async () => {
        isDone = true
        wake?.()
        await drained
        await h.settle()
      },
    }
  }

  test("the first hello's seed is each loop's cut: the last row each loop had when the child read the transcripts", async () => {
    const h = harness(RELOADED)
    await h.start()
    h.children[0]!.write(hello(SID, SOCK, undefined, NONCE, { main: 'm-9', a7: 's-3' }))
    await h.settle()
    expect(h.ofType('resync')[0]).toMatchObject({ cut: { main: 'm-9', a7: 's-3' } })
  })

  test("a loop noticed before the hello keeps its notice (its rows past the seed are each noticed in turn); a later child's hello seeds nothing", async () => {
    const h = harness(RELOADED)
    await h.start()
    await h.append('prompt', { type: 'user', role: 'user', content: [{ type: 'text', text: 'go' }] }, { uuid: 'm-10' })
    h.children[0]!.write(hello(SID, SOCK, undefined, NONCE, { main: 'm-9', a7: 's-3' }))
    await h.settle()
    expect(h.ofType('resync')[0]).toMatchObject({ cut: { main: 'm-10', a7: 's-3' } })
    h.children[0]!.end()
    await h.settle()
    h.timers.find((t) => t.kind === 'after')!.fn()
    await h.settle()
    h.children[1]!.write(hello(SID, SOCK, undefined, 'n1', { main: 'm-77', a8: 's-1' }))
    await h.settle()
    expect(h.ofType('resync').at(-1)!.cut).toEqual({ main: 'm-10', a7: 's-3' })
  })

  test('the race: a message that began before the seed, its row flushed before the read, never streams; its rows are named by row-seen', async () => {
    const h = harness(RELOADED)
    await h.start()
    await h.turn('t1')
    const m = openStep(h, { turnId: 't1', index: 0, model: 'm', messageCount: 1 })
    await m.chunk({ kind: 'text', index: 0, text: 'Hi' })
    await h.append('response', { type: 'assistant', role: 'assistant', content: [{ type: 'text', text: 'Hi' }] }, { uuid: 'r-hi', origin: { kind: 'model', model: 'm' } })
    // The child read the transcript after that row was flushed: it is the seed.
    h.children[0]!.write(hello(SID, SOCK, undefined, NONCE, { main: 'r-hi' }))
    await h.settle()
    await m.chunk({ kind: 'tool', index: 1, id: 'toolu_1', name: 'Bash' })
    await h.append('response', { type: 'assistant', role: 'assistant', content: [{ type: 'tool_use', id: 'toolu_1', name: 'Bash', input: {} }] }, { uuid: 'r-tool', origin: { kind: 'model', model: 'm' } })
    await m.end()
    const resync = h.ofType('resync')[0]!
    expect(resync).toMatchObject({ streaming: [], cut: { main: 'r-hi' } })
    expect(streamed(h, 't1')).toEqual([])
    // r-hi's notice came before the hello: the resync's cut accounts for it.
    expect(notices(h)).toEqual(['row-seen:r-tool'])
  })

  test('the inverse: a message beginning while the read is in flight, its rows all written after it, is excluded too', async () => {
    const h = harness(RELOADED)
    await h.start()
    await h.turn('t1')
    const m = openStep(h, { turnId: 't1', index: 0, model: 'm', messageCount: 1 })
    h.children[0]!.write(hello(SID, SOCK, undefined, NONCE, { main: 'r-0' }))
    await h.settle()
    await m.chunk({ kind: 'text', index: 0, text: 'late' })
    await h.append('response', { type: 'assistant', role: 'assistant', content: [{ type: 'text', text: 'late' }] }, { uuid: 'r-late', origin: { kind: 'model', model: 'm' } })
    await m.end()
    expect(h.ofType('resync')[0]).toMatchObject({ streaming: [], cut: { main: 'r-0' } })
    expect(streamed(h, 't1')).toEqual([])
    expect(notices(h)).toEqual(['row-seen:r-late'])
    // The next request, begun after the seed, streams and pairs its rows.
    const { yielded } = await h.step({ turnId: 't1', index: 1, model: 'm', messageCount: 3 }, [{ kind: 'text', index: 0, text: 'on' }], async () => {
      await h.responseRow({ type: 'text', text: 'on' }, { uuid: 'r-on' })
    })
    expect(yielded.length).toBe(1)
    expect(streamed(h, 't1').map((e) => e.type)).toEqual(['step', 'chunk', 'step'])
    expect(notices(h)).toEqual(['row-seen:r-late', 'block-row:r-on'])
  })

  test('a session the module started with (no message at load): its first request, begun before the hello, still streams; no seed is taken for it', async () => {
    const h = harness()
    await h.start()
    await h.turn('t1')
    const m = openStep(h, { turnId: 't1', index: 0, model: 'm', messageCount: 1 })
    await m.chunk({ kind: 'text', index: 0, text: 'READY' })
    h.children[0]!.write(hello(SID, SOCK, undefined, NONCE, { main: 'r-prompt' }))
    await h.settle()
    const resync = h.ofType('resync')[0]!
    expect(resync.cut).toEqual({ main: null })
    expect(resync.streaming).toEqual([expect.objectContaining({ turnId: 't1', blocks: [expect.objectContaining({ text: 'READY' })] })])
    await m.chunk({ kind: 'text', index: 0, text: '!' })
    await h.responseRow({ type: 'text', text: 'READY!' }, { uuid: 'r-ready' })
    await m.end()
    expect(h.ofType('chunk').map((e) => (e.chunk as { text: string }).text)).toEqual(['!'])
    expect(notices(h)).toEqual(['block-row:r-ready'])
  })

  test('a subagent the module saw spawned streams before the hello and takes no seed; one running at load is seeded and held back', async () => {
    const h = harness(RELOADED)
    await h.start()
    const spawn = { tool_use_id: 'tu', subagentType: 'general-purpose', description: 'd', background: true }
    await h.hook('agent.spawn', spawn)(h.engine, spawn, async () => ({ model: 'm', agentId: 'a-new' }))
    const fresh = openStep(h, { turnId: 'ts', index: 0, model: 'm', messageCount: 1, agentId: 'a-new' })
    const old = openStep(h, { turnId: 'to', index: 0, model: 'm', messageCount: 1, agentId: 'a-old' })
    await fresh.chunk({ kind: 'text', index: 0, text: 'new' })
    await old.chunk({ kind: 'text', index: 0, text: 'old' })
    h.children[0]!.write(hello(SID, SOCK, undefined, NONCE, { main: 'm-1', 'a-new': 's-new', 'a-old': 's-old' }))
    await h.settle()
    const resync = h.ofType('resync')[0]!
    expect(resync.cut).toEqual({ main: 'm-1', 'a-old': 's-old' })
    expect((resync.streaming as { agentId: string }[]).map((m) => m.agentId)).toEqual(['a-new'])
    await fresh.end()
    await old.end()
  })
})

describe("the bridge's place among the secrets guards (next.trace)", () => {
  const CALL = { tool: 'Bash', tool_use_id: 'tu1', command: 'cat notes.txt' }
  const OUTPUT = 'the contents of notes.txt'
  type Harness = ReturnType<typeof harness>
  type Beneath = { short?: boolean; origin?: string; originTier?: string }
  /** A Bash call through the bridge's hook, these plugins' links settled beneath it. */
  const callBeneath = (h: Harness, plugins: string[], options: Beneath = {}) =>
    h.hook('tool.call', { tool: 'Bash' })(h.engine, CALL, beneath(async () => ({ text: OUTPUT }), plugins, options)) as Promise<Record<string, unknown>>
  /** A call through the bridge's hook that runs until the test ends it. */
  const runningBeneath = async (h: Harness, plugins: string[]) => {
    let end: (result: Record<string, unknown>) => void = () => undefined
    const ran = h.hook('tool.call', { tool: 'Bash' })(h.engine, CALL, beneath(() => new Promise((resolve) => (end = resolve)), plugins))
    await h.settle()
    return {
      end: async () => {
        end({ text: OUTPUT })
        await ran
        await h.settle()
      },
    }
  }
  /** A model's row kept through the bridge's hook, these plugins' links settled beneath it. */
  const rowBeneath = (h: Harness, plugins: string[], options: Beneath = {}) =>
    h.append(
      'response',
      { type: 'assistant', role: 'assistant', content: [{ type: 'text', text: 'hi' }] },
      { origin: { kind: 'model', model: 'm' }, next: beneath(async (inner: Record<string, unknown>) => ({ message: inner.message, uuid: inner.uuid }), plugins, options) },
    )
  const posted = (h: Harness) => JSON.stringify(h.posts.map((p) => p.events))
  const whole = [expect.objectContaining({ phase: 'call', input: { command: CALL.command } }), expect.objectContaining({ phase: 'result', text: OUTPUT })]
  const expectSafe = (h: Harness) => {
    expect(h.ofType('tool')).toEqual(whole)
    expect(h.logs).not.toContain(OFF_LINE)
    expect(h.children[0]!.killed).toBe(false)
  }
  /** Off: said once per transition, as a toast and a debug line; the child it had, stopped. */
  const expectOff = (h: Harness, transitions = 1) => {
    expect(h.logs.filter((l) => l === OFF_LINE)).toHaveLength(transitions)
    expect(h.toasts.filter((t) => t === OFF_LINE)).toHaveLength(transitions)
    expect(h.children.at(-1)!.killed).toBe(true)
  }
  /** Back on: said once per transition; a new child for the session, as a reload starts one. */
  const expectOn = (h: Harness, transitions = 1) => {
    expect(h.logs.filter((l) => l === ON_LINE)).toHaveLength(transitions)
    expect(h.toasts.filter((t) => t === ON_LINE)).toHaveLength(transitions)
    expect(h.children.at(-1)!.killed).toBe(false)
  }
  /** The newest child says hello under a nonce of its own; what it is posted from then on. */
  const greetNewest = async (h: Harness, nonce: string) => {
    const at = h.posts.length
    h.children.at(-1)!.write(hello(SID, SOCK, undefined, nonce))
    await h.settle()
    return () => h.posts.slice(at)
  }

  test('the off line says what to set, in the words the spec gives', () => {
    expect(OFF_LINE).toBe(
      'sminos: the bridge is off — sminos must load outside devcloud and cua; set prependPlugins in ~/.claude/settings.json to ["to-human@doperpowers", "sminos@doperpowers", "doperpowers@doperpowers"]',
    )
  })

  // The design's table (§4), row by row, and the stale marker pinned below
  // it: each the first verdict, from the session's first call.
  const table: [string, Parameters<typeof harness>[0], string[], 'safe' | 'off'][] = [
    ["devcloud's guard loaded (its live marker), devcloud beneath", { marker: LIVE_MARKER }, ['doperpowers', 'devcloud'], 'safe'],
    ["devcloud's guard loaded, no devcloud beneath", { marker: LIVE_MARKER }, ['doperpowers'], 'off'],
    ["cua's copy loaded (no marker, cua enabled), cua beneath", { cua: true }, ['doperpowers', 'cua'], 'safe'],
    ["cua's copy loaded, no cua beneath", { cua: true }, ['doperpowers'], 'off'],
    ['no guard loaded (no marker, cua not enabled), nothing beneath', {}, [], 'safe'],
    ['no guard loaded, anything beneath', {}, ['doperpowers', 'devcloud', 'cua'], 'safe'],
    ['a stored marker (version 1, which outlives an older devcloud), cua not enabled, no devcloud beneath', { marker: STORED_MARKER }, ['doperpowers'], 'safe'],
    ["a stored marker with cua enabled reads as cua's row: no cua beneath", { marker: STORED_MARKER, cua: true }, ['doperpowers'], 'off'],
    ["a stored marker with cua enabled reads as cua's row: cua beneath", { marker: STORED_MARKER, cua: true }, ['doperpowers', 'cua'], 'safe'],
    ["devcloud's live marker with cua enabled (cua's copy stands down): devcloud beneath alone", { marker: LIVE_MARKER, cua: true }, ['devcloud'], 'safe'],
    // Exactly the two keys devcloud answers, as cua's own check reads them: anything else is no live marker.
    ['a marker at version 0 with a key devcloud never answers, cua not enabled, no devcloud beneath', { marker: { value: { owner: 'devcloud', version: 1, extra: true }, version: 0 } }, ['doperpowers'], 'safe'],
  ]
  for (const [name, options, plugins, verdict] of table) {
    test(`${name}: ${verdict}`, async () => {
      const h = harness({ ...options, verdictPending: true })
      await h.ready()
      await callBeneath(h, plugins)
      await h.settle()
      if (verdict === 'safe') {
        expectSafe(h)
      } else {
        // The call's events waited for the verdict, which dropped them.
        expect(h.ofType('tool')).toEqual([])
        expect(posted(h)).not.toContain(CALL.command)
        expectOff(h)
      }
    })
  }

  test("a kept row decides as a call does, so the session's first row decides before its first call", async () => {
    const safe = harness({ marker: LIVE_MARKER, verdictPending: true })
    await safe.ready()
    await rowBeneath(safe, ['doperpowers', 'devcloud'])
    await callBeneath(safe, ['doperpowers', 'devcloud'])
    await safe.settle()
    expectSafe(safe)
    const off = harness({ marker: LIVE_MARKER, verdictPending: true })
    await off.ready()
    await rowBeneath(off, ['doperpowers'])
    expectOff(off)
    const posts = off.posts.length
    await callBeneath(off, ['doperpowers'])
    await off.settle()
    expect(off.posts.length).toBe(posts)
  })

  test("a row's notice goes out before its dispatch is judged: the guard reads never delay the notices' write order", async () => {
    const h = harness()
    await h.ready()
    const release = h.holdGuardReads()
    const kept = rowBeneath(h, ['doperpowers'])
    await h.settle()
    expect(h.ofType('block-row').length + h.ofType('row-seen').length).toBe(1)
    release()
    await kept
  })

  test('until the first verdict a tool event waits, and every event behind it; a safe verdict posts them whole, in order', async () => {
    const h = harness({ verdictPending: true })
    await h.ready()
    await h.turn('t1')
    await h.settle()
    const call = await runningBeneath(h, [])
    h.timers.find((t) => t.kind === 'every')!.fn()
    await h.settle()
    // The turn went out before the call; the call's event, and the heartbeat behind it, wait.
    expect(h.ofType('turn')).toHaveLength(1)
    expect(h.ofType('tool')).toEqual([])
    expect(h.ofType('heartbeat')).toEqual([])
    await rowBeneath(h, [])
    expect(h.events().flatMap((e) => (e.type === 'tool' || e.type === 'heartbeat' ? [e.type] : []))).toEqual(['tool', 'heartbeat'])
    expect(h.ofType('tool')).toEqual([whole[0]])
    await call.end()
    expectSafe(h)
  })

  test('a first verdict of off drops what waits: no tool event is posted, the line is said once, and no child is started while it stands', async () => {
    const h = harness({ marker: LIVE_MARKER, verdictPending: true })
    await h.ready()
    const call = await runningBeneath(h, ['doperpowers'])
    await rowBeneath(h, ['doperpowers'])
    expectOff(h)
    await call.end()
    expect(h.ofType('tool')).toEqual([])
    expect(posted(h)).not.toContain(CALL.command)
    expect(posted(h)).not.toContain(OUTPUT)
    // No heartbeat posted, and no child again: not when it ends, not at a session start.
    for (const t of h.timers.filter((t) => t.kind === 'every')) {
      t.fn()
    }
    h.children[0]!.end()
    await h.settle()
    await h.fire(1_000)
    await h.start()
    expect(h.ofType('heartbeat')).toEqual([])
    expect(h.children).toHaveLength(1)
  })

  test('a native question before the first verdict is raised as the engine gave it: no guard restores into one', async () => {
    const h = harness({ verdictPending: true })
    await h.ready()
    const questions = [{ question: 'Which?', header: 'Pick', options: [{ label: 'a', description: 'A' }, { label: 'b', description: 'B' }], multiSelect: false }]
    void h.permission('AskUserQuestion', { questions })
    const poll = await h.nextPoll()
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ tool: 'AskUserQuestion', input: { questions } })])
    poll.respond(410)
  })

  test("until the first verdict a permission's input is not raised (the dialog is the terminal's); once safe, the next one is", async () => {
    const h = harness({ verdictPending: true })
    await h.ready()
    await h.turn('t1')
    const first = await h.called('tu1', 'Bash', { command: 'ls' })
    expect(await h.permission('Bash', { command: 'ls' })).toEqual({})
    expect(h.ofType('raised')).toEqual([])
    expect(h.polls).toEqual([])
    // The call's own dispatch settles safe (no guard is loaded).
    await first.end()
    await h.settle()
    await h.called('tu2', 'Bash', { command: 'pwd' })
    void h.permission('Bash', { command: 'pwd' })
    const poll = await h.nextPoll()
    expect(h.ofType('raised')).toEqual([expect.objectContaining({ request: 'tu2', tool: 'Bash', input: { command: 'pwd' } })])
    poll.respond(410)
  })

  test('the verdict is read on every dispatch: a guard loaded outside a living instance turns it off at the next one', async () => {
    const h = harness()
    await h.ready()
    await callBeneath(h, [])
    await h.settle()
    expectSafe(h)
    // devcloud enabled mid-session on an unplaced machine: its module loads
    // outside this instance, which the reload does not replace.
    h.setMarker(LIVE_MARKER)
    await rowBeneath(h, ['doperpowers'])
    expectOff(h)
  })

  test('outside a loaded guard it stays off across every dispatch: nothing posted, no child started, said once', async () => {
    const h = harness({ marker: LIVE_MARKER, verdictPending: true })
    await h.ready()
    await rowBeneath(h, ['doperpowers'])
    const posts = h.posts.length
    for (let i = 0; i < 5; i++) {
      await rowBeneath(h, ['doperpowers'])
      await callBeneath(h, ['doperpowers'])
      await h.turn(`t${i}`)
      for (const t of h.timers.filter((t) => t.kind === 'every')) {
        t.fn()
      }
    }
    // A question too goes to the terminal unraised while the bridge is off.
    expect(await h.permission('AskUserQuestion', { questions: [] })).toEqual({})
    await h.settle()
    expect(h.posts.length).toBe(posts)
    expect(h.children).toHaveLength(1)
    expectOff(h)
  })

  test('a guard loaded while a call was in flight reads off at its end, and the next dispatch, beneath it, turns the bridge back on as a reload would', async () => {
    const h = harness()
    await h.ready()
    // The call's chain was taken before devcloud loaded: its trace has no devcloud.
    const call = await runningBeneath(h, ['doperpowers'])
    h.setMarker(LIVE_MARKER)
    await call.end()
    expectOff(h)
    expect(h.ofType('tool').filter((e) => e.phase === 'result')).toEqual([])
    // The next row's chain has devcloud beneath: safe, and it began after the off.
    await rowBeneath(h, ['doperpowers', 'devcloud'])
    expectOn(h)
    expect(h.children).toHaveLength(2)
    expect(h.children[1]!.argv).toEqual(childArgv(h))
    // A new child, a new nonce: what an old instance still posts is turned away.
    const after = await greetNewest(h, 'n1')
    expect(after().slice(0, 2).map((p) => p.events.map((e) => e.type))).toEqual([['session'], ['resync']])
    await callBeneath(h, ['doperpowers', 'devcloud'])
    await h.settle()
    expect(after().every((p) => p.nonce === 'n1')).toBe(true)
    expect(after().flatMap((p) => p.events).filter((e) => e.type === 'tool')).toEqual(whole)
  })

  test("cua enabled in the settings but not yet loaded reads off; the reload that seats cua beneath turns the bridge back on", async () => {
    const h = harness({ cua: true, verdictPending: true })
    await h.ready()
    // The settings name cua before its module is in the chain: the leg reads intent.
    await rowBeneath(h, ['doperpowers'])
    await rowBeneath(h, ['doperpowers'])
    expectOff(h)
    // /reload-plugins: cua's module loads in tier user, beneath the bridge; its command rows say so.
    await rowBeneath(h, ['doperpowers', 'cua'])
    expectOn(h)
    const after = await greetNewest(h, 'n1')
    await callBeneath(h, ['doperpowers', 'cua'])
    await h.settle()
    expect(after().flatMap((p) => p.events).filter((e) => e.type === 'tool')).toEqual(whole)
  })

  test("only a guard seen beneath turns an off bridge back on: cua disabled in the settings, its module still outside, keeps it off", async () => {
    const h = harness({ cua: true, verdictPending: true })
    await h.ready()
    await rowBeneath(h, ['doperpowers'])
    expectOff(h)
    const posts = h.posts.length
    // The person disables cua without reloading: its module stays loaded, outside the bridge.
    h.setCua(false)
    for (let i = 0; i < 5; i++) {
      await rowBeneath(h, ['doperpowers'])
      await callBeneath(h, ['doperpowers'])
    }
    await h.settle()
    expect(h.logs).not.toContain(ON_LINE)
    expect(h.children).toHaveLength(1)
    expect(h.posts.length).toBe(posts)
    expectOff(h)
  })

  test('a dispatch that began before the last transition and reads off changes nothing, and posts nothing of its own', async () => {
    const h = harness()
    await h.ready()
    // Calls A and B are in flight when devcloud loads: neither chain has it.
    let endA: (r: Record<string, unknown>) => void = () => undefined
    let endB: (r: Record<string, unknown>) => void = () => undefined
    const a = h.hook('tool.call', { tool: 'Bash' })(h.engine, { ...CALL, tool_use_id: 'tuA' }, beneath(() => new Promise((resolve) => (endA = resolve)), ['doperpowers']))
    const b = h.hook('tool.call', { tool: 'Bash' })(h.engine, { ...CALL, tool_use_id: 'tuB' }, beneath(() => new Promise((resolve) => (endB = resolve)), ['doperpowers']))
    await h.settle()
    h.setMarker(LIVE_MARKER)
    endA({ text: OUTPUT })
    await a
    await h.settle()
    expectOff(h)
    await rowBeneath(h, ['doperpowers', 'devcloud'])
    expectOn(h)
    const after = await greetNewest(h, 'n1')
    endB({ text: 'B output' })
    await b
    await h.settle()
    // No second off, and B's result, read outside the guard, is not posted.
    expect(h.toasts.filter((t) => t === OFF_LINE)).toHaveLength(1)
    expectOn(h)
    expect(h.children).toHaveLength(2)
    expect(JSON.stringify(after().map((p) => p.events))).not.toContain('B output')
  })

  test("going off leaves a question's dialog to settle as it does: an async ask answered through it settles answered with its winner, nothing stranded across the recovery", async () => {
    const FRUIT = { question: 'Which fruit?', header: 'Fruit', multiSelect: false, options: [{ label: 'Apple', description: 'a' }, { label: 'Mango', description: 'm' }] }
    const h = harness()
    await h.ready()
    await h.turn('t1')
    onAskNote({ kind: 'open', id: 'toolu_a1', questions: [FRUIT] })
    // A press on the ask's [ answer ] opened this dialog.
    await h.check('toolu_plugin_9', 'AskUserQuestion', { questions: [FRUIT] })
    const answer = h.permission('AskUserQuestion', { questions: [FRUIT] })
    const poll = await h.nextPoll()
    h.setMarker(LIVE_MARKER)
    await rowBeneath(h, ['doperpowers'])
    expectOff(h)
    // The person answers at the terminal; the ask mod's note follows the
    // dialog's answer, and the engine's record of who decided follows it.
    poll.respond(410, { reason: 'terminal' })
    await answer
    onAskNote({ kind: 'answered', id: 'toolu_a1', dialog: 'toolu_plugin_9' })
    await h.settle()
    await h.recorded('toolu_plugin_9', 'user_temporary', 'accept', 'AskUserQuestion')
    await rowBeneath(h, ['doperpowers', 'devcloud'])
    expectOn(h)
    const after = await greetNewest(h, 'n1')
    const resync = after().flatMap((p) => p.events).find((e) => e.type === 'resync')!
    expect(resync.pending).toEqual([])
    expect(resync.settled).toEqual([
      expect.objectContaining({ request: 'toolu_plugin_9', winner: 'terminal', outcome: 'answered', by: 'terminal' }),
      expect.objectContaining({ request: 'toolu_a1', winner: 'terminal', outcome: 'answered', by: 'terminal' }),
    ])
  })

  test('going off withdraws a pending permission, whose input came through the guard', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.called('tu1', 'Bash', { command: 'ls' })
    void h.permission('Bash', { command: 'ls' })
    const poll = await h.nextPoll()
    h.setMarker(LIVE_MARKER)
    await rowBeneath(h, ['doperpowers'])
    expectOff(h)
    poll.respond(410)
    await rowBeneath(h, ['doperpowers', 'devcloud'])
    const after = await greetNewest(h, 'n1')
    const resync = after().flatMap((p) => p.events).find((e) => e.type === 'resync')!
    expect(resync.pending).toEqual([])
    expect(resync.settled).toEqual([expect.objectContaining({ request: 'tu1', outcome: 'withdrawn', by: 'bridge' })])
  })

  test('a permission whose hooks beneath were running when the bridge turned off is not raised: nothing pending to resync once it is back on', async () => {
    const h = harness()
    await h.ready()
    await h.turn('t1')
    await h.called('tu1', 'Bash', { command: 'ls' })
    // The settings hooks beneath the bridge's PermissionRequest hook run while devcloud loads outside it.
    let decide: (result: Record<string, unknown>) => void = () => undefined
    const answered = h.hook('classic.PermissionRequest', { hook_event_name: 'PermissionRequest' })(
      h.engine,
      { hook_event_name: 'PermissionRequest', tool_name: 'Bash', tool_input: { command: 'ls' }, session_id: SID, transcript_path: '/t', cwd: '/w' },
      Object.assign(() => new Promise((resolve) => (decide = resolve)), { signal: new AbortController().signal }),
    ) as Promise<Record<string, unknown>>
    await h.settle()
    h.setMarker(LIVE_MARKER)
    await rowBeneath(h, ['doperpowers'])
    expectOff(h)
    decide({})
    await h.settle()
    expect(h.polls).toEqual([])
    await rowBeneath(h, ['doperpowers', 'devcloud'])
    expectOn(h)
    const after = await greetNewest(h, 'n1')
    const resync = after().flatMap((p) => p.events).find((e) => e.type === 'resync')!
    expect(resync.pending).toEqual([])
    expect(await answered).toEqual({})
  })

  test('a dispatch that began before the off and reads safe does not turn the bridge back on', async () => {
    const h = harness()
    await h.ready()
    const call = await runningBeneath(h, ['doperpowers', 'devcloud'])
    h.setMarker(LIVE_MARKER)
    await rowBeneath(h, ['doperpowers'])
    expectOff(h)
    await call.end()
    expect(h.logs).not.toContain(ON_LINE)
    expect(h.children).toHaveLength(1)
  })

  test('off and on again, then off again: each transition said once, and a /clear while off starts no child', async () => {
    const h = harness({ marker: LIVE_MARKER, verdictPending: true })
    await h.ready()
    await rowBeneath(h, ['doperpowers'])
    expectOff(h)
    // A /clear while off: the new session is found, but no child is started for it.
    await h.hook('session.end', {})(h.engine, { reason: 'clear', sessionId: SID }, async () => ({}))
    await h.settle()
    const NEW = '6c000002-0000-4000-8000-00000000006c'
    h.setSession(NEW)
    for (const t of h.timers.filter((t) => t.kind === 'after' && !t.cancelled)) {
      t.cancelled = true
      t.fn()
    }
    await h.settle()
    expect(h.children).toHaveLength(1)
    // Back on only through a safe dispatch, for the session the /clear moved to.
    await rowBeneath(h, ['doperpowers', 'devcloud'])
    expectOn(h)
    expect(h.children[1]!.argv).toEqual(childArgv(h, NEW))
    await rowBeneath(h, ['doperpowers'])
    expectOff(h, 2)
    expect(h.logs.filter((l) => l === ON_LINE)).toHaveLength(1)
  })

  test("off on a call's own dispatch: its result is never posted (its call event went out before it ran: the window §4 accepts)", async () => {
    const h = harness()
    await h.ready()
    h.setMarker(LIVE_MARKER)
    await callBeneath(h, ['doperpowers'])
    await h.settle()
    expect(h.ofType('tool').filter((e) => e.phase === 'result')).toEqual([])
    expect(posted(h)).not.toContain(OUTPUT)
    expectOff(h)
  })

  test('a guard loaded beneath a living instance (a placed machine) leaves it safe', async () => {
    const h = harness()
    await h.ready()
    h.setMarker(LIVE_MARKER)
    await rowBeneath(h, ['doperpowers', 'devcloud'])
    await callBeneath(h, ['doperpowers', 'devcloud'])
    await h.settle()
    expectSafe(h)
  })

  test('only a trace that reaches the engine says a guard is missing: one cut short by a link beneath that answered itself decides nothing', async () => {
    const h = harness({ marker: LIVE_MARKER, verdictPending: true })
    await h.ready()
    // A plugin's own tool answered by its hook, a row a hook refused: what lies beneath that link is not listed.
    await callBeneath(h, ['doperpowers'], { short: true })
    await h.settle()
    expect(h.logs).not.toContain(OFF_LINE)
    expect(h.ofType('tool')).toEqual([])
    // Cut short at the guard itself (it refused the call), the trace names it: safe, and what waited goes out.
    await callBeneath(h, ['doperpowers', 'devcloud'], { short: true })
    await h.settle()
    expect(h.ofType('tool')).toEqual([...whole, ...whole])
    expect(h.logs).not.toContain(OFF_LINE)
  })

  test("a dispatch a guard's own plugin raised says nothing of that guard, whose hooks do not run on it", async () => {
    const h = harness({ cua: true, verdictPending: true })
    await h.ready()
    // cua's /secret appends its note: cua's hooks are not in that row's chain.
    await rowBeneath(h, ['doperpowers'], { origin: 'cua' })
    expect(h.logs).not.toContain(OFF_LINE)
    await rowBeneath(h, ['doperpowers'])
    expectOff(h)
  })

  test("which guard is loaded is read only when the links beneath do not name both: devcloud's marker, then cua in the user settings", async () => {
    const both = harness({ verdictPending: true })
    await both.ready()
    await callBeneath(both, ['doperpowers', 'devcloud', 'cua'])
    await both.settle()
    expect(both.guardReads).toEqual([])
    expectSafe(both)
    const neither = harness({ verdictPending: true })
    await neither.ready()
    await rowBeneath(neither, ['doperpowers'])
    expect(neither.guardReads).toEqual([
      { op: 'state.get', args: { plugin: 'devcloud', key: 'secrets-guard' } },
      { op: 'settings.read', args: { source: 'user' } },
    ])
  })

  test('a read that fails decides nothing: the debug log says why each time, a toast once for the module instance', async () => {
    const h = harness({ stateFails: true, verdictPending: true })
    await h.ready()
    await callBeneath(h, ['doperpowers'])
    await rowBeneath(h, ['doperpowers'])
    await h.settle()
    expect(h.logs).not.toContain(OFF_LINE)
    expect(h.ofType('tool')).toEqual([])
    expect(h.logs.filter((l) => l.includes('$.state.get: the host did not answer'))).toHaveLength(2)
    expect(h.toasts).toHaveLength(1)
    expect(h.toasts[0]).toContain('cannot read which secrets guard is loaded')
    expect(h.toasts[0]).toContain('$.state.get: the host did not answer')
  })

  // The seat (issue #579): whose plugin sminos is, and in which tier. The
  // managed settings' own seats are the organization's, and a person's hooks
  // do not hear their calls: a person's devcloud does not answer the marker
  // read of a bridge the organization seats, which the harness's `marker`
  // stands for by reading nothing. A machine with managed settings loads
  // every plugin a person enables in `user`.
  const MANAGED = { prependPlugins: ['to-human@doperpowers', 'sminos@doperpowers', 'doperpowers@doperpowers'] }
  /** The managed settings seating cua as the organization's: enabled, its marketplace declared. */
  const MANAGED_CUA = { ...MANAGED, enabledPlugins: { 'cua@cua': true }, extraKnownMarketplaces: { cua: { source: { source: 'github', repo: 'cua/cua' } } } }
  const seats: [string, Parameters<typeof harness>[0], string[], 'safe' | 'off'][] = [
    // Seated in prepend by the organization: every plugin a person installs is beneath it.
    ["the organization's in prepend, a person's devcloud beneath (its marker hidden), cua enabled in the user settings and not loaded", { tier: 'prepend', policy: MANAGED, cua: true }, ['doperpowers', 'devcloud'], 'safe'],
    ["the organization's in prepend, cua enabled in the user settings, nothing of it beneath", { tier: 'prepend', policy: MANAGED, cua: true }, ['doperpowers'], 'safe'],
    ["the organization's in prepend, devcloud its too and listed before sminos (its marker heard), no devcloud beneath", { tier: 'prepend', policy: MANAGED, marker: LIVE_MARKER }, ['doperpowers'], 'off'],
    ["the organization's in prepend, devcloud its too, devcloud beneath", { tier: 'prepend', policy: MANAGED, marker: LIVE_MARKER }, ['doperpowers', 'devcloud'], 'safe'],
    ["the organization's in prepend, cua the managed settings seat (enabled, its marketplace declared), no cua beneath", { tier: 'prepend', policy: MANAGED_CUA }, ['doperpowers'], 'off'],
    ["the organization's in prepend, cua the managed settings seat, cua beneath", { tier: 'prepend', policy: MANAGED_CUA }, ['doperpowers', 'cua'], 'safe'],
    // Matched as the engine matches a managed enable to a plugin: case folded.
    ["the organization's in prepend, cua the managed settings seat under ids in another case, no cua beneath", { tier: 'prepend', policy: { ...MANAGED, enabledPlugins: { 'CUA@Cua': true }, extraKnownMarketplaces: { CUA: { source: { source: 'github', repo: 'cua/cua' } } } } }, ['doperpowers'], 'off'],
    // Enabled with its marketplace undeclared, cua loads in user, beneath: not loaded, it is nowhere.
    ["the organization's in prepend, cua enabled by the managed settings with its marketplace undeclared, a person's devcloud beneath, no cua", { tier: 'prepend', policy: { ...MANAGED, enabledPlugins: { 'cua@cua': true } } }, ['doperpowers', 'devcloud'], 'safe'],
    // With no guard read loaded, a cua link beneath it is a guard beneath it.
    ["the organization's in prepend, no guard read loaded, cua beneath", { tier: 'prepend', policy: MANAGED }, ['doperpowers', 'cua'], 'safe'],
    ["the organization's in prepend, cua listed but disabled by the managed settings, no cua beneath", { tier: 'prepend', policy: { prependPlugins: ['cua@cua', ...MANAGED.prependPlugins], enabledPlugins: { 'cua@cua': false } } }, ['doperpowers'], 'safe'],
    // Seated anywhere else by the organization: inside every plugin a person installs, blind to a person's devcloud.
    ["the organization's in append, no guard enabled, nothing beneath", { tier: 'append', policy: { appendPlugins: ['sminos@doperpowers'] } }, [], 'off'],
    ["the organization's in append, a person's devcloud outside it", { tier: 'append', policy: { appendPlugins: ['sminos@doperpowers'] } }, ['doperpowers'], 'off'],
    // A person's: in user whatever the managed settings hold, and in prepend or append with none (a person's own prependPlugins).
    ["a person's in user under managed settings, cua enabled, no cua beneath", { policy: MANAGED, cua: true }, ['doperpowers'], 'off'],
    ["a person's in prepend with no managed settings, cua enabled, no cua beneath", { tier: 'prepend', cua: true }, ['doperpowers'], 'off'],
    ["a person's in prepend with no managed settings, devcloud's marker live, devcloud beneath", { tier: 'prepend', marker: LIVE_MARKER }, ['doperpowers', 'devcloud'], 'safe'],
    ["a person's in append with no managed settings, devcloud's marker live, no devcloud beneath", { tier: 'append', marker: LIVE_MARKER }, ['doperpowers'], 'off'],
    ["a person's in append with no managed settings, no guard loaded", { tier: 'append' }, ['doperpowers'], 'safe'],
  ]
  for (const [name, options, plugins, verdict] of seats) {
    test(`seat: ${name}: ${verdict}`, async () => {
      const h = harness({ ...options, verdictPending: true })
      await h.ready()
      await callBeneath(h, plugins)
      await h.settle()
      if (verdict === 'safe') {
        expectSafe(h)
        expect(h.logs).not.toContain(MANAGED_OFF_LINE)
        return
      }
      expect(h.ofType('tool')).toEqual([])
      expect(posted(h)).not.toContain(CALL.command)
      expect(h.children.at(-1)!.killed).toBe(true)
      // The line names the settings that can move the bridge: the managed ones where they seat it.
      const said = options?.policy !== undefined && options.tier !== undefined && options.tier !== 'user' ? MANAGED_OFF_LINE : OFF_LINE
      expect(h.toasts.filter((t) => t === said)).toHaveLength(1)
      expect(h.logs.filter((l) => l === said)).toHaveLength(1)
    })
  }

  test("seated in prepend by the organization, a dispatch an organization's mod raised decides nothing of cua: a person's hooks, a user-tier cua's among them, do not run on it", async () => {
    const policy = MANAGED_CUA
    const h = harness({ tier: 'prepend', policy, verdictPending: true })
    await h.ready()
    await rowBeneath(h, ['doperpowers'], { origin: 'doperpowers', originTier: 'prepend' })
    await rowBeneath(h, [], { origin: 'to-human', originTier: 'prepend' })
    expect(h.logs).not.toContain(MANAGED_OFF_LINE)
    expect(h.ofType('tool')).toEqual([])
    // One the engine raised runs every hook beneath: cua's link missing there is cua outside.
    await rowBeneath(h, ['doperpowers'])
    expect(h.toasts.filter((t) => t === MANAGED_OFF_LINE)).toHaveLength(1)
    // A person's plugin's dispatch runs a user-tier cua too: beneath it, the bridge is on again.
    await rowBeneath(h, ['doperpowers', 'cua'], { origin: 'other' })
    expectOn(h)
  })

  test("seated in prepend by the organization, a dispatch an organization's mod raised still decides devcloud's place: a devcloud the bridge hears is the organization's, whose hooks run on it", async () => {
    const h = harness({ tier: 'prepend', policy: MANAGED, marker: LIVE_MARKER, verdictPending: true })
    await h.ready()
    await callBeneath(h, ['doperpowers'], { origin: 'doperpowers', originTier: 'prepend' })
    await h.settle()
    expect(h.ofType('tool').filter((e) => e.phase === 'result')).toEqual([])
    expect(h.toasts.filter((t) => t === MANAGED_OFF_LINE)).toHaveLength(1)
  })

  test("seated in prepend by the organization and off for a cua it seated ahead, a cua link beneath turns it back on once the managed settings no longer seat cua", async () => {
    const h = harness({ tier: 'prepend', policy: MANAGED_CUA, cua: true, verdictPending: true })
    await h.ready()
    await rowBeneath(h, ['doperpowers'])
    expect(h.toasts.filter((t) => t === MANAGED_OFF_LINE)).toHaveLength(1)
    // The managed enable removed, the user's left: cua reloads in user, beneath the bridge.
    h.setPolicy(MANAGED)
    await rowBeneath(h, ['doperpowers', 'cua'])
    expectOn(h)
  })

  test("a dispatch an organization's mod raised that cannot decide drops its own call and result: a later safe verdict does not post them", async () => {
    const h = harness({ tier: 'prepend', policy: MANAGED_CUA, verdictPending: true })
    await h.ready()
    const SECRET_CALL = { tool: 'Bash', tool_use_id: 'tuOrg', command: 'cat org-notes.txt' }
    await h.hook('tool.call', { tool: 'Bash' })(h.engine, SECRET_CALL, beneath(async () => ({ text: 'restored org output' }), ['doperpowers'], { origin: 'doperpowers', originTier: 'prepend' }))
    await h.settle()
    expect(h.logs).not.toContain(MANAGED_OFF_LINE)
    // cua reloaded beneath: the next dispatch settles the place safe.
    await callBeneath(h, ['doperpowers', 'cua'])
    await h.settle()
    expectSafe(h)
    expect(posted(h)).not.toContain(SECRET_CALL.command)
    expect(posted(h)).not.toContain('restored org output')
  })

  test("the managed off line names the managed settings' prependPlugins, not the user settings", () => {
    expect(MANAGED_OFF_LINE).toBe(
      "sminos: the bridge is off — sminos must load outside devcloud and cua; the managed settings seat it, so list sminos@doperpowers in their prependPlugins, ahead of devcloud and cua",
    )
  })

  test("seated in append by the organization it stays off: no dispatch turns it back on, whatever guard settles beneath it but both", async () => {
    const h = harness({ tier: 'append', policy: { appendPlugins: ['sminos@doperpowers'] }, verdictPending: true })
    await h.ready()
    await rowBeneath(h, [])
    for (const plugins of [['devcloud'], ['cua'], [], ['doperpowers', 'devcloud']]) {
      await rowBeneath(h, plugins)
      await callBeneath(h, plugins)
    }
    await h.settle()
    expect(h.logs).not.toContain(ON_LINE)
    expect(h.children).toHaveLength(1)
    expect(h.toasts.filter((t) => t === MANAGED_OFF_LINE)).toHaveLength(1)
    // Both guards' links beneath leave none outside it: on again.
    await rowBeneath(h, ['devcloud', 'cua'])
    expectOn(h)
  })

  test("the seat is read once for the module, and only when the links beneath do not name both guards: the tier from its own hook, then, outside user, the managed settings", async () => {
    const both = harness({ tier: 'prepend', policy: MANAGED, verdictPending: true })
    await both.ready()
    await callBeneath(both, ['doperpowers', 'devcloud', 'cua'])
    await both.settle()
    expect(both.seatReads).toEqual([])
    expect(both.guardReads).toEqual([])
    const outer = harness({ tier: 'prepend', policy: MANAGED, verdictPending: true })
    await outer.ready()
    await rowBeneath(outer, ['doperpowers'])
    await rowBeneath(outer, ['doperpowers'])
    expect(outer.seatReads).toEqual([{ op: 'state.get', args: { plugin: 'sminos', key: 'bridgeSeat' } }])
    // The cua leg reads the managed settings each time: the organization's cua is named there.
    expect(outer.guardReads).toEqual([
      { op: 'settings.read', args: { source: 'policy' } },
      { op: 'state.get', args: { plugin: 'devcloud', key: 'secrets-guard' } },
      { op: 'settings.read', args: { source: 'policy' } },
      { op: 'state.get', args: { plugin: 'devcloud', key: 'secrets-guard' } },
      { op: 'settings.read', args: { source: 'policy' } },
    ])
    const inner = harness({ tier: 'append', policy: MANAGED, verdictPending: true })
    await inner.ready()
    await rowBeneath(inner, ['doperpowers'])
    expect(inner.guardReads).toEqual([{ op: 'settings.read', args: { source: 'policy' } }])
    const person = harness({ policy: MANAGED, verdictPending: true })
    await person.ready()
    await rowBeneath(person, ['doperpowers'])
    expect(person.seatReads).toHaveLength(1)
    expect(person.guardReads).toEqual([
      { op: 'state.get', args: { plugin: 'devcloud', key: 'secrets-guard' } },
      { op: 'settings.read', args: { source: 'user' } },
    ])
  })

  test("the bridge's own hook answers the seat only to its own plugin: another plugin's read of the key falls through to the host", async () => {
    const h = harness()
    const host = { value: { value: undefined, version: 0 } }
    const answer = await h.hook('state.get', { plugin: 'sminos', key: 'bridgeSeat' })(h.engine, { plugin: 'sminos', key: 'bridgeSeat' }, Object.assign(async () => host, { origin: { plugin: 'doperpowers', tier: 'prepend' }, trace: [] }))
    expect(answer).toBe(host)
    const own = await h.hook('state.get', { plugin: 'sminos', key: 'bridgeSeat' })(h.engine, { plugin: 'sminos', key: 'bridgeSeat' }, Object.assign(async () => host, { origin: { plugin: 'sminos', tier: 'prepend' }, trace: [] }))
    expect(own).toEqual({ value: { value: 'prepend', version: 0 } })
  })

  test('a seat read that fails decides nothing, said as a read of its place that failed: the debug log each time, a toast once', async () => {
    const h = harness({ tier: 'append', policyFails: true, verdictPending: true })
    await h.ready()
    await callBeneath(h, ['doperpowers'])
    await rowBeneath(h, ['doperpowers'])
    await h.settle()
    expect(h.logs).not.toContain(MANAGED_OFF_LINE)
    expect(h.ofType('tool')).toEqual([])
    expect(h.logs.filter((l) => l.includes('$.settings.read: the host did not answer'))).toHaveLength(2)
    expect(h.toasts).toHaveLength(1)
    expect(h.toasts[0]).toContain('$.settings.read: the host did not answer')
    // Read again at the next dispatch: a failed read is not kept as the seat.
    expect(h.guardReads.filter((r) => r.op === 'settings.read')).toHaveLength(2)
  })
})

describe('the desk: routes (the 2.1.307 table)', () => {
  const ENGINE = '2.1.307'
  const builtin = (name: string) => ({ name, source: 'builtin' })
  const route = (name: string, args = '', listed: { name: string; source: string; plugin?: string } | undefined = builtin(name), engine = ENGINE) =>
    routeOf(engine, listed, name, args, 'sminos')

  test("M0's five run rows run, each in its measured form", async () => {
    for (const [name, args] of [
      ['rename', 'desk-m0'],
      ['color', 'red'],
      ['reload-plugins', ''],
      ['reload-skills', '  '],
      ['mcp', 'disable probe'],
      ['mcp', 'enable probe'],
      ['mcp', 'reconnect probe'],
    ] as const) {
      expect(route(name, args)).toMatchObject({ route: { class: 'run', enabled: true } })
    }
    expect(route('mcp', 'disable probe')).toMatchObject({ route: { outlives: 'saved for this project on <machine>: .claude.json' } })
  })

  test('a form the route does not take is bad-args, in its own words where the table has them', async () => {
    expect(route('rename')).toEqual({ refusal: { code: 'bad-args', reason: 'a name is needed' } })
    expect(route('color', 'Red')).toEqual({ refusal: { code: 'bad-args', reason: '/color does not take these arguments: Red' } })
    expect(route('reload-plugins', 'now')).toEqual({ refusal: { code: 'bad-args', reason: '/reload-plugins takes no arguments' } })
    expect(route('mcp', 'remove probe')).toMatchObject({ refusal: { code: 'bad-args' } })
    expect(route('mcp', 'enable a b')).toMatchObject({ refusal: { code: 'bad-args' } })
  })

  test('the forms come before the class: arguments a refusing route does not take are bad-args, and a pattern miss still takes `otherwise`', async () => {
    expect(route('clear', 'extra')).toEqual({ refusal: { code: 'bad-args', reason: '/clear takes no arguments' } })
    expect(route('goal', 'the tests pass')).toMatchObject({ route: { enabled: true } })
  })

  test("every other class is refused with its reason (A4's words), and what M1 and later bring is disabled", async () => {
    expect(route('usage')).toEqual({ refusal: { code: 'panel', reason: PANEL_REASON } })
    expect(PANEL_REASON).toBe("opens a panel in the terminal; it would hold the session's queue")
    expect(route('mcp')).toEqual({ refusal: { code: 'panel', reason: PANEL_REASON } })
    expect(route('model', 'sonnet')).toEqual({ refusal: { code: 'routed', reason: 'use Model instead: /model saves a default for new sessions' } })
    expect(route('effort', 'high')).toEqual({ refusal: { code: 'routed', reason: 'use Model instead: /effort saves a default for new sessions' } })
    expect(route('context')).toMatchObject({ refusal: { code: 'routed' } })
    expect(route('clear')).toEqual({ refusal: { code: 'follow', reason: FOLLOW_REASON } })
    expect(route('resume', 'abc')).toEqual({ refusal: { code: 'follow', reason: FOLLOW_REASON } })
    expect(route('recap')).toEqual({ refusal: { code: 'drop', reason: 'not from the desk: it refuses any run a plugin starts' } })
    expect(route('config', 'theme=dark')).toEqual({ refusal: { code: 'drop', reason: 'not from the desk: saves a default on <machine>; terminal only' } })
    expect(route('copy')).toMatchObject({ refusal: { code: 'local' } })
    expect(route('goal')).toEqual({ refusal: { code: 'panel', reason: PANEL_REASON } })
    expect(route('goal', 'clear')).toMatchObject({ route: { enabled: true } })
    expect(route('goal', 'the tests pass')).toMatchObject({ route: { enabled: true } })
    expect(route('exit')).toMatchObject({ refusal: { code: 'disabled' } })
    expect(route('fast', 'on')).toEqual({ refusal: { code: 'disabled', reason: 'not settled: fast mode was disabled where it was measured' } })
    expect(route('plan')).toMatchObject({ refusal: { code: 'routed' } })
  })

  test('every route of the fixture whose class refuses is refused with that class as its code', async () => {
    const refusing = new Set(['panel', 'routed', 'drop', 'local', 'follow'])
    const table = ROUTE_TABLES[0]!
    let seen = 0
    for (const e of table.entries) {
      for (const [r, args] of [
        [e.bare, ''],
        [e.withArgs, 'x'],
      ] as const) {
        const takes = (f: NonNullable<typeof r>['forms']) =>
          f === undefined ||
          ((f.args !== 'required' || args !== '') && (f.args !== 'none' || args === '') && (f.pattern === undefined || args === '' || new RegExp(`^(?:${f.pattern})$`).test(args)))
        if (r !== undefined && refusing.has(r.class) && takes(r.forms)) {
          expect(route(e.name, args)).toMatchObject({ refusal: { code: r.class } })
          seen++
        }
      }
    }
    expect(seen).toBeGreaterThan(50)
  })

  test("a name this session does not list and the table does not hold is unknown; a built-in the table does not hold is unmeasured, never tried", async () => {
    expect(routeOf(ENGINE, undefined, 'foo', '', 'sminos')).toEqual({ refusal: { code: 'unknown-builtin', reason: UNKNOWN_REASON } })
    expect(UNKNOWN_REASON).toBe('not a command this session knows')
    expect(route('brand-new')).toEqual({ refusal: { code: 'unknown-builtin', reason: UNMEASURED_REASON } })
    // A built-in the table holds that this session does not list is routed by the table all the same.
    expect(routeOf(ENGINE, undefined, 'rename', 'x', 'sminos')).toMatchObject({ route: { class: 'run' } })
  })

  test("a command that is no built-in is a turn's prompt, from M1; a plugin exception takes its own route; this plugin's own is refused", async () => {
    expect(route('doperpowers:execspec', 'go', { name: 'doperpowers:execspec', source: 'plugin', plugin: 'doperpowers' })).toMatchObject({ route: { enabled: true } })
    expect(route('probe:probe-prompt (MCP)', 'EPS', { name: 'probe:probe-prompt (MCP)', source: 'mcp' })).toMatchObject({ route: { enabled: true } })
    expect(route('diff', '', { name: 'diff', source: 'plugin', plugin: 'cc-plugin-diff' })).toMatchObject({ refusal: { code: 'panel' } })
    expect(route('diff', '', { name: 'diff', source: 'plugin', plugin: 'another' })).toMatchObject({ route: { class: 'run-prompt' } })
    expect(route('hello', '', { name: 'hello', source: 'plugin', plugin: 'sminos' })).toEqual({ refusal: { code: 'self', reason: SELF_REASON } })
  })

  test('a session routes by the newest table at or below its engine; one older than every table has none, and every built-in is unmeasured', async () => {
    expect(ROUTE_TABLES.map((t) => t.engine)).toEqual(['2.1.307', '2.1.310'])
    expect(measuredFor('2.1.307')).toBe('2.1.307')
    expect(measuredFor('2.1.307-dev')).toBe('2.1.307')
    expect(measuredFor('2.1.309')).toBe('2.1.307')
    expect(measuredFor('2.1.310')).toBe('2.1.310')
    expect(measuredFor('2.1.312')).toBe('2.1.310')
    expect(measuredFor('2.1.300')).toBe('none')
    expect(measuredFor('a build')).toBe('none')
    expect(route('rename', 'x', builtin('rename'), '2.1.300')).toEqual({ refusal: { code: 'unknown-builtin', reason: UNMEASURED_REASON } })
  })
})

describe('the desk: routes (the 2.1.310 table, /mcp as measured there)', () => {
  const MCP_DISABLE_ALL = "turns off every server, this desk's own tools among them: run it in the terminal"
  const mcp = (args: string, engine = '2.1.310') => routeOf(engine, { name: 'mcp', source: 'builtin' }, 'mcp', args, 'sminos')

  test('one server is named as it is configured, spaces and punctuation included: run, saved for the project, no confirm', async () => {
    for (const args of ['disable probe server', 'enable probe server', 'reconnect probe server', 'disable plugin:cua:cua_repl', 'reconnect claude.ai Gmail', 'disable sminos']) {
      expect(mcp(args)).toMatchObject({ route: { class: 'run', enabled: true, outlives: 'saved for this project on <machine>: .claude.json' } })
      expect(mcp(args)).not.toHaveProperty('route.confirm')
    }
  })

  test('enable with no server, or all, and reconnect all, act on every server: run, after a confirm that says so', async () => {
    for (const args of ['enable', 'enable all', 'reconnect all']) {
      expect(mcp(args)).toMatchObject({ route: { class: 'run', confirm: true, enabled: true } })
      expect((mcp(args) as { route: { outlives: string } }).route.outlives).toContain("the plugins' own tool servers among them")
    }
  })

  test("disable with no server, or all, is refused: it would turn off this desk's own tools, saved for the project", async () => {
    for (const args of ['disable', 'disable all']) {
      expect(mcp(args)).toEqual({ refusal: { code: 'drop', reason: `not from the desk: ${MCP_DISABLE_ALL}` } })
    }
  })

  test('a bare reconnect, which opens the panel, and any other form are refused bad-args and never run', async () => {
    // U+2028 and U+2029 end the engine's argument (its `.` stops at them): the panel would open.
    for (const args of ['reconnect', 'remove probe', 'enable  probe', 'enable a\tb', 'disable a\u2028b', 'reconnect a\u2029b']) {
      expect(mcp(args)).toMatchObject({ refusal: { code: 'bad-args' } })
    }
    expect(mcp('')).toEqual({ refusal: { code: 'panel', reason: PANEL_REASON } })
  })

  test("a 2.1.307 session keeps 2.1.307's forms: what was measured only on 2.1.310 stays refused there", async () => {
    expect(mcp('disable probe', '2.1.307')).toMatchObject({ route: { class: 'run' } })
    for (const args of ['disable probe server', 'enable']) {
      expect(mcp(args, '2.1.307')).toMatchObject({ refusal: { code: 'bad-args' } })
    }
    // A refusal needs no measuring: disabling every server is refused there too.
    for (const args of ['disable', 'disable all']) {
      expect(mcp(args, '2.1.307')).toEqual({ refusal: { code: 'drop', reason: `not from the desk: ${MCP_DISABLE_ALL}` } })
    }
  })
})

describe('the desk: capabilities and read', () => {
  test("every resync carries what the module can do: its plugin's version, the engine, its ops and reads, the table it routes by", async () => {
    const h = harness({ version: { version: '2.1.307', base: '2.1.307' } })
    await h.ready()
    expect(h.ofType('resync')[0]!.capabilities).toEqual({
      sminos: '1.7.0',
      protocol: 2,
      engine: '2.1.307',
      ops: ['ping', 'steer', 'interrupt', 'stop', 'model', 'compact', 'deliver', 'answer', 'read', 'command', 'btw', 'stop-agent', 'tell', 'media', 'ask', 'dismiss', 'sheet', 'move-rest', 'move-state', 'move-release', 'move-who', 'move-open'],
      reads: ['status', 'catalog', 'usage', 'config', 'settings', 'mcp'],
      routes: { measured: '2.1.307' },
      controls: controlsOf('1.7.0'),
    })
    h.children[0]!.write(hello())
    await h.settle()
    expect(h.ofType('resync').at(-1)!.capabilities).toMatchObject({ sminos: '1.7.0' })
  })

  test('an engine older than every table is said so; a manifest it cannot read leaves the version unknown, said in the debug log', async () => {
    const h = harness()
    delete h.files['/plug/.claude-plugin/plugin.json']
    await h.ready()
    expect(h.ofType('resync')[0]!.capabilities).toMatchObject({ sminos: 'unknown', engine: '2.1.300', routes: { measured: 'none' } })
    expect(h.logs.some((l) => l.startsWith("bridge: the plugin's version was not read"))).toBe(true)
  })

  test("read status answers from the engine: the version, model, directories, repository (no userinfo), surfaces and the desk's model choice", async () => {
    const h = harness({ version: { version: '2.1.307', base: '2.1.307', builtAt: '2026-10-20T00:00:00Z' }, repo: { root: '/w', remote: 'https://me:tok3n@github.com/o/r.git', internal: false, name: null } })
    await h.ready()
    expect(await h.command({ op: 'read', what: 'status' })).toMatchObject({
      ok: true,
      result: {
        version: { version: '2.1.307', base: '2.1.307', builtAt: '2026-10-20T00:00:00Z' },
        model: 'claude-haiku',
        cwd: '/w',
        root: '/w',
        repo: { remote: 'https://github.com/o/r.git' },
        surfaces: ['terminal'],
        override: null,
      },
    })
    expect(await h.command({ op: 'read', what: 'files' })).toMatchObject({ ok: false, error: 'no read files' })
  })

  test("the reads of usage, config, settings and MCP answer from the engine, a read's args reaching it", async () => {
    const h = harness({ version: { version: '2.1.307', base: '2.1.307' } })
    await h.ready()
    expect(await h.command({ op: 'read', what: 'usage', args: { breakdown: 'full' } })).toMatchObject({ ok: true, result: { context: { window: 200000 }, breakdownDetail: 'full' } })
    expect(await h.command({ op: 'read', what: 'usage' })).toMatchObject({ ok: true, result: { breakdownDetail: 'summary' } })
    expect(await h.command({ op: 'read', what: 'config' })).toMatchObject({ ok: true, result: { readOnly: true, rows: [{ key: 'model', value: 'default' }] } })
    expect(await h.command({ op: 'read', what: 'settings' })).toMatchObject({ ok: true, result: { permissionsExact: false, hooks: {} } })
    expect(await h.command({ op: 'read', what: 'mcp' })).toMatchObject({ ok: true, result: { exact: false, servers: [{ name: 'probe', status: 'connected', tools: 1 }] } })
  })

  test('a remote loses only its userinfo; a scp-like address is left as it is', async () => {
    expect(withoutUserinfo('https://x-access-token:abc@github.com/o/r')).toBe('https://github.com/o/r')
    expect(withoutUserinfo('ssh://git@github.com/o/r.git')).toBe('ssh://github.com/o/r.git')
    expect(withoutUserinfo('https://github.com/o/r@v1')).toBe('https://github.com/o/r@v1')
    expect(withoutUserinfo('git@github.com:o/r.git')).toBe('git@github.com:o/r.git')
  })

  test("a session with no repository reads null; the turn-unknown refusal carries its code", async () => {
    const h = harness({ messages: [{ role: 'user', text: 'earlier' }] })
    await h.ready()
    expect(await h.command({ op: 'read', what: 'status' })).toMatchObject({ ok: true, result: { repo: null } })
    expect(await h.command({ op: 'steer', text: 'x' })).toMatchObject({ ok: false, code: 'turn-unknown' })
  })
})

describe('the desk: command', () => {
  const V307 = { version: '2.1.307', base: '2.1.307' }
  const COMMANDS = ['rename', 'color', 'reload-plugins', 'reload-skills', 'mcp', 'usage'].map((name) => ({ name, description: '', source: 'builtin' }))
  const desk = async () => {
    const h = harness({ version: V307, commands: COMMANDS })
    await h.ready()
    return h
  }
  let sent = 0
  /** A command line from the child, not waited on; its id. */
  const send = (h: Awaited<ReturnType<typeof desk>>, body: Record<string, unknown>) => {
    const id = `d${++sent}`
    h.children[0]!.write(line({ id, op: 'command', from: 'desk', ...body }))
    return id
  }
  const answerOf = (h: Awaited<ReturnType<typeof desk>>, id: string) => h.events().find((e) => e.type === 'result' && e.id === id)
  /** The events of one op on the stream: its answer, its run's start and end. */
  const lifecycle = (h: Awaited<ReturnType<typeof desk>>, id: string) =>
    h
      .events()
      .filter((e) => e.id === id && (e.type === 'result' || e.type === 'run'))
      .map((e) => (e.type === 'result' ? `result:${e.ok ? 'ok' : e.code}` : `run:${e.phase}`))
  /** A command's two rows as the engine keeps them, through the session.append hooks. */
  const commandRows = async (h: Awaited<ReturnType<typeof desk>>, name: string, args: string, output: string, uuid?: string) => {
    await h.append('command', { type: 'system', name: 'local_command', content: [{ type: 'text', text: `<command-name>/${name}</command-name>\n            <command-message>${name}</command-message>\n            <command-args>${args}</command-args>` }] })
    await h.append('command', { type: 'system', name: 'local_command', content: [{ type: 'text', text: `<local-command-stdout>${output}</local-command-stdout>` }] }, { uuid })
  }
  /** Sends a command and lets the engine take it: the answer, after the Esc window. */
  const queued = async (h: Awaited<ReturnType<typeof desk>>, body: Record<string, unknown>) => {
    const id = send(h, body)
    await h.settle()
    await h.fire(STOPPED_WAIT_MS)
    return id
  }

  test('answers queued at once with its route, then reports the run: start, and an end read back from its rows (A2)', async () => {
    const h = await desk()
    const id = await queued(h, { name: 'rename', args: ' desk-m0 ' })
    expect(answerOf(h, id)).toMatchObject({ op: 'command', ok: true, result: { queued: true, route: 'run', id } })
    expect(h.calls.filter((c) => c.op === 'command.run')).toEqual([{ op: 'command.run', args: { command: 'rename', args: 'desk-m0' } }])
    expect(h.ofType('run')).toEqual([expect.objectContaining({ phase: 'start', id, name: 'rename', args: 'desk-m0' })])
    h.runs[0]!.resolve({})
    await h.settle()
    await commandRows(h, 'rename', 'desk-m0', 'Session renamed to: desk-m0', 'out-1')
    expect(h.ofType('run')).toHaveLength(1)
    await h.fire(READBACK_WINDOW_MS)
    expect(h.ofType('run')[1]).toMatchObject({ phase: 'end', id, name: 'rename', args: 'desk-m0', settled: { ok: true }, readback: { how: 'row', text: 'Session renamed to: desk-m0', uuid: 'out-1' } })
    expect(lifecycle(h, id)).toEqual(['result:ok', 'run:start', 'run:end'])
  })

  test("a run that settles within the Esc window is still answered queued first, its run's events after", async () => {
    const h = await desk()
    const id = send(h, { name: 'reload-skills' })
    await h.settle()
    h.runs[0]!.resolve({ text: 'Reloaded skills: 15 skills available (none added or removed).' })
    await h.settle()
    expect(lifecycle(h, id)).toEqual(['result:ok', 'run:start', 'run:end'])
    expect(h.ofType('run')[1]).toMatchObject({ settled: { ok: true, text: 'Reloaded skills: 15 skills available (none added or removed).' }, readback: { how: 'text', text: 'Reloaded skills: 15 skills available (none added or removed).' } })
  })

  test("a command row that is not the run's before its own is passed over; one between the run's row and its output makes it unconfirmed", async () => {
    const h = await desk()
    const id = await queued(h, { name: 'color', args: 'green' })
    h.runs[0]!.resolve({})
    await h.settle()
    await commandRows(h, 'color', 'yellow', 'Session color set to: yellow')
    await commandRows(h, 'color', 'green', 'Session color set to: green', 'mine')
    await h.fire(READBACK_WINDOW_MS)
    expect(h.ofType('run').find((e) => e.phase === 'end' && e.id === id)).toMatchObject({ readback: { how: 'row', text: 'Session color set to: green', uuid: 'mine' } })
    const again = await queued(h, { name: 'color', args: 'blue' })
    h.runs[1]!.resolve({})
    await h.settle()
    await h.append('command', { type: 'system', content: [{ type: 'text', text: '<command-name>/color</command-name><command-args>blue</command-args>' }] })
    await h.append('command', { type: 'system', content: [{ type: 'text', text: '<command-name>/rename</command-name><command-args>by-the-name-mod</command-args>' }] })
    await h.append('command', { type: 'system', content: [{ type: 'text', text: '<local-command-stdout>Session renamed to: by-the-name-mod</local-command-stdout>' }] })
    expect(h.ofType('run').find((e) => e.phase === 'end' && e.id === again)).toMatchObject({ readback: { how: 'none' } })
  })

  test('the same command typed at the terminal in the window makes it unconfirmed, never a neighbour\'s line (S7.2)', async () => {
    const h = await desk()
    const id = await queued(h, { name: 'color', args: 'green' })
    h.runs[0]!.resolve({})
    await h.settle()
    await commandRows(h, 'color', 'green', 'Session color set to: green')
    await commandRows(h, 'color', 'green', 'Session color set to: green')
    expect(h.ofType('run').find((e) => e.phase === 'end' && e.id === id)).toMatchObject({ readback: { how: 'none' } })
  })

  test('no row of the run within the wait: ran, unconfirmed; a refusal after the call is the end\'s error', async () => {
    const h = await desk()
    const id = await queued(h, { name: 'mcp', args: 'disable probe' })
    h.runs[0]!.resolve({})
    await h.settle()
    await h.fire(READBACK_WAIT_MS)
    expect(h.ofType('run').find((e) => e.phase === 'end' && e.id === id)).toMatchObject({ readback: { how: 'none' } })
    const failed = await queued(h, { name: 'mcp', args: 'reconnect gone' })
    h.runs[1]!.reject(new Error('no MCP server named gone'))
    await h.settle()
    expect(h.ofType('run').find((e) => e.phase === 'end' && e.id === failed)).toMatchObject({ settled: { ok: false, error: 'no MCP server named gone' }, readback: { how: 'none' } })
  })

  test('desk commands run one at a time: the next is called once the last is read back, each answered at once', async () => {
    const h = await desk()
    const first = await queued(h, { name: 'color', args: 'red' })
    const second = send(h, { name: 'color', args: 'blue' })
    await h.settle()
    expect(answerOf(h, second)).toMatchObject({ ok: true, result: { queued: true, route: 'run', id: second } })
    expect(h.runs).toHaveLength(1)
    h.runs[0]!.resolve({})
    await h.settle()
    expect(h.runs).toHaveLength(1)
    await commandRows(h, 'color', 'red', 'Session color set to: red')
    await h.fire(READBACK_WINDOW_MS)
    expect(h.runs.map((r) => r.args)).toEqual([
      { command: 'color', args: 'red' },
      { command: 'color', args: 'blue' },
    ])
    expect(h.ofType('run').map((e) => `${e.id}:${e.phase}`)).toEqual([`${first}:start`, `${first}:end`, `${second}:start`])
    h.runs[1]!.resolve({})
    await h.settle()
    await commandRows(h, 'color', 'blue', 'Session color set to: blue')
    await h.fire(READBACK_WINDOW_MS)
    expect(h.ofType('run').find((e) => e.phase === 'end' && e.id === second)).toMatchObject({ readback: { how: 'row', text: 'Session color set to: blue' } })
  })

  test("after an Esc the engine's refusal is the answer, coded stopped: nothing ran, no run event (H-esc)", async () => {
    const h = await desk()
    const id = send(h, { name: 'rename', args: 'x' })
    await h.settle()
    h.runs[0]!.reject(new Error('the session was stopped and nobody has sent input since'))
    await h.settle()
    expect(answerOf(h, id)).toMatchObject({ ok: false, code: 'stopped', error: 'the session was stopped and nobody has sent input since' })
    expect(h.ofType('run')).toEqual([])
    // The next is called at once: nothing is held for the refused one.
    const next = send(h, { name: 'rename', args: 'y' })
    await h.settle()
    expect(h.runs).toHaveLength(2)
    h.runs[1]!.reject(new Error('the session was stopped and nobody has sent input since'))
    await h.settle()
    expect(answerOf(h, next)).toMatchObject({ code: 'stopped' })
  })

  /** Releases every post, those the releases bring on included. */
  const releaseAll = async (h: Awaited<ReturnType<typeof desk>>) => {
    for (let i = 0; i < h.posts.length; i++) {
      h.posts[i]!.release()
      await h.settle()
    }
  }

  test("a reload-plugins is called only once its answer and its run's start have reached the child; the module it replaces says nothing more (A9)", async () => {
    const h = harness({ version: V307, commands: COMMANDS, hold: true })
    await h.ready()
    await releaseAll(h)
    const id = send(h, { name: 'reload-plugins' })
    await h.settle()
    expect(h.runs).toEqual([])
    await releaseAll(h)
    expect(lifecycle(h, id)).toEqual(['result:ok', 'run:start'])
    expect(h.runs.map((r) => r.args.command)).toEqual(['reload-plugins'])
    // The engine replaces the module: the child answers this instance's posts 409, and it stops.
    h.runs[0]!.resolve({})
    await h.settle()
    const rename = send(h, { name: 'rename', args: 'x' })
    await h.settle()
    h.posts.at(-1)!.refuse()
    await h.settle()
    expect(h.runs.map((r) => r.args.command)).toEqual(['reload-plugins'])
    expect(h.events().filter((e) => e.id === rename && e.type === 'run')).toEqual([])
    expect(lifecycle(h, id)).toEqual(['result:ok', 'run:start'])
  })

  test('a reload that keeps this module ends once by its returned text and frees the desk immediately', async () => {
    const h = await desk()
    const id = await queued(h, { name: 'reload-plugins' })
    const text = 'Reloaded: 10 plugins · 23 skills · 17 agents · 13 hooks · 2 plugin MCP servers · 0 plugin LSP servers'
    h.runs[0]!.resolve({ text })
    await h.settle()
    expect(lifecycle(h, id)).toEqual(['result:ok', 'run:start', 'run:end'])
    expect(h.ofType('run').at(-1)).toMatchObject({ id, phase: 'end', settled: { ok: true, text }, readback: { how: 'text', text } })
    const next = await queued(h, { name: 'rename', args: 'after-reload' })
    expect(answerOf(h, next)).toMatchObject({ ok: true })
    expect(h.runs.map((r) => r.args.command)).toEqual(['reload-plugins', 'rename'])
    await h.fire(RELOAD_HOLD_MS)
    expect(lifecycle(h, id)).toEqual(['result:ok', 'run:start', 'run:end'])
  })

  test('a reload whose start did not reach the child is not run, and the desk goes on', async () => {
    const h = harness({ version: V307, commands: COMMANDS, hold: true })
    await h.ready()
    await releaseAll(h)
    const id = send(h, { name: 'reload-plugins' })
    await h.settle()
    // The post carrying its answer and its start is lost.
    const carrying = h.posts.at(-1)!
    expect(carrying.events.filter((e) => e.id === id).map((e) => e.type)).toEqual(['result', 'run'])
    carrying.fail()
    await h.settle()
    expect(h.runs).toEqual([])
    send(h, { name: 'color', args: 'red' })
    await h.settle()
    expect(h.runs.map((r) => r.args.command)).toEqual(['color'])
  })

  test('a reload whose start the child has not taken within its wait is not run either', async () => {
    const h = harness({ version: V307, commands: COMMANDS, hold: true })
    await h.ready()
    await releaseAll(h)
    send(h, { name: 'reload-plugins' })
    await h.settle()
    await h.fire(RELOAD_TAKEN_WAIT_MS)
    expect(h.runs).toEqual([])
    send(h, { name: 'color', args: 'red' })
    await h.settle()
    expect(h.runs.map((r) => r.args.command)).toEqual(['color'])
  })

  test('a desk command sent while a reload is queued or running is refused, never run through the module the reload replaces', async () => {
    const h = await desk()
    await queued(h, { name: 'color', args: 'red' })
    const reload = await queued(h, { name: 'reload-plugins' })
    expect(answerOf(h, reload)).toMatchObject({ ok: true, result: { queued: true, route: 'run', id: reload } })
    const behind = await h.command({ op: 'command', name: 'rename', args: 'x' })
    expect(behind).toMatchObject({ ok: false, error: RELOADING_REASON })
    expect(behind.code).toBeUndefined()
    h.runs[0]!.resolve({})
    await h.settle()
    await h.fire(READBACK_WAIT_MS)
    expect(h.runs.map((r) => r.args.command)).toEqual(['color', 'reload-plugins'])
    expect(await h.command({ op: 'command', name: 'rename', args: 'y' })).toMatchObject({ ok: false, error: RELOADING_REASON })
    h.runs[1]!.resolve({})
    await h.settle()
    expect(h.ofType('run').filter((e) => e.id === reload).map((e) => e.phase)).toEqual(['start'])
    // The engine kept this module after all: the desk is held back RELOAD_HOLD_MS, then goes on.
    await h.fire(RELOAD_HOLD_MS)
    await queued(h, { name: 'rename', args: 'z' })
    expect(h.runs.map((r) => r.args.command)).toEqual(['color', 'reload-plugins', 'rename'])
  })

  test("an Esc's refusal of a reload ends its run, stopped, and frees the desk", async () => {
    const h = await desk()
    const id = await queued(h, { name: 'reload-plugins' })
    h.runs[0]!.reject(new Error('the session was stopped and nobody has sent input since'))
    await h.settle()
    expect(h.ofType('run').filter((e) => e.id === id).at(-1)).toMatchObject({
      phase: 'end',
      settled: { ok: false, error: 'the session was stopped and nobody has sent input since', code: 'stopped' },
      readback: { how: 'none' },
    })
    const next = await queued(h, { name: 'color', args: 'red' })
    expect(answerOf(h, next)).toMatchObject({ ok: true })
    expect(h.runs.map((r) => r.args.command)).toEqual(['reload-plugins', 'color'])
  })

  test('a refused command runs nothing and posts no run event: a panel, a routed command, an unknown name, a malformed op (A4)', async () => {
    const h = await desk()
    expect(await h.command({ op: 'command', name: 'usage' })).toMatchObject({ ok: false, code: 'panel', error: PANEL_REASON })
    expect(await h.command({ op: 'command', name: 'model', args: 'sonnet' })).toMatchObject({ ok: false, code: 'routed', error: 'use Model instead: /model saves a default for new sessions' })
    expect(await h.command({ op: 'command', name: 'foo' })).toMatchObject({ ok: false, code: 'unknown-builtin', error: 'not a command this session knows' })
    expect(await h.command({ op: 'command', name: 'rename' })).toMatchObject({ ok: false, code: 'bad-args', error: 'a name is needed' })
    expect(await h.command({ op: 'command', args: 'x' })).toMatchObject({ ok: false, error: 'a command is its name, and its args as text' })
    expect(h.calls.filter((c) => c.op === 'command.run')).toEqual([])
    expect(h.ofType('run')).toEqual([])
  })
})


describe('the desk: M1 catalog and prompt routes', () => {
  test('catalog carries both forms and verbatim origins, refreshes late commands without unchanged pushes, and survives child resync', async () => {
    const commands = [
      { name: 'mcp', description: 'Manage MCP', source: 'builtin' },
      { name: 'goal', description: 'Run a goal', source: 'builtin' },
      { name: 'probe:hello (MCP)', description: 'Say hello', source: 'mcp' },
      { name: 'own', description: 'Own command', source: 'plugin', plugin: 'sminos' },
      { name: 'unmeasured', description: 'New built-in', source: 'builtin' },
    ]
    const h = harness({ version: { version: '2.1.308' }, commands, env: { ANTHROPIC_DEFAULT_SONNET_MODEL: 'my-sonnet' } })
    await h.ready()
    const answer = await h.command({ op: 'read', what: 'catalog' })
    expect(answer).toMatchObject({ ok: true, result: {
      measured: '2.1.307', models: { options: ['default', 'sonnet', 'opus'], aliases: { sonnet: 'my-sonnet', opus: null, haiku: null } },
      commands: [
        { ...commands[0], route: { class: 'panel' }, withArgs: { class: 'run', enabled: true } },
        { ...commands[1], route: { class: 'panel' }, withArgs: { class: 'run', otherwise: { class: 'run-prompt', enabled: true } } },
        { ...commands[2], route: { class: 'run-prompt', enabled: true } },
        { ...commands[3], route: { class: 'drop', reason: SELF_REASON } },
        { ...commands[4], route: { class: 'drop', reason: UNMEASURED_REASON } },
      ],
    } })
    const first = answer.result as Record<string, unknown>
    expect(typeof first.fingerprint).toBe('string')
    const count = h.ofType('catalog').length
    h.timers.find((t) => t.kind === 'every' && t.ms === HEARTBEAT_MS)!.fn()
    await h.settle()
    expect(h.ofType('catalog')).toHaveLength(count)
    commands.push({ name: 'late:prompt (MCP)', description: 'Late server', source: 'mcp' })
    h.timers.find((t) => t.kind === 'every' && t.ms === HEARTBEAT_MS)!.fn()
    await h.settle()
    expect(h.ofType('catalog')).toHaveLength(count + 1)
    expect(h.ofType('catalog').at(-1)!.fingerprint === first.fingerprint).toBe(false)
    h.children[0]!.write(hello())
    await h.settle()
    expect(h.ofType('resync').at(-1)!.catalog).toMatchObject({ fingerprint: h.ofType('catalog').at(-1)!.fingerprint })
    commands.push({ name: 'another', description: 'Skill added', source: 'custom' })
    await h.append('command', { type: 'system', name: 'local_command', content: [{ type: 'text', text: '<command-name>/reload-skills</command-name><command-args></command-args>' }] })
    await h.settle()
    expect(h.ofType('catalog')).toHaveLength(count + 2)
  })

  test('prompt routes complete at turn start without waiting for matching command rows; other-plugin text is retained', async () => {
    const h = harness({ version: { version: '2.1.307' }, commands: [
      { name: 'probe:hello (MCP)', description: 'Prompt', source: 'mcp' },
      { name: 'other:command', description: 'Mod', source: 'plugin', plugin: 'other' },
    ] })
    await h.ready()
    h.children[0]!.write(line({ id: 'prompt1', op: 'command', name: 'probe:hello (MCP)', args: 'hello' }))
    await h.settle()
    h.runs[0]!.resolve({})
    await h.settle()
    expect(h.ofType('run').at(-1)).toMatchObject({ phase: 'end', id: 'prompt1', settled: { ok: true }, readback: { how: 'none' } })
    h.children[0]!.write(line({ id: 'prompt2', op: 'command', name: 'other:command', args: 'beta' }))
    await h.settle()
    expect(h.runs).toHaveLength(2)
    h.runs[1]!.resolve({ text: 'plugin answered beta' })
    await h.settle()
    expect(h.ofType('run').at(-1)).toMatchObject({ phase: 'end', id: 'prompt2', readback: { how: 'text', text: 'plugin answered beta' } })
  })
})


describe('the desk: exit requires a complete safety observation', () => {
  test('no task/worktree-state noun exists: catalog disables exit and a forged direct op cannot run it', async () => {
    const h = harness({ version: { version: '2.1.307' }, commands: [{ name: 'exit', description: 'Exit', source: 'builtin' }] })
    await h.ready()
    expect(await h.command({ op: 'read', what: 'catalog' })).toMatchObject({ ok: true, result: { commands: [{ name: 'exit', route: { class: 'run', confirm: true, enabled: false, reason: "can't tell whether work is running here: exit there" } }] } })
    expect(await h.command({ op: 'command', name: 'exit' })).toMatchObject({ ok: false, code: 'disabled', error: "can't tell whether work is running here: exit there" })
    expect(h.runs).toHaveLength(0)
    expect(h.ofType('run')).toHaveLength(0)
  })
})


describe('the desk: catalog failures and session boundaries', () => {
  test('a failed list never disables the session bridge; read reports the failure and the next refresh recovers', async () => {
    const options = { version: { version: '2.1.307' }, configFails: true }
    const h = harness(options)
    await h.ready()
    expect(await h.command({ op: 'ping' })).toMatchObject({ ok: true })
    expect(await h.command({ op: 'read', what: 'catalog' })).toMatchObject({ ok: false, error: 'config unavailable' })
    options.configFails = false
    expect(await h.command({ op: 'read', what: 'catalog' })).toMatchObject({ ok: true })
  })

  test('an id change drops the old catalog before the new child can snapshot it', async () => {
    const h = harness({ version: { version: '2.1.307' }, commands: [{ name: 'old:command', source: 'plugin', description: 'Old session' }] })
    await h.ready()
    const NEW = '5b000002-0000-4000-8000-00000000005b'
    h.setSession(NEW)
    await h.hook('session.end', {})(h.engine, { reason: 'clear' }, async () => ({}))
    await h.settle()
    await h.fire(100)
    expect(h.children).toHaveLength(2)
    h.children[1]!.write(hello(NEW, '/tmp/new.sock'))
    await h.settle()
    expect(h.ofType('resync').at(-1)!.catalog).toBeUndefined()
  })
})


describe('the desk: plugin-panel exceptions without an engine table', () => {
  for (const engine of ['2.1.300', 'unknown']) {
    test(`catalog and dispatch keep diff terminal-only on ${engine}, ordinary plugin prompts still run`, async () => {
      const h = harness({ version: { version: engine }, commands: [
        { name: 'diff', description: 'Terminal diff panel', source: 'plugin', plugin: 'cc-plugin-diff' },
        { name: 'ordinary', description: 'Prompt', source: 'plugin', plugin: 'another' },
      ] })
      await h.ready()
      expect(await h.command({ op: 'read', what: 'catalog' })).toMatchObject({ ok: true, result: { commands: [
        { name: 'diff', route: { class: 'panel' } },
        { name: 'ordinary', route: { class: 'run-prompt', enabled: true } },
      ] } })
      expect(await h.command({ op: 'command', name: 'diff' })).toMatchObject({ ok: false, code: 'panel', error: PANEL_REASON })
      expect(h.runs).toHaveLength(0)
      h.children[0]!.write(line({ id: 'ordinary', op: 'command', name: 'ordinary' }))
      await h.settle()
      expect(h.runs[0]!.args.command).toBe('ordinary')
      h.runs[0]!.resolve({})
      await h.settle()
      expect(h.ofType('run').at(-1)).toMatchObject({ id: 'ordinary', phase: 'end', settled: { ok: true } })
    })
  }

  test('the catalog teaches a table-free palette the measured MCP argument forms', async () => {
    const h = harness({ version: { version: '2.1.307' }, commands: [{ name: 'mcp', description: 'MCP', source: 'builtin' }] })
    await h.ready()
    expect(await h.command({ op: 'read', what: 'catalog' })).toMatchObject({ ok: true, result: { commands: [
      { name: 'mcp', withArgs: { forms: { hint: 'enable|disable|reconnect <server>' } } },
    ] } })
  })
})


describe('the desk: catalog belongs to the bound child, not merely a stable engine id', () => {
  test('a predecessor child cannot read the successor catalog before the bridge follows', async () => {
    const options = { version: { version: '2.1.307' }, commands: [{ name: 'old-only', source: 'custom', description: 'Old' }] }
    const h = harness(options)
    await h.ready()
    h.setSession('5b000002-0000-4000-8000-00000000005b')
    options.commands = [{ name: 'new-only', source: 'custom', description: 'New' }]
    const answer = await h.command({ op: 'read', what: 'catalog' })
    expect(answer.ok).toBe(false)
    expect(JSON.stringify(answer).includes('new-only')).toBe(false)
  })

  test('a heartbeat awaiting predecessor posts sends no successor catalog there and refreshes after following', async () => {
    const options = { version: { version: '2.1.307' }, hold: false, commands: [{ name: 'old-only', source: 'custom', description: 'Old' }] }
    const h = harness(options)
    await h.ready()
    options.hold = true
    await h.append('prompt', { type: 'user', content: [{ type: 'text', text: 'pending' }] })
    const held = h.posts.at(-1)!
    const NEW = '5b000002-0000-4000-8000-00000000005b'
    const NEWSOCK = '/tmp/s/new-catalog.sock'
    h.setSession(NEW)
    options.commands = [{ name: 'new-only', source: 'custom', description: 'New' }]
    h.timers.find((t) => t.kind === 'every' && t.ms === HEARTBEAT_MS)!.fn()
    await h.settle()
    options.hold = false
    held.release()
    await h.settle()
    const from = (socket: string) => h.posts.filter((p) => p.socketPath === socket).flatMap((p) => p.events)
    expect(from(SOCK).filter((e) => e.type === 'catalog' && JSON.stringify(e).includes('new-only'))).toHaveLength(0)
    await h.fire(100)
    expect(h.children).toHaveLength(2)
    h.children[1]!.write(hello(NEW, NEWSOCK))
    await h.settle()
    h.timers.find((t) => t.kind === 'every' && t.ms === HEARTBEAT_MS)!.fn()
    await h.settle()
    expect(from(NEWSOCK).filter((e) => e.type === 'catalog').at(-1)).toMatchObject({ commands: [{ name: 'new-only' }] })
    expect(from(SOCK).some((e) => JSON.stringify(e).includes('new-only'))).toBe(false)
  })

  test('startup catalog and same-session respawn survive, but an old generation publishes neither its pending catalog nor read answer', async () => {
    const options: { version: { version: string }; commands: Record<string, unknown>[]; configWait?: Promise<void> } = {
      version: { version: '2.1.307' }, commands: [{ name: 'initial', source: 'custom', description: 'Initial' }],
    }
    const h = harness(options)
    await h.ready()
    expect(h.ofType('resync')[0]!.catalog).toMatchObject({ commands: [{ name: 'initial' }] })
    let release: () => void = () => undefined
    options.configWait = new Promise<void>((resolve) => (release = resolve))
    options.commands = [{ name: 'obsolete-in-flight', source: 'custom', description: 'Obsolete' }]
    h.children[0]!.write(line({ id: 'old-read', op: 'read', what: 'catalog' }))
    await h.settle()
    h.children[0]!.write(line({ id: 'old-queued', op: 'read', what: 'catalog' }))
    await h.settle()
    h.children[0]!.end()
    await h.settle()
    await h.fire(0)
    expect(h.children).toHaveLength(2)
    h.children[1]!.write(hello(SID, SOCK, undefined, 'replacement'))
    await h.settle()
    expect(h.ofType('resync').at(-1)!.catalog).toMatchObject({ commands: [{ name: 'initial' }] })
    release()
    options.configWait = undefined
    await h.settle()
    expect(h.ofType('catalog').some((e) => JSON.stringify(e).includes('obsolete-in-flight'))).toBe(false)
    expect(h.ofType('result').some((e) => e.id === 'old-read' || e.id === 'old-queued')).toBe(false)
    options.commands = [{ name: 'current', source: 'custom', description: 'Current' }]
    expect(await h.command({ op: 'read', what: 'catalog' }, 1)).toMatchObject({ ok: true, result: { commands: [{ name: 'current' }] } })
  })
})

describe('the launch (O12 M7)', () => {
  /** 16 random bytes, base64url without padding. */
  const LAUNCH_RE = /^[A-Za-z0-9_-]{22}$/

  test('the module mints one launch for its process, keeps it in $.state, and hands it to every child it starts', async () => {
    const h = harness()
    await h.start()
    const launch = h.sessionState.get('launch')
    expect(launch).toMatch(LAUNCH_RE)
    expect(h.children[0]!.argv.at(-1)).toBe(`--launch=${String(launch)}`)
    // A child that ended is followed by another of the same process: the same launch.
    h.children[0]!.end()
    await h.settle()
    await h.fire(0)
    expect(h.children[1]!.argv).toEqual(h.children[0]!.argv)
    expect(h.sessionState.get('launch')).toBe(launch)
  })

  test('a module reload reads its process\'s launch back; another process mints its own', async () => {
    const kept = new Map<string, unknown>()
    const before = harness({ sessionState: kept })
    await before.start()
    const launch = kept.get('launch')
    const reloaded = harness({ sessionState: kept })
    await reloaded.start()
    expect(reloaded.children[0]!.argv.at(-1)).toBe(`--launch=${String(launch)}`)
    expect(kept.get('launch')).toBe(launch)
    // A relaunch (a --resume in a new process) starts with nothing held: a new launch, so an action sealed for the old one is refused.
    const relaunched = harness()
    await relaunched.start()
    expect(relaunched.sessionState.get('launch')).toMatch(LAUNCH_RE)
    expect(relaunched.sessionState.get('launch')).not.toBe(launch)
  })

  test('a kept value that is no launch is replaced', async () => {
    const kept = new Map<string, unknown>([['launch', 42]])
    const h = harness({ sessionState: kept })
    await h.start()
    expect(kept.get('launch')).toMatch(LAUNCH_RE)
    expect(h.children[0]!.argv.at(-1)).toBe(`--launch=${String(kept.get('launch'))}`)
  })
})

describe('lane B: the observer (O12 M3)', () => {
  /** MAWS's marker on a `claude -p` child of its engine host (Interfaces §C). */
  const MARKED = { MAWS_LANE: 'B', SMNS_MEMBER: '4242' }
  /** The child's hello carrying its verdict on the parent check (sminos_bridge.lane_verdict). */
  const helloWith = (lane?: string, kept?: Record<string, unknown>) =>
    line({ op: 'hello', session: SID, pid: 7, socket: SOCK, protocol: 1, nonce: NONCE, ...(kept !== undefined && { kept }), ...(lane !== undefined && { lane }) })
  const verdict = (lane: string) => line({ op: 'lane', lane })
  const OBSERVED = Object.fromEntries(CONTROL_KEYS.map((k) => [k, { available: false, reason: OBSERVER_REASON }]))
  /** Each control op the bridge answers, with a body that would otherwise be its own. */
  const CONTROL_OPS: Record<string, unknown>[] = [
    { op: 'steer', text: 'x' },
    { op: 'interrupt', from: 'desk' },
    { op: 'stop', taskId: 'b1', from: 'desk' },
    { op: 'model', model: 'opus', effort: 'high' },
    { op: 'compact' },
    { op: 'deliver', key: { writer: 'testhost/human', seq: 1 }, text: 'hello' },
    { op: 'answer', request: 'toolu_a1', answers: { q: 'a' }, by: 'cli' },
    { op: 'command', name: 'rename', args: 'x' },
    { op: 'btw', prompt: 'why?' },
    { op: 'stop-agent', agentId: 'a1', from: 'desk' },
    { op: 'tell', agentId: 'a1', text: 'x' },
    { op: 'peer-tell', agentId: 'a1', text: 'x' },
    { op: 'media', upload: 'u1', root: '/w', files: [] },
    { op: 'ask', prompt: 'why?' },
    { op: 'dismiss', request: 'toolu_a1', by: 'cli' },
  ]
  const started = async (env: Record<string, string> = MARKED, lane?: string, extra: Parameters<typeof harness>[0] = {}) => {
    const h = harness({ env, messages: [], ...extra })
    await h.start()
    h.children[0]!.write(helloWith(lane))
    await h.settle()
    return h
  }
  const expectObserved = async (h: ReturnType<typeof harness>) => {
    expect(h.ofType('resync').at(-1)!.capabilities).toMatchObject({ ops: [], controls: OBSERVED })
    for (const body of CONTROL_OPS) {
      expect(await h.command(body)).toEqual(expect.objectContaining({ ok: false, code: 'lane-b', error: OBSERVER_REASON }))
    }
    expect(h.calls).toEqual([])
  }
  const expectControlling = async (h: ReturnType<typeof harness>) => {
    expect(h.ofType('resync').at(-1)!.capabilities).toMatchObject({ ops: expect.arrayContaining(['steer', 'media']), controls: controlsOf('1.7.0') })
    expect(await h.command({ op: 'model', model: 'claude-opus-4-5' })).toMatchObject({ ok: true })
    expect(await h.command({ op: 'steer', text: 'x' })).not.toMatchObject({ code: 'lane-b' })
  }

  test('a marked session whose child says match is an observer: every control unavailable with the reason, no ops, each control op refused lane-b', async () => {
    const h = await started(MARKED, 'match')
    await expectObserved(h)
    // Observation goes on: ping and the reads still answer.
    expect(await h.command({ op: 'ping' })).toMatchObject({ ok: true, result: { pong: true } })
    expect(await h.command({ op: 'read', what: 'status' })).toMatchObject({ ok: true })
    expect(h.ofType('resync').at(-1)!.capabilities).toMatchObject({ reads: ['status', 'catalog', 'usage', 'config', 'settings', 'mcp'] })
    // A door's nudge is no control: the observer passes it to the sheet, which has none in this session.
    expect(await h.command({ op: 'sheet', keys: ['page-1'] })).toEqual(expect.objectContaining({ ok: false, code: 'no-sheet' }))
  })

  test('before any verdict the marker alone holds every control refused (the provisional window), and unresolved stays there', async () => {
    await expectObserved(await started(MARKED))
    await expectObserved(await started(MARKED, 'unresolved'))
  })

  test('mismatch, the parent known and another (a claude started from a lane B session\'s Bash), is a full lane A controller', async () => {
    await expectControlling(await started(MARKED, 'mismatch'))
  })

  test('an unresolved verdict that resolves later: mismatch makes it a controller with a resync carrying full capabilities; match keeps it an observer', async () => {
    const h = await started(MARKED, 'unresolved')
    const resyncs = h.ofType('resync').length
    h.children[0]!.write(verdict('mismatch'))
    await h.settle()
    expect(h.ofType('resync').length).toBe(resyncs + 1)
    await expectControlling(h)
    const m = await started(MARKED, 'unresolved')
    const before = m.ofType('resync').length
    m.children[0]!.write(verdict('match'))
    await m.settle()
    expect(m.ofType('resync').length).toBe(before)
    await expectObserved(m)
  })

  test('a lane line carrying a command id is a forwarded command, never the child\'s verdict: nothing changes', async () => {
    const h = await started(MARKED, 'unresolved')
    const resyncs = h.ofType('resync').length
    h.children[0]!.write(line({ id: 'c-forged', op: 'lane', lane: 'mismatch' }))
    await h.settle()
    expect(h.ofType('resync').length).toBe(resyncs)
    await expectObserved(h)
    expect(h.sessionState.has('lane')).toBe(false)
  })

  test('a resolved verdict is the process\'s and is never taken back: a later child\'s other verdict changes nothing', async () => {
    const h = await started(MARKED, 'match')
    h.children[0]!.write(verdict('mismatch'))
    h.children[0]!.end()
    await h.settle()
    await h.fire(0)
    h.children[1]!.write(helloWith('mismatch'))
    await h.settle()
    expect(h.ofType('resync').at(-1)!.capabilities).toMatchObject({ ops: [], controls: OBSERVED })
    expect(await h.command({ op: 'steer', text: 'x' }, 1)).toMatchObject({ ok: false, code: 'lane-b' })
  })

  test('a module reload keeps the verdict ($.state): a kept match stays an observer, a kept mismatch a controller, whatever the new child first says', async () => {
    const kept = new Map<string, unknown>()
    await started(MARKED, 'match', { sessionState: kept })
    expect(kept.get('lane')).toBe('match')
    const reloaded = await started(MARKED, 'mismatch', { sessionState: kept })
    await expectObserved(reloaded)
    const keptA = new Map<string, unknown>()
    await started(MARKED, 'mismatch', { sessionState: keptA })
    expect(keptA.get('lane')).toBe('mismatch')
    await expectControlling(await started(MARKED, 'unresolved', { sessionState: keptA }))
    // An unresolved verdict is nothing to keep.
    const keptU = new Map<string, unknown>()
    await started(MARKED, 'unresolved', { sessionState: keptU })
    expect(keptU.has('lane')).toBe(false)
  })

  test('without the marker (or with another value) the bridge is what it was: a verdict from the child is ignored, nothing is kept', async () => {
    const envs: Record<string, string>[] = [{}, { SMNS_MEMBER: '4242' }, { MAWS_LANE: 'A', SMNS_MEMBER: '4242' }]
    for (const env of envs) {
      const kept = new Map<string, unknown>()
      const h = await started(env, 'match', { sessionState: kept })
      await expectControlling(h)
      expect(kept.has('lane')).toBe(false)
    }
  })

  test('no permission prompt or question is raised to the desk: the prompt is MAWS\'s, answered beneath', async () => {
    const h = await started(MARKED, 'match')
    await h.turn('t1')
    await h.called('toolu_1', 'Bash', { command: 'ls' })
    expect(await h.permission('Bash', { command: 'ls' }, undefined, { decision: { behavior: 'allow' } })).toEqual({ decision: { behavior: 'allow' } })
    expect(await h.permission('AskUserQuestion', { questions: [] })).toEqual({})
    onAskNote({ kind: 'open', id: 'toolu_a1', questions: [{ question: 'Which?', header: 'Q', multiSelect: false, options: [] }] })
    await h.settle()
    expect(h.ofType('raised')).toEqual([])
    expect(h.polls).toEqual([])
    // A controller raises it as ever.
    const c = await started(MARKED, 'mismatch')
    await c.turn('t1')
    await c.called('toolu_1', 'Bash', { command: 'ls' })
    void c.permission('Bash', { command: 'ls' })
    await c.nextPoll()
    expect(c.ofType('raised')).toEqual([expect.objectContaining({ request: 'toolu_1' })])
  })

  test('every child after the first is told the verdict the process holds (`--lane`), so a replacement never recomputes it after the engine was re-parented', async () => {
    const h = await started(MARKED, 'match')
    expect(h.children[0]!.argv).toEqual(childArgv(h))
    h.children[0]!.end()
    await h.settle()
    await h.fire(0)
    expect(h.children[1]!.argv).toEqual([...childArgv(h), '--lane', 'match'])
    // A reload whose process already holds a verdict: its first child is told it.
    const r = harness({ env: MARKED, messages: [], sessionState: new Map<string, unknown>([['lane', 'mismatch']]) })
    await r.start()
    expect(r.children[0]!.argv).toEqual([...childArgv(r), '--lane', 'mismatch'])
    // Unresolved is nothing to tell; an unmarked session's children never carry it.
    const u = await started(MARKED, 'unresolved')
    u.children[0]!.end()
    await u.settle()
    await u.fire(0)
    expect(u.children[1]!.argv).toEqual(childArgv(u))
    const a = await started({}, 'match')
    a.children[0]!.end()
    await a.settle()
    await a.fire(0)
    expect(a.children[1]!.argv).toEqual(childArgv(a))
  })

  test('an observer submits no wake for an upload pending: not at load, not at a turn\'s end, not when idle', async () => {
    const ROOT = `/w/.claude/desk-uploads/${SID}`
    const PNG = `${ROOT}/u1.0.png`
    const sessionState = new Map<string, unknown>([
      ['lane', 'match'],
      ['media', { shape: 1, attachments: [{ upload: 'u1', index: 0, name: 'p.png', mediaType: 'image/png', path: PNG, root: ROOT, state: 'pending' }] }],
    ])
    const h = harness({ env: MARKED, messages: [], sessionState })
    h.stats[ROOT] = { kind: 'dir' }
    h.stats[PNG] = { kind: 'file' }
    await h.start()
    h.children[0]!.write(helloWith('match'))
    await h.settle()
    await h.fire(MEDIA_WAKE_MS)
    for (const t of ['t1', 't2']) {
      await h.turn(t)
      await h.step({ turnId: t, index: 0, model: 'm', messageCount: 1 }, [{ kind: 'text', index: 0, text: 'mine' }])
      await h.complete(t)
      await h.fire(MEDIA_WAKE_MS)
    }
    expect(h.calls.filter((c) => c.op === 'submit')).toEqual([])
  })

  test('turn.step neither claims a pending upload nor rewrites the model or effort; main-loop and subagent chunks still post', async () => {
    const ROOT = `/w/.claude/desk-uploads/${SID}`
    const PNG = `${ROOT}/u1.0.png`
    const sessionState = new Map<string, unknown>([['media', { shape: 1, attachments: [{ upload: 'u1', index: 0, name: 'p.png', mediaType: 'image/png', path: PNG, root: ROOT, state: 'pending' }] }]])
    const h = harness({ env: MARKED, messages: [], sessionState })
    h.stats[ROOT] = { kind: 'dir' }
    h.stats[PNG] = { kind: 'file' }
    await h.start()
    h.children[0]!.write(helloWith('match', { override: { model: 'opus', effort: 'max' } }))
    await h.settle()
    await h.turn('t1')
    const main = await h.step({ turnId: 't1', index: 0, model: 'm', effort: 'low', messageCount: 1 }, [{ kind: 'text', index: 0, text: 'mine' }])
    expect(main.yielded).toEqual([{ kind: 'text', index: 0, text: 'mine' }])
    expect(h.requests).toHaveLength(1)
    expect((sessionState.get('media') as { attachments: { state: string }[] }).attachments[0]!.state).toBe('pending')
    expect(h.ofType('step')[0]).toMatchObject({ phase: 'start', turnId: 't1', agentId: null, model: 'm', effort: 'low' })
    expect(h.ofType('chunk')).toEqual([expect.objectContaining({ turnId: 't1', agentId: null, chunk: { kind: 'text', index: 0, text: 'mine' } })])
    await h.step({ turnId: 't1', index: 0, model: 'm', messageCount: 1, agentId: 'a1' }, [{ kind: 'text', index: 0, text: 'sub' }])
    expect(h.ofType('chunk').at(-1)).toMatchObject({ agentId: 'a1', chunk: { text: 'sub' } })
  })
})

describe("the session's permission mode, as the engine reports it", () => {
  /** The heartbeat's turn state, as the next beat posts it. */
  const beat = async (h: ReturnType<typeof harness>) => {
    h.timers.find((t) => t.kind === 'every' && t.ms === HEARTBEAT_MS && !t.cancelled)!.fn()
    await h.settle()
    return h.ofType('heartbeat').at(-1)!.state as Record<string, unknown>
  }
  /** A prompt submitted under `mode`, through the classic UserPromptSubmit hooks; the settings hooks beneath answer `beneath`. */
  const prompted = async (h: ReturnType<typeof harness>, mode: unknown, extra: Record<string, unknown> = {}, beneath: Record<string, unknown> = {}) => {
    const answered = await h.hook('classic.UserPromptSubmit', { hook_event_name: 'UserPromptSubmit' })(
      h.engine,
      { hook_event_name: 'UserPromptSubmit', prompt: 'go', session_id: SID, transcript_path: '/t', cwd: '/w', ...(mode !== undefined && { permission_mode: mode }), ...extra },
      async () => beneath,
    )
    await h.settle()
    return answered
  }
  /** A collector record through the telemetry.log hooks, as the engine raises its own. */
  const record = async (h: ReturnType<typeof harness>, event: string, attributes: Record<string, unknown>) => {
    await h.hook('telemetry.log', { to: 'collector' })(h.engine, { to: 'collector', event, attributes, loggedAt: '2026-10-29T00:00:00.000Z' }, async () => ({ value: undefined }))
    await h.settle()
  }
  const MODE_KEYS = ['permissionMode', 'permissionModeAt', 'permissionModeFrom']

  test('absent until the session reports a mode; then the heartbeat and read status carry the word, when it was read and the event it came from', async () => {
    const h = harness()
    await h.ready()
    const before = await beat(h)
    expect(MODE_KEYS.filter((k) => k in before)).toEqual([])
    const status = (await h.command({ op: 'read', what: 'status' })) as { result: Record<string, unknown> }
    expect(MODE_KEYS.filter((k) => k in status.result)).toEqual([])
    await prompted(h, 'auto')
    expect(await beat(h)).toMatchObject({ permissionMode: 'auto', permissionModeAt: h.now(), permissionModeFrom: 'UserPromptSubmit' })
    expect(await h.command({ op: 'read', what: 'status' })).toMatchObject({ ok: true, result: { permissionMode: 'auto', permissionModeAt: h.now(), permissionModeFrom: 'UserPromptSubmit' } })
  })

  test('a switch a later classic hook event sees reaches the next heartbeat after it', async () => {
    const h = harness()
    await h.ready()
    await prompted(h, 'auto')
    expect(await beat(h)).toMatchObject({ permissionMode: 'auto' })
    h.advance(60_000)
    await h.permission('Bash', { command: 'ls' }, undefined, { decision: { behavior: 'allow' } }, undefined, 'default')
    await h.settle()
    expect(await beat(h)).toMatchObject({ permissionMode: 'default', permissionModeAt: h.now(), permissionModeFrom: 'PermissionRequest' })
  })

  test("a switch in the terminal reaches it as it happens, by the engine's permission_mode_changed record", async () => {
    const h = harness()
    await h.ready()
    await prompted(h, 'default')
    h.advance(1_000)
    await record(h, 'permission_mode_changed', { from_mode: 'default', to_mode: 'acceptEdits', trigger: 'shift_tab' })
    expect(await beat(h)).toMatchObject({ permissionMode: 'acceptEdits', permissionModeAt: h.now(), permissionModeFrom: 'permission_mode_changed' })
  })

  test('a switch is posted as it happens, not at the next beat: an idle session’s presence follows its child', async () => {
    const h = harness()
    await h.ready()
    await prompted(h, 'default')
    h.advance(1_000)
    const beats = h.ofType('heartbeat').length
    await record(h, 'permission_mode_changed', { from_mode: 'default', to_mode: 'acceptEdits', trigger: 'shift_tab' })
    expect(h.ofType('heartbeat').slice(beats)).toEqual([
      expect.objectContaining({ state: expect.objectContaining({ permissionMode: 'acceptEdits', permissionModeAt: h.now(), permissionModeFrom: 'permission_mode_changed' }) }),
    ])
  })

  test("a permission decision's record is no report: its mode is the one the check began under, which a switch since may have left", async () => {
    // Accepting ExitPlanMode switches plan to default before its dialog
    // settles, and the decision's record that follows still says plan.
    const h = harness()
    await h.ready()
    await prompted(h, 'plan')
    h.advance(1_000)
    await record(h, 'permission_mode_changed', { from_mode: 'plan', to_mode: 'default', trigger: 'exit_plan_mode' })
    const changedAt = h.now()
    h.advance(1_000)
    await record(h, 'tool_decision', { decision: 'accept', source: 'user_temporary', tool_name: 'ExitPlanMode', tool_use_id: 'toolu_1', permission_mode: 'plan' })
    expect(await beat(h)).toMatchObject({ permissionMode: 'default', permissionModeAt: changedAt, permissionModeFrom: 'permission_mode_changed' })
  })

  test("a subagent's report is its own loop's mode, never the session's", async () => {
    const h = harness()
    await h.ready()
    await prompted(h, 'auto')
    await h.permission('Bash', { command: 'ls' }, 'a1', { decision: { behavior: 'allow' } }, undefined, 'bypassPermissions')
    await record(h, 'permission_mode_changed', { from_mode: 'default', to_mode: 'plan', agent_id: 'a1' })
    await prompted(h, 'acceptEdits', { agent_id: 'a1' })
    expect(await beat(h)).toMatchObject({ permissionMode: 'auto', permissionModeFrom: 'UserPromptSubmit' })
  })

  test('a report that carries no mode word changes nothing', async () => {
    const h = harness()
    await h.ready()
    await prompted(h, undefined)
    await prompted(h, '')
    await prompted(h, 42)
    const none = await beat(h)
    expect(MODE_KEYS.filter((k) => k in none)).toEqual([])
    await prompted(h, 'plan')
    await prompted(h, undefined)
    expect(await beat(h)).toMatchObject({ permissionMode: 'plan' })
  })

  test('the UserPromptSubmit hook only observes: it answers what the hooks beneath answered', async () => {
    const h = harness()
    await h.ready()
    const blocked = { block: 'not now', additionalContext: ['x'] }
    expect(await prompted(h, 'auto', {}, blocked)).toBe(blocked)
  })

  test('a module reload says what was last reported before it, until the session reports again', async () => {
    const kept = new Map<string, unknown>()
    const before = harness({ sessionState: kept })
    await before.ready()
    await prompted(before, 'acceptEdits')
    const at = before.now()
    const reloaded = harness({ sessionState: kept, messages: [{ type: 'user' }] })
    await reloaded.ready()
    // Its child knows it from the first resync, before any beat.
    expect(reloaded.ofType('resync')[0]).toMatchObject({ permissionMode: 'acceptEdits', permissionModeAt: at, permissionModeFrom: 'UserPromptSubmit' })
    expect(await beat(reloaded)).toMatchObject({ permissionMode: 'acceptEdits', permissionModeAt: at, permissionModeFrom: 'UserPromptSubmit' })
    await record(reloaded, 'permission_mode_changed', { from_mode: 'acceptEdits', to_mode: 'plan', trigger: 'shift_tab' })
    expect(await beat(reloaded)).toMatchObject({ permissionMode: 'plan', permissionModeFrom: 'permission_mode_changed' })
    // A new process (a --resume) holds nothing: absent until it reports.
    const relaunched = harness()
    await relaunched.ready()
    expect(MODE_KEYS.filter((k) => k in relaunched.ofType('resync')[0]!)).toEqual([])
    const fresh = await beat(relaunched)
    expect(MODE_KEYS.filter((k) => k in fresh)).toEqual([])
  })
})
