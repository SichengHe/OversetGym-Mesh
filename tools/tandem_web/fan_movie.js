// Rebuild the drawing-to-grid film from the packaged rounded fan. No solver or browser network needed.
import {existsSync,readFileSync,writeFileSync,mkdirSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {fileURLToPath} from 'node:url'
import {resolve,join} from 'node:path'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {pipeline} from 'node:stream/promises'
import {chromium} from 'playwright-core'
import {build} from 'esbuild'

const here=fileURLToPath(new URL('.',import.meta.url)), root=resolve(here,'../..')
const folder=join(root,'examples/installed-preview/streamlined')
const html=readFileSync(join(folder,'interactive.html'),'utf8')
const data=JSON.parse(html.match(/<script id="mesh" type="application\/json">([^<]+)<\/script>/)[1])
if(!data.streamlined||data.rotorPitchRatio!==0||data.cells!==535920||data.blocks.length!==270||
    data.blades!==45||data.vanes!==28||data.frames!==5||!data.banded||
    createHash('sha256').update(readFileSync(join(folder,'replay.py'))).digest('hex')!==data.scriptSha256)
  throw Error('Expected the verified rounded centrebody with baseline rotor')
const drawing='references/jetfoil-patent.png'
if(createHash('sha256').update(readFileSync(join(root,drawing))).digest('hex')!==
    'ee29e4e067a6da580a0f045c1978d01554f06bddb44abf1bfffbba42251a226a')
  throw Error('Figure 2A changed. Recheck fan_camera.js registration before rendering.')
const asset=(kind,file)=>'data:image/'+kind+';base64,'+readFileSync(join(root,file)).toString('base64')
const poster=process.argv[2]==='--stills'?resolve(process.argv[3]):null
const output=resolve(process.env.FAN_MP4||join(root,'media/jetfoil-cad-to-mesh.mp4'))
if(!poster&&existsSync(output))throw Error('Set FAN_MP4 to a new file')
const script=(await build({absWorkingDir:here,entryPoints:['fan_film.js'],bundle:true,write:false,
  format:'iife',target:'es2023'})).outputFiles[0].text
const browser=await chromium.launch({channel:'chrome',headless:true,
  args:['--disable-background-networking','--enable-unsafe-swiftshader','--use-angle=swiftshader','--disable-gpu-compositing']})
try {
  const page=await browser.newPage({offline:true,colorScheme:'light'})
  page.on('pageerror',e=>console.error(e.message))
  page.on('console',m=>{if(m.type()==='error')console.error(m.text())})
  await page.addScriptTag({content:script})
  await page.evaluate(inputs=>window.makeFilm(...inputs),
    [data,asset('png',drawing),asset('svg+xml','media/oversetgym.svg')])
  async function frame(t){
    const url=await page.evaluate(args=>window.filmFrame(...args),[t,!!poster])
    return Buffer.from(url.split(',')[1],'base64')
  }
  if(poster){
    mkdirSync(poster,{recursive:true})
    for(const t of [0,1.75,2.125,2.25,2.375,2.5,2.875,3.125,3.375,3.5,3.75,3.875,4.25,4.75,5.1,5.45,5.8,6.8,8.5,10.3,12.7,14.4,16.1,16.8,17.3,18.8])
      writeFileSync(join(poster,'t'+t+'.png'),await frame(t))
  }else{
    const fps=24
    const ffmpeg=spawn('ffmpeg',['-loglevel','error','-n','-threads','2','-filter_threads','1',
      '-f','image2pipe','-framerate',String(fps),'-vcodec','mjpeg','-i','pipe:0',
      '-vf','scale=out_color_matrix=bt709:out_range=tv','-colorspace','bt709','-color_primaries','bt709',
      '-color_trc','bt709','-c:v','libx264','-pix_fmt','yuv420p','-crf','16','-threads','3',
      '-movflags','+faststart','-metadata','title=JetFoil | From drawing to mesh | OversetGym Mesh',output],
      {stdio:['pipe','ignore','inherit']})
    async function* frames(){
      for(let n=0;n<19*fps;n++){
        if(n%fps===0)console.log(n/fps,'/ 19 s')
        yield await frame(n/fps)
      }
    }
    const [[status]]=await Promise.all([once(ffmpeg,'close'),pipeline(frames(),ffmpeg.stdin)])
    if(status!==0)throw Error('Encoding failed')
    console.log(output)
  }
}finally{await browser.close()}
