// Record the shipped offline viewer. Render each pose from the embedded 04F grid.
// npm run film:04f -- /path/to/new/folder [--stills]
import { chromium } from 'playwright-core'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { resolve, join } from 'node:path'
import { existsSync, mkdirSync, writeFileSync } from 'node:fs'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { pipeline } from 'node:stream/promises'

const app = fileURLToPath(new URL('../../examples/installed/interactive.html',import.meta.url))
const folder = resolve(process.argv[2] || 'film04f')
const stills = process.argv.includes('--stills')
const fps = 24, duration = 16, w = 1440, h = 900
const output = join(folder, 'jetfoil-04f.mp4')
mkdirSync(folder,{recursive:true})
if (existsSync(output) && !stills) throw Error('Select a fresh output folder')
const ease = x => (x = Math.max(0,Math.min(1,x)), x*x*(3-2*x))
const scenes = [
  // seconds, preset, angle about y, camera drag vector
  [0, 'oblique',  0, [ 58, 17]],
  [4, 'axial', -24, [0, 0]],
  [6.5, 'profile', -39, [0, 0]],
  [9, 'section', -54, [0, 0]],
  [12, 'full', -58, [101, 16]],
  [14.5, 'oblique', -72, [0, 0]],
  [16, 'oblique', -80]
]
const browser = await chromium.launch({channel:'chrome',headless:true,
  args:['--disable-background-networking','--enable-unsafe-swiftshader','--use-angle=swiftshader']})
