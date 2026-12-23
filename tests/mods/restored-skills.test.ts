import { describe, expect, test, tier } from 'claude-code/testing'
import type { On } from 'claude-code'

import { bodyOf, installedRoot, registerRestoredSkills, withCurrentSkills } from '../../hooks/mods/restored-skills'

tier('user')

const PLUGINS = '/h/.claude/plugins'
const at = (version: string) => `${PLUGINS}/cache/dp/doperpowers/${version}`
const skill = (name: string, dir: string, body: string) => `### Skill: ${name}\nPath: plugin:${name}\n\nBase directory for this skill: ${dir}\n\n${body}`
const restored = (...skills: string[]) => `The following skills were invoked EARLIER in this session.\n\n${skills.join('\n\n---\n\n')}`
const source = (body: string) => `---\nname: x\ndescription: y\n---\n\n${body}`

const disk = (files: Record<string, string>) => ({
  exists: async (path: string) => Object.keys(files).some((file) => file === path || file.startsWith(`${path}/`)),
  read: async (path: string) => {
    if (files[path] === undefined) {
      throw new Error(`ENOENT ${path}`)
    }
    return files[path] as string
  },
})
const from = (files: Record<string, string>) => ({ plugin: 'doperpowers', root: at('2.0.0'), ...disk(files) })

describe('withCurrentSkills', () => {
  test('a skill whose text changed reads as installed, says so, and keeps its arguments', async () => {
    const text = restored(skill('doperpowers:spec', `${at('1.0.0')}/skills/spec`, '# Spec\n\nOld rule.\n\n\nARGUMENTS: write it\n\nARGUMENTS: twice'))
    const now = await withCurrentSkills(text, from({ [`${at('2.0.0')}/skills/spec/SKILL.md`]: source('# Spec\n\n---\n\nNew rule.\n') }))
    expect(now).toContain(`Base directory for this skill: ${at('2.0.0')}/skills/spec\n\n# Spec\n\n---\n\nNew rule.\n\n\nARGUMENTS: write it\n\nARGUMENTS: twice`)
    expect(now).toContain("this is its text in 2.0.0, in place of 1.0.0's")
    expect(now).not.toContain('Old rule')
    expect(now.startsWith('The following skills were invoked EARLIER in this session.\n\n### Skill: doperpowers:spec\nPath: plugin:doperpowers:spec\n\n')).toBe(true)
  })

  test('a skill of the same text only moves to the installed directory, where its references are current', async () => {
    const text = restored(skill('doperpowers:spec', `${at('1.0.0')}/skills/spec`, '# Spec\n'))
    expect(await withCurrentSkills(text, from({ [`${at('2.0.0')}/skills/spec/SKILL.md`]: source('# Spec\n') }))).toBe(text.replace('1.0.0', '2.0.0'))
  })

  test('a retired skill leaves no guidance behind', async () => {
    const text = restored(skill('doperpowers:gone', `${at('1.0.0')}/skills/gone`, '# Gone\n\nAlways do it.\n'), skill('doperpowers:spec', `${at('1.0.0')}/skills/spec`, '# Spec\n'))
    const now = await withCurrentSkills(text, from({ [`${at('2.0.0')}/skills/spec/SKILL.md`]: source('# Spec\n') }))
    expect(now).toContain('### Skill: doperpowers:gone\nPath: plugin:doperpowers:gone\n\nThis skill is no longer part of doperpowers (2.0.0 is installed)')
    expect(now).not.toContain('Always do it')
    expect(now).toContain(`\n\n---\n\n### Skill: doperpowers:spec`)
  })

  test('arguments outlive a retired skill, and a cut that fell inside them', async () => {
    const gone = restored(skill('doperpowers:gone', `${at('1.0.0')}/skills/gone`, '# Gone\n\n\nARGUMENTS: the task'))
    expect((await withCurrentSkills(gone, from({ [`${at('2.0.0')}/skills/spec/SKILL.md`]: '' }))).endsWith('no longer applies.\n\nARGUMENTS: the task')).toBe(true)
    const tail = '\n\nARGUMENTS: a long tas\n\n[... skill content truncated for compaction]'
    const cut = restored(skill('doperpowers:spec', `${at('1.0.0')}/skills/spec`, `# Old\n${tail}`))
    expect((await withCurrentSkills(cut, from({ [`${at('2.0.0')}/skills/spec/SKILL.md`]: source('# New\n') }))).endsWith(`\n\n# New\n${tail}`)).toBe(true)
  })

  test('a skill header quoted inside another section is text, not a section', async () => {
    const quoted = skill('doperpowers:gone', `${at('1.0.0')}/skills/gone`, '# Gone\n')
    const text = restored(`### Skill: task:tickets\nPath: plugin:task:tickets\n\nNo base directory. It shows:\n\n${quoted}`)
    expect(await withCurrentSkills(text, from({ [`${at('2.0.0')}/skills/spec/SKILL.md`]: '' }))).toBe(text)
  })

  test('other plugins, skills already current, an install without skills and an unknown shape stay as they were', async () => {
    const files = { [`${at('2.0.0')}/skills/spec/SKILL.md`]: source('# New\n') }
    const same = restored(
      skill('task:tickets', `${PLUGINS}/cache/dp/task/1.0.0/skills/tickets`, '# Tickets\n'),
      skill('doperpowers:spec', `${at('2.0.0')}/skills/spec`, '# As invoked\n'),
      '### Skill: doperpowers:odd\nPath: plugin:doperpowers:odd\n\nNo base directory.',
    )
    expect(await withCurrentSkills(same, from(files))).toBe(same)
    const broken = restored(skill('doperpowers:spec', `${at('1.0.0')}/skills/spec`, '# Old\n'))
    expect(await withCurrentSkills(broken, from({}))).toBe(broken)
  })

  test('a text the engine cut stays within the length it left, or drops the notice when the new one fits', async () => {
    const notice = '\n\n[... skill content truncated for compaction. The full text is in SKILL.md]'
    const text = restored(skill('doperpowers:spec', `${at('1.0.0')}/skills/spec`, `${'a'.repeat(50)}${notice}`))
    const path = `${at('2.0.0')}/skills/spec/SKILL.md`
    expect((await withCurrentSkills(text, from({ [path]: source('b'.repeat(80)) }))).endsWith(`\n\n${'b'.repeat(50)}${notice}`)).toBe(true)
    expect((await withCurrentSkills(text, from({ [path]: source('short') }))).endsWith('\n\nshort')).toBe(true)
  })
})

