import * as T from 'three'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
import {OrbitControls} from 'three/addons/controls/OrbitControls.js'
import {parseGrid,cylinderScene} from './cylinder.js'
import {addBlock,createRig,setPose,setFrame,groundGrid,plot3d,iblank,GUST_MS} from './flight.js'

const $=id=>document.getElementById(id)
const decode=id=>Uint8Array.from(atob($(id).textContent.trim()),v=>v.charCodeAt(0))

async function loadCylinder(){
  const manifest=JSON.parse($('manifest').textContent)
  const p=manifest.settings
  const compressed=new Blob([decode('mesh')]).stream()
  const bytes=await new Response(compressed.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()
  const blocks=parseGrid(new TextDecoder().decode(bytes),manifest)
  $('downloadMesh').href=URL.createObjectURL(new Blob([bytes],{type:'application/octet-stream'}))
  $('downloadScript').href=URL.createObjectURL(new Blob([decode('replay')],{type:'text/x-python'}))
  const values={
    cells:manifest.cells.toLocaleString('en-US'),blocks:blocks.length,
    details:'Ø '+(p.radius*2).toFixed(2)+' m  ·  Height '+p.height.toFixed(2)+' m',
    jac:manifest.snapshots[0].min_scaled_jacobian.toFixed(4),faces:manifest.matched_interfaces,
    layers:blocks[0].nk-1,azimuth:blocks[0].ni-1,
    radial:1000*p.wall_spacing+' mm',vertical:1000*p.vertical_spacing+' mm'
  }
  for(const [id,value] of Object.entries(values))$(id).textContent=value
  return {...cylinderScene(blocks,p),settings:p}
}

async function loadWings(){
  const model=await new GLTFLoader().parseAsync(decode('data').buffer,'')
  const formation=createRig(model.scene)
  const meshes=[],grids=[],gusts=[]
  let wave,slice
  model.scene.traverse(obj=>{
    const name=obj.userData.name||obj.name
    if(name.startsWith('1-cos'))wave=obj
    if(!obj.geometry)return
    const geo=obj.geometry
    if(geo.morphAttributes.position){
      const base=geo.attributes.position.array.slice()
      const frames=[new Float32Array(base.length),...geo.morphAttributes.position.map(attr=>attr.array)]
      geo.morphAttributes={}
      obj.frustumCulled=false
      meshes.push(f=>{
        const i=Math.min(39,Math.floor(f)),mix=f-i,a=frames[i],b=frames[i+1],p=geo.attributes.position
        for(let k=0;k<base.length;k++)p.array[k]=base[k]+a[k]+(b[k]-a[k])*mix
        p.needsUpdate=true
        if(obj.isMesh)geo.computeVertexNormals()
      })
    }
    const leader=name.startsWith('Leader')
    if(name==='Shadow plane')obj.visible=false
    else if(obj.isMesh){
      obj.material=new T.MeshLambertMaterial({color:leader?0x89c6ee:0xffbf7b,
        side:T.DoubleSide,polygonOffset:true,polygonOffsetFactor:1,polygonOffsetUnits:1.5})
    }else{
      const gust=name.startsWith('Gust'),surface=name.includes('wall grid'),floor=name.startsWith('Background')
      const color=gust?0x66579d:floor?0x5d8099:leader?0x075c9c:0xa84d10
      const opacity=gust?(name.includes('fronts')?.36:.94):floor?.47:surface?.93:.50
      obj.material=new T.LineBasicMaterial({color,transparent:true,opacity,depthWrite:false})
      obj.renderOrder=surface?3:floor?0:gust?1:2
      if(floor)slice=obj
      else if(gust)gusts.push(obj)
      else if(!surface)grids.push(obj)
    }
  })
  if(meshes.length!==8||!wave||!slice||gusts.length!==3)throw Error('Incomplete wing export')
  // Draw the full rectangular block instead of the single Blender slice.
  slice.removeFromParent()
  const {block,update:cutDomain}=addBlock()
  formation.add(block)
  grids.push(block)
  wave.visible=false
  return {formation,grids,wave,cutDomain,update(ms){
    for(const update of meshes)update(ms/3.75)
    wave.position.x=ms*.015
  }}
}

async function start(){
  const canvas=document.querySelector('canvas')
  const renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:true})
  renderer.setPixelRatio(Math.min(devicePixelRatio,2))
  const scene=new T.Scene(),camera=new T.OrthographicCamera(-1,1,1,-1,.01,70)
  const orbit=new OrbitControls(camera,canvas)
  orbit.maxPolarAngle=Math.PI*.495
  orbit.minZoom=.3
  orbit.maxZoom=30
  orbit.zoomToCursor=true
  const key=new T.DirectionalLight(0xffffff,1.5)
  key.position.set(-1,4,2)
  scene.add(key,new T.HemisphereLight(0xffffff,0xdde8ee,1.92))
  const [c,wing]=await Promise.all([loadCylinder(),loadWings()])
  const world=new T.Group()
  scene.add(world)
  world.add(c.model,c.cut,c.ground,wing.formation)

  let ms=0,playing=false,mode='assembly',dirty=true,follow=false,cut
  function domainCaption(){
    const label=follow?'Domain frame':'Ground frame'
    $('caption').textContent=label+'  ·  Cylinder '+cut.state.toLowerCase()+' the domain'
  }
  function pose(){
    const {turn,travel}=setPose(wing.formation,ms)
    cut=wing.cutDomain(wing.formation,c.settings)
    $('blanked').value=String(cut.blanked)
    domainCaption()
    setFrame(world,wing.formation,follow&&mode==='assembly')
    $('turnNow').value=turn.toFixed(1)+'°'
    $('distance').value=(Math.round((travel+1e-12)*100)/100).toFixed(2)+' m'
    dirty=true
  }
  function setTime(value){
    ms=value
    wing.update(ms)
    $('phase').value=ms
    $('time').textContent=ms.toFixed(1)+' ms'
    pose()
  }
  function playback(on){
    playing=on&&mode==='assembly'
    if(playing&&ms>=GUST_MS)setTime(0)
    $('play').textContent=playing?'Pause':ms>=GUST_MS?'Replay':'Play'
  }
  function resize(){
    const w=canvas.clientWidth,h=canvas.clientHeight
    if(!w||!h)return
    const aspect=w/h
    const hh=mode==='assembly'?(follow?Math.max(2.18,2.60/aspect):Math.max(2.42,3.24/aspect)):
      mode==='cylinder'?Math.max(.73,.70/aspect):Math.max(.50,.67/aspect)
    camera.left=-hh*aspect
    camera.right=hh*aspect
    camera.top=hh
    camera.bottom=-hh
    camera.updateProjectionMatrix()
    renderer.setSize(w,h,false)
    dirty=true
  }
  function viewFrame(){
    const all=mode==='assembly', section=mode==='section'
    setFrame(world,wing.formation,follow&&all)
    $('groundFrame').setAttribute('aria-pressed',!follow)
    $('boxFrame').setAttribute('aria-pressed',follow)
    if(all)domainCaption()
    else $('caption').textContent=section?'Axial section   ·   y = '+c.settings.y.toFixed(2)+' m':'Wall, cap and ground mesh'
    $('hint').textContent=section?'Right-drag to pan · Scroll to zoom':'Drag to orbit · Scroll to zoom'
    orbit.enableRotate=!section
    orbit.maxPolarAngle=section?Math.PI:Math.PI*.495
    const target=follow?new T.Vector3(-.18,-.38,0):new T.Vector3(-.34,-.31,.94)
    orbit.target.copy(all?target:c.center)
    if(mode==='cylinder')orbit.target.y-=.17
    const angle=all?new T.Vector3(1.15,2.45,3.45):new T.Vector3(1.65,2.65,3.18)
    camera.position.copy(orbit.target).add(section?new T.Vector3(0,0,4):angle)
    camera.zoom=1
    orbit.update()
    resize()
  }
  $('groundFrame').onclick=()=>{follow=false;viewFrame()}
  $('boxFrame').onclick=()=>{follow=true;viewFrame()}
  function show(view){
    mode=view
    playback(false)
    const all=mode==='assembly',section=mode==='section'
    for(const id of ['assembly','cylinder','section'])$(id).setAttribute('aria-pressed',id===mode)
    for(const id of ['grid','gust','motion','legend','attitude'])$(id).hidden=!all
    c.model.visible=!section
    c.ground.visible=all
    c.cut.visible=section
    wing.formation.visible=all
    viewFrame()
  }
  for(const id of ['assembly','cylinder','section'])$(id).onclick=()=>show(id)
  $('home').onclick=()=>show(mode)
  $('grid').onclick=()=>{
    const on=$('grid').getAttribute('aria-pressed')!=='true'
    $('grid').setAttribute('aria-pressed',on)
    for(const o of wing.grids)o.visible=on
    dirty=true
  }
  $('gust').onclick=()=>{
    wing.wave.visible=!wing.wave.visible
    $('gust').setAttribute('aria-pressed',wing.wave.visible)
    $('gustKey').hidden=!wing.wave.visible
    dirty=true
  }
  function download(id,text){
    const link=$(id)
    if(link.href)URL.revokeObjectURL(link.href)
    link.href=URL.createObjectURL(new Blob([text],{type:'application/octet-stream'}))
  }
  $('blockMesh').onclick=()=>{
    playback(false)
    download('blockMesh',plot3d(groundGrid(wing.formation)))
  }
  $('blockMask').onclick=()=>{
    playback(false)
    download('blockMask',iblank(cut.mask))
  }
  $('blockScript').onclick=()=>{
    playback(false)
    let source=new TextDecoder().decode(decode('blockReplay'))
    source=source.replace(/"phase": [0-9.]+,/, '"phase": '+ms/GUST_MS+',')
    download('blockScript',source)
  }
  $('play').onclick=()=>playback(!playing)
  $('phase').oninput=e=>{setTime(+e.target.value);playback(false)}
  window.onkeydown=e=>{
    if(mode==='assembly'&&e.code==='Space'&&!e.repeat&&e.target.tagName!=='BUTTON'){
      e.preventDefault()
      playback(!playing)
    }
  }
  new ResizeObserver(resize).observe(canvas)
  orbit.addEventListener('change',()=>{dirty=true})
  setTime(ms)
  show(mode)
  let last=performance.now()
  function frame(t){
    if(playing){
      setTime(Math.min(GUST_MS,ms+Math.min(100,Math.max(0,t-last))*GUST_MS/7200))
      if(ms>=GUST_MS)playback(false)
    }
    last=t
    if(dirty){renderer.render(scene,camera);dirty=false}
    requestAnimationFrame(frame)
  }
  $('loading').hidden=true
  requestAnimationFrame(frame)
}
start().catch(e=>{console.error(e);$('loading').textContent='Could not load the mesh. Use a current WebGL 2 browser.'})
