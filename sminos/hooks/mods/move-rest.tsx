import type { AgentInfo, EngineInterface } from 'claude-code'

import { MAIN, caughtFile, given, homeOf, loopOf, moving, wakeAll, wakeLoop, wordsOf, writeList } from './move-state'
import type { Caught, Loop, MoveCall, MoveState, Owed, Rest } from './move-state'

/**
 * A session brought to rest for its move, with nothing cut in the middle (the session-move spec, D3).
 *
 * From the hold on: a tool call not begun yet is answered `NOT_RUN`, and that answer stands in the conversation, true
 * whatever becomes of the move; a call that runs goes on, until the limit, then is answered `ENDED`; a report handed over
 * passes; and no loop makes another model request. A loop is at rest from the row that holds its last open call's result:
 * before it, at the stop, the engine loses the call, on the main loop with its whole response, and on a subagent writes it as
 * the person's refusal (2.1.358). It need not have come to that next request: the engine makes one up for a minute and more on
 * a busy machine with a person's plugins, and nothing of that is lost, being made up again. What a loop was given and no row
 * of it holds yet (`owed`) is named to the mover, and given where it goes on; one that still makes its request up may be about to
 * take such a thing in, and is waited for until it stands at the request. An answer counts only as long as no row comes after
 * the ones it names: the stop looks once nothing can write any more, and has the session sealed again where one did.
 *
 * One thing more is waited for: a script of a loop's that a call left open. Astra's code tool answers `Script running with cell ID …`
 * where a script has run past its time, as a rule just as its command ended, and gives the rest at the next `wait`. The script is
 * this process's, and what it has not given yet, its commands' output with it, would end with the process. So its loop may make a
 * request, and that call: every other is answered `NOT_RUN`, one of the script's own too, which ends it. After `SCRIPT_REQUESTS` of
 * them the loop is held as any other, and the answer names what stands open (`scripts`): the move tells the loop that it ended.
 *
 * The hold is a lease: the mover renews it with each look, and one it stops renewing lets go. The look that finds the
 * session at rest may seal the hold for as long as a stop may take.
 */

/** The tools whose call hands an agent's report over: never held, since the report is what a parent waits for. */
export const HAND_OVERS: ReadonlySet<string> = new Set(['SubagentHandback', 'StructuredOutput'])
/** Tools that only wait for something else: ended at once, since nothing is lost. */
const WAITERS: ReadonlySet<string> = new Set(['TaskOutput'])
/** How many of a monitor's events that came too late to be read here are given at the other end, the newest. */
export const EVENTS_KEPT = 5
/** What the engine says for an agent that waits for its own work: no report, and never owed (2.1.358). */
export const NOT_REPORTED = 'This agent has not reported yet'
/** What it says for one whose turn ended with nothing handed over and nothing alive to wait for (2.1.358). */
export const NO_REPORT = 'The subagent ended without delivering a report'
/** How long the engine lets a background subagent stand still, unless its variable says otherwise (2.1.358). */
export const STALL_MS = 600_000
/** How long before that a held subagent must be free again, at least: what the last calls, the stop and a doubt take. */
const STALL_MARGIN_MS = 120_000
export const REST_TICK_MS = 1_000

export const notRun = (to: string) =>
  `[sminos] This call was not run: this session is being moved to ${to}. Nothing is wrong with the call. Make it again now.`
export const ended = (to: string) =>
  `[sminos] This call had begun, and was ended because this session is being moved to ${to}. What it had done by then stands and the rest was not done: look at what is there before you make it again.`

export const isHand = (tool: string) => HAND_OVERS.has(tool)

/** The code tool's two calls (the astra-code plugin), and how it answers for a script that is not over. */
const SCRIPT_TOOL = /^mcp__astra[-_]code__(exec|wait)$/
const SCRIPT_OPEN = /^Script running with cell ID (\S+)/
/** How many requests a held loop may make for the rest of its scripts: the model may do something else first. */
export const SCRIPT_REQUESTS = 3

/** Notes, by a call's answer, whether a script of the loop's stands open. A call that was not run says nothing of it. */
export function scriptStands(loop: Loop, e: { tool: string; cell_id?: unknown }, result: { deny?: unknown; text?: unknown; result?: unknown }) {
  const which = SCRIPT_TOOL.exec(e.tool)?.[1]
  if (which === undefined || result.deny !== undefined) {
    return
  }
  const said = typeof result.text === 'string' ? result.text : typeof result.result === 'string' ? result.result : ''
  const cell = SCRIPT_OPEN.exec(said)?.[1]
  if (cell !== undefined) {
    loop.scripts.add(cell)
  } else if (which === 'wait' && typeof e.cell_id === 'string') {
    loop.scripts.delete(e.cell_id)
  }
}

