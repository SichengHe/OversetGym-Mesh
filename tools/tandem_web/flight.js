// Solver (x,y,z) -> Three.js (x,z,-y). The wing vertices deform in box
// coordinates before the entire box follows a level, constant-speed turn.
import * as T from 'three'

export const GROUND_Y = -1.22
export const GUST_MS = 150
export const PIVOT = .575
export const HALF_HEIGHT = .65
export const HALF_SPAN = 1.20
export const ARC_LENGTH = 2.25
export const TURN = Math.PI/6
export const SIZE = [37,25,15]
const [ni,nj,nk]=SIZE
const node=(i,j,k)=>i+ni*(j+nj*k)

export function createRig(localFrame) {
  const rig = new T.Group()
  rig.name = 'Sliding block'
  rig.add(localFrame)
  localFrame.position.x = -PIVOT
  return rig
}

export function setPose(rig, ms) {
  const progress=ms/GUST_MS, angle=TURN*progress, radius=ARC_LENGTH/TURN
  // The leading edge points toward local -X, tangent to the centreline.
  rig.rotation.set(0,-angle,0)
  rig.position.set(1.70-radius*Math.sin(angle),0,-.18-radius*(1-Math.cos(angle)))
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
      v.set(-.75+2.65*i/(ni-1)-PIVOT,0,-span).applyMatrix4(rig.matrix)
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

export function addBlock(){
  const block=new T.Group()
  block.name='Sliding background'
  const xyz=groundGrid(new T.Group())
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
    const obj=new T.LineSegments(geo,new T.LineBasicMaterial({color,transparent:true,opacity,depthWrite:false}))
    obj.frustumCulled=false
    block.add(obj)
  }
  wire(base,0x356a90,.60)
  wire(sides,0x517b98,.23)
  wire(outline,0x2c5977,.80)
  return block
}
