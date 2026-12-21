import { describe, expect, test, tier } from 'claude-code/testing'

import { messageView, reportOutcomes, reportText, sayOutcomes, sayReport } from '../../hooks/mods/message-row'
import { MESSAGE_AGENT_TOOL } from '../../hooks/mods/tools-schema'
import { registerTools } from '../../hooks/mods/tools'

tier('user')

const done = (input: unknown, output: unknown, isErrored = false) => ({ input, output, isRunning: false, isErrored })

describe('sayOutcomes: what sminos said of each @ address', () => {
  test('a thread by the name its address ends in, the project sminos recorded it in, and its line', () => {
    expect(sayOutcomes(['@ebb30c31-6f6e-414d-9a40-c7be37616d06/master-landing-architect'], 'recorded 224621e3:1 in MAWS\ncopy 224621e3:112 in doperpowers\nmaster-landing-architect: sent', 'ok'))
      .toEqual([{ name: 'master-landing-architect', detail: 'thread · MAWS', status: 'sent' }])
  })

  test('each line by its whole label, spaced aliases included, as sminos wrote it; the outcomes that are no delivery', () => {
    const out = sayOutcomes(
      ['@"build lead"', '@sminos-dianosis', '@ops/x', '@mini/far'],
      'recorded 1a2b3c4d:9 in MAWS\nbuild lead: held: stopped; its machine wakes it with this\nsminos-dianosis: delivery uncertain (EPIPE) in doperpowers — check before retrying\nx: sent?\nfar: recorded: mini admits nothing from another machine, and refuses it there',
      'partial',
    )
    expect(out).toEqual([
      { name: 'build lead', detail: 'thread', status: 'held: stopped; its machine wakes it with this' },
      { name: 'sminos-dianosis', detail: 'thread', status: 'delivery uncertain (EPIPE) in doperpowers — check before retrying', isFailed: true },
      { name: 'x', detail: 'thread · ops', status: 'sent?', isFailed: true },
      { name: 'far', detail: 'thread · mini', status: 'recorded: mini admits nothing from another machine, and refuses it there', isFailed: true },
    ])
  })

  test('a line two targets open serves neither: an alias with a dot beside a subagent address ending in it', () => {
    const out = sayOutcomes(['@lead.worker', '@doperpowers/224621e3-c23b-4219-b137-be4f443d9c73.worker'], 'lead.worker: sent', 'partial')
    expect(out.map((r) => r.status)).toEqual([undefined, undefined])
  })

  test('outcomes sminos writes that are no confirmed delivery', () => {
    expect(sayOutcomes(['@a', '@b'], 'a: pending behind an earlier undelivered message (failed: inbox)\nb: settled by another delivery, which could not be confirmed to have reached b', 'partial').map((r) => r.isFailed)).toEqual([true, true])
    const unseen = "c: taken by another delivery, not found in c's conversation yet (it can land late, or that delivery held it or found the session stopped); no deliverer owes it now, so a resend is a second copy if this one lands"
    expect(sayOutcomes(['@c'], unseen, 'ok').map((r) => r.isFailed)).toEqual([true])
    expect(sayOutcomes(['@all'], `${unseen}\nd: sent`, 'ok').map((r) => r.status)).toEqual(['sent to 1, 1 not confirmed'])
    const concurrent = 'e: sent (delivered by a concurrent delivery)'
    expect(sayOutcomes(['@all'], `d: sent\n${concurrent}\n${unseen}`, 'ok').map((r) => r.status)).toEqual(['sent to 2, 1 not confirmed'])
    expect(sayOutcomes(['@all'], `${concurrent}\nf: sent (delivered by a concurrent delivery)`, 'ok').map((r) => r.status)).toEqual(['sent to 2'])
  })

  test('two addresses ending in one alias get no outcome: sminos writes a project\'s lines together, not in the call\'s order', () => {
    const out = sayOutcomes(['@A/lead', '@B/rover', '@A/rover'], 'recorded 1:1 in A\nlead: sent\nrover: not recorded (refused)\nrecorded 1:2 in B\nrover: sent', 'partial')
    expect(out).toEqual([
      { name: 'lead', detail: 'thread · A', status: 'sent' },
      { name: 'rover', detail: 'thread · B' },
      { name: 'rover', detail: 'thread · A' },
    ])
  })

  test('an address no line names has no outcome, whatever the run; one is never named after a diagnostic', () => {
    // Two short ids: the lines name aliases, so neither is known to be whose.
    expect(sayOutcomes(['@1a2b3c4d', '@5e6f7a8b'], 'recorded 1:1 in p\nlead: held: stopped\nrover: sent', 'ok')).toEqual([{ name: '1a2b3c4d', detail: 'thread' }, { name: '5e6f7a8b', detail: 'thread' }])
    expect(sayOutcomes(['@a', '@b'], 'recorded 1:1 in p\na: sent', 'partial')[1]).toEqual({ name: 'b', detail: 'thread' })
    // A short id: the one line left is its, under the alias sminos knows it by.
    expect(sayOutcomes(['@37052769'], 'recorded 2:7 in MAWS\nmaster-landing-architect: sent', 'ok')).toEqual([{ name: 'master-landing-architect', detail: 'thread · MAWS', status: 'sent' }])
    // sminos' diagnostics are no recipient's line.
    expect(sayOutcomes(['@ghost'], 'nothing was sent\nsminos: no member @ghost in project p', 'deny')).toEqual([{ name: 'ghost', detail: 'thread', status: 'not sent: no member @ghost in project p', isFailed: true }])
  })

  test('a cross-session subagent, a broadcast and a note say what they are; a run that did not answer is uncertain', () => {
    expect(sayOutcomes(['@doperpowers/224621e3-c23b-4219-b137-be4f443d9c73.a85f1c37a51205dcd'], 'recorded 2:4 in doperpowers\nagent-thread-spawn.a85f1c37a51205dcd: sent', 'ok'))
      .toEqual([{ name: 'subagent a85f1c37a51205dcd', detail: 'subagent in doperpowers', status: 'sent' }])
    expect(sayOutcomes(['@all'], 'recorded 2:5 in doperpowers\nCI-opt: sent\nux-wave: sent', 'ok')).toEqual([{ name: 'everyone in the project', detail: 'broadcast', status: 'sent to 2' }])
    expect(sayOutcomes(['@all'], 'recorded 2:5 in doperpowers\nCI-opt: sent\nux-wave: delivery uncertain (x)', 'partial')).toEqual([{ name: 'everyone in the project', detail: 'broadcast', status: 'partly delivered (sent to 1, 1 not confirmed): check the log', isFailed: true }])
    // A clean exit beside an unconfirmed delivery says so; a partial run with nothing sent is no partial delivery.
    expect(sayOutcomes(['@all'], 'recorded 2:5 in p\na: sent\nb: sent?', 'ok')).toEqual([{ name: 'everyone in the project', detail: 'broadcast', status: 'sent to 1, 1 not confirmed', isFailed: true }])
    expect(sayOutcomes(['@all'], 'a: not recorded (refused)', 'partial')).toEqual([{ name: 'everyone in the project', detail: 'broadcast', status: 'not delivered: check the log', isFailed: true }])
    expect(sayOutcomes(['@fleet/log'], 'recorded 2:6 in fleet', 'ok')).toEqual([{ name: "fleet's log", detail: 'note, wakes no one', status: 'noted' }])
    expect(sayOutcomes(['@log'], 'timed out after 120000 ms', 'thrown')).toEqual([{ name: 'the project log', detail: 'note, wakes no one', status: 'outcome uncertain: timed out after 120000 ms', isFailed: true }])
  })
})

