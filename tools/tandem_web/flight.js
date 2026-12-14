// Solver (x,y,z) -> Three.js (x,z,-y). The wing vertices deform in box
// coordinates before the entire box follows a level, constant-speed turn.
import * as T from 'three'

export const GROUND_Y = -1.22
export const GUST_MS = 150
export const PIVOT = .575
export const HALF_LENGTH = 1.325
export const HALF_HEIGHT = .65
export const HALF_SPAN = 1.20
export const ARC_LENGTH = 2.25
export const TURN = Math.PI/6
export const SIZE = [37,25,15]
const [ni,nj,nk]=SIZE
const node=(i,j,k)=>i+ni*(j+nj*k)

export function createRig(localFrame) {
  const rig = new T.Group()
  rig.name = 'Moving domain'
  rig.add(localFrame)
  localFrame.position.x = -PIVOT
  return rig
}

export function setPose(rig, ms) {
  const progress=ms/GUST_MS, angle=TURN*progress, radius=ARC_LENGTH/TURN
  // The leading edge points toward local -X, tangent to the centreline.
  rig.rotation.set(0,-angle,0)
  rig.position.set(.85-radius*Math.sin(angle),0,1.12-radius*(1-Math.cos(angle)))
  rig.updateMatrix()
  return {turn:angle*180/Math.PI,travel:ARC_LENGTH*progress}
}

// This is only a reference-frame change. Downloads always use ground coordinates.
export function setFrame(world,rig,follow){
  world.matrixAutoUpdate=false
  if(follow)world.matrix.copy(rig.matrix).invert()
  else world.matrix.identity()
  world.matrixWorldNeedsUpdate=true
}

export function groundGrid(rig){
  const out=new Float64Array(ni*nj*nk*3)
  const v=new T.Vector3()
  rig.updateMatrix()
  for(let j=0;j<nj;j++){
    const span=HALF_SPAN*(2*j/(nj-1)-1)
    for(let i=0;i<ni;i++){
      v.set(HALF_LENGTH*(2*i/(ni-1)-1),0,-span).applyMatrix4(rig.matrix)
      for(let k=0;k<nk;k++){
        const q=3*node(i,j,k)
        out[q]=v.x
        out[q+1]=-v.z
        out[q+2]=GROUND_Y+k*(HALF_HEIGHT-GROUND_Y)/(nk-1)
      }
    }
  }
  return out
}

export function plot3d(coords){
  const lines=['1',SIZE.join(' ')]
  for(let component=0;component<3;component++){
    const row=[]
    for(let n=component;n<coords.length;n+=3){
      row.push(coords[n].toExponential(15))
      if(row.length===6){lines.push(row.join(' '));row.length=0}
    }
    if(row.length)lines.push(row.join(' '))
  }
  return lines.join('\n')+'\n'
}

// Work in the domain's local coordinates. The camera transform is irrelevant.
const localGrid=groundGrid(new T.Group())
export function cylinderCut(rig,p,mask=new Uint8Array(ni*nj*nk)){
  const center=new T.Vector3(p.x,0,-p.y).applyMatrix4(rig.matrix.clone().invert())
  const x=center.x,y=-center.z, r2=p.radius*p.radius
  const dx=Math.abs(x)-HALF_LENGTH, dy=Math.abs(y)-HALF_SPAN
  const outside=Math.hypot(Math.max(dx,0),Math.max(dy,0))>p.radius
  const state=outside?'Outside':Math.max(dx,dy)<=-p.radius?'Inside':'Entering'
  const bottom=p.ground_z,top=bottom+p.height
  mask.fill(1)
  let blanked=0
  // Each vertical column has one horizontal position for all k.
  if(!outside)for(let q=0;q<ni*nj;q++){
    if((localGrid[3*q]-x)**2+(localGrid[3*q+1]-y)**2>r2)continue
    for(let a=q;a<mask.length;a+=ni*nj){
      const z=localGrid[3*a+2]
      if(z>=bottom && z<=top){mask[a]=0;blanked++}
    }
  }
  return {mask,blanked,state,x,y,r2,bottom,top}
}

export function iblank(mask){
  const rows=[]
  for(let a=0;a<mask.length;a+=ni)rows.push(mask.subarray(a,a+ni).join(' '))
  return rows.join('\n')+'\n'
}

// Also suppress grazing edges whose endpoints both fall outside the solid.
function crossesSolid(a,b,cut){
  if(!cut.mask[a]||!cut.mask[b])return true
  const i=3*a,j=3*b
  if(localGrid[i+2]>cut.top || localGrid[j+2]<cut.bottom)return false
  // Local edges run in the positive i, j or k direction.
  const dx=Math.max(localGrid[i]-cut.x,cut.x-localGrid[j],0)
  const dy=Math.max(localGrid[i+1]-cut.y,cut.y-localGrid[j+1],0)
  return dx*dx+dy*dy<=cut.r2
}

export function addBlock(){
  const block=new T.Group()
  block.name='Moving background grid'
  const xyz=localGrid
  const wires=[]
  const display=new T.BufferAttribute(new Float32Array(xyz.length),3)
  for(let n=0;n<xyz.length;n+=3)display.setXYZ(n/3,xyz[n],xyz[n+2],-xyz[n+1])
  const base=[],sides=[],outline=[]
  // Draw the actual floor nodes plus selected coordinate lines on the sides.
  for(let j=0;j<nj;j++)for(let i=0;i<ni;i++){
    const a=node(i,j,0)
    if(i>0)base.push(a-1,a)
    if(j>0)base.push(a-ni,a)
  }
  for(let k=0;k<nk;k++){
    const end=k===0||k===nk-1
    for(let j=0;j<nj;j++)for(let i=0;i<ni;i++){
      const u=i===0||i===ni-1, v=j===0||j===nj-1
      if(!u&&!v)continue
      const a=node(i,j,k)
      if(k>0 && ((u&&j%6===0)||(v&&i%6===0))){
        const edges=u&&v?outline:sides
        edges.push(a-ni*nj,a)
      }
      if(!end && k%2!==0)continue
      const edges=end?outline:sides
      if(i>0&&v)edges.push(a-1,a)
      if(j>0&&u)edges.push(a-ni,a)
    }
  }
  function wire(indices,color,opacity){
    const geo=new T.BufferGeometry().setAttribute('position',display).setIndex(indices)
    geo.index.setUsage(T.DynamicDrawUsage)
    wires.push({geo,indices})
    const obj=new T.LineSegments(geo,new T.LineBasicMaterial({color,transparent:true,opacity,depthWrite:false}))
    obj.frustumCulled=false
    block.add(obj)
  }
  wire(base,0x356a90,.60)
  wire(sides,0x517b98,.23)
  wire(outline,0x2c5977,.80)
  const mask=new Uint8Array(ni*nj*nk)
  function update(rig,p){
    const cut=cylinderCut(rig,p,mask)
    for(const {geo,indices} of wires){
      let n=0
      for(let i=0;i<indices.length;i+=2){
        const a=indices[i],b=indices[i+1]
        if(cut.state!=='Outside'&&crossesSolid(a,b,cut))continue
        geo.index.array[n++]=a
        geo.index.array[n++]=b
      }
      geo.setDrawRange(0,n)
      geo.index.needsUpdate=true
    }
    return cut
  }
  return {block,update}
}
