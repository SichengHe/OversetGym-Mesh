"""Build the offline 04F viewer from structured CGNS coordinates.

Install the existing JS dependencies with npm ci in tools/tandem_web.
Run ./mesh replay --backend mach tools/jetfoil_04f_view.py --preview
to also capture the initial view with Chrome.
"""
import argparse
import base64
import gzip
import json
from pathlib import Path
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "tools" / "tandem_web"
OUT = ROOT / "examples" / "installed"


def extract(source):
    from cgnsutilities.cgnsutilities import readGrid
    grid = readGrid(str(source.resolve()))
    cells = sum(int(np.prod(np.asarray(b.dims) - 1)) for b in grid.blocks)
    if len(grid.blocks) != 257 or cells != 19_633_626:
        raise ValueError("Expected the 257-zone 04F LT_nac grid")
    parts, coords = [], bytearray()

    def add(key, face):
        if not np.isfinite(face).all():
            raise ValueError(f"Nonfinite coordinates on {block.name}")
        parts.append([key, block.name, *face.shape[:2]])
        coords.extend(np.asarray(face, dtype="<f4").tobytes())

    for block in grid.blocks:
        name = block.name.partition(".")[0]
        xyz = block.coords
        if name.startswith(("R1_b", "S_b")):
            add("rotor" if name.startswith("R1_") else "stator", xyz[:, :, 0])
            # An actual constant-j slice from the blade wall to the overset face.
            add("rSlice" if name.startswith("R1_") else "sSlice", xyz[:, xyz.shape[1]//2, :])
        elif name in ("drum_R1", "drum_S"):
            # The k-max surface is the shroud wall. Showing both sides would
            # obscure the rows. Clipping in the viewer reveals their interiors.
            add("rDrum" if name == "drum_R1" else "sDrum", xyz[:, :, -1])
        elif name in ("hub_nearbody", "plateL_nearbody", "plateR_nearbody",
                      "passage", "wing", "cowl"):
            add(name.split("_")[0], xyz[:, :, 0])
            if name in ("wing", "cowl"):
                add("layers", xyz[:, xyz.shape[1]//2, :])
            if name == "passage":
                # Select the lines nearest x=0 on each side of the passage.
                strip = xyz[:, xyz.shape[1]//2, 0]
                for sign in (1, -1):
                    candidates = np.flatnonzero(strip[:, 2] * sign > 0.)
                    i = candidates[np.argmin(np.abs(strip[candidates, 0]))]
                    add("layers", xyz[i, :, :])
        elif not name.startswith(("core", "shell")):
            raise ValueError(f"Unexpected zone {block.name}")
    if len({p[1] for p in parts}) != 122:
        raise ValueError("Incomplete near-body zone selection")
    packed = base64.b64encode(gzip.compress(coords, compresslevel=5, mtime=0)).decode()
    return json.dumps(dict(cells=cells, blocks=len(grid.blocks), parts=parts, data=packed),
                      separators=(",", ":"))


HTML = """<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>JetFoil · 04F · OversetGym Mesh</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#123348;background:#f6f8f9;font:14px -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{height:100dvh;display:grid;grid-template-columns:minmax(0,1fr) 268px;grid-template-rows:auto minmax(0,1fr);min-height:620px}
header{grid-column:1/-1;display:flex;justify-content:space-between;align-items:center;padding:16px 24px;gap:16px;background:#fff;border-bottom:1px solid #d5dfe3}
h1{font-size:19px;margin:0;letter-spacing:-.6px}h1 span{font-weight:400;color:#597287;margin-left:7px}
button{border:1px solid #c1d1d9;border-radius:6px;background:white;color:inherit;padding:8px 12px;font:inherit;cursor:pointer}
button:hover{background:#e6eff2}button[aria-pressed=true]{background:#163a50;color:white;border-color:#163a50}
nav{display:flex;gap:5px;flex-wrap:wrap}article{position:relative;background:radial-gradient(ellipse at 55% 45%,#fff,#edf3f6);overflow:hidden}
canvas{display:block;width:100%;height:100%;touch-action:none;cursor:grab}canvas:active{cursor:grabbing}
#status,footer{position:absolute;left:20px;right:16px;line-height:1.5;pointer-events:none}#status{top:20px}
footer{bottom:15px;font-size:12px;color:#486578}#caption{font-size:15px;font-weight:650}#legend{color:#506e81;font-size:12px}
aside{background:#fff;border-left:1px solid #d5dfe3;overflow:auto;padding:0 19px}section{padding:13px 0;border-bottom:1px solid #dfe7ea}
h2{font-size:11px;letter-spacing:1.4px;color:#4b687a;text-transform:uppercase;margin:0 0 11px}
#counts{font-variant-numeric:tabular-nums;font-size:18px;font-weight:650}small,p{line-height:1.5;color:#4e6d7c;font-size:12px}
p{margin:7px 0 0}label{display:flex;align-items:center;gap:8px;cursor:pointer;min-height:25px}
input{accent-color:#086d77;margin:0}input[type=range]{width:100%;margin:13px 0 2px}i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-left:auto}
.row{display:flex;align-items:center;justify-content:space-between;gap:6px}output{font-variant-numeric:tabular-nums;font-size:18px}
#load{position:absolute;top:45%;left:15%;right:15%;text-align:center}a{color:#006c76}#source{padding:14px 0 18px}
@media(max-width:860px){main{height:auto;min-height:100dvh;grid-template-columns:100%;grid-template-rows:auto 62dvh auto}header{align-items:start;flex-direction:column;gap:9px;padding:12px}button{font-size:12px;padding:6px 8px}aside{border:0;display:grid;grid-template-columns:1fr 1fr;gap:0 16px;padding:0 12px}label{font-size:12px}#status{left:12px;top:10px}footer{left:12px;font-size:11px}#counts{font-size:16px}}
</style>
<main>
<header><h1>JetFoil <span>04F / LT_nac</span></h1>
<nav><button id="oblique">Cutaway</button><button id="axial">Axial</button><button id="profile">Profile</button><button id="section">Blade grids</button><button id="full">Assembly</button></nav></header>
<article><canvas id="model" aria-label="Interactive three-dimensional JetFoil surface grids"></canvas>
<div id="status"><div id="caption"></div><div id="legend"></div></div>
<footer>Drag to orbit · Scroll to zoom · Right-drag to pan · Select a view to reset</footer>
<div id="load">Reading the embedded CGNS surfaces…</div></article>
<aside>
<section><h2>Volume mesh</h2><div id="counts"></div><small>122 near-body zones shown selectively.<br>135 background zones omitted.</small></section>
<section><h2>Rotor angle about +y</h2><div class="row"><button id="play">Play</button><button id="reset">Zero</button><output id="value" for="angle">0°</output></div>
<input id="angle" aria-label="Rotation about positive y in degrees" type="range" min="-360" max="0" step="0.1" value="0">
<p>45 blades and the R1 drum rotate together. The stator and hub stay fixed. Playback is slowed.</p></section>
<section><h2>Visible surfaces</h2><div id="list"></div></section>
<section><h2>Grid inspection</h2>
<label><input type="checkbox" id="cut">Cut away near side</label>
<label><input type="checkbox" id="lines" checked>Structured edges</label>
<label><input type="checkbox" id="dense">Every grid line</label>
<p id="detail"></p></section>
<p id="source">Dewang Sahay · XD² Lab<br>15 December 2026 release<br>Sampled geometry in metres.<br>Grid display before hole cutting.</p>
</aside></main>
<script id="payload" type="application/json">__DATA__</script>
<script>__APP__</script>
</html>"""

JS = """
import * as T from 'three'
import {OrbitControls} from 'three/addons/controls/OrbitControls.js'
const $=id=>document.getElementById(id)
async function boot(){
 const data=JSON.parse($('payload').textContent);$('payload').remove()
 const buf=Uint8Array.from(atob(data.data), ch=>ch.charCodeAt(0))
 const raw=new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'))
 const xyz=new Float32Array(await new Response(raw).arrayBuffer())
 $('counts').textContent=data.cells.toLocaleString('en-US')+' cells'
 $('counts').insertAdjacentHTML('afterend','<small>'+data.blocks+' blocks · 250 mm rotor</small><br>')
 const groups={
   rotor:['Rotor · 45 blades','#ea8a3d','#572605'],
   stator:['Stator · 28 vanes','#2a9c9e','#053b4c'],
   hub:['Hub and tail','#5079a7','#0d344f'],
   drums:['Drum walls','#bbcbd1','#275167'],
   passage:['Passage','#9cadb9','#345061'],
   cowl:['Cowl','#a6c6d4','#265470'],
   wing:['Wing','#7f9fb6','#244563'],
   plates:['End plates','#c1d4da','#365b71'],
   slices:['Blade O-grid slices','#7a3a25','#7a3a25'],
   layers:['Duct and wing layers','#006974','#006974']
 }
 const canvas=$('model'),scene=new T.Scene(),camera=new T.OrthographicCamera(-1,1,1,-1,.02,8)
 const renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:true})
 renderer.setPixelRatio(Math.min(devicePixelRatio,2))
 renderer.localClippingEnabled=true
 camera.up.set(0,0,1)
 const control=new OrbitControls(camera,canvas)
 control.zoomToCursor=true;control.maxZoom=300;control.minZoom=.1
 const spin=new T.Group();scene.add(spin)
 scene.add(new T.HemisphereLight(0xffffff,0xc8d1de,1.95))
 const key=new T.DirectionalLight(0xffffff,2.0)
 key.position.set(-.8,.4,1.6);scene.add(key)
 const shade=new T.DirectionalLight(0xf9faff,.85)
 shade.position.set(.8,1,-.2);scene.add(shade)
 const plane=new T.Plane(new T.Vector3(1,0,0),0)
 const faces=[]
 let offset=0,dirty=true,playing=false,angle=0,view='oblique'
 for(const [name,label] of Object.entries(groups)){
   const row=document.createElement('label')
   row.innerHTML='<input id="'+name+'" type="checkbox">'+label[0]+'<i style="background:'+label[1]+'"></i>'
   $('list').appendChild(row)
 }
 function lattice(rows,cols,stride,mask){
   const visible=(i,j)=>!mask || (i>=0&&j>=0&&i<rows-1&&j<cols-1&&mask[i*(cols-1)+j])
   const index=[]
   for(let i=0;i<rows;i++)for(let j=0;j<cols;j++){
     const k=i*cols+j
     if(i<rows-1&&(j%stride===0||j===cols-1)&&(visible(i,j)||visible(i,j-1)))index.push(k,k+cols)
     if(j<cols-1&&(i%stride===0||i===rows-1)&&(visible(i,j)||visible(i-1,j)))index.push(k,k+1)
   }
   return index
 }
 function addFace(part,name,m,n,coords){
   const kind=part.endsWith('Slice')?'slices':part.endsWith('Drum')?'drums':part.startsWith('plate')?'plates':part
   const rotates=part==='rotor'||part==='rSlice'||part==='rDrum'
   const [label,color,ink]=groups[kind]
   const parent=rotates?spin:scene
   const pos=new T.BufferAttribute(coords,3)
   const clippable=['drums','passage','cowl','wing','plates'].includes(kind)
   const geometry=new T.BufferGeometry().setAttribute('position',pos)
   const objects=[]
   if(kind!=='slices'&&kind!=='layers'){
     const idx=[]
     for(let i=0;i<m-1;i++)for(let j=0;j<n-1;j++){
       const k=i*n+j
       idx.push(k,k+n,k+1,k+1,k+n,k+n+1)
     }
     geometry.setIndex(idx);geometry.computeVertexNormals()
     const mesh=new T.Mesh(geometry,new T.MeshStandardMaterial({color,side:T.DoubleSide,roughness:.82,
       polygonOffset:true,polygonOffsetFactor:1.4,polygonOffsetUnits:1.5}))
     objects.push(mesh);parent.add(mesh)
   }
   const stride=kind==='drums'?6:kind==='slices'||kind==='layers'?2:kind==='rotor'||kind==='stator'||kind==='hub'?3:4
   const g=new T.BufferGeometry().setAttribute('position',pos).setIndex(lattice(m,n,stride))
   const wire=new T.LineSegments(g,new T.LineBasicMaterial({color:kind==='slices'?(rotates?'#a74408':'#08606a'):ink,
     transparent:true,opacity:kind==='slices'?.74:.46,depthWrite:false}))
   objects.push(wire);parent.add(wire)
   faces.push({name,kind,clippable,objects,wire,m,n,stride,thin:g.index})
 }
 for(const [part,name,m,n] of data.parts){
   addFace(part,name,m,n,xyz.subarray(offset,offset+3*m*n))
   offset+=3*m*n
 }
 if(offset!==xyz.length)throw Error('Invalid embedded geometry')
 function update(){
   for(const f of faces){
     let on=$(f.kind).checked
     if(view==='section' && /^(R1|S)_b/.test(f.name)){
       // Follow the blade nearest +z, switching to its neighbour every pitch.
       const blade=Number(f.name.split('_b')[1].split('.')[0])
       on=on && blade===(f.name.startsWith('R1')?Math.round(-angle/8)%45:0)
     }
     const dense=$('dense').checked
     if(on&&dense&&!f.all)f.all=new T.BufferGeometry().setIndex(lattice(f.m,f.n,1,f.mask)).index
     if(on)f.wire.geometry.setIndex(dense?f.all:f.thin)
     for(const o of f.objects){
       o.visible=on&&(o!==f.wire||$('lines').checked||f.kind==='slices'||f.kind==='layers')
       o.material.clippingPlanes=f.clippable&&$('cut').checked?[plane]:null
     }
   }
   $('detail').textContent=($('dense').checked?'All':'Selected')+' structured edges. '+
     (view==='section'?'One rotor blade and one stator vane nearest +z. The rotor selection advances every 8°. ':
       'The cut hides x < 0 on the outer casing and airframe. ')+
     ($('slices').checked?'Blade slices follow the middle j-index. ':'')+
     ($('layers').checked?'Duct and wing slices follow the grid lines nearest x = 0.':'')
   dirty=true
 }
 for(const e of document.querySelectorAll('input[type=checkbox]'))e.onchange=update
 const views={
   oblique:['Installed fan','Cutaway · Inlet on the left',[-1,1.12,.42],[0,-.145,0],.97,.67,'rotor stator hub wing cowl passage drums'],
   axial:['Inlet','Looking downstream along −y',[0,1,0],[0,0,0],.53,.577,'rotor stator hub wing cowl passage drums'],
   profile:['Through the duct','Stator downstream of the rotor',[-1,0,0],[0,-.224,-.025],1.20,.72,'rotor stator hub wing cowl passage drums layers'],
   section:['Blade O-grids','Constant j · Rotor and stator',[-.001,0,1],[0,-.049,.094],.19,.106,'slices'],
   full:['JetFoil wing cell','With both solid end plates',[-1,1,.53],[0,-.222,-.023],1.28,.91,'rotor stator hub wing cowl passage plates drums']
 }
 function size(){
   const w=canvas.clientWidth,h=canvas.clientHeight
   renderer.setSize(w,h,false)
   const a=w/h,d=Math.max(views[view][5],views[view][4]/a)/2
   Object.assign(camera,{left:-a*d,right:a*d,top:d,bottom:-d})
   camera.updateProjectionMatrix();dirty=true
 }
 function choose(id){
   view=Object.hasOwn(views,id)?id:'oblique'
   const [title,sub,eye,centre,w,h,enabled]=views[view]
   $('caption').textContent=title;$('legend').textContent=sub
   for(const n of Object.keys(groups))$(n).checked=enabled.split(' ').includes(n)
   for(const k of Object.keys(views))$(k).setAttribute('aria-pressed',String(k===view))
   $('cut').checked=['profile','oblique'].includes(view)
   $('dense').checked=view==='section';$('lines').checked=true
   control.target.set(...centre)
   camera.position.set(...eye).normalize().multiplyScalar(3).add(control.target)
   camera.zoom=1;camera.lookAt(control.target);control.update()
   size();update()
 }
 for(const id of Object.keys(views))$(id).onclick=()=>{if(location.hash==='#'+id)choose(id);else location.hash=id}
 window.onhashchange=()=>choose(location.hash.slice(1))
 control.addEventListener('change',()=>dirty=true)
 new ResizeObserver(size).observe(canvas)
 function setAngle(val){
   const next=Math.round(-angle/8)!==Math.round(-val/8)
   angle=val;spin.rotation.y=val*Math.PI/180
   if(next&&view==='section')update()
   $('angle').value=val;$('value').textContent=val.toFixed(1)+'°'
   dirty=true
 }
 function play(flag){playing=flag;$('play').textContent=flag?'Pause':'Play'}
 $('play').onclick=()=>play(!playing)
 $('reset').onclick=()=>{play(false);setAngle(0)}
 $('angle').oninput=()=>{play(false);setAngle(Number($('angle').value))}
 let last=0
 function render(t){
    if(playing)setAngle((angle-Math.min(80,t-last)*.005)%360)
    last=t
    if(dirty){renderer.render(scene,camera);dirty=false}
    requestAnimationFrame(render)
 }
 choose(location.hash.slice(1));render(0);$('load').hidden=true
 // WEB_FIELD
}
boot().catch(e=>{document.getElementById('load').textContent=e.message;console.error(e)})
"""

CAPTURE = """
const {chromium}=require('playwright-core');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true,args:['--enable-unsafe-swiftshader','--use-angle=swiftshader','--disable-background-networking']})
 try {
  const page=await browser.newPage({viewport:{width:1456,height:748},offline:true})
  page.on('pageerror',e=>console.error(e))
  await page.goto(process.argv[1])
  await page.waitForSelector('#load',{state:'hidden',timeout:20000})
  await page.addStyleTag({content:'header,aside,#status,footer{display:none}article{background:#fff}main{display:block;min-height:0;height:auto}'})
  async function panel(id,w,h){
    await page.evaluate(([id,w,h])=>{
      const a=document.querySelector('article')
      a.style.width=w+'px';a.style.height=h+'px'
      document.getElementById(id).click()
    },[id,w,h])
    await page.waitForSelector('#'+id+'[aria-pressed="true"]',{state:'attached'})
    await page.waitForFunction(([w,h])=>document.querySelector('canvas').width===w&&document.querySelector('canvas').height===h,[w,h])
    const png=await page.locator('article').screenshot()
    return '<img src="data:image/png;base64,'+png.toString('base64')+'">'
  }
  const cut=await panel('oblique',864,617)
  const side=await panel('profile',537,302)
  const blade=await panel('section',537,240)
  const sheet=await browser.newPage({viewport:{width:1456,height:748},offline:true})
  await sheet.setContent('<style>*{box-sizing:border-box}body{margin:0;font:18px -apple-system,sans-serif;color:#173951}main{display:grid;grid-template-columns:879px auto;gap:20px;margin:25px 10px 0 16px}article{border-right:1px solid #d9e3e8}h2{font-size:21px;margin:0 0 6px 22px}small,p{display:block;color:#506878;font-size:16px;margin:0 0 0 22px}b{margin-right:12px;color:#0a827c}p{border-top:1px solid #d9e3e8;padding-top:18px;margin:4px 0 20px 20px}</style>'+
   '<main><article><h2><b>a</b>JetFoil 04F &nbsp; / &nbsp; LT_nac</h2><small>257 blocks &nbsp; · &nbsp; 19,633,626 cells &nbsp; · &nbsp; Surface grids in cutaway</small>'+cut+
   '<small><strong style="color:#ad4c0b">45 rotor blades</strong> &nbsp; · &nbsp; <strong style="color:#006667">28 stator vanes</strong> &nbsp; · &nbsp; Selected grid lines &nbsp; · &nbsp; End plates hidden</small></article>'+
   '<aside><h2><b>b</b>Wing and duct layers</h2><small>Near the centre plane (x ≈ 0)</small>'+side+
   '<p></p><h2><b>c</b>Blade O-grids</h2><small>Constant j &nbsp; · &nbsp; Rotor at left, stator at right</small>'+blade+'</aside></main>')
  await sheet.screenshot({path:process.argv[2]})
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("grid", nargs="?", type=Path,
                    default=OUT/"run"/"OVERALL_04F_LT_nac.cgns")
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--bundle", type=Path, help="package a standalone offline HTML viewer as a ZIP")
    ap.add_argument("--site", action="store_true", help="Build the web viewer with optional wall fields")
    args = ap.parse_args()
    if args.site and (args.preview or args.bundle or args.out.resolve() == OUT.resolve()):
        ap.error("Use --site --out SITE_DIRECTORY with the existing offline geometry")
    args.out.mkdir(exist_ok=True, parents=True)
    html, js = HTML, JS
    if args.site:
        # Use the same ordered face list as the surface data exporter.
        import re
        page = (OUT / "interactive.html").read_text()
        payload = re.search(r'<script id="payload" type="application/json">([^<]+)</script>', page)[1]
        html = html.replace("</style>", (WEB / "wall_field.css").read_text() + "\n</style>")
        js = "import {wallField} from './wall_field.js'\n" + JS.replace(
            "// WEB_FIELD", "wallField({faces,camera,canvas,play,setAngle,update,addFace,lattice})")
    else:
        payload = extract(args.grid)
    app = subprocess.run([WEB/"node_modules"/".bin"/"esbuild", "--bundle", "--minify",
                          "--format=iife", "--target=es2021"], cwd=WEB, input=js,
                         text=True, capture_output=True, check=True).stdout
    license_text = (WEB/"node_modules"/"three"/"LICENSE").read_text()
    html = html.replace("__APP__", "/*\n"+license_text+"*/\n"+app.replace("</script", r"<\/script"))
    dest = args.out.resolve()/("jetfoil.html" if args.site else "interactive.html")
    dest.write_text(html.replace("__DATA__", payload))
    print(dest, dest.stat().st_size, "bytes")
    if args.bundle:
        info = ZipInfo("JetFoil-04F.html")
        info.external_attr = 0o100644 << 16
        with ZipFile(args.bundle, "w") as archive:
            archive.writestr(info, dest.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=7)
        print(args.bundle, args.bundle.stat().st_size, "bytes")
    if args.preview:
        subprocess.run(["node", "-e", CAPTURE, dest.as_uri(), dest.with_name("jetfoil-04f.png")],
                       cwd=WEB, check=True)


if __name__ == "__main__":
    main()
