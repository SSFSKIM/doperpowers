import type { EngineInterface, On, SessionMessage } from 'claude-code'

import { withoutReminders } from './appeal-judge'

/**
 * The spawn of `doperpowers:advisor` (agents/advisor.md): a Fable agent an
 * Opus or Sonnet loop consults, which reads the repository and a copy of the
 * advisee's transcript.
 *
 * - Only an Opus or Sonnet caller gets it. `agent.offer` names no loop, so the
 *   listing cannot be narrowed by the caller's model; the spawn carries
 *   `parentModel`, so it is refused there, naming why.
 * - It runs in the foreground: the advisee waits on its answer.
 * - It runs on Fable whatever model the call names.
 * - Its prompt ends with the path of a text copy of the advisee's transcript
 *   and, for a subagent advisee, of the main conversation's, where your human
 *   partner's own words are. Each copy is rewritten at each consultation; one
 *   that cannot be written leaves the prompt saying so, and why.
 *
 * A follow-up by SendMessage resumes the same advisor and passes untouched.
 * Measured before it shipped: docs/doperpowers/specs/2026-12-13-advisor-design.md.
 */

export const ADVISOR = 'doperpowers:advisor'

/** Whether a loop on this model is one the advisor serves: Fable and its peers are at or above the advisor's own level. */
export const isAdvisee = (model: string) => /opus|sonnet/i.test(model)

/** The definition's pin, held against a caller's `model`, which would outrank it. */
const FABLE = 'fable'

/** How much of a tool's input and result one entry of the copy keeps. */
const INPUT_MAX = 800
const RESULT_MAX = 2000
/** The copy's ceiling in UTF-8 bytes, under `$.fs.write`'s 4 MiB: past it the oldest part goes. */
const COPY_MAX = 3_500_000
const CUT = '[earlier messages cut]\n'

const clip = (text: string, max: number) =>
  text.length > max ? `${text.slice(0, max)} [… ${text.length - max} more characters]` : text

/**
 * The transcript as text, oldest first: each user message (your human
 * partner's words, and what the engine delivers in that role: a compaction
 * summary, an agent's report, a notification) less the harness's reminders,
 * each assistant message's text, and its tool calls with what each returned,
 * both clipped. Tool results ride their calls, so a user message's own
 * results are not repeated.
 */
export function render(messages: readonly SessionMessage[]): string {
  const parts: string[] = []
  for (const m of messages) {
    if (m.role === 'user') {
      const text = withoutReminders(m.text)
      if (text !== '') parts.push(`## user\n${text}`)
      continue
    }
    const lines = m.text.trim() === '' ? [] : [m.text]
    for (const use of m.toolUses) {
      lines.push(`→ ${use.tool} ${clip(JSON.stringify(use.input), INPUT_MAX)}`)
      if (use.text !== undefined) lines.push(`← ${use.isError ? '(error) ' : ''}${clip(use.text, RESULT_MAX)}`)
    }
    if (lines.length > 0) parts.push(`## assistant\n${lines.join('\n')}`)
  }
  const text = parts.join('\n\n')
  const bytes = new TextEncoder().encode(text)
  if (bytes.length <= COPY_MAX) return text
  // The newest part that fits beside the marker, started on a character's first byte.
  let start = bytes.length - (COPY_MAX - CUT.length)
  while (((bytes[start] ?? 0) & 0xc0) === 0x80) start++
  return `${CUT}${new TextDecoder().decode(bytes.subarray(start))}`
}

/** One loop's copy: where it was written, or why it could not be. */
export type Copy = { path: string } | { failure: string }

/** What the advisor's prompt ends with: where each copy is, or why it is not there. */
export function recordNote(copies: { advisee: Copy; main?: Copy }): string {
  const { advisee, main } = copies
  const lines = ['---']
  lines.push('path' in advisee
    ? `The advisee's transcript up to this consultation, as text: ${advisee.path}`
    : `The advisee's transcript could not be copied (${advisee.failure}).`)
  if (main !== undefined) {
    lines.push('path' in main
      ? `The main conversation that dispatched it, as text (its user rows hold your human partner's words along with what the engine delivers in that role, such as a compaction summary or an agent's report, told apart by their framing; only their own words are the ground truth of intent): ${main.path}`
      : `The main conversation's transcript could not be copied (${main.failure}).`)
  }
  if (!('path' in advisee) && (main === undefined || !('path' in main))) lines.push('Judge from the brief and what you read.')
  return lines.join('\n')
}

const reason = (error: unknown) => (error instanceof Error ? error.message : String(error))

async function writeCopy($: EngineInterface, dir: string, name: string, agentId?: string): Promise<Copy> {
  try {
    const messages = await $.session.messages(agentId === undefined ? {} : { agentId })
    if (!Array.isArray(messages)) {
      const deny = (messages as { deny?: unknown }).deny
      return { failure: typeof deny === 'string' ? deny : `the transcript of ${agentId ?? 'the main conversation'} could not be read` }
    }
    const path = `${dir}/${name}.txt`
    await $.fs.write(path, render(messages))
    return { path }
  } catch (error) {
    return { failure: reason(error) }
  }
}

/** The copies for one consultation, each on its own: the advisee's loop and, for a subagent, the main conversation. */
async function copies($: EngineInterface, parentAgentId?: string): Promise<{ advisee: Copy; main?: Copy }> {
  let dir: string
  try {
    const tmp = ((await $.env.get('TMPDIR')) ?? '/tmp').replace(/\/+$/, '')
    dir = `${tmp}/doperpowers-advisor/${await $.session.id()}`
  } catch (error) {
    const none = { failure: reason(error) }
    return parentAgentId === undefined ? { advisee: none } : { advisee: none, main: none }
  }
  if (parentAgentId === undefined) {
    return { advisee: await writeCopy($, dir, 'main') }
  }
  return { advisee: await writeCopy($, dir, parentAgentId, parentAgentId), main: await writeCopy($, dir, 'main') }
}

export function registerAdvisor(on: On) {
  on('agent.spawn', { subagentType: ADVISOR }, async ($, e, next) => {
    if (e.resume !== undefined) {
      return next(e)
    }
    if (!isAdvisee(e.parentModel)) {
      return { deny: `The advisor runs on Fable to advise Opus and Sonnet loops; this one runs on ${e.parentModel}.` }
    }
    const note = recordNote(await copies($, e.parentAgentId))
    return next({ ...e, model: FABLE, background: false, prompt: `${e.prompt}\n\n${note}` })
  }).catch((_, e, next) => next(e))
}