try {
  const page = await browser.newPage({offline:true,viewport:{width:w,height:h},deviceScaleFactor:1})
  const errors = []
  page.on('pageerror',e=>errors.push(e.message))
  await page.goto(pathToFileURL(app).href)
  await page.waitForSelector('#load[hidden]',{state:'attached',timeout:15000})
  // Keep controls and credits legible at README width. No scene geometry is changed.
  await page.addStyleTag({content:[
    'header{padding:14px 23px} main{grid-template-columns:minmax(0,1fr) 280px}',
    'h1{font-size:22px}nav button{font-size:16px;padding:8px 16px}',
    '#caption{font-size:20px} #legend{font-size:15px} #status{top:17px}',
    '#detail{display:none} #source{padding:10px 0;font-size:12px;line-height:1.4}',
    'section{padding:12px 0} h2{margin-bottom:8px} #counts{font-size:21px}',
    'label{min-height:24px} #angle{margin:10px 0 0} aside{overflow:hidden}',
    'footer{font-size:14px} #status{max-width:300px}',
    '#pointer{position:fixed;width:24px;height:29px;pointer-events:none;z-index:10;filter:drop-shadow(0 2px 2px #12334840)}',
    '#pulse{position:fixed;pointer-events:none;border:3px solid #139d9e;border-radius:50%;z-index:9}'
  ].join('\n')})
  const anchors = await page.evaluate(()=>{
    if(!document.getElementById('counts').textContent.includes('19,633,626'))throw Error('Missing 04F data')
    const ptr = document.createElement('div')
    ptr.id = 'pointer'
    ptr.innerHTML = '<svg viewBox="0 0 24 29"><path d="M2 2 L21 16 H13 L18 25 L13.5 27 L9 18 L3 24 Z" fill="#122e40" stroke="white" stroke-linejoin="round" stroke-width="2"/></svg>'
    const pulse = document.createElement('div')
    pulse.id='pulse'
    document.body.append(ptr,pulse)
    const buttons = [...document.querySelectorAll('nav button')]
    const anchor = id=>{
      const r = document.getElementById(id).getBoundingClientRect()
      return [r.left+r.width*.57,r.top+r.height*.72]
    }
    return Object.fromEntries(buttons.map(b=>[b.id,anchor(b.id)]))
  })
  let current = -1, dragging = false, zoomSteps = 0
  async function frame(t) {
    const i=scenes.findLastIndex(([time])=>time<=t)
    const [start,preset,angle,delta]=scenes[i], [end,next,stop]=scenes[i+1]
    const pct=(t-start)/(end-start)
    const active=anchors[preset], target=anchors[next]
    if(current!==i){
      if(dragging)await page.mouse.up()
      dragging=false
      await page.locator('#'+preset).click()
      await page.waitForSelector('#'+preset+'[aria-pressed=true]')
      current=i
    }
    const origin=[696,415]
    if(preset==='axial'){
      // Zoom on the rotating inlet with the viewer's own wheel handler.
      const goal=Math.round(54*ease((pct-.05)/.78))
      if(goal>zoomSteps){
        await page.mouse.move(580,484)
        await page.mouse.wheel(0,-18*(goal-zoomSteps))
        zoomSteps=goal
      }
    }
    const moving=delta.some(Boolean)
    const drag=ease((pct-.10)/.63)
    const p=origin.map((v,k)=>v+delta[k]*drag)
    if(moving && pct>=.1 && pct<.86){
      if(!dragging){await page.mouse.move(...origin);await page.mouse.down();dragging=true}
      await page.mouse.move(...p)
    }else if(dragging){await page.mouse.up();dragging=false}
    // The pointer traces the real drag, then moves to the next preset.
    const fadeIn=ease((t-start-.12)/.28)
    const reveal=ease((t-end+.52)/.41)
    const xy=moving?active.map((v,k)=>v+(p[k]-v)*fadeIn):active
    const pos=xy.map((v,k)=>v+(target[k]-v)*reveal)
    const visible=moving ? 1 : Math.max(1-fadeIn,reveal)
    const radius=3+24*ease((t-start)/.45)
    await page.evaluate(({a,pos,active,visible,radius,time})=>{
      const $=id=>document.getElementById(id)
      // Use the viewer's angle input and its own section selection and rotation code.
      const slider=$('angle')
      slider.value=String(a)
      slider.dispatchEvent(new Event('input'))
      Object.assign($('pointer').style,{left:pos[0]-2+'px',top:pos[1]-2+'px',opacity:visible})
      Object.assign($('pulse').style,{width:radius*2+'px',height:radius*2+'px',
        left:active[0]-radius+'px',top:active[1]-radius+'px',opacity:Math.max(0,1-time/.45)})
      return new Promise(requestAnimationFrame)
    },{a:angle+(stop-angle)*pct,pos,active,visible: i===0 ? ease(t/.36)*visible :
          i===5 ? 1-fadeIn : visible,radius,time:i===0?1:t-start})
    if(errors.length)throw Error(errors.join('\n'))
    return page.screenshot({type:'jpeg',quality:96})
  }
  if(stills){
    for(const t of [0,2,3.55,4.18,5,7,9.5,11.8,12.2,13.7,15.25])
      writeFileSync(join(folder,'pose-'+t+'.jpg'),await frame(t))
  }else{
    const ff = spawn('ffmpeg',['-hide_banner','-loglevel','error','-n','-threads','2','-filter_threads','1',
      '-f','image2pipe','-framerate',String(fps),'-vcodec','mjpeg','-i','pipe:0',
      '-vf','scale=out_color_matrix=bt709:out_range=tv','-colorspace','bt709','-color_primaries','bt709',
      '-color_trc','bt709','-c:v','libx264','-pix_fmt','yuv420p','-crf','16','-maxrate','4200k','-bufsize','5000k',
      '-threads','3','-movflags','+faststart','-metadata','title=JetFoil 04F | Interactive mesh tour | OversetGym Mesh',output],
      {stdio:['pipe','ignore','inherit']})
    async function* frames(){
      for(let n=0;n<fps*duration;n++){
        if(n%fps===0)console.log(n/fps,'/',duration)
        yield await frame(n/fps)
      }
    }
    const [[code]]=await Promise.all([once(ff,'close'),pipeline(frames(),ff.stdin)])
    if(code!==0)throw Error('H.264 encoding failed')
    console.log(output)
  }
}finally{await browser.close()}
