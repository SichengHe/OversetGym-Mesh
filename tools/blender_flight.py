"""Build the tandem flight in Blender 4.5 from the 41 checked structured grids.

blender -b --factory-startup --python-exit-code 1 -P tools/blender_flight.py
"""
from pathlib import Path
import bpy, hashlib, json, math, os
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'blender_views'
OUT.mkdir(exist_ok=True)
default = ROOT/'verified/mach/flight/run'
if not (default/'manifest.json').is_file():
    default = ROOT/'verified/flight/run'
run = Path(os.environ.get('FLIGHT_RUN',default)).resolve()
meta = json.loads((run/'manifest.json').read_text())
settings = meta['settings']
shots = meta['snapshots']
assert len(shots)==41 and settings['wings']==2
blocks = meta['blocks']
tip_names = {f'wing_{i}_tip_{end}' for i in (1,2) for end in ('lo','hi')}
tips = tip_names.intersection(b['name'] for b in blocks)
if tips and tips != tip_names:
    raise ValueError('Incomplete wing tip blocks')
times = np.array([e['time_seconds'] for e in shots])
assert np.allclose(np.diff(times),.00375)
def read(e):
    source=(run/e['file']).read_bytes()
    assert hashlib.sha256(source).hexdigest()==e['sha256']
    lines=source.split(b'\n',len(blocks)+1)
    assert int(lines[0])==len(blocks)
    raw=np.fromstring(lines[-1],sep=' ')
    parts={}
    i=0
    for block,dims in zip(blocks,lines[1:-1]):
        shape=block['shape']
        assert shape == list(map(int,dims.split()))
        j=i+math.prod(shape)*3
        parts[block['name']]=raw[i:j].reshape((*shape,3),order='F')
        i=j
    assert i==len(raw)
    return parts
snapshots=[read(e) for e in shots]
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.name='Tandem wings  |  Prescribed 1-cos gust'+('' if tips else '  |  Open tips')
scene.frame_start=1
scene.frame_end=121
scene.render.fps=24
scene.render.resolution_x=1600
scene.render.resolution_y=1000
scene.render.resolution_percentage=100
scene.render.engine='CYCLES'
scene.cycles.samples=12
scene.cycles.use_denoising=True
scene.cycles.max_bounces=3
scene.cycles.diffuse_bounces=1
scene.cycles.glossy_bounces=2
scene.view_settings.view_transform='AgX'
scene.view_settings.look='AgX - Medium High Contrast'
scene.sync_mode='FRAME_DROP'
scene.render.image_settings.file_format='PNG'
scene.render.filepath='//gust.png'
scene.unit_settings.system='METRIC'
scene['Physical time']='0 to 150 ms. Frames 1, 4, ... 121 are exact input snapshots.'
scene['Motion']='Prescribed. The teal wave is the input envelope with illustrative vertical scale.'
scene['Layer index']='Skin k=0, outer cage k=max. Grid lines are selected structured coordinate lines.'
scene['Wing tips']='Explicit k=0 end patches' if tips else 'Archived open-tip mesh'
scene['Source']=str((run/'manifest.json').relative_to(ROOT)) if ROOT in run.parents else 'External flight/run/manifest.json'
bpy.context.preferences.filepaths.save_version=0

def collection(name):
    c=bpy.data.collections.new(name)
    scene.collection.children.link(c)
    return c
studio=collection('04    Studio')
wave=collection('03    Gust envelope & background grid')
def object_(name,data,group):
    ob=bpy.data.objects.new(name,data)
    group.objects.link(ob)
    return ob
def material(name,rgb,metallic=.1,rough=.4,glow=0.):
    m=bpy.data.materials.new(name)
    m.diffuse_color=(*rgb,1)
    m.use_nodes=True
    bs=m.node_tree.nodes.get('Principled BSDF')
    for tag,value in [('Base Color',(*rgb,1)),('Roughness',rough),('Metallic',metallic),
                      ('Emission Color',(*rgb,1)),('Emission Strength',glow)]:
        bs.inputs[tag].default_value=value
    return m
ink=material('Graphite',(.006,.015,.036),.15,.39)
sky=material('Leader | cobalt',(.018,.28,.82),.46,.24)
copper=material('Follower | tangerine',(.95,.205,.035),.38,.24)
cageblue=material('Leader | outer grid',(.08,.48,.99),.24,.31,.36)
cageorange=material('Follower | outer grid',(1.,.37,.065),.24,.31,.29)
aqua=material('Gust | crest',(.012,.87,.68),.16,.32,1.6)
water=material('Gust | sections',(.008,.46,.41),.18,.3,.83)
base=material('Graphite blue | floor',(.009,.019,.042),.25,.43)
lines=material('Cartesian grid',(.068,.141,.23),.15,.41,.32)

def linear(block):
    for fc in block.animation_data.action.fcurves:
        for point in fc.keyframe_points: point.interpolation='LINEAR'

