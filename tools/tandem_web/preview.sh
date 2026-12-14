#!/bin/sh
# Make just the ground view loop inline on GitHub. Two passes bound memory use.
set -eu
cd "$(dirname "$0")/../../media"
temp=$(mktemp -d)
trap 'rm -f "$temp/palette.png"; rmdir "$temp"' EXIT
clip() {
    ffmpeg -hide_banner -loglevel error -y -threads 2 -filter_threads 1 -filter_complex_threads 1 \
        -t 6 -i tandem.mp4 "$@"
}
filter="fps=10,scale=800:500:flags=lanczos"
clip -vf "$filter,palettegen=max_colors=128" -frames:v 1 "$temp/palette.png"
clip -i "$temp/palette.png" -filter_complex "[0:v]$filter[v];[v][1:v]paletteuse=dither=none" \
    -loop 0 -final_delay 70 tandem.gif
