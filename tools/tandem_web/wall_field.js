// Optional web-only overlay. Preserve the order of quads in jetfoil_04f_view.py.
import * as T from 'three'
import {activeQuads, fieldReader, joinReader, cpSeries} from './wall_data.js'

const $ = id => document.getElementById(id)
const diverge = ['#17377e','#1675b8','#77bad9','#f0f2ed','#f7b074','#d85233','#8c1330']
const sequential = ['#1b2354','#225e96','#008e9d','#65c19a','#d5df70','#ffbd52','#db4a2f']
const fields = {
  pressure: {title:'Wall pressure', name:'p − p∞', unit:'kPa', lo:-12, hi:12, precision:3, colors:diverge},
  cp: {title:'Pressure coefficient', name:'Cp', unit:'', lo:-120, hi:120, precision:2, colors:diverge},
  cf: {title:'Skin friction magnitude', name:'|Cf|', unit:'', lo:0, hi:1, precision:5, colors:sequential}
}

function palette(stops) {
  const colors=stops.map(hex=>[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16)))
  return Array.from({length:1025},(_,i)=>{
    const x=i/1024*(colors.length-1),j=Math.min(colors.length-2,Math.floor(x))
    return colors[j].map((c,k)=>Math.round(c+(colors[j+1][k]-c)*(x-j))).concat(255)
  })
}

