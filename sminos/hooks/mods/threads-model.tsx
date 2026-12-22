/**
 * The threads view's parts that take no `$` (threads.tsx holds the hooks): the
 * reading of `sminos list --spawned --json` (sminos_spawned.py), the state word
 * the person reads, and the band's line.
 */

/** The state words the view shows; `retired` is counted, never drawn as a row. */
export type Shown = 'busy' | 'idle' | 'waiting' | 'stopped' | 'unreachable' | 'retired'

export type Exchange = { dir: 'in' | 'out'; ts: string; text: string }

export type Thread = {
  alias: string
  /** The address the spawn gave (shown); '' for none. */
  address: string
  /** What the actions name: `@<session in full>`, which no alias taken since can shadow; '' where nothing reaches it. */
  target: string
  session: string
  machine: string
  local: boolean
  state: Shown
  charge: string
  exchange: Exchange | null
  transcript: string | null
}

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)
const str = (v: unknown) => (typeof v === 'string' ? v : '')

/**
 * sminos's state word as the person reads it: a seat no live session holds (`vacant`) is stopped; `gone` (its
 * process or conversation not on its machine) and a thread no view here holds yet (null) are unreachable.
 */
export function shownState(state: unknown): Shown {
  switch (state) {
    case 'busy':
    case 'idle':
    case 'waiting':
    case 'stopped':
    case 'retired':
      return state
    case 'vacant':
      return 'stopped'
    default:
      return 'unreachable'
  }
}

/** The command's answer for `session`, or undefined for anything that is not one. */
export function threadsOf(stdout: string, session: string): Thread[] | undefined {
  let v: unknown
  try {
    v = JSON.parse(stdout)
  } catch {
    return undefined
  }
  if (!isRecord(v) || v.v !== 1 || v.session !== session || !Array.isArray(v.threads)) return undefined
  const out: Thread[] = []
  for (const t of v.threads) {
    if (!isRecord(t) || typeof t.session !== 'string' || typeof t.alias !== 'string') return undefined
    const ex = isRecord(t.exchange) && (t.exchange.dir === 'in' || t.exchange.dir === 'out')
      ? { dir: t.exchange.dir, ts: str(t.exchange.ts), text: str(t.exchange.text) } as Exchange
      : null
    out.push({
      alias: oneLine(t.alias),
      address: str(t.address),
      target: /^@[0-9a-f-]{36}$/.test(str(t.target)) ? str(t.target) : '',
      session: t.session,
      machine: oneLine(str(t.machine)),
      local: t.local === true,
      state: shownState(t.state),
      charge: oneLine(str(t.charge)),
      exchange: ex,
      transcript: typeof t.transcript === 'string' && t.transcript ? t.transcript : null,
    })
  }
  return out
}

/** Text from a record, on one line: controls out, any run of space one space. */
export function oneLine(text: string): string {
  return text
    .replace(/[\t\n\r\f\v]+/g, ' ')
    .replace(/[\u0000-\u001f\u007f-\u009f]/g, '')
    .replace(/ {2,}/g, ' ')
    .trim()
}

/** A thread's name as drawn: its machine before it when that is not this one. */
export function nameOf(t: Thread): string {
  return t.local || t.machine === '' ? t.alias : `${t.machine}/${t.alias}`
}

/** Whether any thread is not retired: the band shows, and the view keeps reading. */
export const isLive = (threads: readonly Thread[] | undefined) => (threads ?? []).some((t) => t.state !== 'retired')

const NAMED_MAX = 4

/**
 * The band's line: each busy, waiting or idle thread by name, then how many are stopped and unreachable;
 * `threads: reviewer busy · mini/builder idle · 1 stopped`. Undefined with no thread that is not retired.
 */
export function bandLine(threads: readonly Thread[] | undefined): string | undefined {
  if (!isLive(threads)) return undefined
  const order: Shown[] = ['waiting', 'busy', 'idle']
  const named = (threads ?? []).filter((t) => order.includes(t.state)).sort((a, b) => order.indexOf(a.state) - order.indexOf(b.state))
  const parts = named.slice(0, NAMED_MAX).map((t) => `${nameOf(t)} ${t.state}`)
  if (named.length > NAMED_MAX) parts.push(`${named.length - NAMED_MAX} more running`)
  for (const s of ['stopped', 'unreachable'] as const) {
    const n = (threads ?? []).filter((t) => t.state === s).length
    if (n > 0) parts.push(`${n} ${s}`)
  }
  return `threads: ${parts.join(' · ')}`
}

/** A short age: `40s`, `5m`, `3h`, `2d`. */
export function age(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000))
  for (const [unit, size] of [['d', 86400], ['h', 3600], ['m', 60]] as const) {
    if (s >= size) return `${Math.floor(s / size)}${unit}`
  }
  return `${s}s`
}

/** The last exchange as one line: `← 5m ago: <text>` (from the thread) or `→ 5m ago: <text>` (to it); undefined for none. */
export function exchangeLine(ex: Exchange | null, now: number): string | undefined {
  if (ex === null) return undefined
  const at = Date.parse(ex.ts)
  const when = Number.isNaN(at) ? '' : ` ${age(now - at)} ago`
  const text = oneLine(ex.text)
  return `${ex.dir === 'in' ? '←' : '→'}${when}: ${text}`
}
