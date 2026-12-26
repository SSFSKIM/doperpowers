import type { On } from 'claude-code'

import type { Part } from './edits'
import { runOf } from './edits'
import type { View } from './to-human'

/** sminos' tool that starts a persistent thread, by its bare name. */
export const SPAWN_THREAD = 'SpawnThread'

/** One spawn as its line names it: `name`, then what else is said of it (a thread's model, effort and machine). */
export type Spawn = { kind: 'subagent' | 'thread'; name: string; more: string[] }

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null
const text = (value: unknown) => (typeof value === 'string' && value.trim() !== '' ? value.trim().replace(/\s+/g, ' ') : undefined)

/** A plugin tool's result as text: a string, or its text blocks. */
const said = (output: unknown): string =>
  typeof output === 'string' ? output : Array.isArray(output) ? output.map((block) => (isRecord(block) && typeof block.text === 'string' ? block.text : '')).join('\n') : ''

/**
 * SpawnThread's two answers that a thread was asked for and not refused, by
 * their opening words (`formatSpawnOutcome`, sminos/hooks/mods/tools.tsx,
 * which `tests/mods/spawn-outcomes.ts` holds these to): started, with its
 * machine, or its launch still under way.
 */
const STARTED = /^Started thread (\S*) \(session [^\s)]*(?: on ([^)]*))?\)/
const ACCEPTED = /^Accepted thread spawn request \S* for "([^"]*)"/

/**
 * The spawn a call made, read from its row's props; none for any other tool,
 * and none until the call has settled as one that started something. A call
 * with no result yet keeps the row beneath, which shows its progress. A
 * refused or cut one, or a thread not known to have started, keeps it too,
 * since what went wrong is what there is to read.
 */
export function spawnOf(props: { tool: string; input: unknown; output?: unknown; isErrored: boolean; isInterrupted: boolean }): Spawn | undefined {
  if ((props.tool !== 'Agent' && props.tool !== SPAWN_THREAD) || props.output === undefined || props.isErrored || props.isInterrupted) return undefined
  const input = isRecord(props.input) ? props.input : {}
  if (props.tool === 'Agent') {
    return { kind: 'subagent', name: text(input.description) ?? text(input.name) ?? text(input.subagent_type) ?? 'unnamed', more: [] }
  }
  const answer = said(props.output)
  const started = STARTED.exec(answer)
  const accepted = ACCEPTED.exec(answer)
  if (started === null && accepted === null) return undefined
  const more = [text(input.model) ?? 'default model', text(input.effort), text(input.host) ?? text(started?.[2]), accepted === null ? undefined : 'launching']
  return { kind: 'thread', name: text(input.name) ?? text((started ?? accepted)?.[1]) ?? 'unnamed', more: more.filter((part) => part !== undefined) }
}

/** The line of a run of spawns of one kind: `Spawned 2 threads: docs-audit · opus · high · mini, probe · default model · macbook`. */
export function spawnedParts(spawns: readonly Spawn[]): Part[] {
  const noun = `${spawns[0]?.kind ?? 'subagent'}${spawns.length === 1 ? '' : 's'}`
  return [
    { text: `Spawned ${spawns.length} ${noun}: ` },
    ...spawns.flatMap((spawn, i): Part[] => [
      ...(i > 0 ? [{ text: ', ' }] : []),
      { text: spawn.name, bold: true },
      ...(spawn.more.length > 0 ? [{ text: ` · ${spawn.more.join(' · ')}` }] : []),
    ]),
  ]
}

const SPAWNED = 'to-human-spawned'
const SPAWNED_ROW = 'to-human-spawned-row'
/** The ground an unfolded run's rows stand on, as an unfolded run of edits does (edits.tsx). */
const CARD = 'userMessageBackgroundHover'

/**
 * Folds the report's spawns into one line for each run of them: subagents by
 * their tasks, threads by their name, model, effort and machine, drawn as the
 * transcript's notices are (`∷ …`). A run is the spawns of one kind with no
 * other row between them. A press on the line unfolds the rows beneath it, as
 * a run of edits unfolds. Only the report on the terminal draws it (`View.isFolding`);
 * the full transcript, ctrl+o and the other surfaces keep the rows.
 *
 * Several `Agent` calls of one response never reach a run: the engine draws
 * them as one row of its own (`3 background agents launched`, then a line
 * each), which it offers to no render hook (2.1.358). Each draws as a row
 * here only while the response still streams, so with no result, and a run
 * holds only calls that have theirs: the first of a run draws its line, and
 * one the engine took up would leave the rest with none.
 */
