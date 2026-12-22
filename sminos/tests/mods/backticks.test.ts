import { describe, expect, test, tier } from 'claude-code/testing'
import type { EngineInterface, On } from 'claude-code'

import { STEPS_FLOOR, liveBacktick, mayRefuse, refusal, registerBackticks } from '../../hooks/mods/backticks'

tier('user')

// Every text here is invented: the shapes are those a scan of real calls found.
const B = '`'

/** Commands the guard refuses, each with the backtick span the shell would have run. */
const REFUSED: [string, string, string][] = [
  ['a double-quoted body', `sminos say "@peer the fix is in ${B}parse()${B}"`, 'parse()'],
  ['a bare word', `sminos say @peer ${B}ls${B}`, 'ls'],
  ['a say --to', `sminos say --to @peer "run ${B}make check${B} first"`, 'make check'],
  ['a hidden send', `sminos send --session 11111111-1111-4111-8111-111111111111 -- 11111111-1111-4111-8111-111111111111 "run ${B}make check${B} first"`, 'make check'],
  ['a halt', `sminos halt "@${B}id${B}"`, 'id'],
  ['a spawn task', `sminos spawn helper "read ${B}notes.md${B}" --brief "owns notes"`, 'notes.md'],
  ['a steer', `sminos steer peer "stop at ${B}main${B}"`, 'main'],
  ['an option value', `sminos spawn helper "x" --brief "owns ${B}docs/${B}"`, 'docs/'],
  ['the absolute path', `/home/u/.claude/plugins/cache/m/sminos/1.0.0/skills/sminos/scripts/sminos say "${B}rm -rf x${B}"`, 'rm -rf x'],
  ['a path with a parameter in it', `"$HOME/plugins/sminos/scripts/sminos" say "${B}date${B}"`, 'date'],
  ['the python script', `python3 /x/sminos.py say "${B}date${B}"`, 'date'],
  ['after an assignment', `SMINOS_HOME=/tmp/s sminos say "${B}date${B}"`, 'date'],
  ['the second command of a list', `cd /work && sminos say "@all see ${B}git log${B}"`, 'git log'],
  ['after a pipe', `true | sminos say "${B}x${B}"`, 'x'],
  ['inside a loop', `for p in a b; do sminos say "@$p see ${B}y${B}"; done`, 'y'],
  ['reached through another command', `devcloud vm ssh box -- sminos say "stop with ${B}svc stop${B} over ssh"`, 'svc stop'],
  ['through env', `env -i sminos say "${B}id${B}"`, 'id'],
  ['a channel verb reached through another command', `devcloud vm ssh box -- sminos channel create "desk-${B}hostname${B}"`, 'hostname'],
  ['inside a $( )', `x=$(sminos say "${B}id${B}")`, 'id'],
  ['an unquoted heredoc feeding it', `sminos say - <<EOF\nthe fix is in ${B}parse()${B}\nEOF`, 'parse()'],
  ['a heredoc with <<-', `sminos say - <<-EOF\n\tsee ${B}a${B}\n\tEOF`, 'a'],
  ['a heredoc piped into it', `cat <<EOF | sminos say -\nsee ${B}b${B}\nEOF`, 'b'],
  ['a here-string', `sminos say - <<< "see ${B}c${B}"`, 'c'],
  ['an unclosed backtick: the span runs to the end', `sminos say "it is ${B}open"`, 'open"'],
  ['a multi-line body', `sminos say "line one\nline ${B}two${B}"`, 'two'],
  ['a second call after a clean one', `sminos list; sminos say "${B}w${B}"`, 'w'],
  ['a backtick in a ${...} default', `sminos say "\${X:-${B}id${B}}"`, 'id'],
  ['a call after a heredoc whose delimiter is a literal $WORD', `sminos say - <<$END\nfine\n$END\nsminos say "${B}w${B}"`, 'w'],
  ['a call after a heredoc whose terminator is joined at a backslash-newline', `sminos say - <<EOF\nfine\nE\\\nOF\nsminos say "${B}j${B}"`, 'j'],
  ['a call in a substitution in another command\'s unquoted heredoc', `cat <<EOF\nnote $(sminos say "${B}printf BAD${B}")\nEOF`, 'printf BAD'],
  ['a call after a heredoc whose double-quoted delimiter holds a backslash-newline', `sminos say - <<"E\\\nOF"\nfine\nEOF\nsminos say "${B}printf BAD${B}"`, 'printf BAD'],
  ['an unquoted body with a backslash-newline before its terminator', `sminos say - <<EOF\nsee ${B}k${B}\\\nEOF\nEOF`, 'k'],
]

