"""Build the exploded view and one turn of the verified MACH JetFoil mesh in Blender 4.5."""
from pathlib import Path
import hashlib
import json
import math
import os

import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "verified/mach/jetfoil/run"
OUT = Path(os.environ.get("JETFOIL_OUT", ROOT / "blender_views")).resolve()
ASSEMBLED, TURN, FPS = 97, 192, 24


def read_grid(manifest, step):
    frame = manifest["snapshots"][step]
    raw = (RUN / frame["file"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != frame["sha256"]:
        raise ValueError(f"Plot3D checksum mismatch at snapshot {step}")
    blocks = manifest["blocks"]
    header = raw.split(b"\n", len(blocks) + 1)
    assert int(header[0]) == len(blocks)
    values = np.fromstring(header[-1], sep=" ")
    grids, start = {}, 0
    for b, dims in zip(blocks, header[1:-1]):
        shape = list(map(int, dims.split()))
        assert shape == b["shape"]
        stop = start + 3 * math.prod(shape)
        grids[b["name"]] = values[start:stop].reshape(*shape, 3, order="F")
        start = stop
    assert start == values.size
    return grids


def material(name, color, metallic=.1, rough=.35):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = rough
    return mat


def object_in(group, name, data, mat=None):
    ob = bpy.data.objects.new(name, data)
    groups[group].objects.link(ob)
    if mat:
        data.materials.append(mat)
        ob.color = mat.diffuse_color
    if group != "studio" and data is not None:
        ob.parent = carriers["hub" if name.startswith("Hub") else group]
    return ob


def surface(group, name, x, mat, periodic=True):
    # Join the duplicate circumferential seam only. Keep all span ends open.
    if periodic:
        assert np.allclose(x[0], x[-1])
        x = x[:-1]
    ni, nj, _ = x.shape
    faces = [(i*nj+j, (i+1)%ni*nj+j, (i+1)%ni*nj+j+1, i*nj+j+1)
             for i in range(ni if periodic else ni-1) for j in range(nj-1)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(x.reshape(-1, 3).tolist(), [], faces)
    mesh.update()
    mesh.polygons.foreach_set("use_smooth", [True]*len(faces))
    return object_in(group, name, mesh, mat)


def lines(group, name, strips, mat, radius):
    data = bpy.data.curves.new(name, "CURVE")
    data.dimensions = "3D"
    data.bevel_depth = radius
    data.bevel_resolution = 0
    for strip in strips:
        s = data.splines.new("POLY")
        s.points.add(len(strip)-1)
        s.points.foreach_set("co", np.c_[strip, np.ones(len(strip))].ravel())
    object_in(group, name, data, mat).visible_shadow = False


manifest = json.loads((RUN / "manifest.json").read_text())
assert manifest["settings"]["backend"] == "mach" and len(manifest["blocks"]) == 78
assert manifest["reference"]["sha256"] == hashlib.sha256(
    (ROOT / "references/jetfoil-patent.png").read_bytes()).hexdigest()
grid = read_grid(manifest, 0)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
groups = {}
for group in ("rotor", "stator", "fixed", "studio"):
    groups[group] = bpy.data.collections.new(group.title())
    scene.collection.children.link(groups[group])
spin = object_in("rotor", "Rotor | one prescribed turn", None)
spin.empty_display_size = .15
spin["Source SHA-256"] = manifest["snapshots"][0]["sha256"]
spin["Motion"] = "Positive rotation around x. Playback speed is illustrative."
scene.frame_start, scene.frame_end, scene.render.fps = 1, 300, FPS
for frame, a in [(ASSEMBLED, 0.), (ASSEMBLED + TURN, math.tau)]:
    spin.rotation_euler.x = a
    spin.keyframe_insert(data_path="rotation_euler", index=0, frame=frame)
for curve in spin.animation_data.action.fcurves:
    for key in curve.keyframe_points:
        key.interpolation = "LINEAR"

# Translations separate components for inspection only. They vanish before the turn.
carriers = {}
for part, offset, start, end in [("hub", -1.36, 23, 93), ("rotor", -.61, 17, 87),
                                 ("stator", .32, 15, 79), ("fixed", 1.34, 13, 83)]:
    carrier = object_in("rotor" if part == "hub" else part, part.title()+" | assembly", None)
    carrier.empty_display_size = .1
    carriers[part] = carrier
    if part in ("hub", "rotor"):
        carrier.parent = spin
    for frame, x in [(start, offset), (end, 0.)]:
        carrier.location.x = x
        carrier.keyframe_insert(data_path="location", index=0, frame=frame)
scene.timeline_markers.new("Exploded view | illustrative", frame=1)
for i in range(5):
    scene.timeline_markers.new(f"Mesh snapshot {i} | {90*i} degrees", frame=ASSEMBLED + i*TURN//4)

bronze = material("Rotor | copper", (.88, .245, .045), .52, .28)
index = material("Phase marker | amber", (1., .74, .035), .28, .33)
blue = material("Stator | azure", (.035, .235, .64), .38, .29)
aqua = material("Hub | teal", (.018, .47, .42), .44, .29)
steel = material("Duct | satin alloy", (.38, .52, .66), .52, .4)
ink = material("Grid | marine", (.009, .061, .095), .13, .5)
umber = material("Grid | umber", (.225, .045, .008), .1, .5)
paper = material("Cyclorama", (.66, .748, .843), 0., .88)

for row, metal, wire in [("rotor", bronze, umber), ("stator", blue, ink)]:
    strips = []
    for name, g in grid.items():
        if name.startswith(row+"_") and name[-1].isdigit():
            skin = g[:, :, 0]
            surface(row, name, skin, index if name == "rotor_01" else metal)
            strips.extend(skin[:-1:4])
            strips.extend(skin[:, ::2].swapaxes(0, 1))
    lines(row, row.title()+" | sampled grid", strips, wire, .00103)

hub = grid["hub"][:, :, 0]
surface("rotor", "Hub", hub, aqua)
lines("rotor", "Hub | wall grid", [*hub[:-1], *hub.swapaxes(0, 1)], ink, .00115)
surface("rotor", "Rotor drum", grid["rotor_drum"][:, :, 0], aqua)
# Coincident drums share a short axial overlap. Skip the first stator strip.
surface("stator", "Stator drum", grid["stator_drum"][:, 1:, 0], blue)

# The far side of the outer collar makes a cutaway without hiding either row.
duct = np.roll(grid["duct"][:-1], 23, axis=0)[:39]
surface("fixed", "Duct | outer collar cutaway", duct[:, :, -1], steel, False)
lines("fixed", "Duct | layers", [*duct[:, :, -1], *duct[:, :, -1].swapaxes(0, 1),
      *duct[0], *duct[-1], *duct[:, 0, :].swapaxes(0, 1), *duct[:, -1, :].swapaxes(0, 1)],
      ink, .0013)

floor = np.array([[[-30.,-30.,-1.16], [-30.,30.,-1.16]], [[30.,-30.,-1.16],[30.,30.,-1.16]]])
surface("studio", "Studio floor", floor, paper, False)
groups["studio"].hide_select = False
scene.world = bpy.data.worlds.new("Studio sky")
scene.world.use_nodes = True
sky = scene.world.node_tree.nodes.get("Background")
sky.inputs["Color"].default_value = (.72,.81,1.,1.)
sky.inputs["Strength"].default_value = .44

def point(ob, loc):
    ob.location = loc
    ob.rotation_euler = (-Vector(loc)).to_track_quat("-Z","Y").to_euler()
    ob.hide_set(True)  # Hide studio helpers only in the working viewport.

for name, loc, energy, size, tint in [
    ("Key", (-3.,-2.,4.), 380, 3., (1.,.89,.74)),
    ("Fill", (-2.,3.,1.), 220, 3., (.72,.84,1.)),
    ("Rim", (2.,-.6,3.), 440, 2., (.75,.9,1.))]:
    lamp = bpy.data.lights.new(name, "AREA")
    lamp.energy, lamp.size, lamp.color = energy, size, tint
    point(object_in("studio", name, lamp), loc)

camera = bpy.data.cameras.new("JetFoil")
camera.type = "ORTHO"
scene.camera = object_in("studio", "JetFoil camera", camera)
scene.camera.hide_set(True)
# Orbit around the shaft with an orthographic lens, then inspect the blade roots.
aim = object_in("studio", "Camera target", None)
aim.hide_set(True)
track = scene.camera.constraints.new("TRACK_TO")
track.target, track.track_axis, track.up_axis = aim, "TRACK_NEGATIVE_Z", "UP_Y"
wide = ((-2.35, -4.2, 2.05), (-.08, 0., -.04), 4.55)
normal = ((-3.7, -2.65, 1.55), (0., 0., -.04), 2.99)
detail = ((-2.48, -4.0, 1.82), (-.04, -.17, .47), 1.72)
for frame, shot in [(1, wide), (12, wide), (95, normal), (146, normal),
                    (193, detail), (215, detail), (265, normal), (300, normal)]:
    scene.camera.location, aim.location, camera.ortho_scale = shot
    for ob in (scene.camera, aim):
        ob.keyframe_insert(data_path="location", frame=frame)
    camera.keyframe_insert(data_path="ortho_scale", frame=frame)
scene.view_settings.look = "AgX - Medium High Contrast"
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 6
scene.cycles.max_bounces = 2
scene.cycles.use_denoising = True
scene.render.resolution_x, scene.render.resolution_y = 1088, 900
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
# Compare the Blender parent transforms with all the source coordinates, including
# the omitted background block (identity). No interpolated flow field is implied.
for step, snap in enumerate(manifest["snapshots"]):
    phase = snap["phase"]
    scene.frame_set(ASSEMBLED + round(phase * TURN))
    expected = read_grid(manifest, step)
    for block in manifest["blocks"]:
        name = block["name"]
        group = "hub" if name == "hub" else block["group"]
        pose = np.array(carriers[group].matrix_world)
        actual = grid[name] @ pose[:3, :3].T + pose[:3, 3]
        np.testing.assert_allclose(actual, expected[name], atol=5e-7, rtol=0)
    print("Verified mesh transform", scene.frame_current, phase)
del expected, actual
scene.frame_set(1)
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.shading.type = "SOLID"
            space.shading.color_type = "MATERIAL"
            space.overlay.show_overlays = False
            space.region_3d.view_perspective = "CAMERA"
            space.region_3d.view_camera_zoom = 11
OUT.mkdir(exist_ok=True)
bpy.context.preferences.filepaths.save_version = 0
scene.render.filepath = "//jetfoil.png"
bpy.ops.wm.save_as_mainfile(filepath=str(OUT/"JetFoil.blend"), relative_remap=False)
if not os.environ.get("JETFOIL_SCENE_ONLY"):
    scene.frame_set(ASSEMBLED + TURN//4)
    scene.render.filepath = str(OUT/"jetfoil.png")
    bpy.ops.render.render(write_still=True)
