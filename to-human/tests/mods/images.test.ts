import type { EngineInterface } from 'claude-code'
import { describe, expect, test, tier } from 'claude-code/testing'

import { BYTES_MAX, MAX_COLUMNS, blockImages, decodedLength, fitCells, forgetImages, fromBase64, imageLinks, nameOf, pngSize } from '../../hooks/mods/images'
import { codeRegions, fileLinks, insideCode } from '../../hooks/mods/to-human'

const links = (block: string) => imageLinks(block, insideCode(codeRegions(block)))
const NO_CODE = () => false

declare const setTimeout: (callback: (value?: unknown) => void, ms: number) => unknown

tier('user')

const tick = (ms = 1) => new Promise((resolve) => setTimeout(resolve, ms))

const BASE64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
function toBase64(bytes: Uint8Array): string {
  let out = ''
  for (let i = 0; i < bytes.length; i += 3) {
    const [a = 0, b = 0, c = 0] = [bytes[i], bytes[i + 1], bytes[i + 2]]
    const n = (a << 16) | (b << 8) | c
    out += BASE64[(n >> 18) & 63]! + BASE64[(n >> 12) & 63]! + (i + 1 < bytes.length ? BASE64[(n >> 6) & 63]! : '=') + (i + 2 < bytes.length ? BASE64[n & 63]! : '=')
  }
  return out
}

/** A PNG's first 24 bytes (signature, IHDR length, type, width, height), then `extra` bytes of body. */
function png(width: number, height: number, extra = 8): Uint8Array {
  const bytes = new Uint8Array(24 + extra)
  bytes.set([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52])
  const view = new DataView(bytes.buffer)
  view.setUint32(16, width)
  view.setUint32(20, height)
  return bytes
}

type Rig = { $: EngineInterface; invalidated: () => number; runs: string[][]; flush: () => Promise<void>; mtimes: Map<string, number> }

/** A `$` over an in-memory disk: `files` by path, the environment, and whether `sips` works (it writes a 100×50 PNG). */
function rig(files: Map<string, Uint8Array>, env: Record<string, string> = {}, sips = true, cell?: { width: number; height: number }, envFails = 0): Rig {
  let failures = envFails
  let invalidations = 0
  const runs: string[][] = []
  const mtimes = new Map<string, number>()
  const timers: (() => void)[] = []
  const missing = (path: string) => Object.assign(new Error(`stat ${path} failed: ENOENT`), {})
  const $ = {
    fs: {
      stat: async (path: string) => {
        const file = files.get(path)
        if (file === undefined) throw missing(path)
        return { kind: 'file', size: file.length, mtimeMs: mtimes.get(path) ?? 1, isLink: false, version: 1 }
      },
      read: async (path: string, options: { as: 'bytes'; length?: number }) => {
        const file = files.get(path)
        if (file === undefined) throw missing(path)
        return { base64: toBase64(file.subarray(0, options.length ?? file.length)) }
      },
      exists: async (path: string) => files.has(path),
      list: async () => [],
      remove: async () => {},
    },
    env: {
      get: async (name: string) => {
        if (failures > 0) {
          failures--
          throw new Error('env.get refused')
        }
        return env[name]
      },
    },
    process: {
      run: async (argv: string[]) => {
        runs.push(argv)
        if (!sips) return { exitCode: 127, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false }
        files.set(argv[6] as string, png(100, 50))
        return { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false }
      },
    },
    state: { get: async () => ({ value: cell, version: 1 }) },
    clock: { after: (_: number, run: () => void) => (timers.push(run), { cancel: () => {} }), now: async () => 0 },
    ui: { resolve: () => ({ Box: 'Box', Image: 'Image' }), invalidate: () => void invalidations++, log: () => {} },
  } as unknown as EngineInterface
  const flush = async () => {
    while (timers.length > 0) timers.shift()!()
    await tick(5)
  }
  return { $, invalidated: () => invalidations, runs, flush, mtimes }
}

/** Draws a block until what it draws is known (the row's stat, then the picture's probe), and returns the last drawing. */
async function settled(r: Rig, e: never, block: string, budget = BYTES_MAX) {
  for (let i = 0; i < 2; i++) {
    blockImages(r.$, e, block, NO_CODE, { bytes: BYTES_MAX })
    await r.flush()
  }
  return blockImages(r.$, e, block, NO_CODE, { bytes: budget })
}

/** The `Image` elements of a drawing, by their props. */
function imagesIn(node: unknown): Record<string, unknown>[] {
  if (typeof node !== 'object' || node === null) return []
  const element = node as { type?: unknown; props?: Record<string, unknown> }
  const own = element.type === 'Image' && element.props !== undefined ? [element.props] : []
  return [...own, ...Object.values(node).flatMap(imagesIn)]
}

