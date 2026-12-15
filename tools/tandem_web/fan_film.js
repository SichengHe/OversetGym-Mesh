// Orthographic views of the actual wall nodes. Only assembly offsets, camera,
// section planes and the prescribed rigid rotation change during the film.
import * as T from 'three'

import {W,H,drawing as figure,pose,step,slant,traceStation} from './fan_camera.js'

const ink='#143247', teal='#007678'
const image = async src => { const el = new Image(); el.src=src; await el.decode(); return el }

function geometry(block, coords) {
  const [ni,nj]=block.shape, n=ni*nj
  const p=new T.BufferAttribute(coords.subarray(block.offset,block.offset+3*n),3)
  const faces=[],edges=[]
  for(let i=0;i<ni;i++) for(let j=0;j<nj;j++){
    const a=i*nj+j, b=a+nj
    if(i+1<ni && j+1<nj) faces.push(a,b,b+1,a,b+1,a+1)
    if(i+1<ni) edges.push(a,b)
    if(j+1<nj) edges.push(a,a+1)
  }
  const skin=new T.BufferGeometry().setAttribute('position',p).setIndex(faces)
  skin.computeVertexNormals()
  // Average the lighting normals at a duplicated circumference seam.
  const normals=skin.attributes.normal, v=new T.Vector3(), w=new T.Vector3()
  for(let j=0;j<nj;j++){
    const b=n-nj+j
    if(v.fromBufferAttribute(p,j).distanceToSquared(w.fromBufferAttribute(p,b))>1.e-12) continue
    v.fromBufferAttribute(normals,j).add(w.fromBufferAttribute(normals,b)).normalize()
    normals.setXYZ(j,v.x,v.y,v.z); normals.setXYZ(b,v.x,v.y,v.z)
  }
  return [skin,new T.BufferGeometry().setAttribute('position',p).setIndex(edges)]
}

function model(data){
  const coords=new Float32Array(Uint8Array.from(atob(data.positions),c=>c.charCodeAt(0)).buffer)
  const world=new T.Scene(), rotor=new T.Group(), vanes=new T.Group(), nose=new T.Group(), casing=new T.Group()
  const cut=new T.Plane(new T.Vector3(0,1,0)), sweep=new T.Plane(new T.Vector3(-1,0,0))
  const fairing=new T.Group()
  vanes.add(fairing)
  world.add(rotor,vanes,casing)
  rotor.add(nose)
  const grids=[]
  for(const b of data.blocks){
    const n=b.name
    if(['core','passage','background'].includes(n))continue
    const isSpinner=n.startsWith('hub'), band=n==='rotor_ring', tail=n.startsWith('tail')
    const group=isSpinner?nose:b.group==='rotor'?rotor:tail?fairing:b.group==='stator'?vanes:casing
    const mounting=group===casing
    const color=band?0xc67a1f:isSpinner?0xf39a4c:group===rotor?0xe87b28:
      tail?0x19b5aa:group===vanes?0x3882cc:n.startsWith('port_')?0xead3c7:n==='duct'?0xbcd4e0:0x77abbc
    const [skin,lines]=geometry(b,coords)
    const material=new T.MeshPhongMaterial({color,side:T.DoubleSide,shininess:27,specular:0x364351,
      polygonOffset:true,polygonOffsetFactor:1.5,polygonOffsetUnits:1,clippingPlanes:mounting?[cut]:null})
    group.add(new T.Mesh(skin,material))
    const fine=/^(hub_nose|tail_end)_/.test(n)
    const wire=new T.LineSegments(lines,new T.LineBasicMaterial({color:tail?0x034740:0x122a3c,
      transparent:true,opacity:fine?.23:mounting||band?.32:.49,depthWrite:false,clippingPlanes:mounting?[cut]:[sweep]}))
    grids.push(wire)
    group.add(wire)
  }
  for(const [color,intensity,x,y,z] of [[0xfff5e9,2.05,-6,-5,8],[0xdff3ff,1.55,2,5,4],[0xeaf6ff,.8,-4,1,-1]]){
    const lamp=new T.DirectionalLight(color,intensity)
    lamp.position.set(x,y,z)
    world.add(lamp)
  }
  world.add(new T.HemisphereLight(0xf7fbff,0xbfcfdc,1.75))
  return {world,rotor,nose,vanes,fairing,casing,sweep,cut,grids}
}

