// Record the actual offline inspector at fixed simulation times, independent of GPU speed.
import { chromium } from 'playwright-core'
import { spawn } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { pipeline } from 'node:stream/promises'
import { once } from 'node:events'

const root = new URL('../../', import.meta.url)
const src = new URL('blender_views/Tandem-3D.html', root)
const media = new URL('media/', root)
mkdirSync(media, {recursive: true})
const dest = fileURLToPath(new URL('tandem.mp4', media))
const fps = 20
const browser = await chromium.launch({
  ...(process.env.CHROME ? {executablePath: process.env.CHROME} : {channel: 'chrome'}),
  headless: true, args: ['--enable-unsafe-swiftshader']
})
try {
  const page = await browser.newPage({viewport: {width: 1280, height: 800}})
  page.on('pageerror', e => console.error(e))
  await page.goto(src.href)
  await page.waitForSelector('#loading', {state: 'hidden', timeout: 15000})
  await page.addStyleTag({content: `
    aside, nav, .tools, footer, #hint, #caption { display: none !important }
    header { display:grid; grid-template-columns:1fr auto 1fr; padding: 16px 30px; font-size: 21px; font-weight: 550 }
    header b { font-size: 26px }
    header output { font: 19px ui-monospace, monospace; color: #006e75 }
    .legend { font-size: 18px; gap: 24px; border-radius: 4px; padding: 4px 7px }
    .legend span:before { width: 16px; height: 4px }
  `})
  await page.evaluate(() => {
    document.querySelector('header').insertAdjacentHTML('beforeend',
      '<span id="viewLabel"></span><output id="readout"></output>')
    document.querySelector('#phase').step = 'any'
  })
  async function snap(ms) {
    await page.evaluate(async ms => {
      const get = id => document.getElementById(id)
      if (ms != null) {
        get('phase').value = ms
        get('phase').dispatchEvent(new Event('input'))
        get('readout').textContent = get('time').value + '  ·  ' + get('turnNow').value + '  ·  ' + get('blanked').value + ' blanked nodes'
      }
      await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))
    }, ms)
    return page.screenshot({type: 'jpeg', quality: 97})
  }
  async function* capture() {
    for (const [id, title, note] of [
      ['groundFrame', 'Ground frame', ''],
      ['boxFrame', 'Moving domain frame', ''],
      ['cylinder', 'Ground cylinder', '100,800 cells'],
      ['section', 'Axial section', '4 mm at side wall']
    ]) {
      console.log(title)
      await page.evaluate(([id, title, note]) => {
        document.getElementById(id).click()
        document.getElementById('viewLabel').textContent = title
        document.getElementById('readout').textContent = note
      }, [id, title, note])
      if (note) {
        const still = await snap(null)
        for (let i = 0; i < 2 * fps; i++) yield still
      } else {
        const count = 6 * fps
        for (let i = 0; i < count; i++) yield await snap(150 * i / (count - 1))
      }
    }
  }
  const encoder = spawn('ffmpeg', [
    '-hide_banner', '-loglevel', 'error', '-y', '-threads', '2', '-filter_threads', '1',
    '-f', 'image2pipe', '-framerate', String(fps), '-vcodec', 'mjpeg', '-i', 'pipe:0',
    '-c:v', 'libx264', '-threads', '2', '-pix_fmt', 'yuv420p', '-crf', '15',
    '-movflags', '+faststart', dest
  ], {stdio: ['pipe', 'ignore', 'inherit']})
  const [[code]] = await Promise.all([once(encoder, 'close'), pipeline(capture(), encoder.stdin)])
  if (code !== 0) throw Error('FFmpeg failed with exit code ' + code)
} finally {
  await browser.close()
}
