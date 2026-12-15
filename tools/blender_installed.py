"""Blender 4.5 LTS. Build linked installed, cutaway and solid views from Plot3D wall nodes.

blender -b --factory-startup -t 5 --python-exit-code 1 -P tools/blender_installed.py
"""
from pathlib import Path
import hashlib
import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tandem_web.installed_data import BOXES, component_parents
sys.path.pop(0)

CASE = Path(__file__).resolve().parents[1] / "examples" / "installed-preview"
CASE = Path(os.environ.get("INSTALLED_CASE", CASE)).resolve()
OUT = Path(os.environ.get("INSTALLED_OUT", CASE)).resolve()
TURN = 192


def walls(manifest):
    """Read only the k=0 surface of each body into the display model."""
    info = manifest["snapshots"][0]
    radius = manifest["settings"]["radius"]
    blocks = manifest["blocks"]
    with (CASE / "run" / info["file"]).open("rb") as f:
        digest = hashlib.sha256()
        for data in iter(lambda: f.read(1 << 20), b""):
            digest.update(data)
        if digest.hexdigest() != info["sha256"]:
            raise ValueError("Plot3D checksum mismatch")
        f.seek(0)
        if int(f.readline()) != len(blocks):
            raise ValueError("Wrong block count")
        for block in blocks:
            if list(map(int, f.readline().split())) != block["shape"]:
                raise ValueError("Wrong shape for " + block["name"])
        coordinates = np.fromfile(f, sep=" ")
    result, start = {}, 0
    for block in blocks:
        name, shape = block["name"], block["shape"]
        stop = start + 3 * math.prod(shape)
        if name not in BOXES:
            result[name] = coordinates[start:stop].reshape(*shape, 3, order="F")[:, :, 0] / radius
        start = stop
    if start != coordinates.size:
        raise ValueError("Wrong coordinate count")
    return result


def material(name, color, metal=.32, roughness=.37):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1.)
    mat.use_nodes = True
    node = mat.node_tree.nodes.get("Principled BSDF")
    node.inputs["Base Color"].default_value = mat.diffuse_color
    node.inputs["Metallic"].default_value = metal
    node.inputs["Roughness"].default_value = roughness
    return mat


def part(group, name, data=None, mat=None, moving=False):
    ob = bpy.data.objects.new(name, data)
    collections[group].objects.link(ob)
    if mat:
        data.materials.append(mat)
        ob.color = mat.diffuse_color
    if moving:
        ob.parent = spin
    return ob


def surface(group, label, points, mat, moving=False):
    # Merge duplicated seams only. Preserve tips and cut edges exactly as supplied.
    q = points
    body = parents.get(label, label) == label
    wrap_i = body and np.allclose(q[0], q[-1], rtol=0., atol=1.e-10)
    wrap_j = body and np.allclose(q[:, 0], q[:, -1], rtol=0., atol=1.e-10)
    ni, nj = q.shape[0] - int(wrap_i), q.shape[1] - int(wrap_j)
    i, j = np.indices((q.shape[0]-1, q.shape[1]-1))
    quads = np.stack([i*nj+j, ((i+1)%ni)*nj+j, ((i+1)%ni)*nj+(j+1)%nj, i*nj+(j+1)%nj], axis=-1)
    mesh = bpy.data.meshes.new(label)
    mesh.from_pydata(q[:ni, :nj].reshape(-1, 3).tolist(), [], quads.reshape(-1, 4).tolist())
    mesh.update()
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    return part(group, label, mesh, mat, moving)


def wires(group, label, q, mat, width, stride=(1, 1), moving=False):
    lines = bpy.data.curves.new(label, "CURVE")
    lines.dimensions = "3D"
    lines.bevel_depth = width
    lines.bevel_resolution = 0
    for a, skip in zip([q, q.swapaxes(0, 1)], stride):
        rows = list(range(0, len(a)-1, skip))
        if not np.allclose(a[0], a[-1], rtol=0., atol=1.e-10):
            rows.append(len(a)-1)
        for i in rows:
            strip = a[i]
            s = lines.splines.new("POLY")
            s.points.add(len(strip)-1)
            s.points.foreach_set("co", np.c_[strip, np.ones(len(strip))].ravel())
    ob = part(group, label, lines, mat, moving)
    ob.visible_shadow = False


