import type { On } from 'claude-code'

import { registerAddress } from './address'
import { registerAsk, registerAskBand } from './ask'
import { registerBackticks } from './backticks'
import { registerBridge } from './bridge'
import { registerMove, registerMoveCalls } from './move'
import { registerName } from './name'
import { registerSheet, registerSheetBand } from './sheet'
import { registerTaskAttribution, registerTaskBand, registerTasks } from './tasks'
import { registerThreads, registerThreadsBand } from './threads'
import { registerTools } from './tools'

/**
 * The plugin's one hooks module: each mod registers its own hooks. The engine
 * loads this only where function hooks are enabled; the shell hooks beside
 * it run everywhere.
 *
 * Across plugins the order is the owner's settings': `prependPlugins` names
 * to-human, sminos and doperpowers in that order, which seats this module
 * outside doperpowers' and outside every user-tier plugin's — devcloud's
 * secrets guard and cua's among them (hooks/mods/README.md, the bridge).
 */
export function register(on: On) {
  // First: a subagent's task names it (tasks.tsx), so every hook after it, the
  // bridge's included, and the person approving the call see the command as it
  // will run.
  registerTaskAttribution(on)
  // The session's move (move.tsx): what comes for the session is held before anything of this module sees it.
  registerMove(on)
  // The bridge's hooks are the module's outermost after it, so it reports what
  // the session showed and recorded, after the ask and the address had their say.
  registerBridge(on)
  // Inside the bridge, so the bridge reports a refused call as the session saw it; outside all else, so that a call the
  // move ends is answered over whatever holds it beneath.
  registerMoveCalls(on)
  // Inside the bridge too, for the same reason.
  registerBackticks(on)
  // Six dedicated sminos mod tools (SpawnThread, MessageAgent, AgentRegistry, ListEnv, SearchThreads, StopThread).
  registerTools(on)
  // The sheet's line above the prompt, outside today's (which yields under the sheet).
  registerSheetBand(on)
  // The tasks' line, beneath the sheet's.
  registerTaskBand(on)
  // The spawned threads' line, beneath the tasks'.
  registerThreadsBand(on)
  registerAskBand(on)
  // Before the ask, so the sheet's hooks are the outer ones of each event: the
  // sheet handles what is its own and passes the rest on (sheet.tsx, I11).
  registerSheet(on)
  registerTasks(on)
  registerThreads(on)
  registerAsk(on)
  registerAddress(on)
  registerName(on)
}
