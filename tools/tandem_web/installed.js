import * as T from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'

const $ = id => document.getElementById(id)
const decode = s => Uint8Array.from(atob(s), ch => ch.charCodeAt(0))
const data = JSON.parse($('mesh').textContent)
const coords = new Float32Array(decode(data.positions).buffer)
$('mesh').remove()
$('download').href = URL.createObjectURL(new Blob([decode($('source').textContent)], {type:'text/x-python'}))
$('source').remove()
$('cells').textContent = data.cells.toLocaleString('en-US')
$('blocks').textContent = data.blocks.length
$('radius').textContent = (data.radius*1000).toLocaleString('en-US')+' mm'
$('jac').textContent = data.minJac.toFixed(4)
$('closure').textContent='0 open edges · '+data.minRotorGapMM.toFixed(2)+' mm to casing'
const projected=data.rotorPitchRatio>0
const pitch=Number((360/data.blades).toFixed(2))
const projection='Tip projection '+data.bladeWidthDeg.at(-1).toFixed(2)+'° · pitch '+pitch+'°'
$('cadMovie').href=data.cadHref
$('fanMovie').href=data.fanHref
$('collarMovie').href=data.collarHref
if(projected){
  const label=data.rotorPitchRatio+'× pitch'
  $('variant').textContent='Assumed rotor · '+label
  $('projected').textContent=label
}
document.title='JetFoil · '+$('variant').textContent+' · '+(data.streamlined?'Rounded':'Flat exit')+' · OversetGym Mesh'
function comparison(group,first,second,alternate,href,view){
  if(!href)return
  $(alternate?second:first).setAttribute('aria-current','page')
  $(alternate?first:second).href=href+'#'+view
  $(group).hidden=false
}
comparison('rotors','baseline','projected',projected,data.compareHref,'axial')
comparison('shapes','flat','rounded',data.streamlined,data.shapeHref,'profile')
const catalog = {
  rotor:['Rotor · '+data.blades+' blades','#e77a30','#843713'],
  ...(data.banded?{ring:['Rotating tip ring','#ce8935','#633b13']}:{}),
  stator:['Stator · '+data.vanes+' OGVs','#408cdd','#103f78'],
  hub:['Tail cone','#1cb4ab','#07434a'],
  duct:['Duct','#afc1d1','#35526b'],
  wing:['Wing & cowl','#26536e','#a6d7e4'],
  plates:['End plates','#e26f5a','#b74638'],
  boxes:['Background grids','#8497aa','#507087']
}
const parts = Object.fromEntries(Object.keys(catalog).map(k=>[k,[]]))
const boxes = ['passage','core','background']
const component = ({group,parent}) => parent==='rotor_ring' ? 'ring' : group !== 'fixed' ? group : boxes.includes(parent) ? 'boxes' :
  /^(port|starboard)_/.test(parent) ? 'plates' : ['hub','tail'].includes(parent) ? 'hub' : parent==='duct'?'duct':'wing'
const vector = (...values)=>new T.Vector3(...values)
const scene = new T.Scene(), spin = new T.Group()
scene.add(spin)
const plane = new T.Plane(vector(0,1,0),0)
const canvas = $('model'), camera = new T.OrthographicCamera(-1,1,1,-1,.01,150)
camera.up.set(0,0,1)
const orbit = new OrbitControls(camera,canvas)
orbit.minZoom=.18
orbit.maxZoom=25
orbit.zoomToCursor=true
orbit.screenSpacePanning=true
let view='installed', selected=null, solo=null, shown=new Set(), dirty=true
let playing=!matchMedia('(prefers-reduced-motion: reduce)').matches
let degrees=0, renderer
const lines = (attr,indices,color,opacity,clippingPlanes)=>{
  const g=new T.BufferGeometry()
  g.setAttribute('position',attr)
  g.setIndex(indices)
  const ob = new T.LineSegments(g,new T.LineBasicMaterial({
    color,transparent:true,opacity,depthWrite:false,clippingPlanes
  }))
  return ob
}