def light(name, position, energy, size, color):
    lamp = bpy.data.lights.new(name, "AREA")
    lamp.energy, lamp.size, lamp.color = energy, size, color
    ob = part("Studio", name, lamp)
    ob.location = position
    ob.rotation_euler = (-Vector(position)).to_track_quat("-Z", "Y").to_euler()


def view(scene, hidden, description, angle, output):
    scene.world = world
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = manifest["settings"]["radius"]
    scene.frame_start, scene.frame_end = 1, TURN+1
    scene.render.fps = 24
    scene["Source SHA-256"] = manifest["snapshots"][0]["sha256"]
    scene["Display"] = description + " Sampled wall grids. Background grids omitted. Prescribed rotor motion."
    for key, collection in collections.items():
        if key not in hidden:
            scene.collection.children.link(collection)
    cam = bpy.data.cameras.new(scene.name)
    cam.type = "ORTHO"
    obj = bpy.data.objects.new(scene.name, cam)
    scene.collection.objects.link(obj)
    scene.camera = obj
    direction = Vector(angle).normalized()
    obj.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
    basis = np.array(obj.rotation_euler.to_matrix())
    cloud = np.concatenate([q.reshape(-1, 3) for q in wall.values()]) @ basis
    lo, hi = cloud.min(axis=0), cloud.max(axis=0)
    width, height, _ = hi-lo
    cam.ortho_scale = max(width, height*1200/840) * 1.11
    obj.location = Vector(basis @ ((lo+hi)/2)) + direction*10
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 6
    scene.cycles.max_bounces = 2
    scene.cycles.use_denoising = True
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.render.resolution_x, scene.render.resolution_y = 1200, 840
    scene.render.resolution_percentage = 100
    scene.render.threads_mode, scene.render.threads = "FIXED", 5
    scene.render.image_settings.file_format = "PNG"
    # The PNG File stamp otherwise includes the absolute .blend path.
    scene.render.use_stamp_filename = False
    scene.render.filepath = "//" + output
    scene.frame_set(1)


manifest = json.loads((CASE / "run/manifest.json").read_text())
parents = component_parents(manifest["settings"], manifest["blocks"])
wall = walls(manifest)
moving = {b["name"] for b in manifest["blocks"] if b["group"] == "rotor"}
bpy.ops.wm.read_factory_settings(use_empty=True)
overview = bpy.context.scene
overview.name = "01  Installed fan"
cutaway = bpy.data.scenes.new("02  Cutaway")
solid = bpy.data.scenes.new("03  Opaque plates")
collections = {key: bpy.data.collections.new(key) for key in
               ("Rotor", "Stator", "Centre body", "Wing and cowl", "Far end plate",
                "Near end plate", "Near plate grid", "Complete duct", "Section", "Studio")}
spin = part("Rotor", "Shaft | one prescribed turn")
spin.empty_display_size = .12
for frame, angle in [(1, 0.), (TURN+1, math.tau)]:
    spin.rotation_euler.x = angle
    spin.keyframe_insert(data_path="rotation_euler", index=0, frame=frame)
for curve in spin.animation_data.action.fcurves:
    for key in curve.keyframe_points:
        key.interpolation = "LINEAR"

copper = material("Rotor | copper", (.93, .245, .04), .38)
gold = material("Phase marker", (.97, .66, .022))
blue = material("Stator | blue", (.045, .26, .75))
aqua = material("Hub | teal", (.018, .46, .4))
slate = material("Wing | ocean", (.038, .13, .21), .32, .5)
steel = material("Passage | silver", (.47, .57, .67))
rim = material("End plate | vermilion", (.63, .076, .043))
wire = material("Grid | dark navy", (.01, .035, .066), .12)
pale = material("Grid | blue silver", (.32, .67, .79), .18)
red = material("Grid | red", (.57, .046, .028), .06)
paper = material("Studio floor", (.7, .78, .87), 0., .9)