// A discontinuity in the visible surface normal gives a view-dependent CAD
// outline, including silhouettes. No tracing or warping of the patent image.
function outlinePass(renderer){
  const target=new T.WebGLRenderTarget(W,H,{samples:4})
  const front=new T.Plane(new T.Vector3(-1,0,-slant).normalize())
  const normal=new T.MeshNormalMaterial({side:T.DoubleSide,clippingPlanes:[front]})
  const plane=new T.Scene(), view=new T.OrthographicCamera(-1,1,1,-1,0,1)
  plane.add(new T.Mesh(new T.PlaneGeometry(2,2),new T.ShaderMaterial({
    uniforms:{source:{value:target.texture}, pixel:{value:new T.Vector2(1/W,1/H)}},
    vertexShader:'varying vec2 p; void main(){p=uv; gl_Position=vec4(position.xy,0.,1.);}',
    fragmentShader:`varying vec2 p; uniform sampler2D source; uniform vec2 pixel;
      void main(){
        vec4 c=texture2D(source,p);
        vec4 x=texture2D(source,p+vec2(pixel.x,0.))-texture2D(source,p-vec2(pixel.x,0.));
        vec4 y=texture2D(source,p+vec2(0.,pixel.y))-texture2D(source,p-vec2(0.,pixel.y));
        // Keep the visible centre of even a one-pixel blade edge.
        float silhouette=max(abs(c.a-texture2D(source,p+vec2(pixel.x,0.)).a),
                             abs(c.a-texture2D(source,p+vec2(0.,pixel.y)).a));
        float edge=smoothstep(.095,.32,max(silhouette,max(length(x),length(y))));
        vec3 base=mix(vec3(.88,.92,.94),vec3(.995),c.z*.85+c.y*.15);
        // Canvas compositing requires premultiplied alpha, even off the model.
        float alpha=max(c.a,edge);
        gl_FragColor=vec4(alpha*mix(base,vec3(.035,.21,.28),edge),alpha);
      }`
  })))
  return (scene,camera,station)=>{
    front.constant=station/Math.hypot(1,slant)
    scene.overrideMaterial=normal
    renderer.setRenderTarget(target)
    renderer.render(scene,camera)
    scene.overrideMaterial=null
    renderer.setRenderTarget(null)
    renderer.render(plane,view)
  }
}