describe('the --json report: each @ address by its own entry', () => {
  const report = {
    recipients: [
      { to: '@b36e17bf', project: { id: 'p1', name: 'Palladion' }, alias: 'palladion-architecture-design', session: 's1', status: 'sent', failed: false },
      { to: '@Palladion/palladion-architecture-design', project: { id: 'p1', name: 'Palladion' }, alias: 'palladion-architecture-design', session: 's1', same_as: '@b36e17bf', status: 'sent', failed: false },
      { to: '@p1/s2.subA', project: { id: 'p1', name: 'Palladion' }, alias: 'lead', session: 's2', agent: 'subA', status: 'pending behind an earlier undelivered message (failed: inbox)', failed: true },
      { to: '@ops/gone', status: null, failed: true, reason: 'gone left channel ops' },
    ],
    recorded: [{ ref: 'b2:12', in: 'Palladion' }],
    copies: [{ ref: 'b2:13', in: 'doperpowers' }],
    notes: ['it waits in Palladion for the upstream'],
    nothing_sent: false,
  }

  test('the entries by place: who each reached, where, and what became of it', () => {
    const targets = report.recipients.map((r) => r.to)
    expect(reportOutcomes(targets, report)).toEqual([
      { name: 'palladion-architecture-design', detail: 'thread · Palladion', status: 'sent' },
      { name: 'palladion-architecture-design', detail: 'thread · Palladion', status: 'sent' },
      { name: 'subagent subA', detail: 'subagent of lead · Palladion', status: 'pending behind an earlier undelivered message (failed: inbox)', isFailed: true },
      { name: 'gone', detail: 'thread · ops', status: 'not sent: gone left channel ops', isFailed: true },
    ])
    // A count that is not the targets' is no report of them.
    expect(reportOutcomes(targets.slice(1), report)).toBeUndefined()
  })

  test('its text is sminos\' own lines, a tag first where it names the recipient otherwise', () => {
    expect(reportText(report, 'sminos: warning: x\n')).toBe(
      [
        'recorded b2:12 in Palladion',
        'copy b2:13 in doperpowers',
        '@b36e17bf → palladion-architecture-design: sent',
        'palladion-architecture-design: sent (the recipient @b36e17bf reached: one delivery)',
        '@p1/s2.subA → lead.subA: pending behind an earlier undelivered message (failed: inbox)',
        '@ops/gone: not sent: gone left channel ops',
        'it waits in Palladion for the upstream',
        'sminos: warning: x',
      ].join('\n'),
    )
    expect(reportText({ ...report, recipients: [], recorded: [], copies: [], notes: [], nothing_sent: true })).toBe('nothing was sent')
    // A quoted alias pinned by its short names its recipient by that alias: no tag before it.
    const pinned = { ...report, recorded: [], copies: [], notes: [], recipients: [{ to: '@"Alice Smith"#1234abcd', project: { id: 'p1', name: 'Palladion' }, alias: 'Alice Smith', session: 's3', status: 'sent', failed: false }] }
    expect(reportText(pinned)).toBe('Alice Smith: sent')
    expect(reportText({ ...pinned, recipients: [{ ...pinned.recipients[0]!, to: '@team/"Alice Smith"' }] })).toBe('Alice Smith: sent')
  })

  test('an outcome the exit lets pass but the sender cannot count on is marked on the row', () => {
    const settled = { ...report, recipients: [{ to: '@alice', project: { id: 'p1', name: 'alpha' }, alias: 'alice', session: 's1', status: 'settled by another delivery, which could not be confirmed', failed: false }] }
    expect(reportOutcomes(['@alice'], settled)).toEqual([{ name: 'alice', detail: 'thread · alpha', status: 'settled by another delivery, which could not be confirmed', isFailed: true }])
  })

  test('a refusal sminos also wrote on stderr is said once; an independent warning is kept', () => {
    // stderr as the CLI writes it for an alias that is a member elsewhere (no_member), then a warning of its own.
    const reason = 'no member @dora in project alpha; elsewhere: @beta/dora\na bare name reaches only your project; @short reaches anyone'
    const stderr = `sminos: ${reason}\nsminos: warning: the copy is not kept in alpha\n`
    const refused = { ...report, recorded: [], copies: [], notes: [], nothing_sent: true, recipients: [{ to: '@dora', status: null, failed: true, reason }] }
    expect(reportText(refused, stderr)).toBe(`@dora: not sent: ${reason}\nsminos: warning: the copy is not kept in alpha\nnothing was sent`)
  })

  test('stdout that is not the report reads as none', () => {
    expect(sayReport(JSON.stringify(report) + '\n')?.recorded).toEqual(report.recorded)
    expect(sayReport('recorded b2:12 in Palladion\nx: sent')).toBeUndefined()
    expect(sayReport('{"recipients": 1}')).toBeUndefined()
  })
})

