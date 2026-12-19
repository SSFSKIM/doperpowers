import { describe, expect, test, tier } from 'claude-code/testing'

import { messageView } from '../../hooks/mods/message-row'
import { MESSAGE_AGENT_TOOL } from '../../hooks/mods/tools-schema'
import { registerTools } from '../../hooks/mods/tools'

tier('user')

const done = (input: unknown, output: unknown, isErrored = false) => ({ input, output, isRunning: false, isErrored })

describe('messageView', () => {
  test('a thread by the name its address ends in, the project sminos recorded it in, and its outcome', () => {
    const view = messageView(done(
      { to: '@ebb30c31-6f6e-414d-9a40-c7be37616d06/master-landing-architect', message: 'Landing request: #1180\n\nmore' },
      'recorded 224621e3:1 in MAWS\ncopy 224621e3:112 in doperpowers\nmaster-landing-architect: sent',
    ))
    expect(view).toEqual({
      state: 'sent',
      headline: 'master-landing-architect',
      recipients: [{ name: 'master-landing-architect', detail: 'thread · MAWS', status: 'sent' }],
      preview: 'Landing request: #1180',
    })
  })

  test('several recipients, each with its outcome; one held and one refused make the call partial', () => {
    const view = messageView(done(
      { to: ['@MAWS/ux-wave', '@sminos-dianosis', '@fleet/rover'], message: 'sync' },
      'recorded 1a2b3c4d:9 in MAWS\nux-wave: sent\nsminos-dianosis: held: stopped; its machine wakes it with this\nrover: not recorded (the log refused it)',
    ))
    expect(view.headline).toBe('3 recipients')
    expect(view.recipients).toEqual([
      { name: 'ux-wave', detail: 'thread · MAWS', status: 'sent' },
      { name: 'sminos-dianosis', detail: 'thread', status: 'held: stopped; its machine wakes it with this' },
      { name: 'rover', detail: 'thread · fleet', status: 'not recorded (the log refused it)', isFailed: true },
    ])
    expect(view.state).toBe('partial')
  })

  test('a local subagent by its own name and task as the call resolved it, and the engine\'s answer as words', () => {
    const seen = [{ raw: 'a5d804ff68753fdeb', name: 'reviewer', detail: 'doperpowers:reviewer-high · "Review the diff"' }]
    const queued = messageView(done({ to: 'a5d804ff68753fdeb', message: 'look at L42' }, '{"success":true,"message":"Message queued for delivery to a5d804ff68753fdeb at its next tool round."}'), seen)
    expect(queued.recipients).toEqual([{ name: 'reviewer', detail: 'doperpowers:reviewer-high · "Review the diff"', status: 'queued for its next tool round', isFailed: false }])
    // Drawn after a reload: named as written, the outcome still from the result.
    const resumed = messageView(done({ to: 'a5d804ff68753fdeb', message: 'go on' }, '{"success":true,"message":"Resuming agent a5d804f","resumedAgentId":"a5d804ff68753fdeb"}'))
    expect(resumed.recipients).toEqual([{ name: 'a5d804ff68753fdeb', status: 'resumed with the message', isFailed: false }])
    // MessageAgent's own failure line for a recipient it could not reach.
    const failed = messageView(done({ to: ['lead', '@peer'], message: 'x' }, 'peer: sent\nfailed: lead: Agent "lead" was not resumed: the session was stopped'))
    expect(failed.recipients[0]).toEqual({ name: 'lead', status: 'Agent "lead" was not resumed: the session was stopped', isFailed: true })
    expect(failed.recipients[1]).toEqual({ name: 'peer', detail: 'thread', status: 'sent' })
    expect(failed.state).toBe('partial')
  })

  test('a cross-session subagent, a broadcast and a note say what they are', () => {
    const sub = messageView(done({ to: '@doperpowers/224621e3-c23b-4219-b137-be4f443d9c73.a85f1c37a51205dcd', message: 'x' }, 'recorded 224621e3:4 in doperpowers\nagent-thread-spawn.a85f1c37a51205dcd: sent'))
    expect(sub.recipients).toEqual([{ name: 'subagent a85f1c37a51205dcd', detail: 'subagent in doperpowers', status: 'sent' }])
    const all = messageView(done({ to: '@all', message: 'heads up' }, 'recorded 224621e3:5 in doperpowers\nCI-opt: sent\nux-wave: sent'))
    expect(all.recipients).toEqual([{ name: 'everyone in the project', detail: 'broadcast', status: 'sent to 2' }])
    const note = messageView(done({ to: '@fleet/log', message: 'for the record' }, 'recorded 224621e3:6 in fleet'))
    expect(note.recipients).toEqual([{ name: "fleet's log", detail: 'note, wakes no one', status: 'noted' }])
  })

  test('a short id address takes the one line sminos wrote for it, and the alias that line names', () => {
    const view = messageView(done({ to: '@37052769', message: 'x' }, 'recorded 224621e3:7 in MAWS\nmaster-landing-architect: sent'))
    expect(view.recipients).toEqual([{ name: 'master-landing-architect', detail: 'thread · MAWS', status: 'sent' }])
    expect(view.headline).toBe('master-landing-architect')
  })

  test('running, refused and interrupted calls', () => {
    expect(messageView({ input: { to: '@a', message: 'x' }, isRunning: true, isErrored: false }).state).toBe('running')
    // As the engine hands the row a refused call: its `Error: `, then sminos' stdout before the reason on its stderr.
    const refused = messageView(done({ to: '@nobody-zzz', message: 'x' }, 'Error: nothing was sent\nsminos: no member @nobody-zzz in project livemsg', true))
    expect(refused.state).toBe('failed')
    expect(refused.error).toBe('no member @nobody-zzz in project livemsg')
    expect(messageView(done({ to: '@a', message: 'x' }, 'Error: nothing was sent', true)).error).toBe('nothing was sent')
    expect(messageView({ input: { to: '@a', message: 'x' }, output: 'Interrupted', isRunning: false, isErrored: true, isInterrupted: true }).state).toBe('interrupted')
  })
})

