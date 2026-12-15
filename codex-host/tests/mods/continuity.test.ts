import { expect, test } from 'claude-code/testing'
import type { EngineInterface, On } from 'claude-code'
import { inputs } from '../../hooks/mods/context'
import { oneShot } from '../../hooks/mods/transport'
import { register } from '../../hooks/mods/register'

test('only current user text can satisfy a new assignment', () => {
  const history = [
    { role: 'assistant' as const, content: [{ type: 'text', text: 'Say continue to proceed' }] },
  ]
  expect(inputs(history, 'continue', false).at(-1)).toEqual({
    type: 'text',
    text: 'continue',
    text_elements: [],
  })
  expect(() => inputs(history, '', false)).toThrow()
  const current = { role: 'user' as const, content: [{ type: 'text', text: 'continue' }] }
  expect(inputs([...history, current], 'continue', true).length).toBe(1)
})

test('a tool-free summary uses the final answer, excluding earlier progress', async () => {
  const events = [
    { type: 'text', text: 'Looking…' },
    { type: 'text', text: 'Recap' },
    { type: 'done', finalText: 'Recap' },
  ]
  const host = {
    plugin: { root: '/plugin' },
    session: { cwd: async () => '/cwd' },
    process: {
      open: async () => ({ token: 'a' }),
      send: async () => {},
      close: async () => {},
      read: async () => ({ stream: 'stdout', text: JSON.stringify(events.shift()) + '\n' }),
    },
  } as unknown as EngineInterface
  expect(await oneShot(host, 'gpt-6.2-sol', 'summary', new AbortController().signal)).toBe('Recap')
})

function capture() {
  const hooks = new Map<string, Function>()
  register(
    ((event: string, ...args: Function[]) => {
      hooks.set(event, args.at(-1)!)
      return { catch() {} }
    }) as unknown as On,
    {},
  )
  return hooks
}

test('a successful compaction by another model invalidates even a surviving Codex anchor', async () => {
  const hooks = capture(),
    removed: string[] = []
  const host = {
    session: { model: async () => 'astra', id: async () => 's' },
    store: { delete: async (k: string) => removed.push(k) },
  }
  const compact = hooks.get('session.compact')!
  await compact(host, { trigger: 'manual' }, async () => ({ skip: 'no' }))
  await compact(host, { trigger: 'precompute' }, async () => ({ messages: [] }))
  expect(removed).toEqual([])
  await compact(host, { trigger: 'manual' }, async () => ({
    messages: [{ role: 'user', text: 'new summary', toolUses: [] }],
  }))
  expect(removed).toEqual(['thread:s:main'])
})

test('an inherited agent with a custom prompt must not run as an unrestricted generic Codex agent', async () => {
  const host = {
    agent: { list: async () => [{ id: 'child', type: 'custom-reviewer' }] },
    session: { root: async () => '/workspace' },
  }
  const stream = capture().get('turn.step')!(
    host,
    { agentId: 'child', turnId: 't', index: 0, model: 'codex:astra' },
    { signal: new AbortController().signal },
  )
  const answer = await stream.next()
  expect(answer.value.text).toContain('codex:astra')
  expect(answer.value.text).toContain('custom-reviewer')
})
