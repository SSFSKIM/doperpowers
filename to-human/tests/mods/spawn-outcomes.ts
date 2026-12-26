// What SpawnThread answers, as sminos writes it (formatSpawnOutcome,
// sminos/hooks/mods/tools.tsx), read as the report names a thread (spawnOf):
// a started one and one still being launched are named, one not known to have
// started is not. The two plugins ship apart, so the wording is held here. Run
// with bun (to-human/tests/mods/run.sh); not a kit test, since the kit loads
// one plugin's code.
import { spawnOf } from '../../hooks/mods/spawned'

// The engine's module, which tools.tsx names state through and formatSpawnOutcome does not use.
Bun.plugin({
  name: 'claude-code',
  setup: (build) => void build.module('claude-code', () => ({ exports: { atom: () => ({}), read: () => undefined }, loader: 'object' })),
})
const { formatSpawnOutcome } = await import('../../../sminos/hooks/mods/tools')

const common = { alias: 'docs-audit', short: '1a2b3c4d', machine: 'mini', address: '@docs-audit', request: 'r-1', project: 'acme' }
const cases = [
  { outcome: { ...common, outcome: 'started' }, reads: '["docs-audit","default model","mini"]' },
  { outcome: { ...common, outcome: 'started', machine: undefined, address: undefined }, reads: '["docs-audit","default model"]' },
  { outcome: { ...common, outcome: 'accepted' }, reads: '["docs-audit","default model","launching"]' },
  { outcome: { ...common, outcome: 'unknown', reason: 'the worker died' }, reads: 'none' },
]

const failures: string[] = []
for (const { outcome, reads } of cases) {
  const answer = formatSpawnOutcome(outcome)
  const output = 'result' in answer ? answer.result : answer.deny
  const spawn = spawnOf({ tool: 'SpawnThread', input: { prompt: 'go' }, output, isErrored: false, isInterrupted: false })
  const got = spawn === undefined ? 'none' : JSON.stringify([spawn.name, ...spawn.more])
  if (got !== reads) failures.push(`${outcome.outcome}: reads ${got}, not ${reads} (from ${JSON.stringify(output)})`)
}
if (failures.length > 0) {
  console.error(`FAIL spawn-outcomes\n${failures.join('\n')}`)
  process.exit(1)
}
console.log(`PASS spawn-outcomes: ${cases.length} answers`)