describe('the row', () => {
  test('MessageAgent draws its own row and no result row; ctrl+o and other tools draw as the engine does', async ($, on) => {
    registerTools(on)
    on('ui.render', (_, e) => ({ type: 'Text', children: [`engine ${e.component}`] }))
    const props = {
      tool_use_id: 'toolu_m1',
      tool: MESSAGE_AGENT_TOOL,
      input: { to: '@MAWS/master-landing-architect', message: 'Landing request: #1180' },
      isRunning: false,
      isErrored: false,
      isInterrupted: false,
      output: 'recorded 224621e3:1 in MAWS\nmaster-landing-architect: sent',
    }
    const row = await $.ui.mount({ plugin: 'sminos', surface: 'terminal', component: 'ToolUse', requestId: 'toolu_m1', props } as never)
    expect(await row.find({ type: 'Text', text: ' → master-landing-architect' })).toBeDefined()
    expect(await row.find({ type: 'Text', text: ' (thread · MAWS)' })).toBeDefined()
    expect(await row.find({ type: 'Text', text: 'sent' })).toBeDefined()
    expect(await row.find({ type: 'Text', text: '  "Landing request: #1180"' })).toBeDefined()
    const result = await $.ui.mount({ plugin: 'sminos', surface: 'terminal', component: 'ToolResult', requestId: 'toolu_m1', props: { tool_use_id: 'toolu_m1', tool: MESSAGE_AGENT_TOOL, output: props.output, isErrored: false } } as never)
    expect(await result.find({ type: 'Text' })).toBeUndefined()

    const expanded = await $.ui.mount({ plugin: 'sminos', surface: 'terminal', component: 'ToolUse', requestId: 'toolu_m2', props: { ...props, tool_use_id: 'toolu_m2', isExpanded: true } } as never)
    expect(await expanded.find({ type: 'Text', text: 'engine ToolUse' })).toBeDefined()
    const bash = await $.ui.mount({ plugin: 'sminos', surface: 'terminal', component: 'ToolUse', requestId: 'toolu_b1', props: { ...props, tool_use_id: 'toolu_b1', tool: 'Bash' } } as never)
    expect(await bash.find({ type: 'Text', text: 'engine ToolUse' })).toBeDefined()
  })
})
