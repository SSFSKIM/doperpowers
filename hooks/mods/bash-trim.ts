import type { EngineInterface, On } from 'claude-code'

/**
 * bash-trim: a long Bash output cut to the lines the work needs, chosen by a
 * fork of the loop that ran the command.
 *
 * Two cases are trimmed, and every other output passes untouched:
 * - an output past the engine's inline limit, which the engine replaces with
 *   the first 2 KB and a file path, whatever those 2 KB hold;
 * - an output of `FLOOR` characters or more from a command the model marked
 *   with a first-line `# trim` comment, its way of saying it does not need
 *   the whole output. A marked command with a shorter output is not trimmed:
 *   under the floor the fork costs more than the lines it removes save.
 *
 * The hook is on `tool.call`, not `tool.run`: the secrets guard (devcloud's,
 * cua's) scrubs a result and its persisted file at `tool.call`, inside this
 * plugin's hooks, so what is read here, sent to the fork and written to disk
 * has already been through it.
 *
 * The fork (`$.model.complete({ from })`: the calling loop's last request)
 * reads the loop's last request from the prompt cache, so it knows the work
 * without a brief, and answers with line ranges only. The kept lines are
 * assembled here, verbatim, each cut stretch replaced by its line count and
 * the fork's few words of why, under a first line naming the file that holds
 * the full output. A fork that fails, answers no usable ranges or would keep
 * nearly everything leaves the output as the engine returned it.
 *
 * The numbers behind the floor and the two cases are in the README's section.
 */

/** The mark: a comment alone on the command's first line. */
const MARK = /^[ \t]*#[ \t]*trim[ \t]*(\r?\n|$)/

/** A marked command's output is trimmed from this many characters on (`BASH_TRIM_FLOOR` replaces it). */
export const FLOOR = 10_000
/** A full output longer than this is left to the engine's preview: the fork would read all of it. */
export const CEILING = 400_000
/** A trim that keeps more than this share of the characters is not worth the cut lines. */
export const KEEP_MAX = 0.9
/** What a trimmed output may hold: past the engine's inline limit it would be replaced by a preview again. */
export const KEPT_MAX = 28_000
/**
 * Where a marked command's full output is kept in a session with no
 * scratchpad, under the session's id. Nothing removes it but the system's
 * sweep of /tmp: a resumed session's transcript still names the file.
 */
export const SPOOL = '/tmp/claude-bash-trim'
/** The fork's time limit: past it the output is returned as it was. */
export const FORK_TIMEOUT_MS = 30_000
/**
 * Where each considered output's outcome is recorded, one JSON line per
 * output in `<session id>.jsonl`, under the home folder. A file untouched
 * for `RECORD_DAYS` is removed when a session first records.
 */
export const RECORD_DIR = '.local/state/bash-trim'
export const RECORD_DAYS = 3

export const DESCRIPTION = `

# Long output
A command whose first line is the comment \`# trim\` says you do not need its whole output. When that output is long, you get back only the lines relevant to your work, verbatim, with each omitted stretch replaced by its line count and a reason, and the path of a file that holds the full output. A short output comes back whole either way. Without the mark the output comes back whole, except past the size limit, where the same selection replaces the first-2KB preview.`

export function isMarked(command: string): boolean {
  return MARK.test(command)
}

/** The output's lines, without the empty one a final newline leaves. */
export function linesOf(output: string): string[] {
  const lines = output.split('\n')
  if (lines.length > 0 && lines[lines.length - 1] === '') lines.pop()
  return lines
}

export type Asked = { command: string; description?: string; isMarked: boolean; lines: readonly string[] }

/** The one message the fork answers. */
export function prompt({ command, description, isMarked: marked, lines }: Asked): string {
  const n = lines.length
  const body = lines.map((line, i) => `${i + 1}\t${line}`).join('\n')
  const why = marked
    ? 'You marked it as output you do not need in full.'
    : 'Its output is too long to return whole.'
  return `<harness-task>
This is a side task from the harness; answer it and do nothing else.

You ran this Bash command${description ? `, described as "${description}"` : ''}:
<command>
${command}
</command>
${why}

Its output is below, ${n} lines, each prefixed by its line number. Choose which lines stay in your context. Everything else is cut: in its place you will see only how many lines were omitted and your few words of why, and the full output remains in a file you can read later.

Keep what the work you are doing needs from this output, and anything whose absence would mislead you (an error, a failure, a result you did not expect). Text you will act on exactly, such as code you will edit or a value you will copy, has to be among the kept lines.

<output>
${body}
</output>

Reply with JSON only:
{"keep": [[first, last], ...], "omit": [{"lines": [first, last], "why": "two to four words"}, ...]}
Every line belongs to exactly one range. To keep everything: {"keep": [[1, ${n}]], "omit": []}
</harness-task>`
}

