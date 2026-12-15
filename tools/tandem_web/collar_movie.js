// npm run collar [-- --stills <folder>]. Read the actual unwarped, first pyHyp wing.
import {readFileSync, writeFileSync, mkdirSync} from 'node:fs'
import {join, resolve} from 'node:path'
import {fileURLToPath} from 'node:url'
import {createHash} from 'node:crypto'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {pipeline} from 'node:stream/promises'
import {chromium} from 'playwright-core'
import {build} from 'esbuild'

const here = fileURLToPath(new URL('.', import.meta.url))
const root = resolve(here,'../..')
const run = process.env.COLLAR_RUN || join(root,'verified/mach/gust/run')
const fps = 30
const size = [1920,1080]
const output = resolve(process.env.COLLAR_MP4 || join(root,'media/airfoil-collar.mp4'))
const preview = process.argv[2]==='--stills' ? resolve(process.argv[3]) : null

function wing() {
  const meta = JSON.parse(readFileSync(join(run,'manifest.json'),'utf8'))
  const s = meta.snapshots[0]
  if (meta.settings.case!=='gust' || meta.settings.backend!=='mach' ||
      meta.units!=='m' || s.phase!==0)
    throw Error('Expected the undeformed MACH gust wing in metres')
  const raw = readFileSync(join(run,s.file))
  if (createHash('sha256').update(raw).digest('hex')!==s.sha256)
    throw Error('Plot3D hash differs from the reference frame')
  const words = raw.toString('ascii').trim().split(/\s+/)
  if (Number(words[0])!==meta.blocks.length) throw Error('Block count mismatch')
  let offset = 1+3*meta.blocks.length
  const grids = new Map()
  meta.blocks.forEach(({name,shape},i)=>{
    if(words.slice(1+3*i,4+3*i).join()!==shape.join()) throw Error('Invalid block dimensions')
    const size=shape.reduce((a,b)=>a*b)
    if(/^wing_1(_tip_(lo|hi))?$/.test(name)){
      if(grids.has(name)||shape.some(n=>!Number.isInteger(n)||n<2)||!(s.quality[name]?.min_scaled_jacobian>0))
        throw Error('Invalid wing block '+name)
      const xyz=words.slice(offset,offset+3*size).map(Number)
      if(xyz.length!==3*size||!xyz.every(Number.isFinite))throw Error('Incomplete coordinates for '+name)
      grids.set(name,{shape,xyz})
    }
    offset+=3*size
  })
  if(offset!==words.length)throw Error('Plot3D payload length mismatch')
  if(grids.size!==3)throw Error('Expected wing_1 and both wing_1_tip_lo and wing_1_tip_hi')
  const body=grids.get('wing_1'), {shape:[ni,nj,nk],xyz}=body
  if((ni-1)%4 || nj%2!==1)throw Error('Expected mid-chord and midspan grid lines')
  for(let m=0;m<3*nj*nk;m++) {
    if(Math.abs(xyz[m*ni]-xyz[m*ni+ni-1])>1e-10) throw Error('Open airfoil section')
  }
  const tips=[grids.get('wing_1_tip_lo'),grids.get('wing_1_tip_hi')]
  // Match the oriented H-patch rim to the collar through all k planes.
  tips.forEach(({shape:[u,v,w],xyz:cap},end)=>{
    const rim=[]
    for(let i=0;i<u-1;i++)rim.push(i)
    for(let j=0;j<v-1;j++)rim.push(j*u+u-1)
    for(let i=u-1;i>0;i--)rim.push((v-1)*u+i)
    for(let j=v-1;j>0;j--)rim.push(j*u)
    if(w!==nk||v%2!==1||rim.length!==ni-1)throw Error('Incompatible tip dimensions')
    rim.forEach((node,n)=>{
      const i=(n+(v-1)/2)%rim.length
      const skin=end?(nj-1)*ni+i:ni-1-i
      for(let m=0;m<3*nk;m++)
        if(Math.abs(cap[m*u*v+node]-xyz[m*ni*nj+skin])>1e-10)throw Error('Tip separates from wing')
    })
  })
  const cells=[...grids.values()].reduce((sum,{shape:[i,j,k]})=>sum+(i-1)*(j-1)*(k-1),0)
  console.log('wing_1, phase 0,',cells,'cells including tips, Plot3D SHA-256',s.sha256)
  return {...body,tips,cells}
}

const data = wing()
const code = (await build({absWorkingDir:here,entryPoints:['collar.js'],
  bundle:true,write:false,format:'iife',target:'es2021'})).outputFiles[0].text
const browser = await chromium.launch({
  ...(process.env.CHROME ? {executablePath:process.env.CHROME} : {channel:'chrome'}),
  headless:true, args:['--disable-background-networking','--enable-unsafe-swiftshader',
                       '--use-angle=swiftshader','--disable-gpu-compositing']
})
try {
  const page=await browser.newPage({offline:true})
  page.on('pageerror',e=>console.error(e.message))
  page.on('console',msg=>{if(msg.type()==='error')console.error(msg.text())})
  await page.addScriptTag({content:code})
  const duration = await page.evaluate(([data,size])=>window.collar(data,...size),[data,size])
  async function render(t,still=false) {
    const uri=await page.evaluate(([t,still])=>window.frame(t,still),[t,still])
    return Buffer.from(uri.split(',')[1],'base64')
  }
  if (preview) {
    mkdirSync(preview,{recursive:true})
    for (const t of [0,1.65,2.5,2.8,3.85,6.85,9.85,10.9,12.4,14.4,15.9,16.8,18.8])
      writeFileSync(join(preview,'t'+t+'.png'),await render(t,true))
  } else {
    const ffmpeg=spawn('ffmpeg',['-hide_banner','-loglevel','error','-y','-threads','2',
      '-filter_threads','1','-f','image2pipe','-framerate',String(fps),'-vcodec','mjpeg','-i','pipe:0',
      '-vf','scale=out_color_matrix=bt709:out_range=tv','-colorspace','bt709','-color_primaries','bt709',
      '-color_trc','bt709','-c:v','libx264','-pix_fmt','yuv420p','-crf','15','-threads','3',
      '-movflags','+faststart','-metadata','title=Airfoil collar mesh | OversetGym Mesh',output],
      {stdio:['pipe','ignore','inherit']})
    async function* capture(){
      for(let n=0;n<duration*fps;n++){
        if(n%fps===0)console.log(n/fps,'/',duration,'s')
        yield await render(n/fps)
      }
    }
    const [[status]]=await Promise.all([once(ffmpeg,'close'),pipeline(capture(),ffmpeg.stdin)])
    if(status!==0)throw Error('Video encoding failed')
    console.log(output)
  }
} finally {
  await browser.close()
}
