// The searches for a transcript's order, its API errors and the responses a
// hook answered without a request, proved by execution, by rg where the
// machine has it and by grep where it has not: the resumed session's
// (placeArgs) lists the rows of the file it is given; the one a module that
// starts mid-session runs (sessionPlaceArgs) finds the session's file by its
// id under CLAUDE_CONFIG_DIR, else ~/.claude, lists its rows the same way, and
// lists none, as a search that finds none, while the session has no file yet.
// Each writes its list to a file of its own, read back whole a piece at a
// time (readList, pieceArgs), the file gone after: here in pieces far smaller
// than the engine's, so a list runs across many, and a piece ends mid-line.
// A search cut short (its run rejected, as on a timeout) leaves no file either.
// Run with bun (to-human/tests/mods/run.sh); not a kit test, as it starts
// processes.
import { spawn, spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import { errorsIn, placeArgs, placesIn, readList, sessionPlaceArgs, unrequestedIn } from '../../hooks/mods/to-human'

const root = mkdtempSync(join(tmpdir(), 'to-human-places-'))
const failures: string[] = []
let checks = 0
try {
  const transcript = (dir: string, rows: string) => {
    mkdirSync(join(root, dir, 'projects', '-work'), { recursive: true })
    writeFileSync(join(root, dir, 'projects', '-work', '0b6f.jsonl'), rows)
  }
  transcript('home/.claude', '{"uuid":"a","message":{"content":[{"type":"tool_use","id":"t1"}]}}\n{"uuid":"b"}\n{"uuid":"e","message":{"model":"<synthetic>"},"error":"server_error","isApiErrorMessage":true}\n{"type":"assistant","uuid":"h","message":{"id":"msg_hook_1","content":[{"type":"text","text":"Message sent to the human.","citations":null}]},"isApiErrorMessage":false,"answeredWithoutRequest":true}\n')
  transcript('reordered/.claude', [
    '{"uuid":"r1","message":{"id":"msg_1","content":[{"name":"mcp__to-human__message","id":"c1","type":"tool_use","input":{"id":"nested_1","text":"hi"}}]}}',
    '{"uuid":"r2","message":{"id":"msg_2","content":[{"id":"c2","name":"Bash","type":"tool_use","input":{"id":"nested_2","command":"ls"}}]}}',
    '{"uuid":"r3","message":{"id":"msg_3","content":[{"type":"tool_use","name":"Bash","id":"c3","input":{"command":"pwd"}}]}}',
    '{"uuid":"r4","message":{"id":"msg_4","content":[{"id":"c4","input":{"id":"nested_4","fake":{"type":"tool_use","id":"fake1"}},"type":"tool_use","name":"Bash"}]}}',
    '{"uuid":"r5","message":{"id":"msg_5","content":[{"input":{"text":"yo"},"name":"mcp__to-human__message","type":"tool_use","id":"c5"}]}}',
    '{"uuid":"r6","message":{"id":"msg_6","content":[{"id":"c6a","name":"Read","type":"tool_use","input":{"id":"nested_6"}},{"type":"tool_use","id":"c6b","name":"Read","input":{}}]}}',
    '{"uuid":"r7","message":{"id":"msg_7","content":[{"type":"tool_use", "name":"Read","id":"c7","input":{}}]}}',
    '{"uuid":"r8","message":{"id":"msg_8","content":[{"type":"tool_use","id": "c8","name":"Read","input":{}}]}}',
    '{"isApiErrorMessage":true,"uuid":"r9","message":{"id":"msg_err_only","content":[{"type":"text","text":"err"}]}}',
  ].join('\n') + '\n')
  // Large reordered inputs covering numeric arrays, quote-heavy depth-3 text, and structured nested objects.
  transcript('large-reordered/.claude', [
    JSON.stringify({ uuid: 'l1', message: { id: 'msg_l1', content: [{ id: 'cl1', input: { nums: Array.from({ length: 25_000 }, (_, i) => i) }, type: 'tool_use', name: 'BigNum' }] } }),
    JSON.stringify({ uuid: 'l2', message: { id: 'msg_l2', content: [{ type: 'text', text: 'a"b'.repeat(40_000) }, { id: 'cl2', input: {}, type: 'tool_use', name: 'AfterQuotes' }] } }),
    JSON.stringify({ uuid: 'l3', message: { id: 'msg_l3', content: [{ id: 'cl3', input: { items: Array.from({ length: 1_500 }, (_, i) => ({ id: `nested_${i}`, v: `x"y\${i}` })) }, type: 'tool_use', name: 'BigStruct' }] } }),
  ].join('\n') + '\n')
  transcript('config', '{"uuid":"c"}\n')
  const many = Array.from({ length: 500 }, (_, i) => `r${i}`)
  transcript('many/.claude', many.map((id) => `{"uuid":"${id}"}\n`).join(''))
  mkdirSync(join(root, 'empty'))
  const temp = join(root, 'tmp')
  mkdirSync(temp)
  // The search takes rg wherever PATH finds it, so with rg's directory first
  // it runs rg; with the system's directories alone, grep (where they hold no
  // rg, as on macOS).
  const rg = spawnSync('sh', ['-c', 'command -v rg'], { encoding: 'utf8' }).stdout.trim()
  const paths: [string, string][] = [['grep', '/usr/bin:/bin']]
  if (rg !== '') {
    // mktemp, tail and head are in /usr/bin on macOS, beside its grep.
    paths.push(['rg', `${rg.slice(0, rg.lastIndexOf('/'))}:/usr/bin:/bin`])
  } else {
    console.log('session-places: no rg on this machine; the grep searches alone')
  }
  for (const [tool, PATH] of paths) {
    const check = async (name: string, argv: (list: string) => string[], env: Record<string, string>, ids: string[], code: number, errors: string[] = [], unrequested: string[] = [], bytes = 37) => {
      const run = async (command: string[]) => {
        const [shell, ...args] = command
        const done = spawnSync(shell!, args, { env: { PATH, TMPDIR: temp, ...env }, encoding: 'utf8' })
        return { exitCode: done.status ?? 2, stdout: done.stdout }
      }
      const found = await readList(run, argv, bytes)
      const got = [placesIn(found.stdout), errorsIn(found.stdout), unrequestedIn(found.stdout)]
      if (found.exitCode !== code || JSON.stringify(got) !== JSON.stringify([ids, errors, unrequested])) {
        failures.push(`${tool}, ${name}: exit ${found.exitCode} ${JSON.stringify(got).slice(0, 300)}, wanted exit ${code} ${JSON.stringify([ids, errors, unrequested]).slice(0, 300)}`)
      }
      checks += 1
    }
    const session = (list: string) => sessionPlaceArgs('0b6f', list)
    await check('~/.claude', session, { HOME: join(root, 'home') }, ['a', 't1', 'b', 'e', 'h'], 0, ['e'], ['h'])
    await check('CLAUDE_CONFIG_DIR', session, { HOME: join(root, 'home'), CLAUDE_CONFIG_DIR: join(root, 'config') }, ['c'], 0)
    await check('no transcript yet', session, { HOME: join(root, 'empty') }, [], 1)
    await check('a resumed transcript', (list) => placeArgs(join(root, 'home/.claude/projects/-work/0b6f.jsonl'), list), {}, ['a', 't1', 'b', 'e', 'h'], 0, ['e'], ['h'])
    await check('a list of many pieces', session, { HOME: join(root, 'many') }, many, 0)
    await check('a list in one piece', session, { HOME: join(root, 'many') }, many, 0, [], [], 1 << 20)
    await check(
      'reordered tool_use keys, enclosing message.id/input.id ignored, and flag-before-uuid',
      session,
      { HOME: join(root, 'reordered') },
      ['r1', 'c1', 'r2', 'c2', 'r3', 'c3', 'r4', 'c4', 'r5', 'c5', 'r6', 'c6a', 'c6b', 'r7', 'c7', 'r8', 'c8', 'r9'],
      0,
      ['r9'],
    )
    const t0 = Date.now()
    await check(
      'large reordered numeric, quote-heavy, and structured inputs stay fast and exact',
      session,
      { HOME: join(root, 'large-reordered') },
      ['l1', 'cl1', 'l2', 'cl2', 'l3', 'cl3'],
      0,
      [],
      [],
      1 << 20,
    )
    const elapsed = Date.now() - t0
    if (elapsed > 3_000) {
      failures.push(`${tool}, large reordered inputs took ${elapsed}ms (> 3000ms)`)
    }
  }
  // A search whose run is cut by its timeout (an rg that never ends, killed
  // as the engine's process.run kills a run past its time) leaves no file.
  const slow = join(root, 'slow')
  mkdirSync(slow)
  writeFileSync(join(slow, 'rg'), '#!/bin/sh\nwhile :; do :; done\n', { mode: 0o700 })
  const timed = (argv: string[]) => new Promise<{ exitCode: number; stdout: string }>((resolve, reject) => {
    const child = spawn(argv[0]!, argv.slice(1), { detached: true, env: { PATH: `${slow}:/usr/bin:/bin`, TMPDIR: temp }, stdio: ['ignore', 'pipe', 'ignore'] })
    let stdout = ''
    let isExpired = false
    child.stdout.on('data', (chunk) => (stdout += chunk))
    const timer = setTimeout(() => ((isExpired = true), process.kill(-child.pid!, 'SIGKILL')), 300)
    child.on('close', (code) => (clearTimeout(timer), isExpired ? reject(new Error('process.run timed out')) : resolve({ exitCode: code ?? 2, stdout })))
  })
  const cut = await readList(timed, (list) => placeArgs(join(root, 'home/.claude/projects/-work/0b6f.jsonl'), list)).then(() => 'read', (error: unknown) => String(error))
  if (!cut.includes('timed out')) failures.push(`a search cut by its timeout: ${cut}`)
  checks += 1
  // A failure in pass 2's search or in awk propagates as exit > 1 even when pass 1 returned 0.
  const runWithPath = (pathDir: string) => async (command: string[]) => {
    const [shell, ...args] = command
    const done = spawnSync(shell!, args, { env: { PATH: `${pathDir}:/usr/bin:/bin`, TMPDIR: temp }, encoding: 'utf8' })
    return { exitCode: done.status ?? 2, stdout: done.stdout }
  }
  const failSearch = join(root, 'fail-pass2')
  mkdirSync(failSearch)
  writeFileSync(join(failSearch, 'rg'), `#!/bin/sh\ncase "$*" in *" -o "*) printf '%s\\n' '1:"uuid":"a"'; exit 0 ;; *) exit 2 ;; esac\n`, { mode: 0o700 })
  const pass2SearchFail = await readList(runWithPath(failSearch), (list) => placeArgs(join(root, 'home/.claude/projects/-work/0b6f.jsonl'), list))
  if (pass2SearchFail.exitCode <= 1 || pass2SearchFail.stdout !== '') {
    failures.push(`pass 2 search failure was not propagated: ${JSON.stringify(pass2SearchFail)}`)
  }
  checks += 1
  const failAwk = join(root, 'fail-awk')
  mkdirSync(failAwk)
  writeFileSync(join(failAwk, 'awk'), '#!/bin/sh\nexit 2\n', { mode: 0o700 })
  const pass2AwkFail = await readList(runWithPath(failAwk), (list) => placeArgs(join(root, 'home/.claude/projects/-work/0b6f.jsonl'), list))
  if (pass2AwkFail.exitCode <= 1 || pass2AwkFail.stdout !== '') {
    failures.push(`pass 2 awk failure was not propagated: ${JSON.stringify(pass2AwkFail)}`)
  }
  checks += 1
  // Every list's file is gone once read.
  const left = spawnSync('ls', [temp], { encoding: 'utf8' }).stdout.trim()
  if (left !== '' || !existsSync(temp)) failures.push(`the lists' files were left: ${left}`)
} finally {
  rmSync(root, { recursive: true, force: true })
}
if (failures.length > 0) {
  console.error(failures.join('\n'))
  process.exit(1)
}
console.log(`session-places: ${checks} searches as expected`)