export type Selection = { keep: boolean[]; why: (string | undefined)[] }

const isRange = (r: unknown): r is [number, number] =>
  Array.isArray(r) && r.length === 2 && Number.isInteger(r[0]) && Number.isInteger(r[1])

/**
 * The fork's reply as a per-line choice: `keep[i]` for line i + 1, and the
 * reason given for a cut line. Undefined when the reply holds no JSON object
 * with a `keep` list. A line no range names is cut.
 */
export function parseSelection(reply: string, n: number): Selection | undefined {
  const start = reply.indexOf('{')
  const end = reply.lastIndexOf('}')
  if (start < 0 || end <= start) return undefined
  let parsed: { keep?: unknown; omit?: unknown }
  try {
    parsed = JSON.parse(reply.slice(start, end + 1)) as { keep?: unknown; omit?: unknown }
  } catch {
    return undefined
  }
  if (!Array.isArray(parsed.keep)) return undefined
  const keep = new Array<boolean>(n).fill(false)
  const why = new Array<string | undefined>(n).fill(undefined)
  for (const r of parsed.keep) {
    if (!isRange(r)) continue
    for (let i = Math.max(1, r[0]); i <= Math.min(n, r[1]); i++) keep[i - 1] = true
  }
  for (const o of Array.isArray(parsed.omit) ? parsed.omit : []) {
    const item = o as { lines?: unknown; why?: unknown }
    if (!isRange(item.lines) || typeof item.why !== 'string') continue
    const reason = item.why.replace(/\s+/g, ' ').trim().slice(0, 60)
    for (let i = Math.max(1, item.lines[0]); i <= Math.min(n, item.lines[1]); i++) why[i - 1] = reason
  }
  return { keep, why }
}

/**
 * The trimmed output: a first line naming the full output's file, then the
 * kept lines verbatim, each run of cut lines as one note. Undefined when the
 * selection is not worth applying: nothing kept, too large a share kept, or
 * more kept than an inline result may hold.
 */
export function assemble(lines: readonly string[], selection: Selection, fullPath: string): string | undefined {
  const total = lines.reduce((sum, line) => sum + line.length + 1, 0)
  const out: string[] = []
  let kept = 0
  let keptLines = 0
  for (let i = 0; i < lines.length; i++) {
    if (selection.keep[i]) {
      out.push(lines[i] as string)
      kept += (lines[i] as string).length + 1
      keptLines++
      continue
    }
    // One note per stretch of cut lines that share a reason.
    const reason = selection.why[i]
    let j = i
    while (j + 1 < lines.length && !selection.keep[j + 1] && selection.why[j + 1] === reason) j++
    const count = j - i + 1
    out.push(`[… ${count} ${count === 1 ? 'line' : 'lines'} omitted${reason ? `: ${reason}` : ''} …]`)
    i = j
  }
  if (keptLines === 0 || kept > total * KEEP_MAX || kept > KEPT_MAX) return undefined
  return [`[bash-trim: ${keptLines} of ${lines.length} lines kept; full output: ${fullPath}]`, ...out].join('\n')
}

type BashRecord = {
  stdout?: unknown
  isImage?: unknown
  backgroundTaskId?: unknown
  persistedOutputPath?: unknown
  persistedOutputSize?: unknown
}

async function floor($: EngineInterface): Promise<number> {
  const set = Number(await $.env.get('BASH_TRIM_FLOOR'))
  return Number.isFinite(set) && set > 0 ? set : FLOOR
}

/** The folder for a marked command's full output: the session's scratchpad where it has one. */
async function spool($: EngineInterface): Promise<string> {
  const { scratchpadDir } = await $.session.info()
  return scratchpadDir === undefined ? `${SPOOL}/${await $.session.id()}` : `${scratchpadDir}/bash-trim`
}

/** The calling loop's last request (main's, or a subagent's) with the prompt after it. */
async function ask($: EngineInterface, agentId: string | undefined, text: string, signal: AbortSignal) {
  return $.model.complete(
    { from: agentId === undefined ? {} : { agentId }, prompt: text, effort: 'low', timeoutMs: FORK_TIMEOUT_MS },
    { signal },
  )
}

/** One output's outcome, as recorded. */
export type Outcome = {
  outcome: 'trimmed' | 'kept-most' | 'no-ranges' | 'no-answer' | 'over-ceiling' | 'failed'
  marked: boolean
  chars: number
  lines?: number
  keptLines?: number
  ms?: number
  reason?: string
  status?: number | null
  error?: string
}

// Writes are chained so parallel calls do not overwrite each other's lines.
let recording: Promise<void> = Promise.resolve()
let pruned = false

