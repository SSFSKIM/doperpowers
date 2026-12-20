import type { Elements, EngineInterface, ImageSource, RenderElement, RenderInput, PluginRenderInput } from 'claude-code'

/**
 * Pictures under a message: a block that links a local image file
 * (`[name](/abs/shot.png)` or `![alt](/abs/shot.png)`) shows the picture
 * under it, fitted to its aspect, on the surfaces that draw an `Image`.
 *
 * A draw never waits on I/O (the engine's 10 s draw budget, CLAUDE.md): the
 * first draw of a path starts `probe`, which learns the picture's size and
 * source in the background and redraws; until then, and for a path that
 * cannot be shown, the block draws as it did, its link a link.
 *
 * - The terminal, local and outside tmux, reads a PNG by its path itself
 *   (`{ file, format: 'png' }`): no pixel crosses `$`.
 * - Inside tmux (which passes bytes only), over ssh (the terminal is on
 *   another machine and cannot read the path), and on the desktop (which draws
 *   bytes only), the picture goes as `{ png }` bytes, at most `BYTES_MAX`
 *   decoded per drawing, the engine's bound for one tree's Images together.
 * - A picture that is not a PNG, or too large to send as bytes, is converted
 *   once by macOS's `sips` into the configuration directory's
 *   `to-human/images/`, named by its path, size and time; where `sips` is
 *   missing (Linux), only a PNG small enough is shown.
 */

/** The extensions a link must end in to be drawn: what `sips` reads. */
const IMAGE_EXT = /\.(?:png|jpe?g|gif|webp|heic|heif|tiff?|bmp)$/i
/** At most this many pictures under one block. */
const PER_BLOCK = 6
/** The widest a picture draws, in cells; a narrower terminal narrows it. */
export const MAX_COLUMNS = 60
/** The tallest a picture draws, in rows. */
export const MAX_ROWS = 20
/** Decoded PNG bytes one drawing may carry, the engine's bound for one tree's Images. */
export const BYTES_MAX = 2 * 1024 * 1024
/** Decoded PNG bytes kept across drawings, for the rows on screen. */
const RETAINED_MAX = 32 * 1024 * 1024
/** The longest side a PNG sent as bytes may have: a desktop draws its `alt` past it. */
const BYTES_PIXELS_MAX = 4096
/** The longest side a converted picture keeps, in pixels: as a file the terminal reads, and as bytes. */
const FILE_SIDE = 1600
const BYTES_SIDE = 1024
/** How long a cached conversion is kept after it was last made. */
const CACHE_DAYS = 30
/** A pixel cell's size where the terminal tells none (tmux, the desktop): a usual 1:2 cell. */
const CELL = { width: 8, height: 16 } as const
/** How often a probe cut short (a redraw, a reload) is tried again before the path is given up. */
const TRIES = 3

/** A link to an absolute path or a `file:///` URL, with or without the `!` of an image. */
const LINK = /(?<!\\)(!?)\[([^[\]\n]*)\]\(((?:\/|file:\/\/\/)(?:[^()\s]|\([^()\s]*\))*)\)/g

export type ImageLink = { path: string; alt: string }

/** The local image files a block links, in order, each once; none where `inCode` says a link is code (the view's `insideCode`). */
export function imageLinks(block: string, inCode: (offset: number) => boolean): ImageLink[] {
  const seen = new Set<string>()
  const links: ImageLink[] = []
  for (const match of block.matchAll(LINK)) {
    if (inCode(match.index) || inCode(match.index + match[0].length - 1)) continue
    const path = pathOf(match[3] as string)
    if (path === undefined || !IMAGE_EXT.test(path) || seen.has(path)) continue
    seen.add(path)
    const name = (match[2] as string).trim()
    links.push({ path, alt: name === '' ? (path.slice(path.lastIndexOf('/') + 1) || path) : name })
    if (links.length === PER_BLOCK) break
  }
  return links
}

