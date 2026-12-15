// Record the actual 04F solution viewer using its controls, probes and camera.
// npm ci --prefix tools/tandem_web
// node tools/tandem_web/cp_movie.js SITE_DIRECTORY OUTPUT_DIRECTORY [--stills]
// SITE_DIRECTORY must contain jetfoil.html and its binary wall data. Uses Chrome and FFmpeg.
import { chromium } from 'playwright-core'
import { mkdirSync, existsSync, writeFileSync } from 'node:fs'
import { resolve, join } from 'node:path'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { pipeline } from 'node:stream/promises'

if (!process.argv[3]) throw Error('Pass the local JetFoil viewer directory and the output directory.')
const site = resolve(process.argv[2]), out = resolve(process.argv[3])
const stills = process.argv.includes('--stills')
const video = join(out, 'jetfoil-cp.mp4'), poster = join(out, 'jetfoil-cp.jpg')
if (!stills && [video, poster].some(existsSync)) throw Error('Use a new output folder.')
mkdirSync(out, { recursive: true })

const fps=24, frames=16*fps
const ease = x => (x=Math.min(1,Math.max(0,x)), x*x*(3-2*x))
const mix = (a,b,x) => a.map((v,k) => v+(b[k]-v)*ease(x))
const browser = await chromium.launch({channel:'chrome',headless:true,
  args:['--disable-background-networking','--enable-unsafe-swiftshader','--use-angle=swiftshader']})
