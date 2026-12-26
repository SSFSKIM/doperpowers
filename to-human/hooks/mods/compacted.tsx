import type { ApiContentBlock, EngineInterface, On } from 'claude-code'

/**
 * A compaction in the report: one line, `Compacted: 439k → 38k`.
 *
 * A typed `/compact` prints a row that opens with `Compacted (ctrl+o to see
 * full summary)` and then repeats, in full, what every PreCompact and
 * PostCompact hook printed, which here is the summarizer's whole instructions.
 * No render hook is asked about that row (2.1.358: `CommandOutput` is raised
 * for a plugin's command, not for this one), so it is rewritten as it is kept:
 * the line in its place, in every later drawing of it, and the model is not
 * handed the instructions a second time. A hook that failed keeps its lines.
 *
 * Every other compaction (the harness's own at its threshold, the compact
 * tool's) prints nothing, so its line is a notice this plugin appends, which
 * no model reads. It waits until the compaction stands in the transcript: the
 * engine files a row appended while it installs one ahead of the boundary,
 * where a resume no longer draws it. So it goes in ahead of the first row that
 * is the conversation's again (the resume prompt, the next response), or on
 * its own where none comes for `SETTLE_MS`.
 *
 * What the engine draws beside them, one line for each thing it put back
 * (`Loaded …/CLAUDE.md`, `Referenced file …`, `Skills restored (…)`), is drawn
 * through no hook, and dropping its row would take the content from the model.
 */

/** How long the line waits for a row to go in ahead of: the compaction's own rows are kept within milliseconds of its boundary. */
export const SETTLE_MS = 1000

const STDOUT = /^<local-command-stdout>([\s\S]*)<\/local-command-stdout>$/
/** A hook's report in the row, from the line that names it to the next one's: `PreCompact [<command>] completed successfully: <what it printed>`. */
const REPORT = /^(?:PreCompact|PostCompact) \[/
const SUCCEEDED = /\] completed successfully(?::|$)/

const dim = (line: string) => `\u001b[2m${line}\u001b[22m`

/** A token count as a person reads it: thousands, or itself below one. */
const kilo = (tokens: number) => (tokens < 1000 ? String(tokens) : `${Math.round(tokens / 1000)}k`)

/** A compaction's sizes, where the engine recorded them. */
export type Sizes = { tokensBefore?: number; tokensAfter?: number }

export const compactedLine = ({ tokensBefore, tokensAfter }: Sizes) =>
  tokensBefore === undefined || tokensAfter === undefined ? 'Compacted' : `Compacted: ${kilo(tokensBefore)} → ${kilo(tokensAfter)}`

/**
 * What `/compact` printed (`text`, the kept row's), cut to the line and the
 * reports of the hooks that did not succeed; undefined for any other row.
 */
export function shortOutput(text: string, sizes: Sizes): string | undefined {
  const printed = STDOUT.exec(text)?.[1]?.replace(/\u001b\[[0-9;]*m/g, '')
  if (printed === undefined || !/^Compacted\b/.test(printed)) return undefined
  const reports: string[][] = []
  for (const line of printed.split('\n').slice(1)) {
    if (REPORT.test(line)) reports.push([line])
    else reports.at(-1)?.push(line)
  }
  const failed = reports.filter(([head]) => !SUCCEEDED.test(head!)).flat()
  return `<local-command-stdout>${[compactedLine(sizes), ...failed].map(dim).join('\n')}</local-command-stdout>`
}

const textOf = (content: readonly ApiContentBlock[]) => (content.length === 1 && content[0]!.type === 'text' ? String((content[0] as { text?: unknown }).text ?? '') : undefined)

async function say($: EngineInterface, sizes: Sizes) {
  try {
    const kept = await $.session.append({ message: { type: 'system', name: 'to-human.compacted', content: [{ type: 'text', text: `∷ ${compactedLine(sizes)}` }] } })
    if (kept.deny !== undefined) {
      $.ui.log(`to-human: a compaction's line was refused (${kept.deny})`, { to: 'debug' })
    }
  } catch (error) {
    $.ui.log(`to-human: a compaction's line could not be kept (${String(error)})`, { to: 'debug' })
  }
}

/**
 * Registers the line, for the main conversation once the view is on (`isOn`),
 * and not under a MAWS, which draws compactions its own way.
 */
export function registerCompacted(on: On, isOn: () => boolean) {
  // The compaction being installed: its sizes, and whether a typed /compact's row will say them.
  let last: (Sizes & { isTyped: boolean }) | undefined
  // The line of one installed, until it is appended.
  let owed: (() => Promise<void>) | undefined

  on('session.compact', { trigger: /^(?:manual|auto|plugin)$/ }, async ($, e, next) => {
    const result = await next(e)
    if (e.agentId === undefined && result.skip === undefined) {
      last = { tokensBefore: result.tokensBefore, tokensAfter: result.tokensAfter, isTyped: e.trigger === 'manual' }
    }
    return result
  })

  on('session.append', { door: 'compaction' }, async ($, e, next) => {
    if (e.agentId !== undefined || last === undefined || !isOn() || ((await $.env.get('MAWS_NATIVE_TO_HUMAN')) ?? '') !== '') {
      return next(e)
    }
    const sizes = last
    if (!sizes.isTyped) {
      if (e.message.name === 'compact_boundary') {
        last = undefined
        const line = async () => {
          if (owed === line) {
            owed = undefined
            await say($, sizes)
          }
        }
        owed = line
        $.clock.after(SETTLE_MS, line)
      }
      return next(e)
    }
    const text = textOf(e.message.content)
    const short = text === undefined ? undefined : shortOutput(text, sizes)
    if (short === undefined) {
      return next(e)
    }
    last = undefined
    return next({ ...e, message: { ...e.message, content: [{ type: 'text', text: short }] } })
  })

  // Another conversation in this one's place: the line was the old one's.
  on('classic.SessionStart', { source: /^(?:clear|resume|fork)$/ }, (_, e, next) => {
    last = undefined
    owed = undefined
    return next(e)
  })

  on('session.append', { door: /^(?:prompt|delivery|response|command|tool-result|tool-message)$/ }, async (_, e, next) => {
    if (e.agentId === undefined) {
      await owed?.()
    }
    return next(e)
  })
}