/** Whether a loop may go on in the hold, for the rest of a script. */
export const mayFinish = (loop: Loop) => moving.rest?.sealedUntil === 0 && loop.scripts.size > 0 && loop.asked < SCRIPT_REQUESTS
/** Whether a call is what it may go on for. */
export const isRest = (loop: Loop, tool: string) => loop.scripts.size > 0 && SCRIPT_TOOL.exec(tool)?.[1] === 'wait'

/** The hold begun, or its lease renewed. */
export function hold($: EngineInterface, now: number, ask: { op: string; to: string; leaseMs: number; limitMs: number; stallMs: number }): Rest {
  const held = moving.rest
  if (held !== undefined && held.op === ask.op) {
    held.until = now + ask.leaseMs
    held.leaseMs = ask.leaseMs
    return held
  }
  const rest: Rest = { op: ask.op, to: ask.to, until: now + ask.leaseMs, leaseMs: ask.leaseMs, limitAt: now + ask.limitMs, stallMs: ask.stallMs, sealedUntil: 0, since: now, caught: moving.due.splice(0) }
  moving.rest = rest
  if (rest.caught.length > 0) {
    void fileCaught($, rest).catch(() => undefined)
  }
  for (const loop of moving.loops.values()) {
    loop.asked = 0
    for (const call of loop.calls) {
      if (!isHand(call.tool) && (!call.begun || WAITERS.has(call.tool))) {
        cutCall(call, 'not-run', notRun(rest.to))
      }
    }
  }
  moving.timer?.cancel()
  moving.timer = $.clock.every(REST_TICK_MS, () => void tick($))
  return rest
}

/** When the first subagent held was, or undefined where none is. */
export function firstHeld(): number | undefined {
  const at = [...moving.loops.values()].filter((l) => l.id !== MAIN && l.heldAt !== undefined).map((l) => l.heldAt as number)
  return at.length > 0 ? Math.min(...at) : undefined
}

/** When the calls that run on are ended: at the mover's limit, or before the engine ends a subagent held for them as stalled. */
export function limitOf(rest: Rest): number {
  const held = firstHeld()
  return held === undefined ? rest.limitAt : Math.min(rest.limitAt, held + Math.max(0, rest.stallMs - STALL_MARGIN_MS))
}

/** What each cut call was answered with, by its id, until the engine is done with it: one that comes to run only then is not let. */
export const answered = new Map<string, string>()

/** The engine ends what a call still runs as its hook answers (a shell's command by SIGKILL, measured on 2.1.358). */
function cutCall(call: MoveCall, how: 'not-run' | 'ended', words: string) {
  if (call.wasCut === undefined) {
    call.wasCut = how
    answered.set(call.id, words)
    call.cut(words)
  }
}

/** A call found to wait for a person, or the classifier, while the session is held: it has not begun, and is answered so. */
export function cutWaiting(call: MoveCall) {
  if (moving.rest !== undefined && !isHand(call.tool)) {
    cutCall(call, 'not-run', notRun(moving.rest.to))
  }
}

/** Once a second while the session is held: the lease, and the limit of the calls that run on. */
async function tick($: EngineInterface) {
  const rest = moving.rest
  if (rest === undefined) {
    return
  }
  const now = await $.clock.now()
  if (rest !== moving.rest) {
    return
  }
  if (now > Math.max(rest.until, rest.sealedUntil)) {
    $.ui.log('move: nobody renewed the hold: the session goes on here', { to: 'debug' })
    letGo($)
    return
  }
  if (rest.sealedUntil !== 0 && now > rest.sealedUntil) {
    // No stop came of it: what a loop is still to read, it may read again.
    rest.sealedUntil = 0
    wakeAll()
  }
  if (now >= limitOf(rest)) {
    for (const loop of moving.loops.values()) {
      for (const call of loop.calls) {
        if (!isHand(call.tool)) {
          cutCall(call, call.begun ? 'ended' : 'not-run', call.begun ? ended(rest.to) : notRun(rest.to))
        }
      }
    }
  }
}

/** The hold over: every loop goes on, and what was caught meanwhile is given now. */
export function letGo($: EngineInterface) {
  const rest = moving.rest
  moving.rest = undefined
  moving.timer?.cancel()
  moving.timer = undefined
  $.state.set({ plugin: 'sminos', key: 'move' }, null).catch(() => undefined)
  wakeAll()
  if (rest !== undefined && rest.caught.length > 0) {
    moving.due.push(...rest.caught)
    // One giver at a time: one that waits to try again may outlast the next hold.
    const mine = moving
    mine.giving = (mine.giving ?? Promise.resolve()).then(() => giveDue($, mine, rest.op)).catch(() => undefined)
  }
}