const terminal = { surface: 'terminal', component: 'AssistantText', requestId: 'r', props: {}, viewport: { columns: 120, rows: 40 } } as never

describe('which links draw a picture', () => {
  test('both link forms, absolute paths and file URLs, any case of extension; code, web links and other files are left alone', () => {
    const block = [
      'See ![shot](/tmp/a.png) and [the chart](/tmp/b.JPG#L3), [notes](/tmp/c.md), [web](https://x.dev/d.png),',
      '[encoded](file:///tmp/My%20Shot.webp), `[raw](/tmp/e.png)` and [](/tmp/f.heic), again [dup](/tmp/a.png).',
    ].join('\n')
    expect(links(block)).toEqual([
      { path: '/tmp/a.png', alt: 'shot' },
      { path: '/tmp/b.JPG', alt: 'the chart' },
      { path: '/tmp/My Shot.webp', alt: 'encoded' },
      { path: '/tmp/f.heic', alt: 'f.heic' },
    ])
    expect(links('```\n[x](/tmp/a.png)\n```')).toEqual([])
    // An empty fence closed before the link leaves it a link.
    expect(links('~~~md\n~~~\n[x](/tmp/a.png)').map((link) => link.path)).toEqual(['/tmp/a.png'])
  })

  test("an image's `!` is dropped from the file link the terminal draws", () => {
    const { text, targets } = fileLinks('Here: ![shot](/tmp/a.png).')
    expect(targets).toEqual(['file:///tmp/a.png'])
    expect(text.includes('!')).toBe(false)
  })
})

describe('sizing', () => {
  test('keeps the aspect under the cell, capped by width and by rows', () => {
    expect(fitCells({ width: 1600, height: 800 }, { width: 8, height: 16 }, 60)).toEqual({ columns: 60, rows: 15 })
    // A tall picture is held to the row cap, its columns narrowed to keep the aspect.
    expect(fitCells({ width: 400, height: 1600 }, { width: 8, height: 16 }, 60)).toEqual({ columns: 10, rows: 20 })
    // A small picture is not blown up past its own size in cells.
    expect(fitCells({ width: 80, height: 32 }, { width: 8, height: 16 }, 60)).toEqual({ columns: 10, rows: 2 })
    // No cell known: a 1:2 cell.
    expect(fitCells({ width: 1600, height: 800 }, undefined, 40)).toEqual({ columns: 40, rows: 10 })
  })

  test('reads a PNG header and refuses anything else', () => {
    expect(pngSize(png(1280, 720))).toEqual({ width: 1280, height: 720 })
    expect(pngSize(new Uint8Array(24))).toBeUndefined()
    expect(pngSize(fromBase64(toBase64(png(3, 2))))).toEqual({ width: 3, height: 2 })
    expect(decodedLength(toBase64(new Uint8Array(10)))).toBe(10)
    expect(nameOf('a')).not.toBe(nameOf('b'))
  })
})