export function registerSpawned(on: On, view: View) {
  const spawns = { subagent: new Map<string, Spawn>(), thread: new Map<string, Spawn>() }
  const known = (id: string) => spawns.subagent.get(id) ?? spawns.thread.get(id)
  // What each call's line last read of it, so one that settles beside another asks its run's rows again;
  // a row that lands beside one does so as the view places it (`see`).
  const seen = new Map<string, string>()
  // The runs unfolded by a press, by their first call.
  const shown = new Set<string>()
  // Results drawn before their call's row told what it started: the call redraws them.
  const early = new Set<string>()

  on('ui.render', { component: 'ToolUse' }, async ($, e, next) => {
    if (e.surface !== 'terminal' || e.props.isExpanded || (e.props.tool !== 'Agent' && e.props.tool !== SPAWN_THREAD)) return next(e)
    const id = e.requestId
    const spawn = spawnOf(e.props)
    const signature = spawn === undefined ? '' : JSON.stringify(spawn)
    if ((seen.get(id) ?? '') !== signature) {
      const kind = (spawn ?? known(id))!.kind
      seen.set(id, signature)
      if (spawn === undefined) {
        spawns[kind].delete(id)
        view.spawned.delete(id)
      } else {
        spawns[kind].set(id, spawn)
        view.spawned.add(id)
      }
      const at = view.order.indexOf(id)
      const besideOne = at >= 0 && [view.order[at - 1], view.order[at + 1]].some((other) => other !== undefined && spawns[kind].has(other))
      if ((besideOne || early.has(id)) && view.isFolding()) $.ui.invalidate('ui.render')
    }
    if (spawn === undefined || !view.isFolding()) return next(e)

    const run = runOf(view.order, spawns[spawn.kind], id)
    const head = run[0]!
    const { Box, Text, Button } = $.ui.resolve(e)
    if (head !== id) {
      return shown.has(head) ? <Box flexDirection="column" backgroundColor={CARD}>{await next(e)}</Box> : <Box />
    }
    const isShown = shown.has(head)
    const line = (
      <Box key={SPAWNED_ROW}>
        <Button key={SPAWNED} plain dimColor hover={{ inverse: false, dimColor: false }} onPress={() => {
          if (!shown.delete(head)) shown.add(head)
        }}>
          {'∷ '}
          {spawnedParts(run.flatMap((call) => known(call) ?? [])).map((part) => (part.bold ? <Text bold>{part.text}</Text> : part.text))}
          {isShown ? '' : ' ›'}
        </Button>
      </Box>
    )
    return isShown ? (
      <Box flexDirection="column" marginTop={1} backgroundColor={CARD}>
        {line}
        {await next(e)}
      </Box>
    ) : (
      <Box marginTop={1}>{line}</Box>
    )
  })

  // What the call answered is its result's row: drawn only while its run is unfolded.
  on('ui.render', { component: 'ToolResult' }, async ($, e, next) => {
    if (e.surface !== 'terminal' || e.props.isExpanded || (e.props.tool !== 'Agent' && e.props.tool !== SPAWN_THREAD) || !view.isFolding()) return next(e)
    const spawn = known(e.requestId)
    if (spawn === undefined) {
      if (!e.props.isErrored) early.add(e.requestId)
      return next(e)
    }
    early.delete(e.requestId)
    const run = runOf(view.order, spawns[spawn.kind], e.requestId)
    const { Box } = $.ui.resolve(e)
    if (!shown.has(run[0]!)) return <Box />
    return (
      <Box flexDirection="column" backgroundColor={CARD} paddingBottom={run.at(-1) === e.requestId ? 1 : 0}>
        {await next(e)}
      </Box>
    )
  })

  // The line is the terminal's alone.
  on('ui.press', { element: SPAWNED }, async ($, e, next) => {
    if (e.surface !== 'terminal') return next(e)
    const result = await next(e)
    $.ui.invalidate('ui.render')
    return result
  })
}