/** What was caught in this hold, on disk too: the mover reads there what came after its last look (sminos_move_rest.py). */
export async function fileCaught($: EngineInterface, rest: Rest) {
  if (rest.isUnfiled !== true) {
    await writeList($, caughtFile(await homeOf($), rest.op), rest.caught)
  }
}

/** One after the other. The file that holds them goes once all are taken in; a hold begun meanwhile takes over those that are not. */
async function giveDue($: EngineInterface, mine: MoveState, op: string) {
  const isStill = () => moving === mine && mine.rest === undefined
  while (isStill() && mine.due.length > 0) {
    const c = mine.due[0] as Caught
    if (!(await given($, c.to, wordsOf(c), isStill))) {
      return
    }
    for (const list of [mine.due, ...(mine.rest === undefined ? [] : [mine.rest.caught])]) {
      if (list.includes(c)) {
        list.splice(list.indexOf(c), 1)
      }
    }
    if (mine.rest !== undefined) {
      await fileCaught($, mine.rest).catch(() => undefined)
    }
  }
  if (isStill()) {
    await $.fs.remove(caughtFile(await homeOf($), op))
  }
}

export function owe(loop: Loop, item: Owed) {
  if (item.mark.trim() === '') {
    return
  }
  loop.owed.push(item)
  if (item.kind === 'event') {
    // Only these may be dropped: the rest somebody waits for.
    const old = loop.owed.filter((o) => o.kind === 'event' && o.from === item.from).slice(0, -EVENTS_KEPT)
    loop.owed = loop.owed.filter((o) => !old.includes(o))
  }
}

const trimmed = (text: string) => text.split('\n').map((line) => line.trim()).join('\n').trim()

/** How often the words stand in the text by themselves: from the start of a line to the end of one, or to where the mark was cut. */
function standsIn(row: string, words: string, isCut: boolean): number {
  const [text, mark] = [trimmed(row), trimmed(words)]
  let n = 0
  // Words that hold nothing (a picture sent alone) are owed to nobody (`owe`), and would be found for ever.
  for (let at = mark === '' ? -1 : text.indexOf(mark); at >= 0; at = text.indexOf(mark, at + mark.length)) {
    const end = text[at + mark.length]
    n += Number((at === 0 || text[at - 1] === '\n') && (isCut || end === undefined || end === '\n'))
  }
  return n
}

/** A report shorter than this says little by itself: its agent's id must stand beside it. */
const SHORT = 80

/** How many of a monitor's events (not its end) a row holds, by the mark of its task. */
const eventsIn = (row: string, mark: string) => (row.match(NOTIFICATION) ?? []).filter((n) => n.includes(mark) && isEvent(n)).length
/** One task's notice; a row, or a record of the queue, may carry several, among other words. */
export const NOTIFICATION = /<task-notification>[\s\S]*?<\/task-notification>/g
export const isEvent = (notice: string) => notice.includes('<event>') && !notice.includes('<status>')

/** A report known by what carries it (a hand-back's sender, a notification's task), or by the whole of its text: an id alone stands in any list of agents. */
function showsReport(row: string, o: Owed): number {
  const carried = row.split(`from="${o.mark}"`).length + row.split(`<task-id>${o.mark}</task-id>`).length - 2
  return carried > 0 ? carried : Number((o.text.length >= SHORT || row.includes(o.mark)) && standsIn(row, o.text, false) > 0)
}

/**
 * A row a loop was given (never one of its own responses): what it shows is owed no more, one thing for each time it is
 * there. `result` is what a tool's result holds: a report may come that way, and nothing else is read there, since a
 * command's output can quote anything. Answers with the ids of what the row brought.
 */
export function rowShows(loop: Loop, door: string, text: string, result = ''): string[] {
  if (loop.owed.length === 0 || (text === '' && result === '') || door === 'response') {
    return []
  }
  const times = (o: Owed) =>
    o.kind === 'report'
      ? showsReport(result === '' ? text : result, o)
      : o.kind === 'event'
        ? eventsIn(text, o.mark)
        : o.kind !== 'prompt'
        ? text.split(o.mark).length - 1 - eventsIn(text, o.mark)
        : door === 'tool-result'
          ? 0
          : standsIn(text, o.mark, o.text.length > o.mark.length)
  const left = new Map<string, number>()
  const shown: string[] = []
  loop.owed = loop.owed.filter((o) => {
    const key = `${o.kind === 'event'} ${o.mark}`
    const n = left.get(key) ?? times(o)
    left.set(key, n - 1)
    if (n > 0 && o.from !== undefined) {
      shown.push(o.from)
    }
    return n <= 0
  })
  return shown
}

/** Before a loop's next response: nothing of the last one is open. */
export function clearCalls(loop: Loop) {
  loop.isReady = false
  loop.isEnding = false
  loop.open.clear()
}

