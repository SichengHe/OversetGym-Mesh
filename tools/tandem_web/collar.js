// Orthographic 3D surface and a vector section share the same camera and Plot3D nodes.
import * as T from 'three'

const clamp = a => Math.max(0, Math.min(1,a))
const ease = a => (a=clamp(a), a*a*(3-2*a))
const smooth = (t,a,b) => ease((t-a)/(b-a))
const mix = (a,b,u) => a+(b-a)*u
const ink='#122e46', teal='#067878', orange='#ee6729', grey='#506b7e'
const vec = (x,y,z) => new T.Vector3(x,y,z)

function wingSurface(s, at, ni, nj, k, periodic=true) {
  const mesh = new T.BufferGeometry()
  const position = new T.BufferAttribute(new Float32Array(ni*nj*3),3)
  const uv = new T.BufferAttribute(new Float32Array(ni*nj*2),2)
  const index=[]
  for(let j=0;j<nj;j++)for(let i=0;i<ni;i++){
    const v=j*ni+i
    const p=at(i,j,k)
    position.setXYZ(v,p.x,p.y,p.z)
    uv.setXY(v,i,j)
    if(i<ni-1&&j<nj-1)index.push(v,v+1,v+ni+1,v,v+ni+1,v+ni)
  }
  mesh.setAttribute('position',position)
  mesh.setAttribute('uv',uv)
  mesh.setIndex(index)
  function normals(){
    mesh.computeVertexNormals()
    if(!periodic)return
    const {normal}=mesh.attributes
    for(let j=0;j<nj;j++){
      const a=j*ni,b=a+ni-1
      const n=vec().fromBufferAttribute(normal,a).add(vec().fromBufferAttribute(normal,b)).normalize()
      for(const v of [a,b])normal.setXYZ(v,n.x,n.y,n.z)
    }
  }
  normals()
  const uniforms={lo:{value:0},hi:{value:nj},fade:{value:1},slice:{value:0},outer:{value:k>0},center:{value:(nj-1)/2}}
  const mat=new T.ShaderMaterial({
    transparent:!!k, depthWrite:!k, uniforms,
    vertexShader:`
      varying vec2 grid;
      varying vec3 N;
      void main(){
        grid=uv;
        N=normalMatrix*normal;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
    fragmentShader:`
      uniform float lo,hi,fade,slice,center;
      uniform bool outer;
      varying vec2 grid;
      varying vec3 N;
      void main(){
        if(grid.y<lo || grid.y>hi)discard;
        vec3 n=normalize(N);
        float sun=clamp(dot(n,normalize(vec3(-.48,.85,.64))),0.,1.);
        float glint=pow(max(0.,dot(n,normalize(vec3(-.23,.55,.84)))),24.);
        float rim=pow(1.-abs(n.z),2.);
        vec2 d=abs(fract(grid-.5)-.5)/max(fwidth(grid),vec2(.0001));
        float line=1.-smoothstep(.08,1.32,min(d.x,d.y));
        if(outer){
          vec3 c=mix(vec3(.25,.63,.7),vec3(.69,.97,.97),sun);
          c=mix(c,vec3(.02,.33,.41),line);
          gl_FragColor=vec4(c,fade*(.55+.41*line));
        }else{
          vec3 base=mix(vec3(.028,.115,.185),vec3(.11,.37,.48),sun);
          base+=glint*vec3(.18,.29,.34)+rim*vec3(.11,.25,.31);
          vec3 c=mix(base,vec3(.60,.93,.96),line*.65);
          float mid=abs(grid.y-center)/max(fwidth(grid.y),.0001);
          c=mix(c,vec3(1.,.54,.19),slice*(1.-smoothstep(2.,3.6,mid)));
          gl_FragColor=vec4(c,1.);
        }
      }`
  })
  const obj=new T.Mesh(mesh,mat)
  s.add(obj)
  let drawn=k
  return (lo,hi,fade=1,slice=0,layer=k)=>{
    obj.visible=hi-lo>.001&&fade>0
    if(obj.visible&&layer!==drawn){
      const lower=Math.floor(layer),upper=Math.ceil(layer),p=vec()
      for(let j=0;j<nj;j++)for(let i=0;i<ni;i++){
        p.copy(at(i,j,lower)).lerp(at(i,j,upper),layer-lower)
        position.setXYZ(j*ni+i,p.x,p.y,p.z)
      }
      position.needsUpdate=true
      normals()
      drawn=layer
    }
    for(const [name,value] of Object.entries({lo,hi,fade,slice}))uniforms[name].value=value
  }
}

window.collar = ({shape:[ni,nj,nk],xyz,tips,cells}, width,height) => {
  const out=document.createElement('canvas')
  out.width=width;out.height=height
  const c=out.getContext('2d',{alpha:false})
  const gl=new T.WebGLRenderer({antialias:true,alpha:true,preserveDrawingBuffer:true})
  gl.setSize(width,height,false)
  const scene=new T.Scene()
  const cam=new T.OrthographicCamera(-1,1,1,-1,.01,12)
  const nx=ni*nj*nk, mid=(nj-1)/2, count=nk-1, quarter=(ni-1)/4
  const nodes=Array.from({length:nx},(_,i)=>vec(xyz[i],xyz[nx+i],xyz[2*nx+i]))
  const at=(i,j,k)=>nodes[(k*nj+j)*ni+i]
  const skin=wingSurface(scene,at,ni,nj,0)
  // Physical end walls are the k-min grids of the two non-periodic patches.
  const caps=tips.map(({shape:[u,v,w],xyz:cap})=>{
    const size=u*v*w
    const wall=(i,j)=>{const n=i+u*j;return vec(cap[n],cap[n+size],cap[n+2*size])}
    const draw=wingSurface(scene,wall,u,v,0,false)
    return visible=>draw(0,v-1,visible?1:0)
  })
  const envelope=wingSurface(scene,at,ni,nj,count)
  const rings=Array.from({length:nk},(_,k)=>Array.from({length:ni},(_,i)=>at(i,mid,k)))
  const spacing=rings.slice(1).map((r,k)=>1000*r[quarter].distanceTo(rings[k][quarter]))
  const bg=c.createRadialGradient(900,480,64,930,515,1170)
  bg.addColorStop(0,'#ffffff');bg.addColorStop(.64,'#f5f9fc');bg.addColorStop(1,'#e9f0f6')
  function text(str,x,y,size,color=ink,weight=500,align='left',mono=false){
    c.fillStyle=color;c.textAlign=align
    c.font=weight+' '+size+'px '+(mono?'Menlo, Consolas, monospace':'"Avenir Next","Segoe UI",Arial,sans-serif')
    c.fillText(str,x,y)
    return c.measureText(str).width
  }
  function path(pts,stroke,w,fill,closed=false){
    c.beginPath()
    c.moveTo(pts[0].x,pts[0].y)
    for(let i=1;i<pts.length;i++)c.lineTo(pts[i].x,pts[i].y)
    if(closed)c.closePath()
    if(fill){c.fillStyle=fill;c.fill()}
    if(stroke){c.lineWidth=w;c.strokeStyle=stroke;c.stroke()}
  }
  function line(x,y,u,v,color,w=2){path([{x,y},{x:u,y:v}],color,w)}
  function dot(p,r,fill){
    c.beginPath();c.arc(p.x,p.y,r,0,2*Math.PI);c.fillStyle=fill;c.fill()
  }
  function shadow(x,y,rx,ry,amount){
    c.save();c.translate(x,y);c.scale(rx,ry)
    const gr=c.createRadialGradient(0,0,0,0,0,1)
    gr.addColorStop(0,'rgba(9,52,75,'+amount+')')
    gr.addColorStop(1,'rgba(9,52,75,0)')
    c.fillStyle=gr;c.fillRect(-1,-1,2,2);c.restore()
  }
  function top(layer,progress,finish){
    c.save()
    c.translate(85,44);c.scale(1.12,1.12)
    c.lineWidth=1.75;c.strokeStyle=teal
    c.stroke(new Path2D('M2 10 18 3 30 9 14 16Z M2 10v12l12 7 16-7V9 M14 16v13M10 6.5l12 6v12M8 13v13M22 12v13M8 26l16-7M2 16l12 7 16-7'))
    c.restore()
    let end=134+text('OversetGym Mesh',134,72,27,teal,650)
    line(end+23,51,end+23,74,'#b2c6d2')
    text('pyHyp',end+47,72,26,grey,550)
    c.letterSpacing='-2px'
    text('Airfoil collar mesh',82,150,62,ink,650)
    c.letterSpacing='0px'
    const start=width-86-340
    const num=x=>String(x).padStart(2,'0')
    text('Layer',start,99,34,grey,550)
    text(num(layer),start+206,100,51,ink,600,'right',true)
    text('/ '+num(count),width-86,98,38,grey,450,'right',true)
    const gap=Math.min(8,85/count), w=(340-(count-1)*gap)/count
    for(let i=0;i<count;i++){
      const x=start+i*(w+gap)
      c.fillStyle='#cfdee7';c.fillRect(x,130,w,10)
      c.fillStyle=i===layer-1&&finish<.5?orange:teal
      c.fillRect(x,130,w*Math.max(0,Math.min(1,progress-i)),10)
    }
  }
  const messages=[
    [0,'Surface grid',`${ni-1} cells around the wing section, ${nj-1} along the span.`],
    [1.82,'Midspan section','The orange line marks the cut through the wing.'],
    [3.44,'Midspan section','Each orange point connects to the previous layer.'],
    [6.28,'Layer growth','The cells widen as the grid advances away from the wall.'],
    [11.94,'3D cutaway',`The same ${count} layers grow across the wing.`],
    [16.55,'Volume mesh',`${cells.toLocaleString('en-US')} hexahedral cells per wing, including both tips.`]
  ]
  function caption(t){
    let idx=messages.findLastIndex(([s])=>t>=s)
    const [start,title,body]=messages[idx]
    c.save()
    const a=idx===0?1:smooth(t,start,start+.25)
    c.globalAlpha=a*(idx===messages.length-1?1:1-smooth(t,messages[idx+1][0]-.22,messages[idx+1][0]))
    const y=1001+(1-a)*8
    const x=86+text(title,86,y,33,teal,650)
    line(x+31,y-28,x+31,y+5,'#b2c6d2',2)
    text(body,x+65,y,31,ink,500)
    c.restore()
  }
  function section(view,step,amount,alpha,finish){
    if(alpha<.001)return
    const hull=view[0]
    c.save();c.globalAlpha=alpha
    const ring=step?view[step-1].map((p,i)=>p.clone().lerp(view[step][i],amount)):hull
    const complete=(step>0?step-1:0)
    // A band is drawn only between successive pyHyp planes. Along k, the
    // moving boundary interpolates corresponding nodes during the reveal.
    function band(a,b,color){
      path([...a,...b.slice().reverse()],null,0,color,true)
    }
    for(let i=1;i<=complete;i++)
      band(view[i-1],view[i],'hsl(187, 48%, '+(66+22.4*i/count)+'%)')
    if(step>0){
      band(view[complete],ring,'rgb('+mix(255,201,finish)+','+mix(202,238,finish)+','+mix(142,242,finish)+')')
      for(let i=0;i<ni-1;i++){
        const chain=view.slice(0,complete+1).map(r=>r[i])
        path([...chain,ring[i]],'#356f80',1.9)
      }
      for(let k=1;k<=complete;k++)path(view[k],'#106071',2.15,null,true)
    }
    const grad=c.createLinearGradient(hull[quarter].x,hull[quarter].y,hull[3*quarter].x,hull[3*quarter].y)
    grad.addColorStop(0,'#204e65');grad.addColorStop(.62,'#10344c');grad.addColorStop(1,'#0b243b')
    path(hull,'#0d3044',3,grad,true)
    for(const p of hull)dot(p,2.8,'#cdf8f7')
    c.globalAlpha=alpha*(1-finish)
    path(ring,orange,4.4,null,true)
    for(const p of ring){dot(p,5.5,'#fff6ea');dot(p,4.2,'#d9501b')}
    if(finish>0){
      c.globalAlpha=alpha*finish
      path(ring,'#066673',3,null,true)
      for(const p of ring)dot(p,3.5,'#045663')
    }
    c.restore()
    return ring
  }
  function measure(anchor,p,target,mm,opacity){
    // Dimension the upper mid-chord k-edge only. No assumption of uniform spacing.
    c.save();c.globalAlpha=opacity
    c.setLineDash([4,5])
    line(p.x,p.y,target.x,target.y,'#db7f55',2)
    c.setLineDash([])
    dot(target,3.7,'#be521c')
    line(anchor.x,anchor.y,p.x,p.y,'#bb420c',5)
    dot(p,6.2,orange);dot(anchor,4.3,'#923915')
    const tx=1540, y=215
    path([target,{x:target.x+62,y:target.y-52},{x:tx-24,y:y-12}], '#c65c2d',2.1)
    text('Local spacing',tx,y,26,grey,550)
    text(mm<.1?(mm*1000).toFixed(2)+' µm':mm.toFixed(2)+' mm',tx,y+55,41,'#b84511',650)
    c.restore()
  }
  function frame(t,still){
    const cut=smooth(t,.85,2.88)
    const volume=t>=11.94, turn=smooth(t,11.94,18.92)
    const az=volume?mix(20,42,turn):(61-9*smooth(t,0,2.6))*(1-cut)
    const el=volume?mix(12,23,turn):(47-6*smooth(t,0,2.6))*(1-cut)
    const yaw=az*Math.PI/180, pitch=el*Math.PI/180
    const eye=vec(Math.sin(yaw)*Math.cos(pitch),-Math.cos(yaw)*Math.cos(pitch),Math.sin(pitch))
    const right=vec(Math.cos(yaw),Math.sin(yaw),0)
    const up=vec().crossVectors(eye,right)
    const lo=mid*smooth(t,.88,2.49), hi=volume?mid*1.625:nj-1-mid*smooth(t,1.52,2.88)
    const tick=clamp(volume?(t-12.44)/4.4:(t-3.10)/8)*count
    const step=Math.ceil(tick)
    const f=step?tick-step+1:0
    const amount=smooth(f,.015,volume?.82:.58)
    const grown=step?step-1+amount:0
    const finish=volume?smooth(t,16.84,17.20):smooth(t,11.10,11.48)
    const project=p=>vec(p.dot(right),p.dot(up),0)
    // Smooth framing tracks the cut, independent of the individual growth steps.
    let minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity
    const space=volume?.34+.66*smooth(t,13.1,16.8):smooth(t,5.5,11)
    function bound(p){
      const {x,y}=project(p)
      minX=Math.min(minX,x);maxX=Math.max(maxX,x);minY=Math.min(minY,y);maxY=Math.max(maxY,y)
    }
    const point=(i,j,k)=>{
      const a=Math.floor(j)
      return at(i,a,k).clone().lerp(at(i,Math.min(nj-1,a+1),k),j-a)
    }
    for(const j of [lo,mid,hi])for(let i=0;i<ni-1;i++)
      bound(point(i,j,0).lerp(point(i,j,count),space))
    const fit=Math.min(1580/(maxX-minX),686/(maxY-minY))
    const scale=fit*(.97+.03*cut)
    const cx=(minX+maxX)/2,cy=(minY+maxY)/2
    const screen=p=>vec(width/2+(p.dot(right)-cx)*scale,548-(p.dot(up)-cy)*scale,0)
    cam.position.copy(eye).multiplyScalar(3)
    cam.up.copy(up);cam.lookAt(0,0,0)
    cam.left=cx-width/(2*scale);cam.right=cx+width/(2*scale)
    cam.top=cy+548/scale;cam.bottom=cy+(548-height)/scale
    cam.updateProjectionMatrix()
    c.lineCap='round';c.lineJoin='round';c.fillStyle=bg;c.fillRect(0,0,width,height)
    const sliced=smooth(t,2.32,2.85)
    const dissolve=1-smooth(Math.abs(t-11.94),0,.21)
    shadow(970,838,740,66,.13*(volume?.55:1-sliced))
    if(t<2.88||volume){
      skin(lo,hi,1,smooth(t,.23,.91)*(1-sliced))
      caps[0](lo===0)
      caps[1](hi===nj-1)
      envelope(mid,hi,volume?smooth(grown,0,2):0,0,grown)
      gl.render(scene,cam)
      c.drawImage(gl.domElement,0,0)
    }
    const view=rings.map(r=>r.map(screen))
    const front=section(view,step,amount,sliced,finish)
    if(front&&step&&!volume){
      const visible=smooth(t,3.15,3.40)*(1-smooth(t,11.18,11.46))
      measure(view[step-1][quarter],front[quarter],view[step][quarter],spacing[step-1],visible)
    }
    top(step,grown,finish)
    if(dissolve>0){
      c.globalAlpha=dissolve;c.fillStyle=bg
      c.fillRect(0,161,width,769);c.fillRect(1400,0,520,161)
      c.globalAlpha=1
    }
    line(86,932,1834,932,'#cadae4',2)
    caption(t)
    return out.toDataURL(still?'image/png':'image/jpeg',.98)
  }
  window.frame=frame
  return 19
}