/** Commands the guard lets run. */
const ALLOWED: [string, string][] = [
  ['single quotes', `sminos say '@peer the fix is in ${B}parse()${B}'`],
  ['escaped in double quotes', `sminos say "@peer the fix is in \\${B}parse()\\${B}"`],
  ['escaped bare', `sminos say @peer \\${B}x\\${B}`],
  ['an ANSI-C string', `sminos say $'see ${B}x${B}\\n'`],
  ['a quoted-delimiter heredoc', `sminos say - <<'EOF'\nthe fix is in ${B}parse()${B}, it's "done"\nEOF`],
  ['a double-quoted delimiter', `sminos send peer - <<"EOF"\n${B}x${B}\nEOF`],
  ['an escaped delimiter', `sminos say - <<\\EOF\n${B}x${B}\nEOF`],
  ['an escaped backtick in an unquoted heredoc', `sminos say - <<EOF\nsee \\${B}x\\${B}\nEOF`],
  ['$( ) interpolation', `sminos say "@peer at $(git rev-parse --short HEAD)"`],
  ['$(cat file)', `sminos say "$(cat /tmp/msg.txt)"`],
  ['a backtick inside a $( )', `sminos say "$(printf '%s' ${B}date${B})"`],
  ['a $(cat heredoc) with a quoted delimiter', `sminos say "$(cat <<'EOF'\nsee ${B}x${B} and it's fine\nEOF\n)"`],
  ['no backtick', `sminos say "@peer merged #12"`],
  ['a comment', `sminos say "done" # see ${B}x${B}`],
  ['another command of the list', `sminos list && echo "${B}date${B}"`],
  ['a backtick before the call', `echo "${B}date${B}"; sminos list`],
  ['a command the call pipes into', `sminos list | grep "${B}x${B}"`],
  ['an upstream argument', `printf '%s' "${B}x${B}" | sminos say -`],
  ['sminos inside another command\'s string', `git commit -m "teach sminos say with ${B}code${B}"`],
  ['sminos inside another command\'s heredoc', `cat > doc.md <<EOF\nrun sminos say "${B}x${B}"\nEOF`],
  ['sminos as an argument that is no call', `grep -rn sminos ${B}git ls-files${B}`],
  ['a word that only ends in sminos', `ls ./notsminos ${B}x${B}`],
  ['sminos in a quoted heredoc of another command', `cat <<'EOF'\nsminos say "${B}x${B}"\nEOF`],
  ['a heredoc of another command in the list', `sminos list; cat <<EOF\n${B}x${B}\nEOF`],
  ['a $\'…\' heredoc delimiter: the body is literal', `sminos say - <<$'EOF'\nsee ${B}x${B}\nEOF`],
  ['a command after a heredoc whose delimiter is a literal $WORD', `sminos say - <<$END\nfine\n$END\nprintf '%s' "${B}x${B}"`],
  ['a command after a heredoc whose terminator is joined at a backslash-newline', `sminos say - <<EOF\nfine\nE\\\nOF\nprintf '%s' "${B}x${B}"`],
  ['a quoted body: a backslash-newline joins nothing', `sminos say - <<'EOF'\nsee ${B}x${B}\\\nEOF\nEOF`],
  ['$\'…\' inside double quotes is a literal $', `sminos say "$'"; printf '%s\\n' '${B}x${B}'`],
  ['$"…" inside double quotes is a literal $', `sminos say "a$"; printf '%s' '${B}x${B}'`],
  ['not modelled, so not judged: a case inside $( )', `sminos say "$(case x in x) printf '%s' '${B}printf BAD${B}';; esac)"`],
  ['not modelled, so not judged: a heredoc delimiter in backticks', `sminos say - <<${B}printf EOF${B}''\nfine\n${B}printf EOF${B}`],
  ['not modelled, so not judged: a $"…" heredoc delimiter', `sminos say - <<$"EOF"\nsee ${B}x${B}\nEOF`],
  ['not judged: a $( that never closes', `sminos say "$(echo ${B}x${B}"`],
  ['not judged: a $( in a heredoc body that never closes there', `sminos say - <<EOF\nsee $(\nEOF\nsminos say "${B}x${B}"`],
  ['a call with no arguments', 'sminos'],
  ['an empty command', ''],
]

describe('liveBacktick: the shell lexed', () => {
  for (const [name, command, span] of REFUSED) {
    test(`refused: ${name}`, () => {
      expect(liveBacktick(command)).toBe(span)
    })
  }
  for (const [name, command] of ALLOWED) {
    test(`allowed: ${name}`, () => {
      expect(liveBacktick(command)).toBeUndefined()
    })
  }
})

describe('the work bound', () => {
  test('a short malformed input that once made the lexer re-parse is given up quickly, and the call runs', () => {
    const command = `${'sminos <<E\n$(\nE\n'.repeat(15)}echo '${B}'`
    const started = performance.now()
    expect(liveBacktick(command)).toBeUndefined()
    expect(performance.now() - started).toBeLessThan(250)
  })

  test('a spent bound gives up, and the call runs', () => {
    const command = `sminos say "${B}x${B}"`
    expect(liveBacktick(command)).toBe('x')
    expect(liveBacktick(command, 3)).toBeUndefined()
  })

  test('nested heredocs and substitutions stay within the bound', () => {
    let command = `sminos say "${B}x${B}"`
    for (let n = 0; n < 40; n++) command = `sminos say - <<E${n}\n$(cat <<F${n}\n${command}\nF${n}\n)\nE${n}\n`
    const started = performance.now()
    liveBacktick(command)
    expect(performance.now() - started).toBeLessThan(250)
    expect(STEPS_FLOOR).toBeGreaterThan(0)
  })
})