// Use the actual structured edges. No triangle diagonals on the grid overlay.
function lattice(ni,nj,step=1) {
  const ix=[]
  for(let i=0;i<ni;i++)for(let j=0;j<nj;j++){
    const v=i*nj+j
    if(i+1<ni && (j%step===0||j===nj-1))ix.push(v,v+nj)
    if(j+1<nj && (i%step===0||i===ni-1))ix.push(v,v+1)
  }
  return ix
}
function smoothSeam(attr,ni,nj,axis){
  for(let s=0;s<(axis?ni:nj);s++){
    const first=axis?s*nj:s,last=first+(axis?nj-1:(ni-1)*nj)
    const normal=vector().fromBufferAttribute(attr,first).add(vector().fromBufferAttribute(attr,last)).normalize()
    for(const v of [first,last])attr.setXYZ(v,normal.x,normal.y,normal.z)
  }
}
function makeBlock(b){
  const {name,parent,shape:[ni,nj]}=b, key=component(b)
  const [,base,ink]=catalog[key], group=new T.Group()
  const clip=key==='duct'?[plane]:null, plate=key==='plates', near=name.startsWith('starboard_')
  const layer=i=>new T.BufferAttribute(coords.subarray(b.offset+3*i*ni*nj,b.offset+3*(i+1)*ni*nj),3)
  const pos=layer(0), last=layer(b.levels.length-1)
  const part = {b,key,near,group,pos,last}
  parts[key].push(part)
  group.name=name
  ;(b.group==='rotor'?spin:scene).add(group)
  if(key==='boxes'){
    const step=6, level=boxes.indexOf(name)
    const color=['#1c9499','#547eba','#526a88'][level]
    const faces=lattice(ni,nj,step)
    const links=[]
    for(let i=0;i<ni;i++)for(let j=0;j<nj;j++){
      if(((i===0||i===ni-1)&&(j%step===0||j===nj-1)) ||
          ((j===0||j===nj-1)&&(i%step===0||i===ni-1))){
        for(const attr of [pos,last])links.push(attr.getX(i*nj+j),attr.getY(i*nj+j),attr.getZ(i*nj+j))
      }
    }
    const ribs=new T.BufferGeometry().setAttribute('position',new T.Float32BufferAttribute(links,3))
    group.add(lines(pos,faces,color,.43),lines(last,faces,color,.43),
      new T.LineSegments(ribs,new T.LineBasicMaterial({color,transparent:true,opacity:.43,depthWrite:false})))
    part.mid=lines(layer(1),lattice(ni,nj,2),color,.24)
    group.add(part.mid)
    return
  }
  const triangles=[]
  for(let i=0;i<ni-1;i++)for(let j=0;j<nj-1;j++){
    const a=i*nj+j, c=a+nj
    triangles.push(a,c,c+1,a,c+1,a+1)
  }
  const geo = new T.BufferGeometry()
  geo.setAttribute('position',pos)
  geo.setIndex(triangles)
  geo.computeVertexNormals()
  // End patches are open parameter rectangles, even on periodic bodies.
  if(name===parent&&(!plate||name.endsWith('_rim')))smoothSeam(geo.attributes.normal,ni,nj,0)
  if(key==='duct'||key==='ring')smoothSeam(geo.attributes.normal,ni,nj,1)
  const color=parent==='rotor_01'?'#ffcc45':plate&&!name.endsWith('_rim')?'#d5e1ea':base
  const mat=new T.MeshPhongMaterial({color,shininess:key==='wing'?36:25,specular:0x333d46,
    side:T.DoubleSide,polygonOffset:true,polygonOffsetFactor:1.1,polygonOffsetUnits:1.5,clippingPlanes:clip,clipShadows:true})
  const skin=new T.Mesh(geo,mat)
  skin.userData.part=part
  skin.castShadow=skin.receiveShadow=true
  // Keep the full wall surface. Sample the grid on the two small end disks.
  const smallEnd=/^(hub_nose|tail_end)_/.test(name)
  const wire=lines(pos,lattice(ni,nj,smallEnd?5:1),ink,smallEnd?.12:key==='wing'?.42:plate?.25:.34,clip)
  if(near&&!name.endsWith('_inner')){
    part.sparse=lines(pos,lattice(ni,nj,2),ink,.52,clip)
    part.sparse.renderOrder=2
    group.add(part.sparse)
  }
  const outer=lines(last,lattice(ni,nj,smallEnd?5:2),key==='wing'?'#21435d':ink,smallEnd?.18:.45,clip)
  wire.renderOrder=2
  outer.renderOrder=3
  group.add(skin,wire,outer)
  Object.assign(part,{skin,wire,outer})
}
const rows={}
function rowUI(){
  for(const [key,[label,color]] of Object.entries(catalog)){
    const row=document.createElement('div')
    row.className='part'
    row.innerHTML='<button class="solo"><span class="swatch"></span><span class="name"></span><span class="count"></span></button><button class="eye"><svg><use href="#eye"/></svg></button>'
    row.style.setProperty('--color',color)
    row.querySelector('.name').textContent=label
    row.querySelector('.count').textContent=parts[key].length
    const caps=parts[key].filter(({b})=>b.parent!==b.name).length
    row.querySelector('.count').title=parts[key].length+' mesh blocks'+(caps?' including '+caps+' end patches':'')
    const isolate=row.querySelector('.solo'), eye=row.querySelector('.eye')
    isolate.title='Isolate '+label
    isolate.onclick=()=>{
      if(solo===key){restore();return}
      solo=key
      shown=new Set([key])
      select(null);display();fit()
    }
    eye.onclick=()=>{
      solo=null
      if(shown.has(key))shown.delete(key)
      else shown.add(key)
      select(null);display()
      if(key==='boxes'||shown.size===1)fit()
    }
    rows[key]={row,isolate,eye}
    $('parts').append(row)
  }
}
function updateCut(){
  const fraction=Number($('depth').value)/100
  plane.constant=view==='cutaway'&&solo!=='duct'?1.32-2.64*fraction:2
  $('level').textContent=$('depth').value+'%'
  dirty=true
}
function display(){
  const grid=$('grid').checked, outer=$('outer').checked
  const showPlate=shown.has('plates')&&view!=='cutaway'&&!solo
  $('plateToggle').hidden=!showPlate
  const translucent=showPlate&&!$('opaque').checked
  for(const [key,entries] of Object.entries(parts)){
    const active=shown.has(key), {row,isolate,eye}=rows[key]
    row.classList.toggle('dim',!active)
    eye.setAttribute('aria-pressed',active)
    eye.title=(active?'Hide ':'Show ')+catalog[key][0]
    eye.setAttribute('aria-label',eye.title)
    eye.querySelector('use').setAttribute('href',active?'#eye':'#hidden')
    isolate.setAttribute('aria-pressed',solo===key)
    isolate.title=solo===key?'Restore components':'Isolate '+catalog[key][0]
    for(const p of entries){
      p.group.visible=active && !(p.near&&view==='cutaway'&&solo!=='plates')
      if(p.mid){p.mid.visible=grid;continue}
      if(p.near){
        // Keep all three k=0 surfaces. The transparent plate lets clicks reach the fan.
        const mat=p.skin.material
        if(mat.transparent!==translucent){
          mat.transparent=translucent
          mat.opacity=translucent?(p.b.name.endsWith('_rim')?.23:.075):1
          mat.depthWrite=p.skin.castShadow=!translucent
          mat.needsUpdate=true
        }
        if(p.sparse)p.sparse.visible=grid&&translucent
      }
      p.wire.visible=grid&&!(p.near&&translucent)
      p.outer.visible=outer
    }
  }
  $('slice').hidden=view!=='cutaway'||!shown.has('duct')||solo==='duct'
  const notes=[]
  if(!shown.size)notes.push('Show a component or choose Restore.')
  if(showPlate)notes.push(translucent?'The near (starboard) plate is translucent so you can see and select the fan.':
    'Both end plates are opaque. Select a surface to inspect its block.')
  if(solo==='plates')notes.push('Both end plates are opaque for inspection.')
  if(view==='cutaway'&&!solo&&shown.has('plates'))notes.push('The near plate is hidden in this view.')
  if(!$('slice').hidden)notes.push('Move the duct cut to expose the two blade rows.')
  if(shown.has('boxes')&&grid)notes.push('The planes mark the middle layer of each background grid.')
  if(outer&&Object.keys(parts).some(key=>key!=='boxes'&&shown.has(key)))notes.push('Wireframes mark the last layer of the wall grids.')
  if(view==='profile'&&!solo){
    const shape=data.streamlined?'The prescribed profile curves smoothly to a rounded end.':'The tail tapers to a flat exit.'
    notes.push(shape+' Tail length '+data.tailLength+' R · '+data.tailRatio.toFixed(2)+' inlet diameters. The cooling bore is omitted.')
  }
  if(view==='axial'&&!solo&&shown.has('rotor')){
    const overlap=data.chordMarginDeg>0?
      'Projected chords overlap by '+data.chordMarginDeg.toFixed(2)+'° at every station.':
      'The projected blades leave gaps near the tip.'
    notes.push(overlap+' Minimum 3D separation of untrimmed blades is '+data.minAdjacentMM.toFixed(2)+' mm.')
  }
  $('explain').textContent=notes.join(' ')||'The spinner, blades and rotor drum turn together'+(data.banded?' with the outer ring.':'.')
  updateCut()
}
function restore(){
  solo=null
  shown=new Set(Object.keys(parts))
  if(view!=='domain')shown.delete('boxes')
  if(view==='fan'||view==='profile')for(const key of ['wing','duct','plates'])shown.delete(key)
  if(view==='axial')shown=new Set(data.banded?['rotor','ring']:['rotor'])
  $('depth').value='50'
  select(null);display();fit()
}
function preset(key){
  view=key
  if(key==='axial'||key==='profile'){setPlaying(false);angle(0)}
  for(const b of document.querySelectorAll('[data-view]'))b.setAttribute('aria-pressed',key===b.dataset.view)
  restore()
}
const componentHelp=$('componentNote').textContent
const orbitHelp=matchMedia('(pointer:coarse)').matches?'Drag to orbit · Pinch to zoom · Tap a block':$('hint').textContent
function updateHint(){
  $('hint').textContent=view==='axial'&&shown.has('rotor')?projection+(playing?' · Rotating':' · Paused'):orbitHelp
}
function select(p){
  if(selected)selected.skin.material.emissive.set(0)
  selected=p
  const key=p?.key||solo||(view==='axial'&&shown.has('rotor')?'rotor':shown.size===1?[...shown][0]:null)
  const blade=!p||/^(rotor|stator)_\d+$/.test(p.b.parent)
  const angle=blade?data.staggerDeg[key]:null
  const stagger=key==='rotor'&&blade&&projected?'Rotor stagger '+data.rotorStaggerRange.map(a=>a.toFixed(1)+'°').join(' to '):
    Number.isFinite(angle)?(key==='rotor'?'Rotor':'OGV')+' stagger '+(angle>0?'+':'')+angle+'°':''
  $('componentNote').textContent=key==='ring'?'The blade tips lock into this rotating tension ring. Clearance is measured to the fixed casing.':stagger?
    stagger+'. Chord angle from axial, positive toward rotation. '+(key==='rotor'?
      (projected?'Assumed twist. ':'Untwisted blades. ')+projection+'.':'Illustrative, untwisted vanes with no camber.'):
    view==='profile'||key==='rotor'||key==='hub'?'The spinner, drum and blades rotate'+(data.banded?' with the tip ring.':'.')+' The OGVs and tail stay fixed.':
    componentHelp
  $('picked').hidden=!p
  $('hint').hidden=!!p
  updateHint()
  for(const [key,{row}] of Object.entries(rows))row.classList.toggle('picked',key===p?.key)
  if(p){
    p.skin.material.emissive.set(0x664414)
    $('zone').textContent=p.b.name+'  ·  '+(p.b.group==='rotor'?'Rotating':'Fixed')+(stagger?'  ·  '+stagger:'')
    $('dimensions').textContent=p.b.shape.join(' × ')+' nodes  ·  Min. scaled Jacobian '+p.b.minJac.toFixed(4)
    setPlaying(false)
  }
  dirty=true
}
let startPoint
canvas.addEventListener('pointerdown',e=>{startPoint=e.isPrimary&&e.button===0?[e.clientX,e.clientY]:null})
canvas.addEventListener('pointerup',e=>{
  if(!startPoint||Math.hypot(e.clientX-startPoint[0],e.clientY-startPoint[1])>4)return
  const box=canvas.getBoundingClientRect(), ray=new T.Raycaster()
  ray.setFromCamera({x:2*(e.clientX-box.left)/box.width-1,y:1-2*(e.clientY-box.top)/box.height},camera)
  const list=Object.values(parts).flat().filter(p=>p.skin&&!p.skin.material.transparent&&p.group.visible).map(p=>p.skin)
  const hit=ray.intersectObjects(list,false).find(h=>h.object.userData.part.key!=='duct'||plane.distanceToPoint(h.point)>=0)
  select(hit?.object.userData.part||null)
})

