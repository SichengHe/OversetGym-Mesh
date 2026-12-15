import {test} from 'node:test'
import assert from 'node:assert/strict'
import {activeQuads, fieldReader, joinReader, cpSeries} from './wall_data.js'
import * as T from 'three'

function fixture(pressures) {
  const n=pressures.length
  const data=new ArrayBuffer(8+8*n)
  new Uint8Array(data).set(Buffer.from('OGF1'))
  new DataView(data).setUint32(4,n,true)
  new Int32Array(data,8,n).set(pressures)
  new Int16Array(data,8+4*n,n).fill(-25)
  new Uint16Array(data,8+6*n,n).fill(9000)
  return data
}

test('blank cells are absent from the draw list and ray hits retain the original face ID',()=>{
  const raw=fixture([-2147483648,500,-2147483648,860])
  const sample=fieldReader(raw,4)
  assert.ok(Number.isNaN(sample('pressure',0)))
  assert.ok(Number.isNaN(sample('cf',2)))
  assert.equal(sample('cp',1),-.5)
  assert.equal(sample('cf',1),.3)
  assert.throws(()=>fieldReader(raw,3),/dimensions/)
  const geometry=new T.PlaneGeometry(4,1,4,1)
  const {cells,mask}=activeQuads(geometry.index.array,sample,0)
  assert.deepEqual([...mask],[0,1,0,1])
  assert.deepEqual([...cells],[1,3])
  geometry.setDrawRange(0,cells.length*6)
  const mesh=new T.Mesh(geometry)
  const ray=new T.Raycaster()
  const probe=x=>{
    ray.set(new T.Vector3(x,.17,1),new T.Vector3(0,0,-1))
    const hit=ray.intersectObject(mesh)[0]
    return hit && sample('pressure',cells[Math.floor(hit.faceIndex/2)])
  }
  assert.deepEqual([-1.5,-.5,.5,1.5].map(probe),[undefined,.5,undefined,.86])
})

test('junction coordinates rotate around +y, field data stay distinct on every vane',()=>{
  const desc=JSON.stringify([['hub','Vane root',2,2,28]])
  const len=Math.ceil(desc.length/4)*4
  const raw=new ArrayBuffer(8+len+48+8+28*8)
  const bytes=new Uint8Array(raw)
  bytes.set(Buffer.from('OGJ1'))
  new DataView(raw).setUint32(4,len,true)
  bytes.set(Buffer.from(desc.padEnd(len)),8)
  new Float32Array(raw,8+len,12).set([0,1,2,0,1,3,0,2,2,0,2,3])
  bytes.set(new Uint8Array(fixture(Array.from({length:28},(_,i)=>i*100))),8+len+48)
  const {count,sample,parts}=joinReader(raw)
  assert.equal(count,28)
  assert.equal(parts.length,28)
  assert.deepEqual([...parts[0][4].slice(0,3)],[0,1,2])
  const [x,y,z]=parts[7][4]
  assert.equal(x,2)
  assert.equal(y,1)
  assert.ok(Math.abs(z)<1e-7)
  assert.equal(sample('pressure',7),.7)
  assert.equal(sample('pressure',27),2.7)
  bytes[0]=0
  assert.throws(()=>joinReader(raw),/Invalid wall/)
})

test('Cp steps reproduce changing masks and signed values in either direction',()=>{
  const raw=new ArrayBuffer(16+15*2*3)
  const bytes=new Uint8Array(raw),header=new DataView(raw)
  bytes.set(Buffer.from('OCP1'))
  ;[3,489,16].forEach((v,i)=>header.setUint32(4+4*i,v,true))
  const rows=Array.from({length:16},(_,i)=>[i===1?-32768:i*50, i%2?-100:-32768, 6000-1712*i])
  for(let s=0;s<15;s++)for(let i=0;i<3;i++){
    const d=rows[s+1][i]-rows[s][i]
    bytes[16+6*s+i]=d
    bytes[16+6*s+i+3]=d>>8
  }
  const row=s=>rows[s].map(v=>v===-32768?NaN:v/50)
  const frames=cpSeries(raw,(_,i)=>row(0)[i],3)
  for(const step of [489,490,491,504,502,490,489,504]){
    frames.seek(step)
    assert.deepEqual([0,1,2].map(i=>frames.sample('cp',i)),row(step-489))
  }
  assert.throws(()=>frames.seek(489.5),RangeError)
  assert.throws(()=>frames.seek(505),RangeError)
  assert.throws(()=>cpSeries(raw,()=>0,4),/Invalid Cp sequence/)
})
