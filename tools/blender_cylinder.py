"""Blender 4.5 background render of two midspan cylinder meshes at equal scale."""
import bpy
import numpy as np
import hashlib, json
from pathlib import Path
from mathutils import Vector

root=Path(__file__).resolve().parents[1]
out=root/'blender_views'
out.mkdir(exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.render.engine='CYCLES'
scene.cycles.samples=48
scene.cycles.use_denoising=False
scene.cycles.max_bounces=2
scene.cycles.adaptive_threshold=.018
scene.render.resolution_x=1840
scene.render.resolution_y=1100
scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG'
scene.render.filter_size=1.05
scene.view_settings.view_transform='Standard'
scene.world=bpy.data.worlds.new("Studio")
scene.world.color=(.26,.33,.43)
bpy.context.preferences.filepaths.save_version=0

def read(case):
    folder=root/'verified'/case/'run'
    info=json.loads((folder/'manifest.json').read_text())
    f=folder/'mesh_000.xyz'
    assert hashlib.sha256(f.read_bytes()).hexdigest()==info['snapshots'][0]['sha256']
    with f.open() as stream:
        shapes=[tuple(map(int,stream.readline().split())) for _ in range(int(stream.readline()))]
        return [np.fromfile(stream,sep=' ',count=int(np.prod(s))*3).reshape(*s,3,order='F') for s in shapes]

def material(name,c,metal=False):
    m=bpy.data.materials.new(name)
    m.diffuse_color=(*c,1)
    m.use_nodes=True
    t=m.node_tree
    if metal:
        n=t.nodes['Principled BSDF']
        n.inputs['Base Color'].default_value=m.diffuse_color
        n.inputs['Metallic'].default_value=.59
        n.inputs['Roughness'].default_value=.33
    else:
        n=t.nodes.new('ShaderNodeEmission')
        n.inputs[0].default_value=m.diffuse_color
        t.links.new(n.outputs[0],t.nodes['Material Output'].inputs['Surface'])
    return m

blue=material("Body grid",(.018,.131,.375))
teal=material("Short collar",(.002,.235,.229))
cyan=material("Cartesian grid",(.157,.5,.555))
ink=material("Typography",(.015,.047,.099))
muted=material("Legend",(.103,.176,.253))
rule=material("Divider",(.51,.626,.743))
metal=material("Satin titanium",(.13,.23,.357),True)
paper=material("Ivory",(.923,.957,.989))

def obj(name,data,mat=None):
    ob=bpy.data.objects.new(name,data)
    scene.collection.objects.link(ob)
    if mat:
        data.materials.append(mat)
        ob.visible_shadow=False
    return ob

def strokes(name,paths,mat,r):
    c=bpy.data.curves.new(name,'CURVE')
    c.dimensions='3D'
    c.bevel_depth=r
    c.bevel_resolution=0
    for path in paths:
        s=c.splines.new('POLY')
        s.points.add(len(path)-1)
        s.points.foreach_set('co',np.column_stack([path,np.ones(len(path))]).astype('f').ravel())
    return obj(name,c,mat)

def label(name,x,y,size,mat,align='LEFT'):
    d=bpy.data.curves.new(name,'FONT')
    d.body=name
    d.size=size
    d.align_x=align
    d.align_y='CENTER'
    obj(name,d,mat).location=(x,y,.13)

def draw(name,g,x,z,mat,r):
    v=g.copy()
    v[:,:,0]+=x
    v[:,:,2]=z
    strokes(name,[*v,*v.swapaxes(0,1)],mat,r)
    strokes(name+' boundary',[v[:,-1,:]],mat,1.75*r)

plain,=read('cylinder')
collar,bg=read('overlap')
assert np.allclose(plain[:,2,0],collar[:,2,0],atol=1e-10)
bpy.ops.mesh.primitive_plane_add(size=30,location=(0,0,-.15))
bpy.context.object.name='Backdrop'
bpy.context.object.data.materials.append(paper)
draw('Full O-grid',plain[:,2],-4.52,0,blue,.009)
draw('Cartesian plane',bg[:,:,2],4.52,-.032,cyan,.0066)
draw('O-grid collar',collar[:,2],4.52,.004,teal,.0043)
for i,(x,col,name,subtitle) in enumerate([(-4.52,blue,'Single O-grid','1 block    /    7,680 cells'),(4.52,teal,'Overlapping grids','2 blocks    /    20,224 cells')]):
    bpy.ops.mesh.primitive_cylinder_add(vertices=160,radius=.5,depth=.23,location=(x,0,-.029))
    disk=bpy.context.object
    disk.name='Cylinder section '+str(i+1)
    disk.data.materials.append(metal)
    bevel=disk.modifiers.new('Rounded rim','BEVEL')
    bevel.width=.029
    bevel.segments=5
    label('0'+str(i+1),x-4,4.62,.29,col)
    label(name,x-3.50,4.62,.41,ink)
    label(subtitle,x+4,4.62,.216,muted,'RIGHT')
    strokes('Section rule', [[(x-4,4.29,.11),(x+4,4.29,.11)]],rule,.006)
    for sign in [-1,1]:
        light=bpy.data.lights.new('Softbox','AREA')
        light.energy=72 if sign==1 else 29
        light.shape='RECTANGLE'
        light.size=2.5
        light.size_y=.5
        lamp=obj('Rim light',light)
        lamp.location=(x-.58,sign*.62,2.55)
        lamp.rotation_euler=(Vector((x,0,0))-lamp.location).to_track_quat('-Z','Y').to_euler()
strokes('Divider', [[(0,-4.03,.1),(0,4.93,.1)],[(-8.52,-4.32,.1),(8.52,-4.32,.1)]],rule,.007)
label('Cylinder    /    Midspan section',-8.52,-4.72,.265,ink)
label('Equal scale     ·     Cell counts before hole cutting',0,-4.72,.23,muted,'CENTER')
strokes('One metre', [[(7.51,-4.61,.11),(7.51,-4.80,.11)],[(8.51,-4.61,.11),(8.51,-4.80,.11)],[(7.51,-4.705,.11),(8.51,-4.705,.11)]],ink,.013)
label('1 m',7.31,-4.72,.24,ink,'RIGHT')
camera=obj('Orthographic section',bpy.data.cameras.new('Equal scale'))
camera.location=(0,0,16)
camera.data.type='ORTHO'
camera.data.ortho_scale=18.40
scene.camera=camera
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=='VIEW_3D':
            s=area.spaces.active
            s.region_3d.view_perspective='CAMERA'
            s.region_3d.view_camera_zoom=10
            s.shading.color_type='MATERIAL'
            s.overlay.show_overlays=False
scene.render.filepath='//cylinder.png'
bpy.ops.wm.save_as_mainfile(filepath=str(out/'Cylinder.blend'))
bpy.ops.render.render(write_still=True)