window.makeFilm=async(data,source,brand)=>{
  const [drawing,logo]=await Promise.all([image(source),image(brand)])
  const c=document.createElement('canvas')
  c.width=W;c.height=H
  const ctx=c.getContext('2d',{alpha:false})
  const renderer=new T.WebGLRenderer({alpha:true,antialias:true,preserveDrawingBuffer:true})
  renderer.setSize(W,H); renderer.localClippingEnabled=true
  const parts=model(data)
  const {world,casing,cut,sweep,grids}=parts
  if(drawing.width!==figure.width||drawing.height!==figure.height)throw Error('Uncalibrated reference crop')
  const camera=new T.OrthographicCamera(-1,1,1,-1,.1,100)
  const outline=outlinePass(renderer)
  function text(str,x,y,size,weight=500,color=ink,align='left',face='Arial'){
    ctx.fillStyle=color; ctx.textAlign=align; ctx.font=weight+' '+size+'px '+face
    ctx.fillText(str,x,y)
  }
  function intro(t){
    const {x,y,scale}=figure
    ctx.save()
    ctx.globalAlpha=(1-.73*step(t,1.52,2.43))*(1-step(t,3.41,3.84))
    ctx.drawImage(drawing,x,y,drawing.width*scale,drawing.height*scale)
    ctx.globalAlpha=1-step(t,2.75,3.82)
    text('JETFOIL',1230,390,30,700,teal)
    text('From drawing',1226,493,78,700)
    text('to mesh',1226,578,78,700)
    ctx.fillStyle=teal; ctx.fillRect(1232,631,91,5)
    text('A ducted fan in a wing',1230,705,39,400,'#476374')
    ctx.restore()
  }
  const titles=[
    [0,'Reference drawing','Whisper Aero    /    US 12,291,977 B2    /    Figure 2A','Exploded view'],
    [3.85,'Geometry','Prescribed centrebody profile    /    Rounded spinner and tail','Illustrative model'],
    [6.65,'Surface mesh','Surface grid lines follow the exported wall nodes.','45 rotor blades    /    28 fixed vanes'],
    [10.65,'Rotor motion','The spinner, blades and outer ring turn together.','One turn in 8 s'],
    [14.95,'Installed fan','Cutaway    /    Wing, duct and end plates','270 blocks    /    535,920 cells']
  ]
  function overlay(t){
    const k=titles.findLastIndex(([a])=>a<=t)
    const [start,title,note,stats]=titles[k]
    ctx.drawImage(logo,60,39,336,336*140/820)
    ctx.strokeStyle='#cedce3';ctx.lineWidth=2
    for(const y of [122,962]){
      ctx.beginPath();ctx.moveTo(74,y);ctx.lineTo(1846,y);ctx.stroke()
    }
    ctx.save()
    ctx.globalAlpha=(k?step(t,start,start+.27):1)*(k<4?1-step(t,titles[k+1][0]-.24,titles[k+1][0]):1)
    text('0'+(k+1),1828,83,34,700,teal,'right','monospace')
    text(title,1753,83,36,600,ink,'right')
    text(note,76,1030,30,400,'#405b6c')
    text(stats,1844,1030,30,600,ink,'right')
    ctx.restore()
    ctx.fillStyle=teal;ctx.fillRect(74,960,1772*t/19,4)
  }
  window.filmFrame=(t,still=false)=>{
    const {half,target,mount}=pose(t,camera,parts)
    const solid=step(t,4.75,6.4)
    casing.visible=mount>0
    const cutProgress=step(t,14.9,18.45)
    cut.normal.set(-.28*(1-cutProgress),1,0).normalize()
    cut.constant=-2.05+2.09*cutProgress
    const reveal=step(t,6.9,10.32)
    sweep.constant=-.84+2.96*reveal
    for(const g of grids)g.visible=reveal>0
    ctx.fillStyle='white';ctx.fillRect(0,0,W,H)
    if(t<3.82)intro(t)
    if(t>1.48&&solid<1){
      outline(world,camera,traceStation(t))
      ctx.drawImage(renderer.domElement,0,0)
    }
    if(solid>0){
      renderer.render(world,camera)
      ctx.globalAlpha=solid;ctx.drawImage(renderer.domElement,0,0);ctx.globalAlpha=1
    }
    if(reveal>0&&reveal<1){
      const px=W/2+(sweep.constant-target.x)*H/(2*half)
      ctx.save(); ctx.globalAlpha=.8*step(reveal,0,.1)*(1-step(reveal,.9,1))
      ctx.strokeStyle=teal;ctx.lineWidth=2;ctx.setLineDash([6,7])
      ctx.beginPath();ctx.moveTo(px,140);ctx.lineTo(px,939);ctx.stroke()
      ctx.fillStyle=teal;ctx.fillRect(px-6,140,12,7);ctx.fillRect(px-6,932,12,7);ctx.restore()
    }
    overlay(t)
    // Catch invalid alpha in the normal pass before encoding a dark flash.
    if(t<6.4&&ctx.getImageData(24,540,1,1).data[0]<250)throw Error('Dark background at '+t+' s')
    return c.toDataURL(still?'image/png':'image/jpeg',.98)
  }
}