/** Appends the outcome to the session's record; a failure to record is only logged. */
function recordOutcome($: EngineInterface, e: { tool_use_id?: unknown; agentId?: unknown }, outcome: Outcome): Promise<void> {
  recording = recording.then(async () => {
    try {
      const dir = `${await $.env.get('HOME')}/${RECORD_DIR}`
      if (!pruned) {
        pruned = true
        const cutoff = Date.now() - RECORD_DAYS * 86_400_000
        for (const entry of (await $.fs.exists(dir)) ? await $.fs.list(dir) : []) {
          if (entry.kind === 'file' && entry.mtimeMs < cutoff) await $.fs.remove(`${dir}/${entry.name}`)
        }
      }
      const path = `${dir}/${await $.session.id()}.jsonl`
      const before = (await $.fs.exists(path)) ? String(await $.fs.read(path)) : ''
      const line = JSON.stringify({ at: new Date().toISOString(), toolUseId: e.tool_use_id, agentId: e.agentId, ...outcome })
      await $.fs.write(path, `${before}${line}\n`)
    } catch (error) {
      $.ui.log(`bash-trim: could not record an outcome: ${String(error)}`, { to: 'debug' })
    }
  })
  return recording
}

export function registerBashTrim(on: On) {
  on('tool.describe', { tool: 'Bash' }, async ($, e, next) => {
    const described = await next(e)
    return (await $.env.get('BASH_TRIM')) === 'off' ? described : { ...described, description: described.description + DESCRIPTION }
  })

  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    const answered = await next(e)
    let considered: Pick<Outcome, 'marked' | 'chars'> | undefined
    try {
      const record = answered.result as BashRecord | undefined
      if (answered.deny !== undefined || answered.isError === true || record === undefined) return answered
      if (record.isImage === true || typeof record.backgroundTaskId === 'string' || typeof record.stdout !== 'string') return answered
      if ((await $.env.get('BASH_TRIM')) === 'off') return answered

      const command = String(e.command ?? '')
      const marked = isMarked(command)
      const persisted = typeof record.persistedOutputPath === 'string' ? record.persistedOutputPath : undefined
      let full = record.stdout
      if (persisted !== undefined) {
        const size = typeof record.persistedOutputSize === 'number' ? record.persistedOutputSize : full.length
        considered = { marked, chars: size }
        if (size > CEILING) {
          await recordOutcome($, e, { outcome: 'over-ceiling', ...considered })
          return answered
        }
        full = await $.fs.read(persisted)
      } else if (!marked || full.length < (await floor($))) {
        return answered
      }

      considered = { marked, chars: full.length }
      if (full.length > CEILING) {
        await recordOutcome($, e, { outcome: 'over-ceiling', ...considered })
        return answered
      }

      const lines = linesOf(full)
      const started = Date.now()
      const reply = await ask($, e.agentId, prompt({ command, description: typeof e.description === 'string' ? e.description : undefined, isMarked: marked, lines }), next.signal)
      const asked = { ...considered, lines: lines.length, ms: Date.now() - started }
      if (!reply.isAnswered) {
        const failure = reply as { reason?: string; status?: number | null; error?: unknown }
        await recordOutcome($, e, {
          outcome: 'no-answer',
          ...asked,
          reason: failure.reason,
          ...(failure.status !== undefined && { status: failure.status }),
          ...(failure.error !== undefined && { error: JSON.stringify(failure.error).slice(0, 300) }),
        })
        return answered
      }
      const selection = parseSelection(reply.text, lines.length)
      if (selection === undefined) {
        await recordOutcome($, e, { outcome: 'no-ranges', ...asked, error: reply.text.slice(0, 300) })
        return answered
      }

      const path = persisted ?? `${(await spool($))}/${e.tool_use_id}.txt`
      const stdout = assemble(lines, selection, path)
      const keptLines = selection.keep.filter(Boolean).length
      if (stdout === undefined) {
        await recordOutcome($, e, { outcome: 'kept-most', ...asked, keptLines })
        return answered
      }
      if (persisted === undefined) await $.fs.write(path, full)
      await recordOutcome($, e, { outcome: 'trimmed', ...asked, keptLines })
      return {
        result: { ...record, stdout, persistedOutputPath: undefined, persistedOutputSize: undefined, stdoutHoldsOutputEnd: undefined },
        ...(answered.context !== undefined && { context: answered.context }),
      } as typeof answered
    } catch (error) {
      $.ui.log(`bash-trim: left the output as it was: ${String(error)}`, { to: 'debug' })
      if (considered !== undefined) await recordOutcome($, e, { outcome: 'failed', ...considered, error: String(error).slice(0, 300) })
      return answered
    }
  })
}