for name, q in wall.items():
    body = parents[name]
    turns = name in moving
    if body == "rotor_ring":
        surface("Rotor", name, q, copper, turns)
        wires("Rotor", name+" | grid", q, wire, .00116, (4, 4), turns)
    elif body.startswith(("rotor_", "stator_")) and body[-1].isdigit():
        group = "Rotor" if turns else "Stator"
        color = gold if body == "rotor_01" else copper if turns else blue
        surface(group, name, q, color, turns)
        wires(group, name+" | grid", q, wire, .00116, (4, 2), turns)
    elif body in {"hub", "tail", "rotor_drum", "stator_drum"}:
        surface("Centre body", name, q, aqua if body in {"hub", "rotor_drum"} else blue, turns)
        small_end = name.startswith(("hub_nose_", "tail_end_"))
        wires("Centre body", name+" | grid", q, wire, .00032 if small_end else .0016,
              (5, 5) if small_end else (2, 1), turns)
    elif body in {"cowl", "wing"}:
        surface("Wing and cowl", name, q, slate)
        wires("Wing and cowl", name+" | grid", q, pale, .0017, (1, 1))
    elif name.startswith(("port_", "starboard_")):
        near = name.startswith("starboard_")
        group = "Near end plate" if near else "Far end plate"
        surface(group, name, q, rim if name.endswith("_rim") else steel)
        if near and name.endswith("_rim"):
            wires("Near plate grid", name+" | edge", q, red, .0038, (3, 4))
        elif name.endswith("_rim"):
            wires(group, name+" | edge", q, wire, .00175, (2, 2))
        elif near and name.endswith("_outer"):
            wires("Near plate grid", name+" | grid", q, red, .0029, (2, 2))
        elif not near:
            wires(group, name+" | grid", q, wire, .0018, (1, 1))
    elif name == "duct":
        surface("Complete duct", name, q, steel)
        wires("Complete duct", "Duct | grid", q, wire, .0016, (2, 2))
        # A display section bounded by two existing meridians of the annular wall.
        rings = q[:-1]
        far = np.argmax(rings[:, :, 1].mean(axis=1))
        count = round(.27*len(rings))
        section = np.roll(rings, count-far, axis=0)[:2*count+1]
        surface("Section", "Duct | section", section, steel)
        wires("Section", "Duct | section grid", section, wire, .0017, (1, 2))
    else:
        raise ValueError("Unexpected body " + name)

bottom = min(q[..., 2].min() for q in wall.values()) - .075
floor = np.array([[[-90., -90., bottom], [-90., 90., bottom]],
                  [[90., -90., bottom], [90., 90., bottom]]])
surface("Studio", "Ground", floor, paper)
world = bpy.data.worlds.new("Soft sky")
world.use_nodes = True
sky = world.node_tree.nodes.get("Background")
sky.inputs["Color"].default_value = (.76, .84, 1., 1.)
sky.inputs["Strength"].default_value = .56
light("Key", (-5., -4., 6.), 560, 5., (1., .91, .82))
light("Intake", (-5., .3, .25), 270, 3.5, (1., .95, .88))
light("Fill", (1., -5., 2.), 420, 4., (.74, .87, 1.))
light("Rim", (4., 2., 5.), 850, 3.5, (.76, .92, 1.))
view(overview, {"Section", "Near end plate"}, "Near plate shown as a wireframe.",
     (-1., -.415, .31), "installed.png")
view(cutaway, {"Complete duct", "Near end plate", "Near plate grid"}, "Near plate hidden. Duct section.",
     (-.52, -1., .11), "installed-cutaway.png")
# Keep all k=0 blocks available for inspection in the .blend without a third preview render.
view(solid, {"Section"}, "Both end plates opaque.", (-1., -.415, .31), "installed-solid.png")
for screen in bpy.data.screens:
    for area in screen.areas:
        for space in area.spaces:
            if space.type == "FILE_BROWSER" and space.params is not None:
                # Blender saves the whole fixed-size field, including bytes
                # past the terminator. Overwrite the previous directory first.
                space.params.directory = b"." * len(space.params.directory)
                space.params.directory = b"//"
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.shading.type = "SOLID"
            space.shading.color_type = "MATERIAL"
            space.overlay.show_overlays = False
            space.region_3d.view_perspective = "CAMERA"
            space.region_3d.view_camera_zoom = 10
OUT.mkdir(parents=True, exist_ok=True)
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=str(OUT/"Installed.blend"), relative_remap=False)
for scene in (overview, cutaway):
    scene.render.filepath = str(OUT / Path(scene.render.filepath).name)
    bpy.ops.render.render(scene=scene.name, write_still=True)
