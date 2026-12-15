// Exercise the four packaged views offline. Set FAN_STILLS to a new directory for documentation shots.
import assert from 'node:assert/strict'
import { existsSync, mkdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const base = new URL('../../examples/installed-preview/', import.meta.url)
const stills = process.env.FAN_STILLS
if (stills) mkdirSync(stills)
const browser = await chromium.launch({ channel: 'chrome', headless: true,
  args: ['--enable-unsafe-swiftshader', '--use-angle=swiftshader', '--disable-background-networking'] })
try {
  const page = await browser.newPage({ viewport: {width:1360, height:872}, offline:true, reducedMotion:'reduce' })
  page.setDefaultTimeout(12000)
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  const text = selector => page.locator(selector).innerText()
  const capture = (selector, file) => stills && page.locator(selector).screenshot({path:join(stills, file)})
  const checkMovies = async () => {
    for (const [id, file] of [
      ['header #cadMovie','../../media/jetfoil-cad-to-mesh.mp4'],
      ['aside #fanMovie','installed.mp4'],
      ['aside #collarMovie','../../media/airfoil-collar.mp4'],
    ]) {
      const link = await page.locator(id).evaluate(a => a.href)
      assert.equal(link, new URL(file, base).href)
      assert(existsSync(fileURLToPath(link)), 'Missing video ' + link)
    }
  }
  const ready = async key => {
    await page.waitForSelector('#'+key+'[aria-current="page"]')
    await page.waitForSelector('#loading', {state:'hidden'})
    assert.equal(await page.inputValue('#angle'), '0')
    assert.equal(await page.getAttribute('#play', 'aria-label'), 'Play')
  }

  await page.goto(new URL('interactive.html#axial', base).href)
  for (const key of ['baseline', 'projected']) {
    const projected = key === 'projected'
    const root = projected ? new URL('projected/', base) : base
    await ready(key)
    assert.equal(page.url(), new URL('interactive.html#axial', root).href)
    assert.equal(await text('#blocks'), '270')
    assert.equal(await text('#cells'), '503,280')
    assert.match(await text('#componentNote'), projected ? /-56\.1.*-27\.5/ : /-23°/)
    assert.match(await text('#hint'), projected ? /8\.64°/ : /2\.58°/)
    assert.match(await text('#explain'), projected ? /0\.64°.*4\.69 mm/ : /5\.04 mm/)
    await checkMovies()
    const [download] = await Promise.all([page.waitForEvent('download'), page.click('#download')])
    assert(readFileSync(await download.path()).equals(readFileSync(new URL('replay.py', root))))
    await capture('#stage', projected ? 'axial.png' : 'baseline-axial.png')
    await page.click('[data-view=profile]')
    assert.match(await text('#explain'), /1\.85 inlet diameters/)
    await page.click('#tipSection')
    if (!projected) await capture('#tipDialog', 'tip-section.png')
    await page.locator('#tipLayer').press('End')
    assert.equal(await text('#tipIndex'), 'k = 11 / 11')
    assert.match(await text('#tipNote'), /2\.020 mm/)
    await page.click('#wallCheck summary')
    assert.equal(await page.inputValue('#wallMode'), 'sizing')
    const sizing = await text('#wallRows')
    assert.match(sizing, /Outer ring.*0\.904/)
    assert.doesNotMatch(sizing, /Rotor tip/)
    await page.selectOption('#wallMode', 'preview')
    assert.match(await text('#wallModel'), /Five-frame/)
    assert.notEqual(await text('#wallRows'), sizing)
    await page.fill('#wallNu', '0')
    assert.match(await text('#wallTarget'), /positive/)
    await page.click('[data-tip=stator]')
    assert.match(await text('#wallRows'), /OGV/)
    await page.click('#tipClose')
    await page.click(projected ? '#baseline' : '#projected')
  }
  await ready('baseline')
  // Crossing either axis of the comparison must preserve the other setting.
  await page.click('[data-view=profile]')
  await capture('#stage', 'flat-profile.png')
  await page.click('#rounded')
  for (const key of ['baseline', 'projected']) {
    await ready('rounded')
    await ready(key)
    const folder = key==='baseline' ? 'streamlined/' : 'projected/streamlined/'
    const root = new URL(folder, base)
    assert.equal(page.url().split('#')[0], new URL('interactive.html', root).href)
    assert.equal(await text('#cells'), '535,920')
    if (key==='baseline') assert.equal(new URL(page.url()).hash, '#profile')
    else await page.click('[data-view=profile]')
    assert.match(await text('#explain'), /prescribed.*rounded end.*1\.85 inlet diameters/)
    await checkMovies()
    const [download] = await Promise.all([page.waitForEvent('download'), page.click('#download')])
    assert(readFileSync(await download.path()).equals(readFileSync(new URL('replay.py', root))))
    if (key==='baseline') await capture('#stage', 'rounded-profile.png')
    await page.click('#tipSection')
    await page.click('#wallCheck summary')
    assert.equal(await page.inputValue('#wallMode'), 'sizing')
    assert.match(await text('#wallRows'), /Outer ring.*0\.904/)
    await page.click('#tipClose')
    await page.click(key==='baseline' ? '#projected' : '#flat')
  }
  await ready('flat')
  await ready('projected')
  assert.match(await text('#explain'), /flat exit/)
  await page.click('#baseline')
  await ready('baseline')
  await page.setViewportSize({width:390,height:844})
  await page.click('#projected')
  await ready('projected')
  await page.click('#rounded')
  await ready('rounded')
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  await page.click('#tipSection')
  await page.click('#wallCheck summary')
  assert(await page.locator('#tipDialog').evaluate(d => d.scrollWidth <= d.clientWidth))
  assert.deepEqual(errors, [])
  console.log('PASS  Four offline fan views, script downloads, tip sections, sizing and mobile layout')
} finally {
  await browser.close()
}
