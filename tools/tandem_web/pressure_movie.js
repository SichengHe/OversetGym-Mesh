// Dewang Sahay, JetFoil 04F / XV1, 15 Nov 2026, 02_animations.
// After npm ci --prefix tools/tandem_web, with Chrome and FFmpeg on PATH:
// node tools/tandem_web/pressure_movie.js INPUT_GIF_DIRECTORY OUTPUT_DIRECTORY [--stills]
// Video time is for presentation. Labels use simulated travel and time.
import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync, existsSync, mkdirSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { spawn } from 'node:child_process'
import { pipeline } from 'node:stream/promises'
import { chromium } from 'playwright-core'

if (!process.argv[3]) throw Error('Pass the source GIF directory and the output directory.')
const input = resolve(process.argv[2]), output = resolve(process.argv[3])
const stills = process.argv.includes('--stills')
const mp4 = join(output, 'jetfoil-pressure.mp4'), jpg = join(output, 'jetfoil-pressure.jpg')
if (!stills && [mp4, jpg].some(existsSync)) throw Error('Use an empty output directory.')
mkdirSync(output, { recursive: true })

// Calibrated crops and ticks belong to these exact source legends.
const sources = [
  { name: 'rotor_revolution', count: 186, from: 0, to: 186,
    sha: '5a5a9c1d59dcc8f61a0459c327226c78110a67c64551023ca2a98788bff76d57' },
  { name: 'rotor_in_duct', count: 120, from: 0, to: 60,
    sha: '295f72208e2cba18bd710a3b3da6561a540dde74b0169c7cf031bfbe67b23aea' },
  { name: 'blade_pressure', count: 120, from: 60, to: 120,
    sha: '4f5efd2e03dc3b756dc5772f84570683d1d59d29a0dd74443c2242c8ecef0435' },
  { name: 'wall_pressure_movie', count: 72, from: 0, to: 72,
    sha: 'dd551257859b065deab183ccb4a33eb6602e0997befbf18a3d6bb4d04e401f18' }
]
for (const { name, sha } of sources) {
  const raw = readFileSync(join(input, name + '.gif'))
  if (createHash('sha256').update(raw).digest('hex') !== sha) throw Error('Unexpected input ' + name)
}

function compose() {
  const canvas = document.createElement('canvas')
  canvas.width = 1280
  canvas.height = 720
  const g = canvas.getContext('2d', { alpha: false, willReadFrequently: true })
  const navy = '#112e45', teal = '#006f73', mid = '#445f70', pale = '#d4dfe4'
  const left = 60
  const text = (value, x, y, size, weight = 500, color = navy, align = 'left', spacing = 0) => {
    g.font = weight + ' ' + size + 'px system-ui, sans-serif'
    g.letterSpacing = spacing + 'px'
    g.textAlign = align
    g.fillStyle = color
    g.fillText(value, x, y)
  }
  const rect = (x, y, w, h, color) => {
    g.fillStyle = color
    g.fillRect(x, y, w, h)
  }

  // Use an actual strip of each source colour bar. The last plot has a
  // different (signed logarithmic) legend. Its ticks are not equidistant.
  function legend(i, src, width) {
    const wall = i === 3, top = 388
    text(wall ? 'Pressure fluctuation' : 'Wall pressure', left, top - 19, 22, 620)
    text(wall ? 'Pa   /   log scale' : 'p − p∞   /   kPa', left + width, top - 19, 20, 500, mid, 'right')
    const [low, high, pixels] = [
      [472, 104, [442, 390, 339, 288, 237, 186, 134]],
      [473, 103, [442, 391, 339, 288, 237, 185, 134]],
      [481, 105, [453, 400, 346, 293, 240, 186, 133]],
      [210, 490, [222, 264, 305, 350, 395, 436, 478]]
    ][i]
    const labels = wall ? ['−1000','−100','−10','0','10','100','1000'] : ['−15','−10','−5','0','5','10','15']
    if (wall) g.drawImage(src, 210, 383, 280, 10, left, top, width, 19)
    else {
      // Rotate clockwise so the negative end stays on the left.
      g.save()
      g.translate(left + width, top)
      g.rotate(Math.PI / 2)
      g.drawImage(src, 622, high, 10, low-high, 0, 0, 19, width)
      g.restore()
    }
    pixels.forEach((val, j) => {
      const x = left + (val - low) / (high - low) * width
      rect(x - .65, top + 19, 1.3, 7, mid)
      text(labels[j], x, top + 48, wall ? 17 : 18, 500, mid, 'center')
    })
  }

  let decoder
  window.loadScene = async (name, count) => {
    decoder?.close()
    const data = await (await fetch(name + '.gif')).arrayBuffer()
    decoder = new ImageDecoder({ data, type: 'image/gif' })
    await decoder.tracks.ready
    await decoder.completed
    if (decoder.tracks.selectedTrack.frameCount !== count) throw Error('Frame count mismatch')
  }
  window.drawFrame = async (i, n, asPng) => {
    const { image: source } = await decoder.decode({ frameIndex: n })
    g.drawImage(source, 0, 0)
    const bg = g.getImageData(0, 0, 1, 1).data.slice(0, 3)
    rect(0, 0, 1280, 720, 'rgb(' + bg.join(',') + ')')
    g.imageSmoothingQuality = 'high'
    const wall = i === 3, axial = i === 0
    const width = wall ? 398 : 440
    if (wall) g.drawImage(source, 0, 0, 700, 352, 471, 149, 802, 403)
    else {
      // Register the two oblique views on the fixed stator tips at the cut.
      if (i === 2) g.drawImage(source, 0, 0, 588, 588, 582, 18, 638, 638)
      else g.drawImage(source, 0, 0, 578, 578, 581, 18, 684, 684)
    }
    text('XD² Lab', left, 68, 26, 750, navy, 'left', -.5)
    rect(174, 46, 1.5, 25, '#97aebc')
    text('OversetGym', 194, 68, 25, 600, teal, 'left', -.6)
    const scene = axial ? 1 : wall ? 3 : 2
    text('JETFOIL 04F     /     0' + scene, left, 161, 18, 700, teal, 'left', 2.1)
    text(['Rotor pressure', 'Inside the duct', 'Inside the duct', 'Wall fluctuations'][i],
      left-2, 221, wall ? 46 : 53, 730, navy, 'left', -1.5)
    const lines = [
      ['Inlet view at 10,478 rpm. Three blades', 'marked in magenta track the rotation.'],
      ['The cutaway reveals 45 rotor blades', 'and 28 stationary vanes.'],
      ['The duct is hidden to show the blades', 'passing the stationary vanes.'],
      ['Wall pressure minus its 96-step', 'moving average. The rotor is grey.']
    ][i]
    lines.forEach((s,k) => text(s, left, 268+k*30, wall ? 22 : 23, 430, mid, 'left', -.25))
    legend(i, source, width)
    source.close()

    const progress = axial ? n/185 : wall ? n/71 : n/119
    const value = axial ? (122 + 2*n) + '°' : wall ? (n * 2 * 0.5 / (10478 * 6) * 1000).toFixed(2) + ' ms'
      : (240 + 0.5*(n+1)).toFixed(1) + '°'
    const label = axial ? (n < 60 ? 'Rotor travel   /   Spin-up' : 'Rotor travel   /   Recording') : wall ? 'Elapsed time' : 'Rotor travel'
    text(value, left, 536, 41, 650, navy, 'left', -1)
    text(label, left + width, 534, 21, 520, mid, 'right')
    const x = left + progress * width
    rect(left, 558, width, 4, pale)
    rect(left, 558, x-left, 4, teal)
    g.beginPath()
    g.arc(x, 560, 7, 0, Math.PI*2)
    g.fillStyle = teal
    g.fill()
    text('ADflow   /   Dewang Sahay', left, 664, 20, 520, mid)
    return canvas.toDataURL(asPng ? 'image/png' : 'image/jpeg', .965).split(',')[1]
  }
}