test('bodyOf drops the frontmatter alone', async () => {
  expect(bodyOf('---\nname: x\n---\n\n# X\n\n---\n\nrest\n')).toBe('# X\n\n---\n\nrest\n')
  expect(bodyOf('# X\n')).toBe('# X\n')
})

describe('installedRoot', () => {
  const records = JSON.stringify({ plugins: { 'doperpowers@dp': [{ scope: 'user', installPath: at('2.0.0'), version: '2.0.0' }] } })
  const where = { plugins: PLUGINS, cwd: '/w' }

  test('is the recorded install, which can be ahead of the version this process runs', async () => {
    expect(await installedRoot(at('1.0.0'), where, disk({ [`${PLUGINS}/installed_plugins.json`]: records }))).toBe(at('2.0.0'))
  })

  test('is the running copy outside the cache, and nothing without a record', async () => {
    expect(await installedRoot('/repo', where, disk({}))).toBe('/repo')
    expect(await installedRoot(at('1.0.0'), where, disk({ [`${PLUGINS}/installed_plugins.json`]: '{"plugins":{}}' }))).toBe(undefined)
  })
})

describe('registerRestoredSkills', () => {
  type Handler = (...args: unknown[]) => Promise<Record<string, unknown>>
  const old = restored(skill('doperpowers:spec', `${at('1.0.0')}/skills/spec`, '# Old\n'))

  function harness(files: Record<string, string>) {
    const handlers = new Map<string, Handler>()
    registerRestoredSkills(((event: string, _: unknown, handler: Handler) => void handlers.set(event, handler)) as unknown as On)
    const $ = {
      plugin: { name: 'doperpowers', root: at('1.0.0') },
      env: { get: async (name: string) => (name === 'HOME' ? '/h' : undefined) },
      session: { cwd: async () => '/w' },
      fs: disk(files),
      ui: { log: () => undefined },
    }
    const compact = (agentId?: string, result: Record<string, unknown> = { messages: [] }, trigger = 'auto') => handlers.get('session.compact')?.($, { trigger, agentId }, async () => result)
    const end = () => handlers.get('session.end')?.($, { reason: 'resume' }, async () => ({}))
    const attach = async (agentId?: string) => (await handlers.get('prompt.attachment')?.($, { type: 'invoked_skills', text: old, agentId }, async () => ({ text: old })))?.text
    return { compact, end, attach }
  }
  const files = {
    [`${PLUGINS}/installed_plugins.json`]: JSON.stringify({ plugins: { 'doperpowers@dp': [{ scope: 'user', installPath: at('2.0.0') }] } }),
    [`${at('2.0.0')}/skills/spec/SKILL.md`]: source('# New\n'),
  }

  test('answers once for the loop that compacted, so no attachment already standing is rewritten', async () => {
    const h = harness(files)
    expect(await h.attach()).toBe(old)
    await h.compact('agent-1')
    expect(await h.attach()).toBe(old)
    await h.compact(undefined, { skip: 'off' })
    await h.compact(undefined, { messages: [] }, 'precompute')
    expect(await h.attach()).toBe(old)
    await h.compact()
    expect(await h.attach()).toContain('# New')
    expect(await h.attach()).toBe(old)
    expect(await h.attach('agent-1')).toContain('# New')
  })

  test('a compaction left unanswered does not reach the conversation resumed after it', async () => {
    const h = harness(files)
    await h.compact()
    await h.end()
    expect(await h.attach()).toBe(old)
  })

  test('a failure leaves what the engine restored', async () => {
    const h = harness({})
    await h.compact()
    expect(await h.attach()).toBe(old)
  })
})
