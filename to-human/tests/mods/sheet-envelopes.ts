// Every envelope sminos's published set of the question sheet holds
// (sminos/types/sheet/examples/), each the composer's own output beside the
// record it was composed from, read as the view reads a sheet answer at an
// idle prompt (sheetAnswerLine): a main conversation's gives a line for each
// answer, opening with the question the record holds (cut short) and then the
// labels the record says were picked, and one line
// naming the dismissed, all within what the terminal draws of a prompt
// whole; a subagent's, which never comes to the main
// conversation's prompt, gives none. Run with bun (to-human/tests/mods/run.sh);
// not a kit test, since the kit loads no file but code.
import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

import { PROMPT_DRAWN_MAX, sheetAnswerLine } from '../../hooks/mods/to-human'

const root = join(import.meta.dir, '../../../sminos/types/sheet/examples')
const examples = readdirSync(root, { withFileTypes: true })
  .filter((entry) => entry.isDirectory())
  .flatMap((entry) => [join(root, entry.name), join(root, entry.name, 'then')])
  .filter((dir) => existsSync(join(dir, 'envelope.txt')))

type Outcome = { id: string; kind: string; picks?: string[]; question?: { question?: string } }
type Block = { answered: { id: string; picks: number[] }[]; dismissed: string[] }

/** The prose's cut of a label: its first 200 characters and `…`. */
const cut = (label: string) => (Array.from(label).length > 200 ? `${Array.from(label).slice(0, 200).join('')}…` : label)

/** The line's opening for a question: whole within 40 code points, else cut at the last space from the 24th on (hard at the 40th), then `…`. */
const shown = (question: string) => {
  const chars = Array.from(question.replace(/\s+/g, ' ').trim())
  if (chars.length <= 40) return chars.join('')
  const space = chars.slice(24, 41).lastIndexOf(' ')
  return `${chars.slice(0, space < 0 ? 40 : 24 + space).join('').trimEnd()}…`
}

const failures: string[] = []
for (const dir of examples) {
  const name = dir.slice(root.length + 1)
  const text = readFileSync(join(dir, 'envelope.txt'), 'utf8')
  const { recipient } = JSON.parse(readFileSync(join(dir, 'case.json'), 'utf8')) as { recipient: unknown }
  const line = sheetAnswerLine(text)
  if (recipient !== 'main') {
    if (line !== undefined) failures.push(`${name}: a subagent's envelope read as ${JSON.stringify(line)}`)
    continue
  }
  if (line === undefined) {
    failures.push(`${name}: not read as a sheet answer`)
    continue
  }
  // The same envelope with the short block (version 2), its words in the prose alone, draws the same.
  const short = text.replace(/<sheet-delivery>(.*)<\/sheet-delivery>$/, (_, json: string) => {
    const { answered, dismissed, keys } = JSON.parse(json) as Block & { keys: string[] }
    const held = [...answered.map((a) => a.id), ...dismissed].map((id, i) => [id, keys[i]] as const)
    return `<sheet-delivery>${JSON.stringify({ v: 2, answered: Object.fromEntries(held.slice(0, answered.length)), dismissed: Object.fromEntries(held.slice(answered.length)) })}</sheet-delivery>`
  })
  if (sheetAnswerLine(short) !== line) failures.push(`${name}: with a short block reads ${JSON.stringify(sheetAnswerLine(short)?.slice(0, 300))}, expected ${JSON.stringify(line.slice(0, 300))}`)
  const block = JSON.parse(/<sheet-delivery>(.*)<\/sheet-delivery>$/.exec(text)?.[1] ?? '{}') as Block
  const sheets = join(dir, 'input', 'sheet')
  const session = readdirSync(sheets).find((entry) => !entry.startsWith('.')) ?? ''
  const { pending } = JSON.parse(readFileSync(join(sheets, session, 'state.json'), 'utf8')) as { pending: Outcome[] }
  if (line.length > PROMPT_DRAWN_MAX) failures.push(`${name}: ${line.length} characters, past what the terminal draws of a prompt`)
  const lines = line.split('\n')
  const expected = block.answered.length + (block.dismissed.length > 0 ? 1 : 0)
  if (lines.length !== expected) failures.push(`${name}: ${lines.length} lines, expected ${expected}`)
  block.answered.forEach((answer, i) => {
    const outcome = pending.find((o) => o.id === answer.id && o.kind === 'answer')
    const picks = outcome?.picks ?? []
    const question = outcome?.question?.question
    if (question === undefined) {
      failures.push(`${name}: the record holds no question for ${answer.id}`)
      return
    }
    const opening = picks.length === 0 ? `"${shown(question)}" → ` : `"${shown(question)}" → ${picks.map(cut).join(', ')}`
    if (!(lines[i] ?? '').startsWith(opening)) failures.push(`${name}: ${answer.id} reads ${JSON.stringify(lines[i]?.slice(0, 300))}, expected it to open ${JSON.stringify(opening)}`)
  })
  if (block.dismissed.length > 0 && lines.at(-1) !== `${block.dismissed.join(', ')} · Dismissed`) failures.push(`${name}: the dismissed read ${JSON.stringify(lines.at(-1))}`)
}

if (examples.length === 0) failures.push(`no envelope found under ${root}`)
if (failures.length > 0) {
  for (const failure of failures) console.error(`sheet-envelopes: ${failure}`)
  process.exit(1)
}
console.log(`sheet-envelopes: ${examples.length} envelopes read as expected`)
