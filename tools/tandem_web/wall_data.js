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
