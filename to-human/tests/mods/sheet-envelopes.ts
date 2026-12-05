// Every envelope sminos's published set of the question sheet holds
// (sminos/types/sheet/examples/), each the composer's own output beside the
// record it was composed from, read as the view reads a sheet answer at an
// idle prompt (sheetAnswerLine): a main conversation's gives a line for each
// answer, opening with the labels the record says were picked, and one line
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

type Outcome = { id: string; kind: string; picks?: string[] }
type Block = { answered: { id: string; picks: number[] }[]; dismissed: string[] }

/** The prose's cut of a label: its first 200 characters and `…`. */
const cut = (label: string) => (Array.from(label).length > 200 ? `${Array.from(label).slice(0, 200).join('')}…` : label)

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
  const block = JSON.parse(/<sheet-delivery>(.*)<\/sheet-delivery>$/.exec(text)?.[1] ?? '{}') as Block
  const sheets = join(dir, 'input', 'sheet')
  const session = readdirSync(sheets).find((entry) => !entry.startsWith('.')) ?? ''
  const { pending } = JSON.parse(readFileSync(join(sheets, session, 'state.json'), 'utf8')) as { pending: Outcome[] }
  if (line.length > PROMPT_DRAWN_MAX) failures.push(`${name}: ${line.length} characters, past what the terminal draws of a prompt`)
  const lines = line.split('\n')
  const expected = block.answered.length + (block.dismissed.length > 0 ? 1 : 0)
  if (lines.length !== expected) failures.push(`${name}: ${lines.length} lines, expected ${expected}`)
  block.answered.forEach((answer, i) => {
    const picks = pending.find((outcome) => outcome.id === answer.id && outcome.kind === 'answer')?.picks ?? []
    const opening = picks.length === 0 ? `${answer.id} → ` : `${answer.id} → ${picks.map(cut).join(', ')}`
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