describe('drawing', () => {
  test('a PNG draws by its path on a local terminal once known, sized by the cell, without sips', async () => {
    forgetImages()
    const r = rig(new Map([['/tmp/a.png', png(1600, 800)]]), {}, true, { width: 10, height: 20 })
    expect(blockImages(r.$, terminal, '![shot](/tmp/a.png)', NO_CODE, { bytes: BYTES_MAX })).toEqual([])
    const drawn = imagesIn(await settled(r, terminal, '![shot](/tmp/a.png)'))
    expect(r.invalidated()).toBe(2)
    expect(drawn).toEqual([{ source: { file: '/tmp/a.png', format: 'png', generation: expect.any(Number) }, columns: MAX_COLUMNS, rows: 15, alt: 'shot' }])
    expect(r.runs).toEqual([])
  })

  test('a file written again under its path shows anew in a later message; an earlier row keeps what it drew', async () => {
    forgetImages()
    const files = new Map([['/tmp/shot.png', png(200, 100)]])
    const r = rig(files, { TMUX: 'x' })
    const first = { ...(terminal as object), requestId: 'm1' } as never
    const second = { ...(terminal as object), requestId: 'm2' } as never
    const [before] = imagesIn(await settled(r, first, '[s](/tmp/shot.png)'))
    files.set('/tmp/shot.png', png(300, 100))
    r.mtimes.set('/tmp/shot.png', 2)
    const [after] = imagesIn(await settled(r, second, '[s](/tmp/shot.png)'))
    expect(after?.source).toEqual({ png: toBase64(png(300, 100)) })
    expect(after?.source).not.toEqual(before?.source)
    // The earlier message redraws from what it holds, with no read.
    expect(imagesIn(blockImages(r.$, first, '[s](/tmp/shot.png)', NO_CODE, { bytes: BYTES_MAX }))[0]?.source).toEqual(before?.source)
  })

  test('on a local terminal the generation tells a file written again from the first', async () => {
    forgetImages()
    const files = new Map([['/tmp/shot.png', png(200, 100)]])
    const r = rig(files)
    const [before] = imagesIn(await settled(r, { ...(terminal as object), requestId: 'm1' } as never, '[s](/tmp/shot.png)'))
    r.mtimes.set('/tmp/shot.png', 2)
    const [after] = imagesIn(await settled(r, { ...(terminal as object), requestId: 'm2' } as never, '[s](/tmp/shot.png)'))
    expect((after?.source as { file: string }).file).toBe('/tmp/shot.png')
    expect((after?.source as { generation: number }).generation).not.toBe((before?.source as { generation: number }).generation)
  })

  test('inside tmux a PNG goes as bytes; a JPEG is converted once by sips', async () => {
    forgetImages()
    const files = new Map([['/tmp/a.png', png(200, 100)], ['/tmp/b.jpg', new Uint8Array([0xff, 0xd8, 0xff, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])]])
    const r = rig(files, { TMUX: '/tmp/tmux-1/default,1,0', HOME: '/home/u' })
    const drawn = imagesIn(await settled(r, terminal, '[a](/tmp/a.png) [b](/tmp/b.jpg)'))
    expect(drawn.map((image) => Object.keys(image.source as object))).toEqual([['png'], ['png']])
    expect(r.runs.length).toBe(1)
    expect(r.runs[0]![5]).toBe('/tmp/b.jpg')
    expect((r.runs[0]![4] as string).startsWith('/home/u/.claude/to-human/images')).toBe(true)
  })

  test('the bytes budget of a drawing drops pictures past it', async () => {
    forgetImages()
    const r = rig(new Map([['/tmp/a.png', png(200, 100, 1000)], ['/tmp/b.png', png(200, 100, 1000)]]), { TMUX: 'x' })
    expect(imagesIn(await settled(r, terminal, '[a](/tmp/a.png) [b](/tmp/b.png)', 1500)).map((image) => image.alt)).toEqual(['a'])
  })

  test('a missing file, or a picture sips cannot convert, draws nothing and is not asked again', async () => {
    forgetImages()
    const r = rig(new Map([['/tmp/b.webp', new Uint8Array(30)]]), {}, false)
    const block = '[gone](/tmp/gone.png) [b](/tmp/b.webp)'
    expect(imagesIn(await settled(r, terminal, block))).toEqual([])
    await r.flush()
    expect(imagesIn(blockImages(r.$, terminal, block, NO_CODE, { bytes: BYTES_MAX }))).toEqual([])
    await r.flush()
    expect(r.runs.length).toBe(1)
  })

  test('iTerm2, which reads no path, gets bytes', async () => {
    forgetImages()
    const r = rig(new Map([['/tmp/a.png', png(200, 100)]]), { TERM_PROGRAM: 'iTerm.app' })
    expect(imagesIn(await settled(r, terminal, '[a](/tmp/a.png)')).map((image) => Object.keys(image.source as object))).toEqual([['png']])
  })

  test('the desktop gets a PNG over 4096 pixels a side downscaled, however small its file', async () => {
    forgetImages()
    const r = rig(new Map([['/tmp/wide.png', png(5120, 1440)]]), { HOME: '/home/u' })
    const desktop = { ...(terminal as object), surface: 'desktop' } as never
    const [image] = imagesIn(await settled(r, desktop, '[w](/tmp/wide.png)'))
    expect(r.runs.length).toBe(1)
    expect(image?.source).toEqual({ png: toBase64(png(100, 50)) })
  })

  test('a failed read of the environment is asked again on the next draw', async () => {
    forgetImages()
    const r = rig(new Map([['/tmp/a.png', png(200, 100)]]), {}, true, undefined, 3)
    expect(imagesIn(await settled(r, terminal, '[a](/tmp/a.png)'))).toEqual([])
    await r.flush()
    expect(imagesIn(await settled(r, terminal, '[a](/tmp/a.png)')).map((image) => (image.source as { file: string }).file)).toEqual(['/tmp/a.png'])
  })

  test('VS Code and the mobile apps draw nothing extra', () => {
    forgetImages()
    const r = rig(new Map([['/tmp/a.png', png(10, 10)]]))
    expect(blockImages(r.$, { ...(terminal as object), surface: 'vscode' } as never, '[a](/tmp/a.png)', NO_CODE, { bytes: BYTES_MAX })).toEqual([])
  })
})
