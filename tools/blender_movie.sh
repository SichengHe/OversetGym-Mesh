#!/bin/bash
# Render one frame per checked mesh sample and encode a slow-motion preview.
set -eu
cd "$(dirname "$0")/.."
app="${BLENDER:-blender}"
if ! command -v "$app" >/dev/null; then
    for candidate in /Applications/Blender.app/Contents/MacOS/Blender /Volumes/Blender/Blender.app/Contents/MacOS/Blender; do
        if [ -x "$candidate" ]; then app="$candidate"; break; fi
    done
fi
out="${1:-blender_views/gust-preview.mp4}"
test ! -e "$out" || { echo "Choose a new output file"; exit 1; }
frames=$(mktemp -d)
"$app" -b --factory-startup "$PWD/blender_views/Tandem.blend" --python-exit-code 1 \
  --python-expr 'import bpy; s=bpy.context.scene; s.render.resolution_percentage=68; s.cycles.samples=4; s.cycles.max_bounces=2; s.render.use_persistent_data=True; s.render.image_settings.compression=12' \
  -o "$frames/wing-####" -F PNG -s 1 -e 121 -j 3 -a
ffmpeg -hide_banner -loglevel error -framerate 8 -pattern_type glob -i "$frames/wing-*.png" \
  -c:v libx264 -preset medium -crf 15 -pix_fmt yuv420p -movflags +faststart -n "$out"
echo "Frames in $frames"