/** A row of a loop's: whether its next request has all it answers, every call of the last response having its result in one. */
export function rowReadies(loop: Loop, door: string, content: unknown) {
  const blocks = Array.isArray(content) ? (content as { type?: unknown; id?: unknown; name?: unknown; tool_use_id?: unknown }[]) : []
  if (door === 'response') {
    loop.isReady = false
    for (const b of blocks) {
      if (b?.type === 'tool_use' && typeof b.id === 'string') {
        loop.open.add(b.id)
        loop.isEnding ||= typeof b.name === 'string' && isHand(b.name)
      }
    }
  } else if (door === 'prompt' || door === 'tool-result' || door === 'delivery') {
    for (const b of blocks) {
      if (b?.type === 'tool_result' && typeof b.tool_use_id === 'string') {
        loop.open.delete(b.tool_use_id)
      }
    }
    loop.isReady = loop.open.size === 0 && !loop.isEnding
  }
}

/** What an answer says of one loop. */
export type LoopView = {
  id: string
  /** `held`: in a turn, at rest, whether it stands at its next request or is on its way there; `waiting`: its turn is over and work of its own goes on; `idle`: neither; else what keeps it from rest. */
  state: 'held' | 'waiting' | 'idle' | 'request' | 'calls' | 'turn' | 'compacting' | 'unknown'
  isAtRest: boolean
  parent?: string
  type?: string
  description?: string
  workflow?: string
  lastRow?: string
  /** The scripts that would end with the process, by their cells' ids: said at rest, once no request is made for them any more. */
  scripts?: string[]
  calls: { id: string; tool: string; what: string; begun: boolean; since?: number }[]
  unread: { kind: string; text: string; from?: string }[]
}

const ENDED = new Set(['completed', 'failed', 'killed'])

/**
 * The session's loops as they stand: those of the table, and those only the engine lists (older than the module). A
 * finished agent is left out unless something of it is still to be said. `isMainIdle`: whether the main loop, unseen by
 * this module, is known to be between turns.
 */
export function viewLoops(listed: readonly Pick<AgentInfo, 'id' | 'status' | 'parentId' | 'type' | 'description'>[], isMainIdle: boolean): LoopView[] {
  const views: LoopView[] = []
  const byId = new Map(listed.map((a) => [a.id, a]))
  for (const id of new Set([MAIN, ...moving.loops.keys(), ...byId.keys()])) {
    const loop = moving.loops.get(id)
    const info = byId.get(id)
    const calls = [...(loop?.calls ?? [])].filter((c) => c.wasCut === undefined).map(({ id: callId, tool, what, begun, since }) => ({ id: callId, tool, what, begun, ...(since !== undefined && { since }) }))
    const unread = (loop?.owed ?? []).map(({ kind, text, from }) => ({ kind, text, ...(from !== undefined && { from }) }))
    let state: LoopView['state']
    if (loop !== undefined && loop.compacting > 0) {
      state = 'compacting'
    } else if (loop !== undefined && loop.phase !== 'idle') {
      state = calls.length === 0 && (loop.phase === 'held' || (loop.phase === 'turn' && loop.isReady && loop.owed.length === 0 && !mayFinish(loop))) ? 'held' : loop.phase === 'request' ? 'request' : calls.length > 0 ? 'calls' : 'turn'
    } else if (id === MAIN) {
      state = loop?.turnId !== undefined || isMainIdle ? 'idle' : 'unknown'
    } else if (info === undefined || ENDED.has(info.status)) {
      // Its report is on its way to whoever waits for it, and in no row and no list of ours yet.
      state = loop?.report === undefined ? 'idle' : 'turn'
    } else {
      state = info.status === 'waiting' || info.status === 'idle' ? 'waiting' : 'unknown'
    }
    if (id !== MAIN && state === 'idle' && unread.length === 0) {
      continue
    }
    const parent = info?.parentId ?? loop?.parent
    const type = info?.type ?? loop?.type
    const description = info?.description ?? loop?.description
    views.push({
      id,
      state,
      isAtRest: state === 'held' || state === 'waiting' || state === 'idle',
      ...(parent !== undefined && { parent }),
      ...(type !== undefined && { type }),
      ...(description !== undefined && { description }),
      ...(loop?.workflow !== undefined && { workflow: loop.workflow }),
      ...(loop?.lastRow !== undefined && { lastRow: loop.lastRow }),
      ...(loop !== undefined && loop.scripts.size > 0 && { scripts: [...loop.scripts] }),
      calls,
      unread,
    })
  }
  return views
}

/** The loop of a call, a request or a row that carries `agentId`, noted as in a turn (one whose start this module did not see). */
export function inTurn(agentId: string | undefined, turnId: string): Loop {
  const loop = loopOf(agentId)
  loop.turnId = turnId
  return loop
}
