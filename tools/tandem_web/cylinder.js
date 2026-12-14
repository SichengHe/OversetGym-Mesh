// Formatted multiblock Plot3D, i fastest. Solver (x,y,z) -> view (x,z,-y).
import * as T from 'three'

export function parseGrid(text, manifest) {
  const vals = text.trim().split(/\s+/)
  let n = 0
  const count = +vals[n++]
  if (count !== manifest.blocks.length) throw Error('Block count mismatch')
  const blocks = manifest.blocks.map(({name, shape})=>{
    const ni = +vals[n++], nj = +vals[n++], nk = +vals[n++]
    if (shape.join() !== [ni,nj,nk].join()) throw Error('Grid shape mismatch for '+name)
    return {name, ni,nj,nk}
  })
  for (const b of blocks) {
    const {ni,nj,nk} = b
    const size = ni*nj*nk
    const data = new Float64Array(3*size)
    for (let k=0;k<data.length;k++) data[k] = +vals[n++]
    if (!data.every(Number.isFinite)) throw Error('Nonfinite coordinates')
    b.point = (i,j,k)=>{
      const offset = i + ni*(j + nj*k)
      return [data[offset],data[offset+2*size],-data[offset+size]]
    }
  }
  if (n!==vals.length) throw Error('Unexpected Plot3D trailing data')
  return blocks
}

// Draw only grid edges, never diagonals from tessellation.
function patch(group,nu,nv,point,fill,stroke,opacity=1,shaded=false) {
  const vertices=[],triangles=[],edges=[]
  for(let v=0;v<nv;v++)for(let u=0;u<nu;u++){
    const i = u + nu*v
    vertices.push(...point(u,v))
    if (u) edges.push(i-1,i)
    if (v) edges.push(i-nu,i)
    if (u&&v) triangles.push(i-nu-1,i-nu,i,i,i-1,i-nu-1)
  }
  const coords=new T.Float32BufferAttribute(vertices,3)
  if(fill){
    const geo=new T.BufferGeometry().setAttribute('position',coords).setIndex(triangles)
    geo.computeVertexNormals()
    const opts={color:fill,side:T.DoubleSide,polygonOffset:true,polygonOffsetFactor:1,polygonOffsetUnits:2}
    const mat=shaded ? new T.MeshLambertMaterial(opts) : new T.MeshBasicMaterial(opts)
    group.add(new T.Mesh(geo,mat))
  }
  const geo=new T.BufferGeometry().setAttribute('position',coords).setIndex(edges)
  group.add(new T.LineSegments(geo,new T.LineBasicMaterial({
    color:stroke,transparent:opacity<1,opacity,depthWrite:false
  })))
}

export function cylinderScene(blocks,settings){
  const byName=Object.fromEntries(blocks.map(b=>[b.name,b]))
  const {collar:c,cap_core:core,cap_east:east,cap_west:west}=byName
  const {x,y,ground_z:base,height,outer_radius:outer,cap_height,lid_index:lid}=settings
  const z=-y
  const model=new T.Group(), cut=new T.Group(), ground=new T.Group()
  model.name='Stationary cylinder'
  cut.name='Through-axis section'
  const surface=0xc1e5e2, ink=0x165856, field=0xf4fafb
  // Actual side wall, foot and lid faces of the component grid.
  patch(model,c.ni,lid+1,(i,j)=>c.point(i,j,0),surface,ink,.76,true)
  patch(model,c.ni,c.nk,(i,k)=>c.point(i,0,k),field,0x147372,.78)
  for(const b of blocks.slice(1)){
    patch(model,b.ni,b.nj,(i,j)=>b.point(i,j,0),0xd3eeea,ink,.84)
  }
  // At constant solver y the two rays are theta = 0, pi. The lid section
  // continues along the centres of the east, core and west patches.
  for(const i of [(c.ni-1)/8,5*(c.ni-1)/8]){
    patch(cut,c.nk,c.nj,(k,j)=>c.point(i,j,k),field,0x196d70,.96)
  }
  for(const b of [west,core,east]){
    patch(cut,b.ni,b.nk,(i,k)=>b.point(i,(b.nj-1)/2,k),0xe9f5fb,0x24648e)
  }
  const r=settings.radius
  const solid=new T.Mesh(new T.PlaneGeometry(2*r,height),new T.MeshBasicMaterial({color:0xd7e0e6}))
  solid.position.set(x,base+height/2,z-.001)
  cut.add(solid)
  function line(parent,points,color){
    const geo = new T.BufferGeometry().setFromPoints(points.map(v=>new T.Vector3(...v)))
    parent.add(new T.Line(geo,new T.LineBasicMaterial({color})))
  }
  line(cut,[[x-r,base,z],[x-r,base+height,z],[x+r,base+height,z],[x+r,base,z]],0x073c50)
  line(cut,[[x-outer-.05,base,z],[x+outer+.05,base,z]],0x203949)
  // A neutral reference plane, outside the actual component mesh.
  const plane = new T.Mesh(new T.PlaneGeometry(6.3,4.7),new T.MeshBasicMaterial({color:0xe9eff3,polygonOffset:true,polygonOffsetFactor:2,polygonOffsetUnits:4}))
  plane.rotation.x=-Math.PI/2
  plane.position.set(-.435,base,.66)
  ground.add(plane)
  const {x:cx,z:cz}=plane.position
  const {width,height:depth}=plane.geometry.parameters
  line(ground,[[-1,-1],[1,-1],[1,1],[-1,1],[-1,-1]].map(([i,j])=>
    [cx+i*width/2,base,cz+j*depth/2]),0xc5d2dc)
  return {model,cut,ground,center:new T.Vector3(x,base+(height+cap_height)/2,z)}
}