let halfHeight=3
const heading={installed:[-1,-.415,.31],cutaway:[-.52,-1,.15],fan:[-1,-.68,.32],axial:[-1,0,0],profile:[0,-1,0],domain:[-1,-.72,.6]}
function fit(){
  const direction=vector(...heading[shown.has('boxes')?'domain':solo?'fan':view]).normalize()
  const right=vector().crossVectors(camera.up,direction).negate().normalize()
  const up=vector().crossVectors(right,direction).normalize()
  let l=Infinity,r=-Infinity,b=Infinity,t=-Infinity
  const v=vector()
  for(const p of Object.values(parts).flat()){
    if(!p.group.visible)continue
    for(const buf of (p.mid||$('outer').checked)?[p.pos,p.last]:[p.pos]){
      for(let i=0;i<buf.count;i++){
        v.fromBufferAttribute(buf,i)
        const x=v.dot(right),y=v.dot(up)
        l=Math.min(l,x);r=Math.max(r,x);b=Math.min(b,y);t=Math.max(t,y)
      }
    }
  }
  if(!isFinite(l))return
  orbit.target.copy(right).multiplyScalar((l+r)/2).addScaledVector(up,(t+b)/2)
  camera.position.copy(orbit.target).addScaledVector(direction,48)
  const aspect=canvas.clientWidth/canvas.clientHeight
  halfHeight=Math.max((r-l)/aspect,t-b)*.5
  const pad=canvas.clientHeight<540?1.36:1.27
  halfHeight*=pad
  camera.zoom=1
  resize();orbit.update()
}
function resize(){
  const {clientWidth:w,clientHeight:h}=canvas
  if(!h||!w)return
  renderer.setSize(w,h,false)
  camera.left=-(camera.right=halfHeight*w/h)
  camera.bottom=-(camera.top=halfHeight)
  camera.updateProjectionMatrix()
  dirty=true
}
function zoom(factor){
  camera.zoom=T.MathUtils.clamp(camera.zoom*factor,orbit.minZoom,orbit.maxZoom)
  camera.updateProjectionMatrix()
  dirty=true
}
function axes(){
  const rotation=camera.quaternion.clone().invert()
  $('axes').innerHTML=['X','Y','Z'].map((axis,i)=>{
    const v=vector().setComponent(i,1).applyQuaternion(rotation)
    const color=['#c45138','#13857b','#266cc2'][i]
    return '<path d="M50 50l'+(v.x*30)+' '+(-v.y*30)+'" stroke="'+color+'" stroke-width="2.4"/>'+
      '<text x="'+(50+v.x*42)+'" y="'+(50-v.y*42)+'" fill="'+color+'">'+axis+'</text>'
  }).join('')+'<circle cx="50" cy="50" r="3" fill="#51667a" stroke="none"/>'
}
function setPlaying(on){
  playing=on
  updateHint()
  const title=on?'Pause':'Play'
  $('play').setAttribute('aria-label',title)
  $('play').title=title+' rotor motion'
  $('play').querySelector('use').setAttribute('href',on?'#pauseIcon':'#playIcon')
}
function angle(a){
  degrees=a;spin.rotation.x=T.MathUtils.degToRad(a)
  $('angle').value=degrees.toFixed(1)
  $('value').textContent=degrees.toFixed(1)+'°'
  dirty=true
}
function setupTipSection(){
  const dialog=$('tipDialog'),slider=$('tipLayer')
  const nu=$('wallNu'),utau=$('wallUtau'),mode=$('wallMode')
  mode.hidden=!data.sizing
  if(data.sizing){
    nu.value=data.sizing.nu
    utau.value=Number(data.sizing.uTau.toPrecision(4))
    mode.value='sizing'
  }
  let row='rotor',resume=false
  function estimate(){
    const refined=mode.value==='sizing'
    const distances=refined?data.sizing.distances:data.firstCellNormalM
    $('wallModel').textContent=(refined?'Separate one-frame design mesh. ':'Five-frame preview mesh. ')+
      (data.sizing?'Inputs initially use the 04F XH1 flat-plate estimate at 137 m/s.':'')
    const v=nu.valueAsNumber,u=utau.valueAsNumber
    const zones=row==='rotor'?[['Rotor skin',distances.rotor_01]]:[['OGV skin',distances.stator_01]]
    if(row==='rotor' && distances.rotor_01_tip)zones.unshift(['Rotor tip',distances.rotor_01_tip])
    if(row==='rotor' && distances.rotor_ring)zones.push(['Outer ring',distances.rotor_ring])
    const incomplete=[nu,utau].some(input=>!input.value)
    const invalid=[nu,utau].some(input=>input.validity.badInput || (input.value && !(input.valueAsNumber>0)))
    const valid=!incomplete && !invalid && Number.isFinite(1e6*v/u) && 1e6*v/u>0 &&
      zones.every(([,d])=>Number.isFinite(d*u/v) && d*u/v>0)
    const show=x=>Number(x.toPrecision(3)).toString()
    $('wallRows').innerHTML=zones.map(([name,d])=>
      '<tr><th scope="row">'+name+'</th><td>'+show(d*1e6)+'</td><td>'+(valid?show(d*u/v):'—')+'</td></tr>'
    ).join('')
    $('wallTarget').textContent=valid?'Wall-resolved reference at y+ = 1 · d ≈ '+show(1e6*v/u)+' µm':
      invalid||!incomplete?'Enter two positive values within range.':'Wall-resolved reference · y+ = 1'
  }
  mode.onchange=nu.oninput=utau.oninput=estimate
  function draw(){
    const cut=data.tipSlices[row],n=cut.length-1,max=cut[0].length-1
    slider.max=max
    const k=Number(slider.value)
    for(const tab of dialog.querySelectorAll('[data-tip]'))tab.setAttribute('aria-pressed',tab.dataset.tip===row)
    const point=([x,y])=>[360+184*x,183-184*y]
    const path=nodes=>'M'+nodes.map(point).join('L')
    const plane=i=>cut.map(points=>points[i])
    const traces=points=>'<path d="'+path(points)+'"/>'
    const wall=plane(0),active=plane(k)
    // Keep the last full span cell. The SVG viewport clips its long sides.
    const parts=[
      '<path d="'+path(wall)+'Z" fill="'+(row==='rotor'?'#ffe2ba':'#cbe3ff')+'" stroke="none"/>',
      '<g stroke="#7791a5">'+cut.map(traces).join('')+
        cut[0].map((_,i)=>traces(plane(i))).join('')+'</g>',
      '<g stroke="#18384c" stroke-width="2.5">'+traces(wall)+'</g>',
      '<g stroke="#007b78" stroke-width="3.5">'+traces(active)+'</g>',
      '<text x="360" y="37">Tip cap</text><text x="360" y="226">Solid</text>',
      '<text x="97" y="37">Skin</text><text x="623" y="37">Skin</text>',
      '<path d="M314 270v6h92v-6" stroke="#152d42"/><text x="360" y="306">0.5 mm</text>'
    ]
    for(const side of [1,n-1]){
      const [x,y]=point(active[side])
      parts.push('<circle cx="'+x+'" cy="'+y+'" r="6" fill="#007b78" stroke="white" stroke-width="2"/>')
    }
    $('tipPlot').innerHTML=parts.join('')
    $('tipIndex').textContent='k = '+k+' / '+max
    $('tipNote').textContent='The dots mark shared nodes at both seams. '+(row==='stator'?
      'The OGV tip is embedded in the casing. Check y+ on the exposed vane skin only.':
      data.firstCellNormalM.rotor_01_tip?'The rotor tip faces the clearance. The minimum rotor gap across the five frames is '+data.minRotorGapMM.toFixed(3)+' mm.':
      'This section omits the rotating ring that encloses the tip. Minimum ring-to-case gap '+data.minRotorGapMM.toFixed(3)+' mm.')
  }
  function open(){
    row=(selected?.key||solo)==='stator'?'stator':'rotor'
    resume=playing
    setPlaying(false)
    draw()
    estimate()
    dialog.showModal()
  }
  for(const tab of dialog.querySelectorAll('[data-tip]'))tab.onclick=()=>{row=tab.dataset.tip;draw();estimate()}
  slider.oninput=draw
  $('tipSection').onclick=open
  $('tipClose').onclick=()=>dialog.close()
  dialog.onclose=()=>setPlaying(resume)
  if(location.hash==='#tip')open()
}
function start(){
  renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:true,powerPreference:'low-power'})
  renderer.setPixelRatio(Math.min(devicePixelRatio,1.8))
  renderer.localClippingEnabled=true
  renderer.shadowMap.enabled=true
  renderer.shadowMap.type=T.PCFSoftShadowMap
  const key=new T.DirectionalLight(0xfff6e9,2.1)
  key.position.set(-6,-4,8)
  key.castShadow=true
  key.shadow.mapSize.set(1024,1024)
  Object.assign(key.shadow.camera,{left:-4,right:4,top:4,bottom:-4,near:.5,far:20})
  key.shadow.normalBias=.008
  key.shadow.bias=-.00016
  const rim=new T.DirectionalLight(0xdceefa,1.35)
  rim.position.set(2,4,4)
  const fill=new T.DirectionalLight(0xeaf6ff,.9)
  fill.position.set(-5,1,-1)
  scene.add(key,rim,fill,new T.HemisphereLight(0xfafcff,0xcbd9e9,1.7))
  data.blocks.forEach(makeBlock)
  rowUI()
  orbit.addEventListener('change',()=>{dirty=true;axes()})
  for(const b of document.querySelectorAll('[data-view]'))b.onclick=()=>preset(b.dataset.view)
  $('depth').oninput=()=>{select(null);updateCut()}
  $('play').onclick=()=>setPlaying(!playing)
  $('angle').oninput=()=>{setPlaying(false);angle(Number($('angle').value))}
  $('restore').onclick=restore
  $('clear').onclick=()=>select(null)
  $('home').onclick=fit
  $('plus').onclick=()=>zoom(1.25)
  $('minus').onclick=()=>zoom(.8)
  $('grid').onchange=$('outer').onchange=display
  $('opaque').onchange=()=>{select(null);display()}
  document.addEventListener('keydown',e=>{
    if($('tipDialog').open)return
    if(e.key==='Escape')select(null)
    if(['INPUT','SELECT','BUTTON','A'].includes(e.target.tagName))return
    if(e.code==='Space'){e.preventDefault();setPlaying(!playing)}
    if(e.key==='r'||e.key==='R')fit()
    if(e.key==='+'||e.key==='=')zoom(1.25)
    if(e.key==='-')zoom(.8)
  })
  preset(location.hash==='#axial'?'axial':location.hash==='#profile'?'profile':'installed');setPlaying(playing);axes()
  setupTipSection()
  new ResizeObserver(()=>fit()).observe($('stage'))
  let previous=0
  function tick(now){
    const dt=Math.min(100,now-previous)/1000
    previous=now
    if(playing)angle((degrees+dt*45*Number($('speed').value))%360)
    if(dirty){renderer.render(scene,camera);dirty=false}
    requestAnimationFrame(tick)
  }
  tick(0);$('loading').hidden=true
}
try{start()}catch(error){
  $('loading').textContent='The 3D view needs WebGL 2. Enable graphics acceleration or try a different browser.'
  console.error(error)
}
