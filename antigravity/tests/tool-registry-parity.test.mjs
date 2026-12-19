import test from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import {
  cpSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const PLUGIN_ROOT = path.resolve(__dirname, '..')
const DRIVER_PATH = path.join(PLUGIN_ROOT, 'scripts', 'agy-main-driver.mjs')

/**
 * Parses Claude Code's engine-generated `claude-code-tools/index.d.ts` (`interface BuiltinToolInputs`)
 * into `{ [toolName]: { required: string[], optional: string[], all: string[], deprecatedOrUnavailable: string[] } }`.
 */
function parseBuiltinToolInputs(dtsText) {
  const m = dtsText.match(/interface BuiltinToolInputs \{([\s\S]*?)\n  \}\n\}/)
  assert.ok(m, 'claude-code-tools/index.d.ts must declare interface BuiltinToolInputs')
  const body = m[1]
  const entries = ('\n' + body).split(/\n    (?=(?:"?[A-Za-z0-9_$-]+"?): \{)/)
  /** @type {Record<string, { required: string[], optional: string[], all: string[], deprecatedOrUnavailable: string[] }>} */
  const out = {}
  for (const entry of entries) {
    const header = entry.match(/^\s*("?[A-Za-z0-9_$-]+"?): \{([\s\S]*)/)
    if (!header) continue
    const toolName = header[1].replace(/^"|"$/g, '')
    const inner = header[2]
    const required = []
    const optional = []
    const deprecatedOrUnavailable = []
    const lines = inner.split('\n')
    let lastDoc = ''
    for (const line of lines) {
      const docMatch = line.match(/^      \/\*\*([\s\S]*?)\*\/\s*$/)
      if (docMatch) {
        lastDoc = docMatch[1].trim()
        continue
      }
      const propMatch = line.match(/^      ("?[A-Za-z0-9_$-]+"?)(\??):/)
      if (propMatch) {
        const propName = propMatch[1].replace(/^"|"$/g, '')
        const isOptional = propMatch[2] === '?'
        if (isOptional) {
          optional.push(propName)
          if (/^(Deprecated|Not available in this build)\b/i.test(lastDoc)) {
            deprecatedOrUnavailable.push(propName)
          }
        } else {
          required.push(propName)
        }
        lastDoc = ''
      } else if (!/^\s*\*/.test(line) && line.trim() !== '') {
        lastDoc = ''
      }
    }
    out[toolName] = {
      required,
      optional,
      all: [...required, ...optional],
      deprecatedOrUnavailable,
    }
  }
  return out
}

/**
 * Probes the installed `claude` binary with zero API spend (`ANTHROPIC_API_KEY=unauthenticated`)
 * to capture both the live CLI `$.tool.list()` and the engine-laid `claude-code-tools/index.d.ts`.
 */
function probeInstalledClaudeRegistry(tmpDir) {
  const probePlugin = path.join(tmpDir, 'probe-plugin')
  mkdirSync(path.join(probePlugin, '.claude-plugin'), { recursive: true })
  mkdirSync(path.join(probePlugin, 'hooks', 'mods'), { recursive: true })
  writeFileSync(
    path.join(probePlugin, '.claude-plugin', 'plugin.json'),
    JSON.stringify({ name: 'registry-probe', version: '0.0.1', description: 'Probe Claude tool registry' }),
  )
  writeFileSync(
    path.join(probePlugin, 'hooks', 'hooks.json'),
    JSON.stringify({ modules: ['./mods/probe.ts'] }),
  )
  writeFileSync(
    path.join(probePlugin, 'hooks', 'mods', 'probe.ts'),
    [
      "import type { On } from 'claude-code'",
      'export function register(on: On) {',
      "  on('session.start', async ($, e, next) => {",
      '    const tools = await $.tool.list()',
      "    $.ui.log('CLAUDE_LIVE_TOOLS=' + JSON.stringify(tools.map(t => ({ name: t.name, mcp: t.mcp, description: t.description ?? '' }))))",
      '    return next(e)',
      '  })',
      '}',
      '',
    ].join('\n'),
  )

  const probeHome = path.join(tmpDir, 'probe-home')
  const probeCwd = path.join(tmpDir, 'probe-cwd')
  mkdirSync(probeHome, { recursive: true })
  mkdirSync(probeCwd, { recursive: true })

  const env = { ...process.env }
  delete env.ANTHROPIC_AUTH_TOKEN
  delete env.ANTHROPIC_BASE_URL
  delete env.CLAUDE_CODE_OAUTH_TOKEN
  env.ANTHROPIC_API_KEY = 'unauthenticated'
  env.HOME = probeHome
  env.SMINOS_HOME = path.join(probeHome, 'sminos')
  env.CLAUDE_CODE_PLUGIN_DIR_WATCH = '1'
  env.CLAUDE_CODE_ENABLE_FUNCTION_HOOKS = '1'

  const dtsPath = path.join(probePlugin, '.claude-plugin', 'types', 'claude-code-tools', 'index.d.ts')
  let liveTools = null
  let dtsText = null

  for (let attempt = 1; attempt <= 3; attempt++) {
    const logPath = path.join(tmpDir, `probe-${attempt}.log`)
    spawnSync(
      'claude',
      ['-p', '--no-session-persistence', '--debug-file', logPath, '--plugin-dir', probePlugin, 'probe registry'],
      { cwd: probeCwd, env, stdio: 'ignore', timeout: 60_000 },
    )
    if (existsSync(logPath) && !liveTools) {
      const log = readFileSync(logPath, 'utf8')
      for (const line of log.split('\n')) {
        const idx = line.indexOf('CLAUDE_LIVE_TOOLS=')
        if (idx >= 0) {
          liveTools = JSON.parse(line.slice(idx + 'CLAUDE_LIVE_TOOLS='.length).trim())
          break
        }
      }
    }
    if (existsSync(dtsPath)) {
      dtsText = readFileSync(dtsPath, 'utf8')
    }
    if (liveTools && dtsText) break
  }

  assert.ok(Array.isArray(liveTools) && liveTools.length > 0, 'Failed to capture live $.tool.list() from installed claude CLI')
  assert.ok(dtsText, 'Failed to lay claude-code-tools/index.d.ts from installed claude CLI')
  return { liveTools, builtinSchemas: parseBuiltinToolInputs(dtsText) }
}

/**
 * Evaluates the real `antigravity` bridge (`buildHarnessCatalog`, `mapMcpCallToClaudeTool`, and
 * exported tool sets) inside `claude plugin test` against the probed live Claude tool registry.
 */
function evaluateAntigravityBridge(tmpDir, liveTools, builtinToolNames) {
  const stagedPlugin = path.join(tmpDir, 'staged-antigravity')
  mkdirSync(path.join(stagedPlugin, 'tests', 'mods'), { recursive: true })
  cpSync(path.join(PLUGIN_ROOT, '.claude-plugin', 'plugin.json'), path.join(stagedPlugin, '.claude-plugin', 'plugin.json'))
  cpSync(path.join(PLUGIN_ROOT, 'hooks'), path.join(stagedPlugin, 'hooks'), { recursive: true })

  writeFileSync(
    path.join(stagedPlugin, 'tests', 'mods', 'parity-eval.test.ts'),
    `
import { test, expect } from 'claude-code/testing'
import {
  ANTIGRAVITY_OWN_TOOLS,
  HOST_TOOL_MAP,
  INTENTIONALLY_OMITTED_TOOL_PARAMS,
  INTENTIONALLY_REQUIRED_TOOL_PARAMS,
  INTENTIONALLY_UNBRIDGED_CLAUDE_TOOLS,
  SUBAGENT_EXCLUDED_TOOLS,
  buildHarnessCatalog,
  mapMcpCallToClaudeTool,
} from '../../hooks/mods/main-session'
import { NEON_DISALLOWED_TOOLS } from '../../hooks/mods/register'

const liveTools = ${JSON.stringify(liveTools)}
const builtinToolNames = ${JSON.stringify(builtinToolNames)}

test('dump bridge catalog for parity check', () => {
  const liveCatalog = buildHarnessCatalog(liveTools, false)
  const liveRoundTrip: Record<string, string | null> = {}
  for (const t of liveCatalog.tools) {
    const mapped = mapMcpCallToClaudeTool({ callId: 'p1', name: t.name, arguments: {} }, liveCatalog)
    liveRoundTrip[t.name] = 'toolName' in mapped ? mapped.toolName : null
  }

  // Build full catalog across every built-in tool name so schema parity covers interactive/MCP-only
  // bridged tools (AskUserQuestion dialog, EnterPlanMode, ExitPlanMode, ListMcpResourcesTool, etc.) too.
  const allBuiltinInfos = builtinToolNames.map((name: string) => ({
    name,
    description: name === 'AskUserQuestion' ? 'Ask structured multiple-choice dialog question' : name,
    mcp: false,
  }))
  const fullCatalog = buildHarnessCatalog(allBuiltinInfos, false)
  const fullRoundTrip: Record<string, string | null> = {}
  for (const t of fullCatalog.tools) {
    const mapped = mapMcpCallToClaudeTool({ callId: 'p2', name: t.name, arguments: {} }, fullCatalog)
    fullRoundTrip[t.name] = 'toolName' in mapped ? mapped.toolName : null
  }

  // Subagent catalog with all disallowed/excluded tools offered
  const subagentProbeTools = [
    ...liveTools,
    { name: 'AskUserQuestion', description: 'Ask dialog', mcp: false },
    { name: 'EnterPlanMode', description: 'Enter plan', mcp: false },
    { name: 'ExitPlanMode', description: 'Exit plan', mcp: false },
    { name: 'mcp__to-human__message', description: 'Send report', mcp: true },
    { name: 'mcp__sminos__AskUserQuestion', description: 'Question sheet', mcp: true },
    { name: 'mcp__doperpowers__AskUserQuestion', description: 'Ask', mcp: true },
    { name: 'mcp__doperpowers__compact', description: 'Compact', mcp: true },
  ]
  const subagentCatalog = buildHarnessCatalog(subagentProbeTools, true)

  console.log(
    'BRIDGE_DUMP=' +
      JSON.stringify({
        hostToolMap: HOST_TOOL_MAP,
        antigravityOwnTools: [...ANTIGRAVITY_OWN_TOOLS],
        intentionallyUnbridged: INTENTIONALLY_UNBRIDGED_CLAUDE_TOOLS,
        intentionallyOmittedParams: INTENTIONALLY_OMITTED_TOOL_PARAMS,
        intentionallyRequiredParams: INTENTIONALLY_REQUIRED_TOOL_PARAMS,
        subagentExcludedTools: [...SUBAGENT_EXCLUDED_TOOLS],
        subagentDisallowedTools: [...NEON_DISALLOWED_TOOLS],
        liveCatalogTools: liveCatalog.tools,
        liveRoundTrip,
        fullCatalogTools: fullCatalog.tools,
        fullRoundTrip,
        subagentCatalogNames: subagentCatalog.tools.map(t => t.name),
        subagentHasToHuman: subagentCatalog.hasToHumanMessage,
        subagentAskToolName: subagentCatalog.askToolName,
      }),
  )
  expect(liveCatalog.tools.length).toBeGreaterThan(0)
})
`,
  )

  const res = spawnSync('claude', ['plugin', 'test', stagedPlugin], {
    encoding: 'utf8',
    timeout: 60_000,
  })
  assert.equal(
    res.status,
    0,
    `claude plugin test failed while evaluating antigravity bridge:\n${res.stdout}\n${res.stderr}`,
  )
  const combined = `${res.stdout ?? ''}\n${res.stderr ?? ''}`
  for (const line of combined.split('\n')) {
    const idx = line.indexOf('BRIDGE_DUMP=')
    if (idx >= 0) {
      return JSON.parse(line.slice(idx + 'BRIDGE_DUMP='.length).trim())
    }
  }
  assert.fail(`parity-eval.test.ts did not emit BRIDGE_DUMP:\n${combined}`)
}

/**
 * Pure comparator so both the live registry test and the synthetic-deviation self-test run the exact
 * same drift detector.
 */
function findRegistryDeviations({ liveTools, builtinSchemas, bridge }) {
  const deviations = []
  const ownSet = new Set(bridge.antigravityOwnTools)
  const unbridgedSet = new Set(Object.keys(bridge.intentionallyUnbridged))
  const liveBridgedClaudeNames = new Set(
    Object.values(bridge.liveRoundTrip).filter((v) => typeof v === 'string'),
  )

  // 1. Every live Claude CLI built-in tool must be accounted for (bridged, agy-owned, or explicitly unbridged)
  for (const t of liveTools) {
    if (t.mcp || t.name.startsWith('mcp__')) continue
    const isBridged = liveBridgedClaudeNames.has(t.name)
    const isOwn = ownSet.has(t.name)
    const isUnbridged = unbridgedSet.has(t.name)
    if (!isBridged && !isOwn && !isUnbridged) {
      deviations.push(
        `Unclassified live Claude CLI tool "${t.name}": bridge it via claude_harness, add to ANTIGRAVITY_OWN_TOOLS, or document in INTENTIONALLY_UNBRIDGED_CLAUDE_TOOLS.`,
      )
    }
    if ((isBridged ? 1 : 0) + (isOwn ? 1 : 0) + (isUnbridged ? 1 : 0) > 1) {
      deviations.push(
        `Tool "${t.name}" appears in multiple classification buckets (bridged=${isBridged}, own=${isOwn}, unbridged=${isUnbridged}).`,
      )
    }
  }

  // 2. Every bridged tool in HOST_TOOL_MAP (+ AskUserQuestion) must exist in Claude Code's BuiltinToolInputs
  const expectedBridgedClaudeNames = new Set([...Object.values(bridge.hostToolMap), 'AskUserQuestion'])
  for (const claudeName of expectedBridgedClaudeNames) {
    if (!(claudeName in builtinSchemas)) {
      deviations.push(
        `Stale bridged tool "${claudeName}": present in antigravity bridge but missing from installed Claude Code BuiltinToolInputs.`,
      )
    }
  }

  // 3. Input-schema parameter parity for every bridged tool
  /** @type {Map<string, { name: string, inputSchema: { properties?: Record<string, unknown>, required?: string[] } }>} */
  const bridgeToolByClaudeName = new Map()
  for (const def of bridge.fullCatalogTools) {
    const claudeName = bridge.fullRoundTrip[def.name]
    if (claudeName) bridgeToolByClaudeName.set(claudeName, def)
  }

  for (const claudeName of expectedBridgedClaudeNames) {
    const claudeSchema = builtinSchemas[claudeName]
    if (!claudeSchema) continue
    const bridgeDef = bridgeToolByClaudeName.get(claudeName)
    if (!bridgeDef) {
      deviations.push(`Bridged tool "${claudeName}" was not emitted by buildHarnessCatalog().`)
      continue
    }
    const bridgeProps = new Set(Object.keys(bridgeDef.inputSchema?.properties ?? {}))
    const bridgeRequired = new Set(bridgeDef.inputSchema?.required ?? [])
    const claudeAll = new Set(claudeSchema.all)
    const claudeRequired = new Set(claudeSchema.required)
    const deprecated = new Set(claudeSchema.deprecatedOrUnavailable)
    const omitted = new Set(bridge.intentionallyOmittedParams[claudeName] ?? [])
    const intentionalRequired = new Set(bridge.intentionallyRequiredParams?.[claudeName] ?? [])

    for (const reqField of claudeSchema.required) {
      if (!bridgeProps.has(reqField)) {
        deviations.push(`Missing required param "${claudeName}.${reqField}" in ${bridgeDef.name} inputSchema.`)
      } else if (!bridgeRequired.has(reqField)) {
        deviations.push(`Param "${claudeName}.${reqField}" is required in Claude Code but optional in ${bridgeDef.name}.`)
      }
    }
    for (const bridgeReqField of bridgeRequired) {
      if (!claudeRequired.has(bridgeReqField) && !intentionalRequired.has(bridgeReqField)) {
        deviations.push(
          `Param "${claudeName}.${bridgeReqField}" is optional in Claude Code but required in ${bridgeDef.name} (relax it or document in INTENTIONALLY_REQUIRED_TOOL_PARAMS).`,
        )
      }
    }
    for (const optField of claudeSchema.optional) {
      if (!bridgeProps.has(optField) && !omitted.has(optField) && !deprecated.has(optField)) {
        deviations.push(
          `Missing optional param "${claudeName}.${optField}" in ${bridgeDef.name} inputSchema (bridge it or document in INTENTIONALLY_OMITTED_TOOL_PARAMS).`,
        )
      }
    }
    for (const bridgeField of bridgeProps) {
      if (!claudeAll.has(bridgeField)) {
        deviations.push(
          `Unknown/stale param "${claudeName}.${bridgeField}" in ${bridgeDef.name} inputSchema (not in Claude Code BuiltinToolInputs).`,
        )
      }
    }
    for (const omittedField of omitted) {
      if (!claudeAll.has(omittedField)) {
        deviations.push(
          `Stale INTENTIONALLY_OMITTED_TOOL_PARAMS entry "${claudeName}.${omittedField}" (no longer in Claude Code BuiltinToolInputs).`,
        )
      }
    }
    for (const reqOverride of intentionalRequired) {
      if (!claudeAll.has(reqOverride) || claudeRequired.has(reqOverride)) {
        deviations.push(
          `Stale INTENTIONALLY_REQUIRED_TOOL_PARAMS entry "${claudeName}.${reqOverride}".`,
        )
      }
    }
  }

  // 4. Subagent exclusion lockstep between register.tsx and main-session.tsx
  const subExcluded = new Set(bridge.subagentExcludedTools)
  for (const disallowed of bridge.subagentDisallowedTools) {
    if (!subExcluded.has(disallowed)) {
      deviations.push(
        `NEON_DISALLOWED_TOOLS entry "${disallowed}" in register.tsx is missing from SUBAGENT_EXCLUDED_TOOLS in main-session.tsx.`,
      )
    }
  }
  if (bridge.subagentHasToHuman) {
    deviations.push('Subagent catalog unexpectedly enabled hasToHumanMessage.')
  }
  if (bridge.subagentAskToolName !== null) {
    deviations.push(`Subagent catalog unexpectedly enabled askToolName=${bridge.subagentAskToolName}.`)
  }
  for (const forbidden of ['claude_message', 'claude_ask_user', 'claude_enter_plan_mode', 'claude_exit_plan_mode', 'claude_cron_create', 'claude_schedule_wakeup', 'claude_push_notification']) {
    if (bridge.subagentCatalogNames.includes(forbidden)) {
      deviations.push(`Subagent catalog unexpectedly exposed session-only tool "${forbidden}".`)
    }
  }

  return deviations
}

test('agy claude_harness bridge matches installed Claude Code native tool registry and parameter schemas', () => {
  const tmpDir = mkdtempSync(path.join(os.tmpdir(), 'agy-tool-parity-'))
  try {
    const { liveTools, builtinSchemas } = probeInstalledClaudeRegistry(tmpDir)
    const bridge = evaluateAntigravityBridge(tmpDir, liveTools, Object.keys(builtinSchemas))

    // Live parity check against the installed Claude Code binary
    const deviations = findRegistryDeviations({ liveTools, builtinSchemas, bridge })
    assert.deepEqual(
      deviations,
      [],
      `Tool registry drift detected between Claude Code native tools and antigravity claude_harness bridge:\n- ${deviations.join('\n- ')}`,
    )

    // Verify managed agy agent boundary: no run_command, keeps agy's own file/web/steps tools
    const driverSrc = readFileSync(DRIVER_PATH, 'utf8')
    const agentBlock = driverSrc.match(/function customAgentContent[\s\S]*?\n\}/)
    assert.ok(agentBlock, 'Could not locate customAgentContent in agy-main-driver.mjs')
    assert.equal(agentBlock[0].includes('- run_command'), false, 'Managed agy agent must never expose run_command')
    for (const requiredAgyTool of ['read_file', 'write_file', 'edit_file', 'search_web', 'update_steps']) {
      assert.ok(
        agentBlock[0].includes(`- ${requiredAgyTool}`),
        `Managed agy agent must keep built-in tool "${requiredAgyTool}"`,
      )
    }

    // Negative self-checks: prove the detector actually catches real registry deviations
    const addedToolDrift = findRegistryDeviations({
      liveTools: [...liveTools, { name: 'HypotheticalNewClaudeTool', mcp: false, description: 'New tool' }],
      builtinSchemas,
      bridge,
    })
    assert.ok(
      addedToolDrift.some((d) => d.includes('HypotheticalNewClaudeTool')),
      'Parity check must flag a newly added unclassified Claude CLI tool',
    )

    const addedParamSchemas = {
      ...builtinSchemas,
      Bash: {
        ...builtinSchemas.Bash,
        optional: [...builtinSchemas.Bash.optional, 'hypothetical_new_flag'],
        all: [...builtinSchemas.Bash.all, 'hypothetical_new_flag'],
      },
    }
    const addedParamDrift = findRegistryDeviations({
      liveTools,
      builtinSchemas: addedParamSchemas,
      bridge,
    })
    assert.ok(
      addedParamDrift.some((d) => d.includes('Bash.hypothetical_new_flag')),
      'Parity check must flag a newly added parameter on a bridged Claude tool',
    )

    const removedToolSchemas = { ...builtinSchemas }
    delete removedToolSchemas.ScheduleWakeup
    const removedToolDrift = findRegistryDeviations({
      liveTools,
      builtinSchemas: removedToolSchemas,
      bridge,
    })
    assert.ok(
      removedToolDrift.some((d) => d.includes('Stale bridged tool "ScheduleWakeup"')),
      'Parity check must flag a bridged tool removed or renamed in Claude Code',
    )

    const tightenedBridge = {
      ...bridge,
      fullCatalogTools: bridge.fullCatalogTools.map((t) =>
        t.name === 'claude_bash'
          ? { ...t, inputSchema: { ...t.inputSchema, required: [...(t.inputSchema.required ?? []), 'timeout'] } }
          : t,
      ),
    }
    const reverseRequiredDrift = findRegistryDeviations({
      liveTools,
      builtinSchemas,
      bridge: tightenedBridge,
    })
    assert.ok(
      reverseRequiredDrift.some((d) => d.includes('Bash.timeout') && d.includes('optional in Claude Code')),
      'Parity check must flag an optional Claude parameter marked required in the bridge',
    )
  } finally {
    rmSync(tmpDir, { recursive: true, force: true })
  }
})