/** The file a link's target names: a `file://` URL decoded, a line anchor or query dropped. */
function pathOf(target: string): string | undefined {
  const bare = target.replace(/[?#].*$/, '')
  if (!bare.startsWith('file://')) return bare
  try {
    return decodeURIComponent(bare.slice('file://'.length))
  } catch {
    return undefined
  }
}

export type Size = { width: number; height: number }

/**
 * The cells a picture of `pixels` takes: its aspect kept under the cell's
 * own (`cell`, `CELL` where unknown), no wider than `maxColumns` or its own
 * width in cells, no taller than `maxRows`.
 */
export function fitCells(pixels: Size, cell: Size | undefined, maxColumns: number, maxRows = MAX_ROWS): { columns: number; rows: number } {
  const { width: cw, height: ch } = cell !== undefined && cell.width > 0 && cell.height > 0 ? cell : CELL
  const clamp = (n: number, most: number) => Math.max(1, Math.min(most, 255, Math.round(n)))
  let columns = clamp(Math.min(maxColumns, Math.ceil(pixels.width / cw)), maxColumns)
  let rows = (columns * cw * pixels.height) / (pixels.width * ch)
  if (rows > maxRows) {
    rows = maxRows
    columns = clamp((maxRows * ch * pixels.width) / (pixels.height * cw), maxColumns)
  }
  return { columns, rows: clamp(rows, maxRows) }
}

const PNG_SIGNATURE = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]

/** A PNG's width and height from its first 24 bytes (signature, IHDR); undefined for anything else. */
export function pngSize(head: Uint8Array): Size | undefined {
  if (head.length < 24 || PNG_SIGNATURE.some((byte, i) => head[i] !== byte)) return undefined
  if (String.fromCharCode(...head.subarray(12, 16)) !== 'IHDR') return undefined
  const word = (at: number) => (((head[at] as number) << 24) | ((head[at + 1] as number) << 16) | ((head[at + 2] as number) << 8) | (head[at + 3] as number)) >>> 0
  const size = { width: word(16), height: word(20) }
  return size.width > 0 && size.height > 0 ? size : undefined
}

const BASE64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'

/** Base64 to bytes, for a header's few bytes. */
export function fromBase64(text: string): Uint8Array {
  const clean = text.replace(/[^A-Za-z0-9+/]/g, '')
  const out = new Uint8Array(Math.floor((clean.length * 3) / 4))
  let bits = 0
  let value = 0
  let at = 0
  for (const char of clean) {
    value = (value << 6) | BASE64.indexOf(char)
    bits += 6
    if (bits >= 8) {
      bits -= 8
      out[at++] = (value >> bits) & 0xff
    }
  }
  return out.subarray(0, at)
}

/** Decoded bytes of base64 text, without decoding it. */
export const decodedLength = (base64: string) => Math.floor((base64.replace(/=+$/, '').length * 3) / 4)

/** A short stable name for a text (two FNV-1a words), for a cached conversion. */
export function nameOf(text: string): string {
  let a = 0x811c9dc5
  let b = 0x01000193 ^ 0x5bd1e995
  for (let i = 0; i < text.length; i++) {
    const code = text.charCodeAt(i)
    a = Math.imul(a ^ code, 0x01000193)
    b = Math.imul(b ^ code, 0x01000193 + 2)
  }
  return `${(a >>> 0).toString(16).padStart(8, '0')}${(b >>> 0).toString(16).padStart(8, '0')}`
}

/** Where a picture can go: by path to the terminal, as bytes, or nowhere (the surface draws the `alt` alone). */
export type Way = 'file' | 'bytes'

type Entry =
  | { state: 'pending'; tries: number }
  | { state: 'retry'; tries: number }
  | { state: 'none' }
  | { state: 'ready'; source: ImageSource; pixels: Size; bytes: number }

/**
 * What each version of a path is known to show, per way, keyed by
 * `version`'s key: a file written again under the same name is a new entry.
 */
const known = new Map<string, Entry>()
/**
 * The version of a path each row drew, by row (`requestId`), way and path:
 * learned by a stat the first time the row draws the path, so a message drawn
 * after the file changed shows the new picture, and a redraw does no I/O. A
 * row whose picture goes by path (the terminal reads the file itself) shows
 * the file as it is now once the terminal reads it again; one whose picture
 * went as bytes keeps the version it first showed while those are held.
 */
const rowVersions = new Map<string, string | 'pending'>()
/** At most this many rows' versions are kept, the oldest let go (stat again when next drawn). */
const ROWS_MAX = 4096
/** The terminal's cell in pixels, once asked; undefined where it said none. */
let cell: Promise<Size | undefined> | undefined
/** Whether this process draws to a terminal that takes bytes alone (tmux, ssh, iTerm2), once known. */
let isBytesOnly: Promise<boolean> | undefined
/** The cache's pruning in this module's life, which every lookup waits on so none takes a file it removes. */
let pruned: Promise<void> | undefined
/** Decoded PNG bytes the entries hold together, at most `RETAINED_MAX`. */
let retained = 0

/** Forgets what is known, for a test. */
export function forgetImages() {
  known.clear()
  rowVersions.clear()
  cell = undefined
  isBytesOnly = undefined
  pruned = undefined
  retained = 0
}

/**
 * Keeps an entry, the oldest held bytes let go (asked again when next drawn)
 * while the bytes kept pass `RETAINED_MAX`.
 */
function keep(key: string, entry: Entry) {
  const old = known.get(key)
  if (old?.state === 'ready') retained -= old.bytes
  known.delete(key)
  known.set(key, entry)
  if (entry.state !== 'ready' || entry.bytes === 0) return
  retained += entry.bytes
  for (const [other, held] of known) {
    if (retained <= RETAINED_MAX) break
    if (other === key || held.state !== 'ready' || held.bytes === 0) continue
    known.delete(other)
    retained -= held.bytes
  }
}

/**
 * The pictures a block links, drawn under it where they are known; a path not
 * yet known starts its probe. The terminal and the desktop only: the other
 * surfaces draw the `alt` alone, which the link already says. `budget` is the
 * bytes left in this drawing, spent by each picture sent as bytes.
 */
export function blockImages<E extends RenderInput | PluginRenderInput>(
  $: EngineInterface,
  e: E,
  block: string,
  inCode: (offset: number) => boolean,
  budget: { bytes: number },
): RenderElement[] {
  if (e.surface !== 'terminal' && e.surface !== 'desktop') return []
  const links = imageLinks(block, inCode)
  if (links.length === 0) return []
  const { Box, Image } = $.ui.resolve(e) as unknown as Elements['terminal']
  const viewport = 'viewport' in e ? e.viewport : undefined
  const maxColumns = Math.max(8, Math.min(MAX_COLUMNS, (viewport?.columns ?? 80) - 6))
  const drawn: RenderElement[] = []
  for (const link of links) {
    const way = e.surface === 'terminal' ? 'terminal' : 'bytes'
    const row = `${e.requestId}\0${way}:${link.path}`
    const version = rowVersions.get(row)
    if (version === undefined) {
      rowVersions.set(row, 'pending')
      while (rowVersions.size > ROWS_MAX) rowVersions.delete(rowVersions.keys().next().value as string)
      $.clock.after(0, () => void learn($, row, link.path))
      continue
    }
    if (version === 'pending') continue
    const key = `${way}:${link.path}\0${version}`
    const entry = known.get(key)
    if (entry === undefined || entry.state === 'retry') {
      keep(key, { state: 'pending', tries: entry?.state === 'retry' ? entry.tries : 0 })
      $.clock.after(0, () => void probe($, key, link.path, way === 'terminal' ? undefined : 'bytes', version))
      continue
    }
    if (entry.state !== 'ready' || entry.bytes > budget.bytes) continue
    budget.bytes -= entry.bytes
    const { columns, rows } = fitCells(entry.pixels, 'file' in entry.source ? cellNow : undefined, maxColumns)
    drawn.push(
      <Box marginTop={1}>
        <Image source={entry.source} columns={columns} rows={rows} alt={link.alt} />
      </Box>,
    )
  }
  return drawn
}

/** The cell as last read, for a draw that cannot wait on it. */
let cellNow: Size | undefined

/** A file's version as a stat tells it: its size and time. */
const versionOf = (stat: { size: number; mtimeMs: number }) => `${stat.size}|${stat.mtimeMs}`

/**
 * Learns which version of a path a row draws, then redraws; a path that
 * cannot be read is a version of its own, which shows nothing.
 */
async function learn($: EngineInterface, row: string, path: string): Promise<void> {
  let version: string
  try {
    version = versionOf(await $.fs.stat(path))
  } catch (error) {
    if (!/ENOENT|ENOTDIR|EACCES|EPERM/.test(String(error))) {
      // Cut short (a redraw, a reload): asked again on the next draw.
      rowVersions.delete(row)
      return
    }
    version = 'gone'
  }
  if (rowVersions.get(row) === 'pending') rowVersions.set(row, version)
  $.ui.invalidate('ui.render')
}

/**
 * Learns what one version of a path shows, then redraws: its size, and its
 * source for the way it goes (`way`, or for the terminal whichever its place
 * allows). A path that cannot be shown, or no longer holds that version, is
 * remembered as none; a probe cut short is tried again on the next draw, up
 * to `TRIES` times.
 */
export async function probe($: EngineInterface, key: string, path: string, way: Way | undefined, version: string): Promise<void> {
  const pending = known.get(key)
  const tries = pending?.state === 'pending' ? pending.tries : 0
  let entry: Entry
  try {
    entry = version === 'gone' ? { state: 'none' } : await show($, path, way ?? ((await bytesOnly($)) ? 'bytes' : 'file'), version)
  } catch (error) {
    const isGone = /ENOENT|ENOTDIR|EACCES|EPERM/.test(String(error))
    entry = isGone || tries + 1 >= TRIES ? { state: 'none' } : { state: 'retry', tries: tries + 1 }
    $.ui.log(`to-human: the picture at ${path} could not be read (${String(error)})`, { to: 'debug' })
  }
  keep(key, entry)
  $.ui.invalidate('ui.render')
}

/**
 * Whether the terminal takes a picture as bytes alone: inside tmux and over
 * ssh, where it cannot read this machine's paths, and in iTerm2, which
 * reads none. Asked again after a read that failed.
 */
function bytesOnly($: EngineInterface): Promise<boolean> {
  isBytesOnly ??= Promise.all([$.env.get('TMUX'), $.env.get('SSH_CONNECTION'), $.env.get('TERM_PROGRAM')]).then(
    ([tmux, ssh, program]) => (tmux ?? '') !== '' || (ssh ?? '') !== '' || program === 'iTerm.app',
  )
  return isBytesOnly.catch((error: unknown) => {
    isBytesOnly = undefined
    throw error
  })
}

async function show($: EngineInterface, path: string, way: Way, version: string): Promise<Entry> {
  const stat = await $.fs.stat(path)
  if (stat.kind !== 'file' || stat.size === 0 || versionOf(stat) !== version) return { state: 'none' }
  let file = path
  let pixels = await headSize($, path)
  const isTooLarge = (size: Size) => stat.size > BYTES_MAX || Math.max(size.width, size.height) > BYTES_PIXELS_MAX
  if (pixels === undefined || (way === 'bytes' && isTooLarge(pixels))) {
    const converted = await convert($, path, `${path}|${stat.size}|${stat.mtimeMs}|${way}`, way === 'bytes' ? BYTES_SIDE : FILE_SIDE)
    if (converted === undefined) return { state: 'none' }
    file = converted
    pixels = await headSize($, file)
    if (pixels === undefined) return { state: 'none' }
  }
  if (way === 'file') {
    cellNow = await (cell ??= cellPixels($))
    // The generation tells the terminal a file written again under its name is a new picture.
    return { state: 'ready', source: { file, format: 'png', generation: parseInt(nameOf(version).slice(0, 8), 16) }, pixels, bytes: 0 }
  }
  const { base64 } = (await $.fs.read(file, { as: 'bytes' })) as { base64: string }
  const bytes = decodedLength(base64)
  return bytes > BYTES_MAX ? { state: 'none' } : { state: 'ready', source: { png: base64 }, pixels, bytes }
}

async function headSize($: EngineInterface, path: string): Promise<Size | undefined> {
  const { base64 } = (await $.fs.read(path, { as: 'bytes', length: 24 })) as { base64: string }
  return pngSize(fromBase64(base64))
}

async function cellPixels($: EngineInterface): Promise<Size | undefined> {
  try {
    const { value } = await $.state.get({ plugin: 'engine', key: 'cellPixels' })
    return value ?? undefined
  } catch {
    return undefined
  }
}

/** The PNG `sips` makes of a picture, at most `side` pixels a side, cached by `name`; undefined where it cannot. */
async function convert($: EngineInterface, path: string, name: string, side: number): Promise<string | undefined> {
  const [configured, home] = await Promise.all([$.env.get('CLAUDE_CONFIG_DIR'), $.env.get('HOME')])
  const dir = `${configured || `${home}/.claude`}/to-human/images`
  const out = `${dir}/${nameOf(name)}.png`
  await (pruned ??= prune($, dir))
  if (await $.fs.exists(out)) return out
  const script = 'mkdir -p "$1" && command -v sips >/dev/null && sips -s format png -Z "$4" "$2" --out "$3.part" >/dev/null 2>&1 && mv -f "$3.part" "$3"'
  try {
    const run = await $.process.run(['sh', '-c', script, 'sh', dir, path, out, String(side)], { timeoutMs: 20_000 })
    return run.exitCode === 0 ? out : undefined
  } catch {
    return undefined
  }
}

/** Removes the cached conversions not made again in `CACHE_DAYS`. */
async function prune($: EngineInterface, dir: string) {
  try {
    const now = await $.clock.now()
    for (const entry of await $.fs.list(dir)) {
      if (entry.kind === 'file' && now - entry.mtimeMs > CACHE_DAYS * 86_400_000) await $.fs.remove(`${dir}/${entry.name}`).catch(() => {})
    }
  } catch {
    // No cache yet.
  }
}