def mesh(name,vertices,edges,faces,mat,coll):
    data=bpy.data.meshes.new(name)
    data.from_pydata(vertices.tolist(),edges,faces)
    data.update()
    obj=object_(name,data,coll)
    data.materials.append(mat)
    obj.color=mat.diffuse_color
    return obj

def keys(obj,coords):
    # Absolute shape keys enforce the measured positions at every third frame.
    obj.shape_key_add(name='0.00 ms',from_mix=False)
    key=obj.data.shape_keys
    key.use_relative=False
    for i,t in enumerate(times):
        k=key.key_blocks[0] if i==0 else obj.shape_key_add(name=f'{t*1000:.2f} ms',from_mix=False)
        k.interpolation='KEY_LINEAR'
        k.data.foreach_set('co',np.ascontiguousarray(coords[i],dtype='f').ravel())
        key.eval_time=k.frame
        key.keyframe_insert(data_path='eval_time',frame=1+3*i)
    linear(key)

def tubes(obj,mat,radius):
    # A non-destructive tube profile keeps the original grid vertices editable.
    graph=bpy.data.node_groups.new(obj.name+' | mesh lines','GeometryNodeTree')
    graph.interface.new_socket(name='Geometry',in_out='INPUT',socket_type='NodeSocketGeometry')
    graph.interface.new_socket(name='Geometry',in_out='OUTPUT',socket_type='NodeSocketGeometry')
    def node(id,x,y):
        n=graph.nodes.new(id)
        n.location=(x,y)
        return n
    source=node('NodeGroupInput',-630,100)
    edge=node('GeometryNodeMeshToCurve',-430,100)
    profile=node('GeometryNodeCurvePrimitiveCircle',-430,-120)
    profile.inputs['Resolution'].default_value=5
    profile.inputs['Radius'].default_value=radius
    pipe=node('GeometryNodeCurveToMesh',-185,100)
    shade=node('GeometryNodeSetMaterial',50,100)
    shade.inputs['Material'].default_value=mat
    out=node('NodeGroupOutput',300,100)
    for a,idx,b,dst in [(source,0,edge,0),(edge,0,pipe,0),(profile,0,pipe,1),(pipe,0,shade,0),(shade,0,out,0)]:
        graph.links.new(a.outputs[idx],b.inputs[dst])
    obj.modifiers.new('Line thickness','NODES').node_group=graph
    obj.visible_shadow=False

def strips(name,arrays,mat,r,coll,moving=False):
    n=0
    e=[]
    for x in arrays:
        count=x.shape[-2]
        e.extend((i,i+1) for i in range(n,n+count-1))
        n+=count
    points=np.concatenate(arrays,axis=-2)
    o=mesh(name,points[0] if moving else points,e,[],mat,coll)
    if moving: keys(o,points)
    tubes(o,mat,r)
    return o

def wing_surface(name,w):
    """Stitch k-min end patches to the skin without inventing outer faces."""
    assert np.allclose(w[:,0],w[:,-1],atol=1e-10)
    ni,nj=w.shape[1]-1,w.shape[2]
    surf=w[:,:-1,:,0].reshape(len(w),-1,3)
    faces=[(a*nj+b,(a+1)%ni*nj+b,(a+1)%ni*nj+b+1,a*nj+b+1)
           for a in range(ni) for b in range(nj-1)]
    smooth=[True]*len(faces)
    surface=[w[:,a,:,0] for a in range(0,ni,2)]+[w[:,:,b,0] for b in range(nj)]
    for end,b in [('lo',0),('hi',nj-1)]:
        cap_name=name+'_tip_'+end
        if cap_name not in tips:
            continue
        cap=np.stack([e[cap_name][:,:,0] for e in snapshots])
        u,v=cap.shape[1:3]
        ids=np.full((u,v),-1,dtype=int)
        ids[1:-1,1:-1]=np.arange((u-2)*(v-2)).reshape(u-2,v-2)+surf.shape[1]
        edge=ids<0
        # Map each perimeter vertex once and check the mapping on all keys.
        dist=np.linalg.norm(cap[0,edge][:,None]-w[0,:-1,b,0],axis=-1)
        idx=dist.argmin(axis=1)
        if (not np.array_equal(np.sort(idx),np.arange(ni))
                or not np.allclose(cap[:,edge],w[:,idx,b,0],rtol=0,atol=1e-10)):
            raise ValueError('End patch does not match the moving rim of '+cap_name)
        ids[edge]=idx*nj+b
        surf=np.concatenate([surf,cap[:,1:-1,1:-1].reshape(len(w),-1,3)],axis=1)
        quads=np.stack([ids[:-1,:-1],ids[1:,:-1],ids[1:,1:],ids[:-1,1:]],-1).reshape(-1,4)
        faces.extend(quads.tolist())
        smooth.extend([False]*len(quads))
        surface.extend(cap[:,a] for a in range(1,u-1))
        surface.extend(cap[:,:,b] for b in range(1,v-1))
    return surf,faces,smooth,surface

