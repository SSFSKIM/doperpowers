import type { On } from 'claude-code'

import { registerAddress } from './address'
import { registerAsk, registerAskBand } from './ask'
import { registerBackticks } from './backticks'
import { registerBridge } from './bridge'
import { registerList } from './list'
import { registerName } from './name'
import { registerSend } from './send'
import { registerSheet, registerSheetBand } from './sheet'
import { registerTaskAttribution, registerTaskBand, registerTasks } from './tasks'
import { registerThread } from './thread'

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
  // The bridge's hooks are the module's outermost after it, so it reports what
  // the session showed and recorded, after the ask and the address had their say.
  registerBridge(on)
  // Inside the bridge, so the bridge reports a refused call as the session saw it.
  registerBackticks(on)
  // The sheet's line above the prompt, outside today's (which yields under the sheet).
  registerSheetBand(on)
  // The tasks' line, beneath the sheet's.
  registerTaskBand(on)
  registerAskBand(on)
  // Before the ask, so the sheet's hooks are the outer ones of each event: the
  // sheet handles what is its own and passes the rest on (sheet.tsx, I11).
  registerSheet(on)
  registerTasks(on)
  registerAsk(on)
  registerAddress(on)
  registerName(on)
  // SendMessage's `@` addresses (send.tsx): inside the bridge, which reports the call as the model made it.
  registerSend(on)
  // Threads through Agent and TaskStop on a thread (thread.tsx): inside the bridge, as SendMessage's route is.
  registerThread(on)
  // The listing tool in ListAgents' place (list.tsx).
  registerList(on)
}
