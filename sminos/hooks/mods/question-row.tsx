import type { EngineInterface, RenderElement, RenderInput } from 'claude-code'

/** How a question call ended, as its row's bullet tells it. */
export type RowState = 'running' | 'done' | 'failed' | 'interrupted'

const BULLET: Record<RowState, string> = { running: 'inactive', done: 'success', failed: 'error', interrupted: 'warning' }

export const rowStateOf = (props: { isRunning: boolean; isErrored: boolean; isInterrupted?: boolean }): RowState =>
  props.isInterrupted === true ? 'interrupted' : props.isErrored ? 'failed' : props.isRunning ? 'running' : 'done'

/**
 * A question call's row, the sheet's and today's tool's alike: what it did,
 * then its questions, one line each, in place of the engine's head, which is
 * the call's raw JSON. The call's result stays the engine's own block under
 * it where the row does not say it.
 */
export function questionRow<E extends RenderInput>($: EngineInterface, e: E, { state, head, lines }: { state: RowState; head: string; lines: readonly string[] }): RenderElement {
  const { Box, Text } = $.ui.resolve(e)
  return (
    <Box flexDirection="column" marginTop={1}>
      <Box>
        <Text color={BULLET[state]}>⏺ </Text>
        <Text bold>{head}</Text>
      </Box>
      {lines.length === 0 ? null : (
        <Box flexDirection="row">
          <Text dimColor>{'  ⎿  '}</Text>
          <Box flexDirection="column">
            {lines.map((line, i) => (
              <Text key={`${i}:${line}`} color="inactive" wrap="truncate-end">
                {line}
              </Text>
            ))}
          </Box>
        </Box>
      )}
    </Box>
  )
}
