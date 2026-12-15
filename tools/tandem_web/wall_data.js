// Binary layouts are written by tools/jetfoil_04f_surface.py.
// All field indices refer to complete structured sheets, including blank cells.
export function fieldReader(raw, count, offset=0) {
  const header=new DataView(raw,offset)
  if(header.byteLength!==8+8*count || header.getUint32(0)!==0x4f474631 || header.getUint32(4,true)!==count)
    throw Error('Wall data and grid have different dimensions')
  const start=offset+8
  const p=new Int32Array(raw,start,count)
  const cp=new Int16Array(raw,start+4*count,count)
  const cf=new Uint16Array(raw,start+6*count,count)
  return (name,i)=>p[i]===-2147483648 ? NaN :
    name==='pressure'?p[i]/1000:name==='cp'?cp[i]/50:cf[i]/30000
}

// Repeated endwall grids share a geometry template. They have distinct samples.
// Coordinates already include the recorded rotor angle in the world frame.
export function joinReader(raw) {
  const header=new DataView(raw)
  const length=header.getUint32(4,true)
  if(header.getUint32(0)!==0x4f474a31 || !length || length%4)throw Error('Invalid wall patch file')
  const list=JSON.parse(new TextDecoder().decode(new Uint8Array(raw,8,length)))
  let offset=8+length,count=0
  const parts=[]
  for(const [kind,name,m,n,copies] of list) {
    if(!['hub','drums','plates'].includes(kind) || typeof name!=='string' ||
       ![m,n].every(k=>Number.isInteger(k)&&k>=2&&k<=4096) || ![1,28,45].includes(copies))
      throw Error('Unknown wall patch')
    const template=new Float32Array(raw,offset,m*n*3)
    offset+=template.byteLength
    count+=(m-1)*(n-1)*copies
    if(count>272848)throw Error('Unexpected number of 04F wall cells')
    for(let k=0;k<copies;k++) {
      let xyz=template
      if(k){
        const angle=2*Math.PI*k/copies, c=Math.cos(angle),s=Math.sin(angle)
        xyz=template.slice()
        for(let j=0;j<xyz.length;j+=3){
          xyz[j]=c*template[j]+s*template[j+2]
          xyz[j+2]=c*template[j+2]-s*template[j]
        }
      }
      parts.push([kind,copies===1?name:name+' '+(k+1),m,n,xyz])
    }
  }
  return {parts,count,sample:fieldReader(raw,count,offset)}
}

// Keep both triangles of each active cell in draw order. A ray hit on the
// compacted geometry must be mapped back to the original texture and field.
export function activeQuads(index, sample, start) {
  const n=index.length/6
  const cells=new Uint32Array(n), mask=new Uint8Array(n)
  let active=0
  for(let i=0;i<n;i++){
    if(!Number.isFinite(sample('pressure',start+i)))continue
    mask[i]=1
    cells[active]=i
    if(active!==i)index.copyWithin(6*active,6*i,6*i+6)
    active++
  }
  return {cells:cells.subarray(0,active),mask:active===n?null:mask}
}

// OCP1 stores the little- and high-byte planes of the signed differences.
// Keep only one decoded field. Reverse stepping subtracts the same deltas.
export function cpSeries(raw, base, count=627220) {
  const header=new DataView(raw)
  if(raw.byteLength!==16+15*2*count || header.getUint32(0)!==0x4f435031 ||
     header.getUint32(4,true)!==count || header.getUint32(8,true)!==489 ||
     header.getUint32(12,true)!==16) throw Error('Invalid Cp sequence')
  const delta=new Uint8Array(raw,16)
  const field=new Int16Array(count)
  for(let i=0;i<count;i++){
    const v=base('cp',i)
    field[i]=Number.isFinite(v)?Math.round(v*50):-32768
  }
  let current=489
  function seek(step) {
    if(!Number.isInteger(step)||step<489||step>504)throw RangeError('Invalid record step')
    const sign=step>current?1:-1
    while(current!==step){
      const at=2*count*(Math.min(current,current+sign)-489)
      for(let i=0;i<count;i++)field[i]+=sign*(delta[at+i] | (delta[at+count+i]<<8))
      current+=sign
    }
  }
  return {seek, sample:(_,i)=>field[i]===-32768?NaN:field[i]/50}
}