describe('linear work', () => {
  // What proves linear work is the span itself: work past the lexer's bound (steps per character) gives up, and the
  // span would be undefined. The clock catches only work hidden inside one step, which at these sizes takes tens of
  // seconds when quadratic; the largest case takes about 70 ms on a CI runner and took 271 ms on a slow one
  // (run 44958757624, every case 3 to 5 times its usual), so the bound leaves a slow runner room.
  const quick = (command: string) => {
    const started = performance.now()
    const span = liveBacktick(command)
    expect(performance.now() - started).toBeLessThan(2_000)
    return span
  }

  test('a long run of backslashes in a heredoc line is counted within the bound', () => {
    const run = '\\'.repeat(60_000)
    expect(quick(`sminos say - <<'EOF'\n${run}x\nEOF\nsminos say "${B}y${B}"`)).toBe('y')
    expect(quick(`sminos say - <<EOF\n${run}x\nEOF\nsminos say "${B}y${B}"`)).toBe('y')
  })

  test('many lines joined at backslash-newlines are read in linear work', () => {
    expect(quick(`sminos say - <<EOF\n${'a\\\n'.repeat(20_000)}EOF\nsminos say "${B}y${B}"`)).toBe('y')
  })

  test('many pipelines and heredocs are judged in linear work', () => {
    expect(quick(`${'sminos list | sminos list <<E\nx\nE\n'.repeat(5_000)}sminos say "${B}y${B}"`)).toBe('y')
  })
})

describe('a command with no backtick', () => {
  test('is never lexed: there is nothing a refusal could be over', () => {
    expect(mayRefuse('sminos say "@peer merged #12"')).toBe(false)
    expect(mayRefuse(`echo ${B}date${B}`)).toBe(false)
    expect(mayRefuse(`sminos say "${B}date${B}"`)).toBe(true)
    // The inputs that once kept the lexer from ending: no backtick, so not lexed at all.
    const started = performance.now()
    expect(liveBacktick('sminos <<E\n$(\nE\n'.repeat(100_000))).toBeUndefined()
    expect(performance.now() - started).toBeLessThan(100)
  })
})

describe('refusal', () => {
  test('says what the shell would have done, and the stdin form', () => {
    const text = refusal('docker desktop stop')
    expect(text).toContain('was not run')
    expect(text).toContain('would have run `docker desktop stop` as a command on this machine')
    expect(text).toContain("sminos say - <<'EOF'")
    expect(text).toContain('$(...)')
    expect(text).not.toContain('resume')
    expect(text).not.toContain('fill')
  })

  test('a long span is cut, its lines joined', () => {
    const text = refusal(`a\n${'b'.repeat(200)}`)
    expect(text).toContain('`a bbbb')
    expect(text).not.toContain('b'.repeat(100))
  })
})

describe('the hook', () => {
  type Handler = ($: EngineInterface, e: Record<string, unknown>, next: (e: Record<string, unknown>) => Promise<unknown>) => Promise<unknown>
  const hooks: { event: string; matcher: Record<string, unknown>; handler: Handler }[] = []
  const on = ((event: string, matcher: Record<string, unknown>, handler: Handler) => {
    hooks.push({ event, matcher, handler })
    return { catch: () => undefined }
  }) as unknown as On
  registerBackticks(on)

  const call = async (command: unknown) => {
    const ran: Record<string, unknown>[] = []
    const result = await hooks[0]!.handler({} as EngineInterface, { tool: 'Bash', tool_use_id: 'toolu_1', command }, async (e) => {
      ran.push(e)
      return { result: { stdout: 'ok' } }
    })
    return { result, ran }
  }

  test('it watches Bash alone', () => {
    expect(hooks.map((h) => [h.event, h.matcher])).toEqual([['tool.call', { tool: 'Bash' }]])
  })

  test('a live backtick in a sminos call is refused before it runs', async () => {
    const { result, ran } = await call(`sminos say "@peer see ${B}date${B}"`)
    expect(ran).toEqual([])
    expect(result).toEqual({ deny: refusal('date') })
  })

  test('any other command runs as it came', async () => {
    const { result, ran } = await call(`sminos say - <<'EOF'\n${B}date${B}\nEOF`)
    expect(ran).toEqual([{ tool: 'Bash', tool_use_id: 'toolu_1', command: `sminos say - <<'EOF'\n${B}date${B}\nEOF` }])
    expect(result).toEqual({ result: { stdout: 'ok' } })
  })

  test('a call with no command string runs', async () => {
    const { ran } = await call(undefined)
    expect(ran.length).toBe(1)
  })
})
