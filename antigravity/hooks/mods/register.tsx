import type { Register } from 'claude-code'
import {
  MAIN_NEON_MODEL_ID,
  createMainSessionState,
  drainMainRequeueOutbox,
  formatActiveNeonTurns,
  initMainSessionOnStart,
  pruneChildStoreEntries,
  registerMainSession,
  resolveMainNeonModelId,
  shutdownMainSession,
} from './main-session'

const TICK_MS = 200

const NEON_DESCRIPTION =
  'Gemini 4 Neon coding agent running through unmodified Google Antigravity ACP (agy acp) with the Claude Code harness bridge (Claude Bash, CLAUDE.md, and session MCP tools). ' +
  'Delegate standalone tasks (coding, debugging, research, review) for Neon to execute in its own agentic loop. ' +
  'Pass effort (low, medium, high, xhigh) to choose the Gemini 4 Neon thinking level (defaults to high); continue with SendMessage({ to: agentId | name }).'

const NEON_PROMPT =
  'Complete your delegated task using your built-in Antigravity file/web tools and the available Claude Code harness tools (claude_bash for shell, plus allowed host extensions). Return your final result clearly to the caller.'

export const NEON_DISALLOWED_TOOLS = [
  'mcp__to-human__message',
  'mcp__sminos__AskUserQuestion',
  'mcp__doperpowers__AskUserQuestion',
  'mcp__doperpowers__compact',
] as const

export function resolveNeonModelId(effort?: string): string {
  return resolveMainNeonModelId(effort)
}

export const register: Register = on => {
  const mainState = createMainSessionState()
  let tickerStarted = false

  registerMainSession(on, mainState)

  on('session.start', async ($, e, next) => {
    const started = await next(e)
    await initMainSessionOnStart($, mainState, e.isInteractive)
    try {
      const reg = await $.agent.register({
        name: 'neon',
        model: MAIN_NEON_MODEL_ID,
        effort: 'high',
        description: NEON_DESCRIPTION,
        prompt: NEON_PROMPT,
        disallowedTools: [...NEON_DISALLOWED_TOOLS],
      })
      mainState.registeredAgentName = reg.agent
    } catch (err) {
      $.ui.log(
        `failed to register neon agent: ${err instanceof Error ? err.message : String(err)}`,
        { to: 'debug' },
      )
    }
    void pruneChildStoreEntries($)
    if (!tickerStarted) {
      tickerStarted = true
      $.clock.every(TICK_MS, () => drainMainRequeueOutbox($, mainState))
    }
    return started
  })

  on('ui.render', { component: 'AbovePrompt' }, ($, e, next) => {
    if (e.props.hasSurvey) {
      return next(e)
    }
    const parts = formatActiveNeonTurns(mainState)
    if (parts.length === 0) {
      return next(e)
    }

    const { Box, Text } = $.ui.resolve(e)
    return (
      <Box>
        <Text bold>{`● ${parts.length} neon running:`}</Text>
        <Text dimColor>{` ${parts.join(', ')}`}</Text>
      </Box>
    )
  })

  on('session.end', async ($, e, next) => {
    await shutdownMainSession($, mainState)
    $.ui.invalidate('ui.render')
    return next(e)
  })
}