for i,tag,fill,tint in [(1,'Leader',sky,cageblue),(2,'Follower',copper,cageorange)]:
    c=collection(f'0{i}    {tag}')
    w=np.stack([e[f'wing_{i}'] for e in snapshots])
    ni,nj,nk=w.shape[1]-1,w.shape[2],w.shape[3]
    surf,faces,smooth,surface=wing_surface(f'wing_{i}',w)
    body=mesh(tag+' | wall',surf[0],[],faces,fill,c)
    body.data.polygons.foreach_set('use_smooth',smooth)
    keys(body,surf)
    # Preserve every node along the displayed coordinate lines.
    strips(tag+' | wall grid',surface,ink,.00082,c,True)
    outer=[w[:,a,:,-1] for a in range(0,ni,6)]+[w[:,:,b,-1] for b in range(0,nj,4)]
    strips(tag+' | collar',outer,tint,.00059,c,True)
    step=max(1,nk//4)
    ends=[w[:,:,b,k] for b in (0,nj-1) for k in range(step,nk-1,step)]
    ends+=[w[:,a,b,:] for a in range(0,ni,3) for b in (0,nj-1)]
    strips(tag+' | tip sections',ends,tint,.00076,c,True)

grid=snapshots[0]['background'][:,:,4]
strips('Background | k = 4',[*grid,*grid.transpose(1,0,2)],lines,.00084,wave)
z=grid[0,0,2]
mesh('Shadow plane',np.array([[-20.,-20,z-.002],[20,-20,z-.002],[20,20,z-.002],[-20,20,z-.002]]),
     [],[(0,1,2,3)],base,studio)
gust=object_('1-cos gust | translating envelope',None,wave)
length=settings['gust_length']
height=.16
def curve(u,y):
    return np.stack(np.broadcast_arrays(-u*length,y,z+.006+height*(.5-.5*np.cos(2*np.pi*u))),axis=-1)
u=np.linspace(0.,1.,97)
strips('Gust | outline',[curve(u,y) for y in (-.88,.88)],aqua,.0025,wave).parent=gust
strips('Gust | wave fronts',[curve(t,np.array([-.88,.88])) for t in np.linspace(0.,1.,37)],water,.001,wave).parent=gust
strips('Gust | crest',[curve(.5,np.array([-.88,.88]))],aqua,.0021,wave).parent=gust
for n in (0,40):
    gust.location.x=times[n]*settings['speed']
    gust.keyframe_insert(data_path='location',frame=n*3+1)
linear(gust)
for n,label in [(1,'Gust reaches leader'),(37,'Leader peak  |  45 ms'),(49,'Gust reaches follower'),(85,'Follower peak  |  105 ms'),(121,'Gust clears both wings')]:
    scene.timeline_markers.new(label,frame=n)

def point(obj,focus):
    obj.rotation_euler=(Vector(focus)-obj.location).to_track_quat('-Z','Y').to_euler()
scene.world=bpy.data.worlds.new('Night studio')
scene.world.use_nodes=True
scene.world.node_tree.nodes['Background'].inputs[0].default_value=(.13,.2,.33,1)
scene.world.node_tree.nodes['Background'].inputs[1].default_value=.38
for name,pos,power,size,color in [
    ('Key',(-.6,-1.6,2.8),115,2.5,(.84,.93,1.)),
    ('Cool rim',(-.75,1.3,1.15),80,1.7,(.35,.66,1.)),
    ('Warm rim',(1.9,1.1,1.5),85,1.65,(1.,.73,.46))]:
    light=bpy.data.lights.new(name,'AREA')
    ob=object_(name,light,studio)
    ob.location=pos
    light.energy=power
    light.shape='DISK'
    light.size=size
    light.color=color
    point(ob,(.55,0.,0.))
cam=object_('Camera | formation',bpy.data.cameras.new('Formation'),studio)
cam.location=(2.36,-2.7,2.8)
point(cam,(.56,0.,.04))
cam.data.type='ORTHO'
cam.data.ortho_scale=2.73
scene.camera=cam
for scr in bpy.data.screens:
    for a in scr.areas:
        if a.type=='VIEW_3D':
            v=a.spaces.active
            v.region_3d.view_perspective='CAMERA'
            v.region_3d.view_camera_zoom=9
            v.overlay.show_overlays=False
            v.shading.type='SOLID'
            v.shading.color_type='MATERIAL'
            v.shading.light='STUDIO'
            v.shading.show_specular_highlight=True
            v.shading.background_type='VIEWPORT'
            v.shading.background_color=(.013,.026,.047)
scene.frame_set(37)
bpy.ops.wm.save_as_mainfile(filepath=str(OUT/'Tandem.blend'),compress=True)
bpy.ops.render.render(write_still=True)
