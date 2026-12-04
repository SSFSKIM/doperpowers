import { describe, expect, test, tier } from 'claude-code/testing'
import type { EngineInterface, On } from 'claude-code'

import { registerEndRun, resetEndRun, resultText, startedTask } from '../../hooks/mods/end-run'

tier('user')

type Handler = ($: unknown, e: Record<string, unknown>, next: (e: Record<string, unknown>) => Promise<unknown>) => Promise<unknown>
type Registration = { event: string; matcher: Record<string, unknown>; handler: Handler }

function hooks() {
  const registered: Registration[] = []
  const on = ((event: string, matcher: Record<string, unknown>, handler: Handler) => {
    registered.push({ event, matcher, handler })
    return { catch: () => undefined }
  }) as unknown as On
  registerEndRun(on)
  return registered
}

const matches = (m: unknown, tool: string) => (Array.isArray(m) ? m.includes(tool) : m === tool)

/**
 * An engine whose TaskStop stops what `running` holds (an id it does not hold
 * is an error, as for a task already ended), and a tool call runner: the
 * matching hook over `core`.
 */
function engine(running: string[], refused = new Set<string>()) {
  const stops: string[] = []
  const live = new Set(running)
  const $ = {
    tool: {
      call: async (input: { tool: string; task_id: string }) => {
        stops.push(input.task_id)
        if (refused.has(input.task_id)) {
          return { deny: 'a policy refused TaskStop' }
        }
        return live.delete(input.task_id)
          ? { result: { message: 'stopped', task_id: input.task_id, task_type: 'local_bash' }, text: 'stopped' }
          : { result: undefined, isError: true, text: `No task found with ID: ${input.task_id}` }
      },
    },
    ui: { log: () => undefined },
  } as unknown as EngineInterface
  const registered = hooks().filter((r) => r.event === 'tool.call')
  const call = async (e: Record<string, unknown>, core: () => unknown = () => ({ deny: 'no hook answered' })) => {
    const hook = registered.find((r) => matches(r.matcher.tool, e.tool as string))
    return hook === undefined ? core() : hook.handler($, e, async () => core())
  }
  const bash = (agentId: string | undefined, command: string, backgroundTaskId?: string) =>
    call({ tool: 'Bash', tool_use_id: 't', command, run_in_background: true, ...(agentId && { agentId }) },
      () => ({ result: { stdout: '', stderr: '', interrupted: false, ...(backgroundTaskId && { backgroundTaskId }) }, text: '' }))
  const endRun = (agentId?: string) => call({ tool: 'mcp__doperpowers__end_run', tool_use_id: 'e', ...(agentId && { agentId }) })
  return { stops, call, bash, endRun }
}

describe('startedTask', () => {
  test('reads a Bash record\'s background id and a Monitor\'s task id', async () => {
    expect(startedTask('Bash', { command: 'npm run dev' }, { backgroundTaskId: 'b1' })).toEqual({ id: 'b1', label: '`npm run dev`' })
    expect(startedTask('Monitor', { description: 'CI', command: 'gh run watch' }, { taskId: 'm1', timeoutMs: 0 })).toEqual({ id: 'm1', label: 'monitor "CI"' })
    expect(startedTask('Bash', { command: 'ls' }, { stdout: '' })).toBeUndefined()
  })

  test('labels a long or multi-line command by its first line, clipped', async () => {
    const label = startedTask('Bash', { command: `${'x'.repeat(200)}\nsecond` }, { backgroundTaskId: 'b1' })?.label ?? ''
    expect(label.length).toBeLessThan(90)
    expect(label.includes('second')).toBe(false)
  })
})

describe('end_run', () => {
  test('stops the calling agent\'s running shells and monitors and names them', async () => {
    resetEndRun()
    const { stops, call, bash, endRun } = engine(['b1', 'm1'])
    await bash('a1', 'npm run dev', 'b1')
    await call({ tool: 'Monitor', tool_use_id: 'm', description: 'CI', timeout_ms: 0, agentId: 'a1' }, () => ({ result: { taskId: 'm1', timeoutMs: 0 }, text: '' }))
    expect(await endRun('a1')).toEqual({ result: resultText([{ id: 'b1', label: '`npm run dev`' }, { id: 'm1', label: 'monitor "CI"' }]) })
    expect(stops.sort()).toEqual(['b1', 'm1'])
  })

  test('names only what it stopped: a task already ended is passed over', async () => {
    resetEndRun()
    const { bash, endRun } = engine(['b2'])
    await bash('a1', 'make test', 'b1')
    await bash('a1', 'npm run dev', 'b2')
    expect(await endRun('a1')).toEqual({ result: resultText([{ id: 'b2', label: '`npm run dev`' }]) })
  })

  test('touches only the calling agent\'s work, never the main loop\'s or another agent\'s', async () => {
    resetEndRun()
    const { stops, bash, endRun } = engine(['main', 'b1', 'b2'])
    await bash(undefined, 'npm run dev', 'main')
    await bash('a1', 'sleep 1', 'b1')
    await bash('a2', 'sleep 2', 'b2')
    await endRun('a2')
    expect(stops).toEqual(['b2'])
    expect(await endRun('a2')).toEqual({ result: resultText([]) })
    expect(stops).toEqual(['b2'])
  })

  test('records no foreground or refused Bash call', async () => {
    resetEndRun()
    const { stops, call, bash, endRun } = engine(['b1'])
    await bash('a1', 'ls')
    await call({ tool: 'Bash', tool_use_id: 't', command: 'npm run dev', run_in_background: true, agentId: 'a1' }, () => ({ deny: 'blocked' }))
    expect(await endRun('a1')).toEqual({ result: resultText([]) })
    expect(stops).toEqual([])
  })

  test('names a stop that was refused and tries it again on the next call', async () => {
    resetEndRun()
    const refused = new Set(['b1'])
    const { stops, bash, endRun } = engine(['b1', 'b2'], refused)
    await bash('a1', 'npm run dev', 'b1')
    await bash('a1', 'sleep 9', 'b2')
    expect(await endRun('a1')).toEqual({ result: resultText([{ id: 'b2', label: '`sleep 9`' }], [{ id: 'b1', label: '`npm run dev`', reason: 'a policy refused TaskStop' }]) })
    refused.clear()
    expect(await endRun('a1')).toEqual({ result: resultText([{ id: 'b1', label: '`npm run dev`' }]) })
    expect(stops).toEqual(['b1', 'b2', 'b1'])
  })

  test('refuses the main conversation', async () => {
    resetEndRun()
    const { stops, bash, endRun } = engine(['main'])
    await bash(undefined, 'npm run dev', 'main')
    expect(await endRun()).toHaveProperty('deny')
    expect(stops).toEqual([])
  })
})
