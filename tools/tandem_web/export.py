"""Export a temporary copy of the Blender shape keys as relative glTF targets."""
from pathlib import Path
import sys

import bpy

output = Path(sys.argv[sys.argv.index("--") + 1])
scene = bpy.context.scene
if scene.frame_start != 1 or scene.frame_end != 121:
    raise ValueError("Expected the original 121-frame Tandem scene")

animated = 0
for obj in scene.objects:
    if obj.type != "MESH" or not obj.data.shape_keys:
        continue
    keys = obj.data.shape_keys
    if keys.use_relative or len(keys.key_blocks) != 41:
        raise ValueError(f"{obj.name} needs 41 absolute shape keys")
    keys.animation_data_clear()
    keys.use_relative = True
    last = len(keys.key_blocks) - 1
    for i, key in enumerate(keys.key_blocks):
        if not i:
            continue
        key.relative_key = keys.key_blocks[0]
        for j in range(i - 1, min(i + 1, last) + 1):
            key.value = float(i == j)
            key.keyframe_insert("value", frame=1 + 3*j)
    for curve in keys.animation_data.action.fcurves:
        for point in curve.keyframe_points:
            point.interpolation = "LINEAR"
    animated += 1

if animated != 8:
    raise ValueError("Missing wing surfaces or animated grid lines")
scene.frame_set(1)
bpy.ops.export_scene.gltf(
    filepath=str(output), export_format="GLB", export_animations=True,
    export_morph=True, use_mesh_edges=True, export_morph_normal=False,
)
