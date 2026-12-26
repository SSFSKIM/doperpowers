import type { EngineInterface, RenderElement, RenderInput } from 'claude-code'

import { cut, refusalOf, textOf } from './message-row'

/**
 * SpawnThread's row: the thread's name, its model and effort, the machine it
 * runs on, what became of the call, and the task's first line, in place of
 * the call's raw input and result. ctrl+o shows the call whole.
 *
 * The outcome is read from the result text, which SpawnThread writes itself
 * (`formatSpawnOutcome` in tools.tsx: its opening words are what `OUTCOMES`
 * reads, change both), so a row drawn after a resume reads as it did. An
 * accepted request's settled outcome comes later as a message, which
 * to-human draws where it is a failure; the row, drawn once, keeps saying
 * the launch was under way.
 */
export type SpawnView = {
  state: 'running' | 'started' | 'accepted' | 'unknown' | 'failed' | 'interrupted'
  name: string
  /** Model and effort as given (`default model` where neither is), then where it runs. */
  detail: string
  /** What became of the call; `error` where it is a refusal. */
  status?: string
  error?: string
  /** The task's first line, cut. */
  preview: string
}

const PREVIEW_MAX = 100

/** Each settled result by its opening words: the thread's name, and for a started one its short id and machine. */
const OUTCOMES = {
  started: /^Started thread (\S*) \(session ([^\s)]*)(?: on ([^)]*))?\)/,
  accepted: /^Accepted thread spawn request \S* for "([^"]*)"/,
  unknown: /^Outcome unknown for thread "([^"]*)": ([\s\S]*)$/,
} as const

/** Errors that leave the launch unknown: the hook failed or timed out, or its answer was not read (`runSpawnThread`, `failClosedResult`). */
const UNCERTAIN = /^SpawnThread(?: failed: |: outcome could not be parsed| aborted before returning)/
const OPENING = /^SpawnThread(?: refused| failed)?: /

/** What a SpawnThread row draws, from the call as the row has it. */
export function spawnView(props: { input: unknown; output?: unknown; isRunning: boolean; isErrored: boolean; isInterrupted?: boolean }): SpawnView {
  const input = (typeof props.input === 'object' && props.input !== null ? props.input : {}) as Record<string, unknown>
  const field = (key: string) => {
    const value = input[key]
    return typeof value === 'string' && value.trim() !== '' ? value.trim() : undefined
  }
  const text = props.output === undefined ? '' : textOf(props.output)
  const started = OUTCOMES.started.exec(text)
  const accepted = OUTCOMES.accepted.exec(text)
  const unknown = OUTCOMES.unknown.exec(text)
  // A call that gave no name has the one sminos chose, once its result names it.
  const name = field('name') ?? [started, accepted, unknown].map((m) => m?.[1]).find((n) => n !== undefined && n !== '') ?? 'new thread'
  const [model, effort, host] = [field('model'), field('effort'), field('host') ?? started?.[3]]
  const detail = [model ?? 'default model', effort, host === undefined ? 'on this machine' : `on ${host}`].filter((part) => part !== undefined).join(' · ')
  const preview = cut((field('prompt') ?? '').split('\n').find((line) => line.trim() !== '') ?? '', PREVIEW_MAX)
  const base = { name, detail, preview }
  if (props.isInterrupted === true) return { ...base, state: 'interrupted', status: 'interrupted' }
  if (props.isRunning || props.output === undefined) return { ...base, state: 'running', status: 'starting…' }
  if (props.isErrored) {
    const why = refusalOf(text)
    const reason = why.replace(OPENING, '')
    return UNCERTAIN.test(why) ? { ...base, state: 'unknown', status: `not known to have started: ${reason}` } : { ...base, state: 'failed', error: reason }
  }
  if (started !== null) return { ...base, state: 'started', status: `started [${started[2]}]` }
  if (accepted !== null) return { ...base, state: 'accepted', status: 'launching; its outcome comes as a message' }
  if (unknown !== null) return { ...base, state: 'unknown', status: `not known to have started: ${cut(unknown[2]!)}` }
  return { ...base, state: 'started', status: cut(text) }
}

const BULLET: Record<SpawnView['state'], string> = { running: 'inactive', started: 'success', accepted: 'success', unknown: 'warning', failed: 'error', interrupted: 'warning' }

/** The row: `⏺ Spawn thread → <name> (<model> · <effort> · on <machine>)`, then what became of it and the task's first line, dim. */
export function spawnRow<E extends RenderInput>($: EngineInterface, e: E, view: SpawnView): RenderElement {
  const { Box, Text } = $.ui.resolve(e)
  const quoted = view.preview === '' ? '' : `"${view.preview}"`
  return (
    <Box flexDirection="column" marginTop={1}>
      <Box>
        <Text color={BULLET[view.state]}>⏺ </Text>
        <Text bold>Spawn thread</Text>
        <Text>{` → ${view.name}`}</Text>
        <Text dimColor>{` (${view.detail})`}</Text>
      </Box>
      <Box flexDirection="row">
        <Text dimColor>{'  ⎿  '}</Text>
        <Box flexDirection="column">
          {view.error !== undefined ? <Text color="error">{`not started: ${view.error}`}</Text> : null}
          {view.status !== undefined ? <Text {...(view.state === 'unknown' ? { color: 'warning' } : {})}>{view.status}</Text> : null}
          {quoted !== '' ? <Text dimColor>{quoted}</Text> : null}
        </Box>
      </Box>
    </Box>
  )
}
