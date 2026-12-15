// Figure 2A, cropped reference pixels. Fit the front rim of rotor 209 as an
// ellipse. Its minor axis follows the shaft towards 221. Only the camera and
// exploded translations use the drawing. Wall coordinates stay unchanged.
import {Vector3} from 'three'

export const W=1920, H=1080
export const drawing={x:80, y:(H-1354*.56)/2, scale:.56, width:1875, height:1354}
const rim={x:756.5, y:767.8, major:212.2, minor:125.4, tilt:Math.PI/6}
const axial=Math.sqrt(1-(rim.minor/rim.major)**2)
const pixels=rim.major/1.012   // projected pixels per rotor radius in the PNG
const dx=axial*Math.cos(rim.tilt), dy=axial*Math.sin(rim.tilt)
const pitch=Math.atan2(dy,rim.minor/rim.major), yaw=-Math.acos(dx)
const front=-.244
const station=x=>front+(x-rim.x)/(pixels*dx)
const spinner=station(536)+.308, stator=station(1304)-.155, tail=station(1840)-2.06
const anchor=.635
const cx=drawing.x+drawing.scale*(rim.x+(anchor-front)*pixels*dx)
const cy=drawing.y+drawing.scale*(rim.y-(anchor-front)*pixels*dy)
export const ramp=(t,a,b)=>Math.min(1,Math.max(0,(t-a)/(b-a)))
export const step=(t,a,b)=>{const x=ramp(t,a,b);return x*x*(3-2*x)}

export function pose(t,camera,parts){
  const lift=step(t,3.85,5.48), assemble=step(t,4.55,6.55)
  const move=step(t,10.3,14.5), mount=step(t,14.35,17.95)
  const angle=yaw*(1-assemble)-1.03*move+.54*mount
  const elevation=pitch*(1-assemble)+.29*move-.13*mount
  const target=new Vector3(anchor-.48*move+.36*mount,0,-.035*mount)
  // Off-axis framing holds the shaft on the figure until the last trace is gone.
  const half=H/(2*pixels*drawing.scale)*(1-lift)+2.27*lift-.76*assemble+1.49*step(t,14.35,16.12)
  const units=2*half/H
  camera.left=-(cx*(1-lift)+W/2*lift)*units
  camera.right=camera.left+W*units
  camera.top=(cy*(1-lift)+H/2*lift)*units
  camera.bottom=camera.top-H*units
  camera.up.set(0,0,1)
  camera.position.set(Math.sin(angle)*Math.cos(elevation),-Math.cos(angle)*Math.cos(elevation),Math.sin(elevation))
  camera.position.multiplyScalar(30).add(target)
  camera.lookAt(target)
  camera.updateProjectionMatrix()
  const {rotor,nose,vanes,fairing}=parts
  rotor.position.x=-.32*lift*(1-assemble)
  nose.position.x=(spinner*(1-lift)-1.08*lift)*(1-assemble)
  vanes.position.x=(stator*(1-lift)+1.14*lift)*(1-assemble)
  fairing.position.x=(tail-stator)*(1-lift)*(1-assemble)
  rotor.rotation.x=2*Math.PI*ramp(t,11,19)
  return {half,target,mount}
}

// Tilt the moving cut so a flat drum end never appears in a single frame.
// The larger exploded gaps get fewer frames than each row of blades.
export const slant=.30
const keys=[[1.48,spinner-.83],[1.89,spinner-.16],[1.97,-.57],[2.60,.25],
  [2.68,stator-.27],[3.26,stator+.56],[3.33,tail+.17],[3.76,tail+2.08]]
export function traceStation(t){
  for(let i=1;i<keys.length;i++){
    const [a,x]=keys[i-1], [b,y]=keys[i]
    if(t<=b)return x+(y-x)*ramp(t,a,b)
  }
  return keys.at(-1)[1]
}
