import assert from 'node:assert/strict'
import test from 'node:test'
import {readFileSync} from 'node:fs'
import {parseGrid, cylinderScene} from './cylinder.js'
import * as T from 'three'
import {groundGrid,plot3d,SIZE,createRig,setPose,GUST_MS,GROUND_Y,HALF_HEIGHT,HALF_SPAN,HALF_LENGTH,PIVOT,setFrame,cylinderCut,addBlock,iblank} from './flight.js'

const folder=new URL('../../examples/ground_cylinder/run/',import.meta.url)
const manifest=JSON.parse(readFileSync(new URL('manifest.json',folder),'utf8'))
const p=manifest.settings

test('Cylinder surfaces and axial section use the verified Plot3D coordinates',()=>{
  const data=readFileSync(new URL(manifest.snapshots[0].file,folder),'utf8')
  const blocks=parseGrid(data,manifest)
  assert.equal(blocks.reduce((n,b)=>n+(b.ni-1)*(b.nj-1)*(b.nk-1),0),manifest.cells)
  const {model,cut}=cylinderScene(blocks,p)
  for(const o of [...model.children,...cut.children]){
    const vertices=o.geometry.attributes.position
    assert.ok(vertices.array.every(Number.isFinite))
    if(cut.children.includes(o)&&o.isLineSegments){
      for(let i=0;i<vertices.count;i++){
        const x=vertices.getX(i),y=vertices.getY(i),z=vertices.getZ(i)
        assert.ok(Math.abs(z+p.y)<1e-6)
        assert.ok(y>=p.ground_z+p.height-1e-6 || Math.abs(x-p.x)>=p.radius-1e-6)
      }
    }
  }
  const first=blocks[0].point(10,0,0)
  assert.ok(Math.abs(first[0]-p.x-p.radius)<1e-10)
  assert.ok(Math.abs(first[1]-GROUND_Y)<1e-10)
  assert.ok(Math.abs(first[2]+p.y)<1e-10)
})

const [ni,nj,nk]=SIZE
const plane=ni*nj
const point=(a,n)=>new T.Vector3().fromArray(a,3*n)

test('The default browser export and NumPy replay agree',()=>{
  const rig=createRig(new T.Group())
  setPose(rig,45)
  const xyz=groundGrid(rig)
  const baseline=readFileSync(new URL('../../examples/sliding_block/run/mesh_000.xyz',import.meta.url),'utf8')
  const parse=s=>s.trim().split(/\s+/).map(Number)
  const actual=parse(plot3d(xyz)), reference=parse(baseline)
  assert.equal(actual.length,reference.length)
  assert.ok(actual.every((value,i)=>Math.abs(value-reference[i])<1e-12))
  const mask=readFileSync(new URL('../../examples/sliding_block/run/mesh_000.iblank',import.meta.url),'utf8')
  assert.equal(iblank(cylinderCut(rig,p).mask),mask)
})

test('Rigid arc motion keeps the grid level, orthogonal and on the ground',()=>{
  const frame=new T.Group(), rig=createRig(frame)
  for(let step=0;step<=40;step++){
    const {turn,travel}=setPose(rig,GUST_MS*step/40)
    assert.ok(Math.abs(turn-30*step/40)<1e-12)
    assert.ok(Math.abs(travel-2.25*step/40)<1e-12)
    const xyz=groundGrid(rig)
    const origin=point(xyz,0)
    const dx=point(xyz,ni-1).sub(origin), dy=point(xyz,plane-ni).sub(origin)
    assert.ok(Math.abs(dx.length()-2.65)<1e-12)
    assert.ok(Math.abs(dy.length()-2.4)<1e-12)
    assert.ok(Math.abs(dx.dot(dy))<1e-12)
    assert.ok(dx.clone().cross(dy).z>0)
    for(let q=0;q<plane*nk;q++){
      const z=GROUND_Y+Math.floor(q/plane)*(HALF_HEIGHT-GROUND_Y)/(nk-1)
      assert.equal(xyz[3*q+2],z)
      const base=q%plane
      assert.equal(xyz[3*q],xyz[3*base])
      assert.equal(xyz[3*q+1],xyz[3*base+1])
    }
    // The box centre must move toward the local leading edge.
    const angle=turn*Math.PI/180
    const forward=new T.Vector3(-Math.cos(angle),Math.sin(angle),0)
    assert.ok(Math.abs(dx.dot(forward)+2.65)<1e-12)
  }
})

test('The moving domain sweeps over the wall and encloses the full cylinder grid',()=>{
  const rig=createRig(new T.Group())
  const at=ms=>{setPose(rig,ms);return cylinderCut(rig,p)}
  assert.ok(at(0).x+p.outer_radius < -HALF_LENGTH)
  assert.equal(at(37.6).state,'Outside')
  assert.equal(at(37.8).state,'Entering')
  assert.equal(at(70.6).state,'Entering')
  assert.equal(at(70.7).state,'Inside')
  for(let ms=88.1;ms<=150;ms+=.1){
    const {x,y}=at(ms)
    assert.ok(Math.abs(x)+p.outer_radius<HALF_LENGTH)
    assert.ok(Math.abs(y)+p.outer_radius<HALF_SPAN)
  }
  assert.ok(p.ground_z+p.height+p.cap_height<HALF_HEIGHT)
  assert.deepEqual([0,45,75,105,150].map(ms=>at(ms).blanked),[0,35,140,150,145])
})

test('All domain nodes match the ground-coordinate solid test, and blanked edges stay hidden',()=>{
  const rig=createRig(new T.Group()),domain=addBlock()
  for(let frame=0;frame<=40;frame++){
    setPose(rig,frame*GUST_MS/40)
    const xyz=groundGrid(rig)
    const {mask}=domain.update(rig,p)
    for(let i=0;i<mask.length;i++){
      const x=xyz[3*i],y=xyz[3*i+1],z=xyz[3*i+2]
      const solid=Math.hypot(x-p.x,y-p.y)<=p.radius && z>=p.ground_z && z<=p.ground_z+p.height
      assert.equal(mask[i],solid?0:1)
    }
    for(const {geometry:g} of domain.block.children){
      for(let k=0;k<g.drawRange.count;k++)assert.equal(mask[g.index.array[k]],1)
    }
  }
})

test('The block view preserves the wing offset and ground-coordinate export',()=>{
  const world=new T.Group(), local=new T.Group(), rig=createRig(local)
  world.add(rig)
  const wing=new T.Object3D()
  local.add(wing)
  for(const ms of [0,45,75,105,150]){
    setPose(rig,ms)
    const coordinates=groundGrid(rig)
    wing.position.set(.9,ms===105?.11:0,0)
    setFrame(world,rig,true)
    world.updateMatrixWorld(true)
    const pos=wing.getWorldPosition(new T.Vector3())
    assert.ok(pos.distanceTo(new T.Vector3(.9-PIVOT,wing.position.y,0))<1e-12)
    assert.deepEqual(groundGrid(rig),coordinates)
    setFrame(world,rig,false)
    world.updateMatrixWorld(true)
    assert.ok(rig.matrixWorld.equals(rig.matrix))
  }
})