describe('messageView: a row with no record of its call reads the result', () => {
  test('local answers in order only where they align, MessageAgent\'s own failure lines, and a refused @ batch', () => {
    const queued = messageView(done({ to: 'a5d804ff68753fdeb', message: 'look at L42' }, '{"success":true,"message":"Message queued for delivery to a5d804ff68753fdeb at its next tool round."}'))
    expect(queued.recipients).toEqual([{ name: 'a5d804ff68753fdeb', status: 'queued for its next tool round' }])
    // Read back from text, no row claims that everything went through.
    expect(queued.state).toBe('done')
    // Two spellings of one agent beside another: one answer each delivery, so none is pinned on a spelling.
    const deduped = messageView(done({ to: ['reviewer', 'a1', 'writer'], message: 'x' }, '{"success":true,"message":"Resuming agent a1"}\n{"success":true,"message":"Message queued for delivery to a2"}'))
    expect(deduped.recipients.map((r) => r.status)).toEqual([undefined, undefined, undefined])
    expect(deduped.state).toBe('done')
    // A partial sminos run reads as a clean one in the text alone: an address no line names claims nothing.
    const partial = messageView(done({ to: ['@a', '@ghost'], message: 'x' }, 'recorded 1:1 in p\na: sent'))
    expect(partial.recipients).toEqual([{ name: 'a', detail: 'thread', status: 'sent' }, { name: 'ghost', detail: 'thread' }])
    expect(partial.state).toBe('done')
    // A local delivery went, the @ batch was refused: the refusal is the @ address's, not a recipient named sminos.
    const refused = messageView(done({ to: ['lead', '@ghost'], message: 'x' }, '{"success":true,"message":"Resuming agent a1"}\nfailed: nothing was sent\nsminos: no member @ghost in project p'))
    expect(refused.recipients).toEqual([
      { name: 'lead', status: 'resumed with the message' },
      { name: 'ghost', detail: 'thread', status: 'not sent: no member @ghost in project p', isFailed: true },
    ])
    expect(refused.state).toBe('partial')
    // A local recipient MessageAgent could not reach.
    const failed = messageView(done({ to: ['lead', '@peer'], message: 'x' }, 'peer: sent\nfailed: lead: Agent "lead" was not resumed: the session was stopped'))
    expect(failed.recipients).toEqual([
      { name: 'lead', status: 'Agent "lead" was not resumed: the session was stopped', isFailed: true },
      { name: 'peer', detail: 'thread', status: 'sent' },
    ])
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

  test('the record of a call, where this process ran it, is what the row draws, and its verdict the row\'s', () => {
    const recorded = { recipients: [{ name: 'reviewer', detail: 'doperpowers:reviewer-high · "Review the diff"', status: 'queued for its next tool round' }] }
    const view = messageView(done({ to: 'a5d804ff68753fdeb', message: 'look at L42' }, 'whatever the text says'), recorded)
    expect(view).toEqual({ state: 'sent', headline: 'reviewer', recipients: recorded.recipients, preview: 'look at L42' })
    // A run that was partial stays partial though each line it wrote reads as a delivery.
    expect(messageView(done({ to: '@a', message: 'x' }, 'a: sent'), { recipients: [{ name: 'a', status: 'sent' }], isPartial: true }).state).toBe('partial')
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