try {
  const page = await browser.newPage({viewport:{width:1280,height:720},deviceScaleFactor:1})
  const errors=[]
  page.on('pageerror', e=>errors.push(e.message))
  page.on('console', m=>{ if(m.type()==='error') console.warn(m.text()) })
  await page.route('**/*',route=>{
    const url=new URL(route.request().url())
    if (url.origin!=='https://viewer.invalid' || !/^\/(jetfoil\.html|[a-zA-Z0-9_.-]+\.bin)$/.test(url.pathname))
      return route.abort()
    const path=join(site,url.pathname.slice(1))
    if(!existsSync(path)) return route.fulfill({status:404,body:'Missing '+url.pathname})
    return route.fulfill({path})
  })
  await page.goto('https://viewer.invalid/jetfoil.html?mode=solution')
  await page.locator('body[data-field=ready]').waitFor({timeout:30000})
  await page.selectOption('#field','cp')
  await page.addStyleTag({content:`
    main{grid-template-columns:minmax(0,1fr) 288px}
    header{padding:13px 22px} header h1{font-size:21px;letter-spacing:-.65px;color:#006f71}
    header h1 span{color:#15374f;font-weight:650}
    header button{font-size:15px;padding:8px 13px}
    #status{left:24px;top:20px;max-width:340px}
    #caption{font-size:21px;letter-spacing:-.35px}#legend{font-size:15px}
    #status,footer{text-shadow:0 0 5px white,0 0 12px white}
    footer{left:24px;bottom:19px;font-size:14px}
    aside{overflow:hidden;padding:0 19px}
    section{padding:10px 0} h2,#fields label{font-size:12px;letter-spacing:1.1px}
    h2{margin-bottom:6px} label{font-size:14px;min-height:23px}
    #field{font-size:16px;margin-top:4px}
    #ramp{height:12px} #ticks{font-size:13px}
    #probe{font-weight:600;color:#00595d;font-size:15px;background:#e8f4f4;padding:10px 4px}
    #snapshot{font-size:13px} #detail{display:none} #source{font-size:13px;padding:6px 0}
    #cursor,#pulse{position:fixed;pointer-events:none;z-index:20}
    #cursor{width:25px;height:30px;filter:drop-shadow(0 1px 2px #0b21395c)}
    #pulse{border:3px solid #00797c;box-shadow:0 0 0 2px white;border-radius:50%}
  `})
  const animated=await page.locator('#cp-step').count()>0
  if(animated){
    await page.locator('#cp-play').click()
    await page.locator('body[data-series=ready]').waitFor({timeout:60000})
    if((await page.locator('#cp-play').innerText()).trim()==='Pause')await page.locator('#cp-play').click()
    await page.evaluate(()=>{
      const slider=document.getElementById('cp-step')
      slider.value='489'
      slider.dispatchEvent(new Event('input',{bubbles:true}))
      return new Promise(requestAnimationFrame)
    })
  }
  const el = await page.evaluate(()=>{
    const $=id=>document.getElementById(id)
    const title=document.querySelector('header h1')
    title.innerHTML='OversetGym <span>· JetFoil 04F</span>'
    document.querySelector('#fields label').textContent='Cₚ   /   Dimensionless'
    const pointer=document.createElement('div')
    pointer.id='cursor'
    pointer.innerHTML='<svg viewBox="0 0 24 29"><path d="M2 2 L21 16 H13 L18 25 L13.5 27 L9 18 L3 24 Z" fill="#113247" stroke="white" stroke-linejoin="round" stroke-width="2"/></svg>'
    const pulse=document.createElement('div')
    pulse.id='pulse'
    document.body.append(pointer,pulse)
    const ids=['oblique','axial','section','lines','model']
    if($('cp-step'))ids.push('cp-step')
    const anchors=ids.map(id=>{
      const r=$(id).getBoundingClientRect()
      return [id,[r.left+r.width*.5,r.top+r.height*.5,r.width]]
    })
    return Object.fromEntries(anchors)
  })
  console.log('Timeline',animated,'anchors',el)
  const axialProbe=[699,285], bladeProbe=[322,315]
  let view='',step=489,zoom=0,dragging=false,drag=[0,0],lines=false
  const clock=performance.now()
  async function frame(n){
    const preset=n<60?'oblique':n<204?'axial':n<318?'section':'oblique'
    const lineOn=n>=267 && n<300
    const goal=animated && n>=96 && n<204 ? 489+Math.min(15,Math.floor((n-96)/4)) : 489
    const p = (a,b)=>ease((n-a)/(b-a))
    let dx=0,dy=0,wheel=0
    if(n<60){
      dx=39*p(2,52); dy=10*p(2,52)
      wheel=-235
    }else if(n<204){
      wheel=animated ? -1400*p(60,95) : -1290*p(60,95)-110*p(96,156)
    }else if(n<318){
      dx=-29-76*p(204,235); dy=-65-90*p(204,235)
      wheel=-245-395*p(236,248)
    }else{
      dx=-12*(1-p(318,380)); dy=-13*(1-p(318,380))
      wheel=-235
    }
    if(view!==preset) {
      if(dragging)await page.mouse.up()
      dragging=false
      await page.locator('#'+preset).click()
      await page.locator('#'+preset+'[aria-pressed=true]').waitFor()
      await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))))
      view=preset
      lines=false
      zoom=0
      drag=[0,0]
    }
    if (goal!==step) {
      await page.locator('#cp-step:enabled').waitFor({timeout:30000})
      await page.evaluate(value=>{
        const slider=document.getElementById('cp-step')
        slider.value=String(value)
        slider.dispatchEvent(new Event('input',{bubbles:true}))
        if (+slider.value!==value || +document.body.dataset.step!==value) throw Error('Unexpected Cp step')
      },goal)
      step=goal
    }
    if(wheel!==zoom){
      await page.evaluate(([x,y,dy])=>{
        document.getElementById('model').dispatchEvent(new WheelEvent('wheel',{
          clientX:x,clientY:y,deltaY:dy,bubbles:true,cancelable:true}))
      },[el.model[0],el.model[1],wheel-zoom])
      zoom=wheel
    }
    if(dx!==drag[0]||dy!==drag[1]){
      if(!dragging) {
        await page.mouse.move(el.model[0]+drag[0],el.model[1]+drag[1])
        await page.mouse.down()
        dragging=true
      }
      drag=[dx,dy]
      await page.mouse.move(el.model[0]+dx,el.model[1]+dy)
    }else if(dragging && n<380) {
      // Keep the last drag held through the cut. Releasing exactly where it
      // began would also count as a click on the surface beneath the pointer.
      await page.mouse.up()
      dragging=false
    }
    if(lines!==lineOn) {
      await page.locator('#lines').setChecked(lineOn)
      lines=lineOn
    }
    if(n===167 || n===249){
      await page.mouse.click(...(n===167?axialProbe:bladeProbe))
      const probe=await page.locator('#probe').innerText()
      console.log(n, probe)
      if(!stills && !probe.includes('Cp =')) throw Error('Probe missed a surface')
    }
    // The pulse follows the exact button or face used above.
    const events=[
      [60,el.axial],[167,axialProbe],[204,el.section],
      [249,bladeProbe],[267,el.lines],[300,el.lines],[318,el.oblique]
    ]
    let alpha=0,pos=[0,0],pulse=0,focus=[0,0]
    for(const [at,anchor] of events){
      if(n>=at-13 && n<at+14) {
        alpha=p(at-13,at-3)*(1-p(at+3,at+14))
        pos=mix([anchor[0]-52,anchor[1]+32],anchor,(n-at+13)/12)
        if(n>=at) {pulse=p(at,at+13);focus=anchor}
      }
    }
    if(animated && n>=87 && n<161) {
      const [cx,cy,width]=el['cp-step']
      alpha=p(87,95)*(1-p(156,161))
      pos=[cx+((goal-489)/15-.5)*(width-16),cy+3]
    }
    await page.evaluate(({pos,alpha,pulse,focus})=>{
      const $=id=>document.getElementById(id)
      if($('field').value!=='cp') throw Error('Wrong surface field')
      const radius=4+24*pulse
      Object.assign($('cursor').style,{left:pos[0]-2+'px',top:pos[1]-2+'px',opacity:alpha})
      Object.assign($('pulse').style,{left:focus[0]-radius+'px',top:focus[1]-radius+'px',
        width:2*radius+'px',height:2*radius+'px',opacity:pulse?1-pulse:0})
      return new Promise(requestAnimationFrame)
    },{pos,alpha,pulse,focus})
    if(errors.length)throw Error(errors.join('\n'))
    return page.screenshot({type:'jpeg',quality:96})
  }
  if(stills){
    for(const n of [0,23,59,60,94,96,119,145,159,167,180,204,226,236,246,249,267,284,300,318,355,383])
      writeFileSync(join(out,'cp-'+n+'.jpg'),await frame(n))
    console.log('Preview seconds', ((performance.now()-clock)/1000).toFixed(2))
  }else{
    const ff=spawn('ffmpeg',['-n','-loglevel','error','-threads','2','-filter_threads','1',
      '-f','image2pipe','-framerate',String(fps),'-vcodec','mjpeg','-i','pipe:0',
      '-vf','scale=out_color_matrix=bt709:out_range=tv','-colorspace','bt709',
      '-color_primaries','bt709','-color_trc','bt709','-pix_fmt','yuv420p',
      '-c:v','libx264','-threads','3','-crf','16','-maxrate','3350k','-bufsize','4700k',
      '-movflags','+faststart','-an','-metadata','title=OversetGym | JetFoil 04F | Pressure coefficient',
      '-metadata','artist=XD² Lab | Dewang Sahay | OversetGym',video],
      {stdio:['pipe','ignore','inherit']})
    async function* capture() {
      for(let n=0;n<frames;n++){
        const data=await frame(n)
        if(!n)writeFileSync(poster,data)
        if(n%fps===0) console.log(n+'/'+frames,((performance.now()-clock)/1000).toFixed(1)+' s')
        yield data
      }
    }
    const [[code]]=await Promise.all([once(ff,'close'),pipeline(capture(),ff.stdin)])
    if(code!==0)throw Error('Cp film encoding failed')
    console.log(video)
  }
} finally {
  await browser.close()
}
