import type { On } from 'claude-code'

import { gitRootOf, parseInstalled, runningRecord } from './reload'

/**
 * A compaction gives the skills invoked before it back to the model, in the
 * `invoked_skills` attachment, with the text each had when it was invoked. A
 * session that runs for days so kept following versions of this plugin's
 * skills that updates had replaced, retired ones included. This mod puts the
 * installed version's text in their place.
 */

const SEPARATOR = /\n\n---\n\n(?=### Skill: )/
const HEADER = /^([\s\S]*?### Skill: )(\S+)(\nPath: [^\n]*\n\n)Base directory for this skill: ([^\n]+)\n\n([\s\S]*)$/
/** The engine cuts a long skill's restored text and ends it with a notice that opens so. */
const CUT = '\n\n[... skill content truncated for compaction'
/** What the skill was invoked with, which the engine puts after its text. */
const ARGUMENTS = '\n\nARGUMENTS: '

/** The plugin's install the session should read its skills from. */
export type SkillSource = {
  /** The plugin's manifest name, the prefix of its skills' names. */
  plugin: string
  root: string
  exists: (path: string) => Promise<boolean>
  read: (path: string) => Promise<string>
}

/** A SKILL.md as the engine gives it to the model: without its frontmatter. */
export const bodyOf = (source: string) => source.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, '').trimStart()

const versionOf = (root: string) => root.slice(root.lastIndexOf('/') + 1)

async function currentSkill(section: string, from: SkillSource): Promise<string> {
  const match = HEADER.exec(section)
  if (match === null) {
    return section
  }
  const [, lead, name, path, dir, rest] = match as unknown as [string, string, string, string, string, string]
  const at = dir.lastIndexOf('/skills/')
  if (!name.startsWith(`${from.plugin}:`) || at < 0 || dir.slice(0, at) === from.root) {
    return section
  }
  const now = `${from.root}${dir.slice(at)}`
  if (!(await from.exists(`${now}/SKILL.md`))) {
    // A root without skills is a broken install, not a retirement.
    return (await from.exists(`${from.root}/skills`))
      ? `${lead}${name}${path}This skill is no longer part of ${from.plugin} (${versionOf(from.root)} is installed): the guidance it gave no longer applies.`
      : section
  }
  const body = bodyOf(await from.read(`${now}/SKILL.md`))
  const cut = rest.indexOf(CUT)
  const given = rest.indexOf(ARGUMENTS)
  const end = cut >= 0 ? cut : given >= 0 ? given : rest.length
  const was = rest.slice(0, end)
  // A cut text stays as long as the engine left it: its cap is on what a
  // compaction may give back.
  const isCut = cut >= 0 && body.length > end
  const text = isCut ? body.slice(0, end) : body
  const tail = cut >= 0 && !isCut ? '' : rest.slice(end)
  const note =
    text === was
      ? ''
      : `(${from.plugin} was updated since this skill was invoked: this is its text in ${versionOf(from.root)}, in place of ${versionOf(dir.slice(0, at))}'s.)\n\n`
  return `${lead}${name}${path}${note}Base directory for this skill: ${now}\n\n${text}${tail}`
}

/** The attachment's text with this plugin's skills as `from` has them; every other part as it was. */
export async function withCurrentSkills(text: string, from: SkillSource): Promise<string> {
  const sections = await Promise.all(text.split(SEPARATOR).map((section) => currentSkill(section, from)))
  return sections.join('\n\n---\n\n')
}

/**
 * Where the plugin is installed now: the record of installed_plugins.json the
 * engine would load, which can be ahead of the version this process runs
 * until the reload mod's next idle moment. A copy run from outside the cache
 * (--plugin-dir) is its own; undefined where the plugin has no record.
 */
export async function installedRoot(
  root: string,
  where: { plugins: string; cwd: string },
  io: Pick<SkillSource, 'exists' | 'read'>,
): Promise<string | undefined> {
  const cache = `${where.plugins}/cache/`
  if (!root.startsWith(cache)) {
    return root
  }
  const [marketplace, plugin] = root.slice(cache.length).split('/')
  const records = parseInstalled(await io.read(`${where.plugins}/installed_plugins.json`))?.[`${plugin}@${marketplace}`] ?? []
  const cwdRoot = await gitRootOf(where.cwd, io.exists)
  return (await runningRecord(records, { cwd: where.cwd, cwdRoot, exists: io.exists }))?.installPath
}

/**
 * Answers only for a loop this module saw compact. The engine asks again
 * after a reload, with the text answered before, in messages the loop has
 * cached: another answer then would rewrite its whole context, once for each
 * plugin update. A reload starts the module anew with no loop compacted, so
 * what stands stays until the next compaction. The answer is what the
 * transcript keeps, so a resume has it too.
 */
export function registerRestoredSkills(on: On) {
  const compacted = new Set<string>()

  on('session.compact', { trigger: /./ }, async (_, e, next) => {
    const result = await next(e)
    if (result.skip === undefined) {
      compacted.add(e.agentId ?? '')
    }
    return result
  })

  on('prompt.attachment', { type: 'invoked_skills' }, async ($, e, next) => {
    const result = await next(e)
    if (result.text === null || !compacted.has(e.agentId ?? '')) {
      return result
    }
    try {
      const io = { exists: (path: string) => $.fs.exists(path), read: (path: string) => $.fs.read(path) }
      const config = (await $.env.get('CLAUDE_CONFIG_DIR')) ?? `${await $.env.get('HOME')}/.claude`
      const root = await installedRoot($.plugin.root, { plugins: `${config}/plugins`, cwd: await $.session.cwd() }, io)
      return root === undefined ? result : { ...result, text: await withCurrentSkills(result.text, { ...io, plugin: $.plugin.name, root }) }
    } catch (error) {
      $.ui.log(`restored-skills: left as the engine restored them: ${error instanceof Error ? error.message : String(error)}`, { to: 'debug' })
      return result
    }
  })
}
