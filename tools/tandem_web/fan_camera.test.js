import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import test from 'node:test'
import {Group,Line3,OrthographicCamera,Vector3} from 'three'
import {W,H,drawing,pose,traceStation} from './fan_camera.js'

const camera=new OrthographicCamera(-1,1,1,-1,.1,100)
const parts={rotor:new Group(),nose:new Group(),vanes:new Group(),fairing:new Group()}
parts.rotor.add(parts.nose)
parts.vanes.add(parts.fairing)

function project(part,x,y=0,z=0){
  const p=part.localToWorld(new Vector3(x,y,z)).project(camera)
  return new Vector3((1+p.x)*W/2,(1-p.y)*H/2,0)
}
const reference=(x,y)=>new Vector3(drawing.x+drawing.scale*x,drawing.y+drawing.scale*y,0)

test('Figure 2A landmarks stay registered until the drawing has faded',()=>{
  for(let n=0;n<=92;n++){
    pose(n/24,camera,parts)
    camera.updateMatrixWorld()
    for(const [part,x,u,v] of [[parts.nose,-.308,536,895],[parts.rotor,-.244,756.5,767.8],
        [parts.vanes,.155,1304,452],[parts.fairing,2.06,1840,142]]){
      assert.ok(project(part,x).distanceTo(reference(u,v))<1,'misaligned at frame '+n)
    }
  }
})

test('The projected front rim follows the patent ellipse',t=>{
  // Manually sampled points on the visible front rim in the unscaled PNG.
  const samples=[[617,746],[610,692],[610,656],[616,624],[628,599],[644,579],[675,570],
    [718,579],[757,596],[806,634],[854,684],[884,738],[902,789],[906,834],[903,883],
    [886,928],[855,955],[817,961],[779,953],[741,935],[699,905],[686,888]]
  const file=new URL('../../examples/installed-preview/streamlined/interactive.html',import.meta.url)
  const html=readFileSync(file,'utf8')
  const data=JSON.parse(html.match(/<script id="mesh" type="application\/json">([^<]+)<\/script>/)[1])
  const ring=data.blocks.find(b=>b.name==='rotor_ring')
  const xyz=Buffer.from(data.positions,'base64')
  pose(2.5,camera,parts)
  camera.updateMatrixWorld()
  const vertices=Array.from({length:ring.shape[0]},(_,i)=>{
    const pos=4*(ring.offset+3*i*ring.shape[1])
    return project(parts.rotor,xyz.readFloatLE(pos),xyz.readFloatLE(pos+4),xyz.readFloatLE(pos+8))
  })
  const segments=vertices.slice(1).map((p,i)=>new Line3(vertices[i],p))
  const errors=samples.map(([x,y])=>{
    const p=reference(x,y)
    return Math.min(...segments.map(seg=>seg.closestPointToPoint(p,true,new Vector3()).distanceTo(p)))
  })
  const rms=Math.sqrt(errors.reduce((s,e)=>s+e*e,0)/samples.length)
  t.diagnostic('Rim RMS '+rms.toFixed(2)+' px, max '+Math.max(...errors).toFixed(2)+' px at 1080p')
  assert.ok(rms<3&&Math.max(...errors)<6)
})

test('One forward reveal, followed by exact assembly before the grid sweep',()=>{
  for(let i=1;i<=93;i++)assert.ok(traceStation(i/24)>=traceStation((i-1)/24))
  pose(6.9,camera,parts)
  for(const part of Object.values(parts))assert.equal(part.position.length(),0)
  assert.equal(parts.rotor.rotation.x,0)
  pose(19,camera,parts)
  assert.equal(parts.rotor.rotation.x,2*Math.PI)
  assert.equal(parts.vanes.rotation.x,0)
})
