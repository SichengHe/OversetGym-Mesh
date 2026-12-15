"""Blender 4.5 background script for one installed-fan revolution, with a section view."""
import os
from pathlib import Path
import tempfile
import subprocess

import bpy
from mathutils import Vector

CASE = Path(__file__).resolve().parents[1] / "examples" / "installed-preview"
dest = Path(os.environ.get("INSTALLED_MP4", CASE / "installed.mp4")).resolve()
if dest.exists():
    raise FileExistsError(f"Choose a new output with INSTALLED_MP4. Already exists: {dest}")
bpy.ops.wm.open_mainfile(filepath=str(Path(os.environ.get("INSTALLED_OUT", CASE)) / "Installed.blend"))
outside, inside = [bpy.data.scenes[name] for name in ("01  Installed fan", "02  Cutaway")]
if os.environ.get("USE_METAL") == "1":
    devices = bpy.context.preferences.addons["cycles"].preferences
    devices.compute_device_type = "METAL"
    devices.refresh_devices()
    for device in devices.devices:
        device.use = device.type == "METAL"
    for scene in (outside, inside):
        scene.cycles.device = "GPU"
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
        scene.cycles.denoising_use_gpu = True

# A modest change of orthographic scale in the cutaway. Both views share the
# original rotating parent in the .blend, including at each camera change.
cam = inside.camera
pos, width = cam.location.copy(), cam.data.ortho_scale
forward = cam.rotation_euler.to_matrix() @ Vector((0., 0., -1.))
toward_rotor = Vector((-.10, 0., 0.)) - pos
offset = toward_rotor - forward*toward_rotor.dot(forward)
for frame, weight in [(61, 0.), (98, 1.), (119, 1.), (156, 0.)]:
    cam.location = pos + .90*weight*offset
    cam.data.ortho_scale = width*(1-.43*weight)
    cam.keyframe_insert(data_path="location", frame=frame)
    cam.data.keyframe_insert(data_path="ortho_scale", frame=frame)

with tempfile.TemporaryDirectory() as temp:
    for scene, start, end in [(outside, 1, 60), (outside, 157, 192), (inside, 61, 156)]:
        scene.frame_start, scene.frame_end = start, end
        scene.render.resolution_percentage = 80
        scene.cycles.samples = 5
        scene.render.use_persistent_data = True
        scene.render.image_settings.file_format = "JPEG"
        scene.render.image_settings.quality = 99
        scene.render.filepath = temp+"/view-####"
        bpy.ops.render.render(scene=scene.name, animation=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-n", "-threads", "2",
                    "-framerate", "24", "-start_number", "1", "-i", temp+"/view-%04d.jpg",
                    "-frames:v", "192", "-c:v", "libx264", "-threads", "3", "-pix_fmt", "yuv420p",
                    "-crf", "16", "-movflags", "+faststart", "-metadata",
                    "title=Installed fan | Illustrative component grids before overset assembly", str(dest)],
                   check=True)