async function read(url) {
  const response=await fetch(url)
  if(!response.ok) throw Error('Field data unavailable')
  return new Response(response.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()
}

function maskWall(f, sample, lattice) {
  const geometry=f.mesh.geometry
  if(f.cells) {
    const a=geometry.index.array
    // Only compact again if the active set actually changed.
    let changed=false
    for(let q=0;q<a.length/6;q++){
      if(Number.isFinite(sample('cp',f.start+q))!==(!f.mask || !!f.mask[q])){changed=true;break}
    }
    if(!changed)return
    // Restore the original quad order before applying the new step's mask.
    for(let i=0,k=0;i<f.m-1;i++)for(let j=0;j<f.n-1;j++){
      const v=i*f.n+j
      a[k++]=v;a[k++]=v+f.n;a[k++]=v+1
      a[k++]=v+1;a[k++]=v+f.n;a[k++]=v+f.n+1
    }
    f.wire.geometry.dispose()
  }
  const {cells,mask}=activeQuads(geometry.index.array,sample,f.start)
  f.cells=cells
  if(!mask && !f.mask)return
  // The same triangles are omitted by the renderer and Three.js raycaster.
  geometry.index.needsUpdate=true
  geometry.setDrawRange(0,cells.length*6)
  f.mask=mask
  f.thin=new T.BufferGeometry().setIndex(lattice(f.m,f.n,f.stride,mask)).index
  f.all=null
}

// An MSAA pixel centre can lie outside a thin triangle, on a blank cell.
// Sample UVs inside the covered part of the primitive even at grazing angles.
function sampleCoveredUV(shader) {
  for(const stage of ['vertex','fragment']){
    const key='uv_pars_'+stage
    const chunk=T.ShaderChunk[key].replace('varying vec2 vMapUv;', 'centroid varying vec2 vMapUv;')
    shader[stage+'Shader']=shader[stage+'Shader'].replace('#include <'+key+'>',chunk)
  }
}

function makeTexture(f) {
  const h=f.m-1,w=f.n-1
  const uv=new Float32Array(f.m*f.n*2)
  for(let i=0;i<f.m;i++) for(let j=0;j<f.n;j++){
    const k=2*(i*f.n+j)
    uv[k]=j/w
    uv[k+1]=i/h
  }
  f.mesh.geometry.setAttribute('uv',new T.BufferAttribute(uv,2))
  const map=new T.DataTexture(new Uint8Array(4*w*h),w,h)
  map.colorSpace=T.SRGBColorSpace
  map.flipY=false
  map.magFilter=map.minFilter=T.NearestFilter
  f.mesh.material.dispose()
  f.mesh.material=new T.MeshBasicMaterial({map,side:T.DoubleSide,
    polygonOffset:true,polygonOffsetFactor:1.4,polygonOffsetUnits:1.5})
  f.mesh.material.onBeforeCompile=sampleCoveredUV
  f.wire.material.opacity=.23
  return map
}

export async function wallField({faces,camera,canvas,play,setAngle,update,addFace,lattice}) {
  const control=$('angle').closest('section')
  control.className='motion'
  const header=document.querySelector('header')
  const aside=document.querySelector('aside')
  const nav=header.querySelector('nav')
  const controls=document.createElement('button')
  controls.id='options'
  controls.setAttribute('aria-expanded','false')
  controls.textContent='Layers'
  controls.onclick=()=>{
    const open=document.body.classList.toggle('show-options')
    controls.setAttribute('aria-expanded',String(open))
    controls.textContent=open?'Close':'Layers'
  }
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape' && document.body.classList.contains('show-options'))controls.click()
  })
  nav.appendChild(controls)
  document.querySelector('footer').textContent='Drag to orbit · Scroll or pinch to zoom · Select a view to reset'
  $('source').innerHTML='Grid by Dewang Sahay · XD² Lab<br>Sampled surfaces before hole cutting.'
  const params=new URL(location.href).searchParams
  if(params.get('mode')!=='solution')return
  document.body.classList.add('solution')
  play(false)
  setAngle(-124.5) // 235.5° about +y, rec09 step 9.
  control.hidden=true
  $('lines').checked=false
  update()
  const bar=document.createElement('section')
  bar.id='fields'
  bar.innerHTML='<label for="field">Surface field</label><select id="field" disabled>'+
    Object.entries(fields).map(([id,v])=>'<option value="'+id+'">'+v.title+'</option>').join('')+
    '</select><div id="ramp"></div><div id="ticks"></div>'+
    '<div id="probe" role="status">Loading wall data…</div>'+
    '<div id="cp-motion" hidden><button type="button" id="cp-play">Play</button>'+
    '<input type="range" id="cp-step" aria-label="Recorded Cp step" min="489" max="504" value="489" step="1">'+
    '<span id="cp-info" role="status">16 recorded steps</span></div>'+
    '<p id="snapshot">Step 489 of 504 · 235.5° about +y</p>'
  aside.prepend(bar)
  $('section').textContent='Blades'
  document.querySelector('footer').textContent='Click a face to pause and probe · Drag to orbit · Scroll to zoom'
  $('source').innerHTML='Dewang Sahay · 04F / XV1<br>ADflow · rec09 · step 9'
  const sheets=[]
  let sample
  try {
    const [raw,joins]=await Promise.all([read('wall-0489.bin'),read('wall-0489-joins.bin')])
    const baseCount=354372,base=fieldReader(raw,baseCount),extra=joinReader(joins)
    if(baseCount+extra.count!==627220)throw Error('Incomplete wall data')
    for(const part of extra.parts)addFace(...part)
    sample=(key,i)=>i<baseCount?base(key,i):extra.sample(key,i-baseCount)
    let count=0,active=0
    for(const f of faces){
      const mesh=f.objects.find(o=>o.isMesh)
      if(!mesh)continue
      f.mesh=mesh
      f.start=count
      mesh.userData.sheet=f
      count+=(f.m-1)*(f.n-1)
      maskWall(f,sample,lattice)
      active+=f.cells.length
      sheets.push(f)
    }
    if(count!==627220 || active!==570253)throw Error('Wall geometry and field disagree')
    document.body.dataset.activeFaces=String(active)
  } catch(error) {
    console.error(error)
    $('probe').textContent='Unable to read the field. Reload to retry.'
    $('probe').classList.add('error')
    return
  }
  const picker=$('field')
  let picked=null
  const palettes={pressure:palette(diverge),cf:palette(sequential)}
  palettes.cp=palettes.pressure
  function label() {
    const def=fields[picker.value]
    const unit=def.unit?' '+def.unit:''
    if(!picked){
      $('probe').textContent='Select a face to probe '+def.name
      return
    }
    const [sheet,i]=picked
    const v=sample(picker.value,i)
    $('probe').textContent=sheet.name.split('.')[0]+' · '+
      (Number.isFinite(v)?def.name+' = '+v.toFixed(def.precision)+unit:'No active cell')
  }
  function paint(){
    const key=picker.value,def=fields[key],lut=palettes[key]
    const unit=def.unit?' '+def.unit:''
    $('ramp').style.background='linear-gradient(to right,'+def.colors.join(',')+')'
    $('ticks').innerHTML='<span>'+(def.lo<0?'≤ ':'')+def.lo+'</span><span>'+((def.hi+def.lo)/2)+
       '</span><span>≥ '+def.hi+unit+'</span>'
    for(const f of sheets){
      if(!f.tex)f.tex=makeTexture(f)
      const data=f.tex.image.data
      for(const i of f.cells){
        const val=sample(key,f.start+i)
        const t=Math.max(0,Math.min(1,(val-def.lo)/(def.hi-def.lo)))
        data.set(lut[Math.round(1024*t)],i*4)
      }
      f.tex.needsUpdate=true
    }
    label()
    update()
  }
  function onView(){
    if($('section').getAttribute('aria-pressed')==='true'){
      $('rotor').checked=$('stator').checked=true
      $('slices').checked=false
      $('caption').textContent='Blade surfaces'
      $('legend').textContent='One rotor blade and one stator vane'
    }
    $('lines').checked=false
    picked=null
    label()
    update()
  }
  const ray=new T.Raycaster()
  let down=null
  canvas.addEventListener('pointerdown',e=>{
    down=e.isPrimary && e.button===0 ? [e.clientX,e.clientY] : null
  })
  const dragged=e=>down && Math.hypot(e.clientX-down[0],e.clientY-down[1])>5
  canvas.addEventListener('pointermove',e=>{if(dragged(e))down=null})
  canvas.addEventListener('pointercancel',()=>{down=null})
  canvas.addEventListener('pointerup',e=>{
    const click=down && !dragged(e)
    down=null
    if(!click)return
    const rect=canvas.getBoundingClientRect()
    ray.setFromCamera(new T.Vector2(2*(e.clientX-rect.left)/rect.width-1,1-2*(e.clientY-rect.top)/rect.height),camera)
    const hits=ray.intersectObjects(sheets.filter(s=>s.mesh.visible).map(s=>s.mesh),false)
    picked=null
    for(const hit of hits) {
      const s=hit.object.userData.sheet
      if(s.clippable && $('cut').checked && hit.point.x<0)continue
      stop()
      picked=[s,s.start+s.cells[Math.floor(hit.faceIndex/2)]]
      break
    }
    label()
  })
  const original=sample, slider=$('cp-step'), action=$('cp-play')
  let series=null, loading=null, pending=null, timer=0, current=489
  let running=false, inView=true
  function schedule(){
    clearTimeout(timer)
    if(!running || document.hidden || !inView)return
    timer=setTimeout(()=>{
      // Replay only the sampled interval. Never extrapolate beyond step 504.
      stepTo(current===504?489:current+1)
      schedule()
    },160)
  }
  function stop(){
    clearTimeout(timer)
    timer=0
    pending=null
    running=false
    action.textContent='Play'
  }
  function stepTo(step){
    const cp=picker.value==='cp'
    $('cp-motion').hidden=!cp
    slider.value=step
    if(series)series.seek(step)
    sample=step===489?original:series.sample
    if(current!==step){
      setAngle(-124.5-(step-489)*.5)
      let active=0
      for(const f of sheets){
        // Extra rotor endwalls were exported in the frame of step 489.
        if(f.name.startsWith('Rotor ')){
          for(const obj of f.objects)obj.rotation.y=-(step-489)*Math.PI/360
        }
        maskWall(f,sample,lattice)
        active+=f.cells.length
      }
      document.body.dataset.activeFaces=String(active)
      current=step
    }
    $('snapshot').textContent=(cp?'Loop 489–504 · Step ':'Step ')+step+' · '+(235.5-.5*(step-489)).toFixed(1)+'°'
    slider.setAttribute('aria-valuetext','Step '+step+' of 504')
    $('source').innerHTML='Dewang Sahay · 04F / XV1<br>ADflow · rec09 · step '+(step-480)
    if(series)$('cp-info').textContent=((step-489)*7.952980333).toFixed(1)+' µs from step 489'
    document.body.dataset.step=String(step)
    paint()
  }
  async function requestStep(step,run){
    stop()
    const request={}
    pending=request
    if(!series){
      $('cp-info').textContent='Loading 16 steps…'
      action.textContent=run?'Pause':'Play'
      try{
        loading ??= read('cp-0489-0504.bin').then(raw=>cpSeries(raw,original))
        series=await loading
        document.body.dataset.series='ready'
      }catch(err){
        loading=null
        stop()
        console.error(err)
        $('cp-info').textContent='Could not load steps. Retry.'
        slider.value=current
        return
      }
      if(pending===null)$('cp-info').textContent='16 recorded steps'
    }
    if(request!==pending || picker.value!=='cp')return
    pending=null
    stepTo(step)
    if(run){
      picked=null
      label()
      running=true
      action.textContent='Pause'
      schedule()
    }
  }
  action.onclick=()=>running || pending ? stop() : requestStep(current===504?489:current,true)
  slider.oninput=()=>requestStep(Number(slider.value),false)
  picker.disabled=false
  picker.onchange=()=>{
    stop()
    picked=null
    stepTo(489)
  }
  document.addEventListener('visibilitychange',schedule)
  new IntersectionObserver(([entry])=>{
    inView=entry.isIntersecting
    schedule()
  }).observe(canvas)
  window.addEventListener('hashchange',onView)
  for(const button of nav.querySelectorAll('button:not(#options)')){
    button.addEventListener('click',()=>requestAnimationFrame(onView))
  }
  const initial=params.get('field')
  picker.value=Object.hasOwn(fields,initial)?initial:'cp'
  stepTo(489)
  onView()
  document.body.dataset.field='ready'
  const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches || navigator.connection?.saveData
  if(picker.value==='cp' && !reduced && params.get('autoplay')!=='0')requestStep(489,true)
}