const browser = await chromium.launch({ channel: 'chrome', headless: true,
  args: ['--disable-background-networking', '--disable-gpu'] })
try {
  const page = await browser.newPage()
  await page.route('**/*', route => {
    const url = new URL(route.request().url())
    if (url.origin !== 'https://movie.invalid') return route.abort()
    if (url.pathname === '/') return route.fulfill({ contentType: 'text/html', body: '<!doctype html>' })
    const src = sources.find(s => '/' + s.name + '.gif' === url.pathname)
    if (!src) return route.abort()
    return route.fulfill({ path: join(input, src.name + '.gif'), contentType: 'image/gif' })
  })
  await page.goto('https://movie.invalid/')
  await page.evaluate(compose)
  async function* frames() {
    for (const [i, scene] of sources.entries()) {
      const { name, count, from, to } = scene
      await page.evaluate(([s, n]) => window.loadScene(s, n), [name, count])
      for (let n = from; n < to; n++) {
        if (stills && ![from, to - 1].includes(n)) continue
        const raw = await page.evaluate(args => window.drawFrame(...args), [i, n, stills])
        const frame = Buffer.from(raw, 'base64')
        if (stills) writeFileSync(join(output, name + '-' + n + '.png'), frame)
        else {
          if (i === 0 && n === 0) writeFileSync(jpg, frame)
          yield frame
          if (i === 3) yield frame
        }
      }
      console.log(name, from, to-1)
    }
  }
  if (stills) {
    for await (const unused of frames()) void unused
  } else {
    const ff = spawn('ffmpeg', [
      '-n', '-loglevel', 'error', '-threads', '2', '-filter_threads', '1',
      '-f', 'image2pipe', '-framerate', '24', '-vcodec', 'mjpeg', '-i', 'pipe:0',
      '-vf', 'scale=out_color_matrix=bt709:out_range=tv', '-colorspace', 'bt709',
      '-color_primaries', 'bt709', '-color_trc', 'bt709', '-pix_fmt', 'yuv420p',
      '-c:v', 'libx264', '-threads', '3', '-crf', '18', '-maxrate', '3000k',
      '-bufsize', '4000k', '-movflags', '+faststart', '-an',
      '-metadata', 'title=JetFoil 04F | Wall pressure in a crosswind',
      '-metadata', 'artist=XD² Lab | Dewang Sahay | OversetGym', mp4
    ], { stdio: ['pipe', 'ignore', 'inherit'] })
    const done = new Promise((accept, reject) => {
      ff.on('error', reject)
      ff.on('close', status => status === 0 ? accept() : reject(Error('FFmpeg exited ' + status)))
    })
    await Promise.all([pipeline(frames(), ff.stdin), done])
  }
} finally {
  await browser.close()
}
