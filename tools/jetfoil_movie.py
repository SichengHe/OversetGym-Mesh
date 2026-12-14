"""Render the JetFoil scene in Blender and add the drawing, key and angle with FFmpeg."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
VIEWS = ROOT / "blender_views"
FPS, COUNT = 24, 300
# Blender starts at frame 1. FFmpeg drawtext starts at 0.
START, TURN = 96, 192


def render(folder, metal):
    app = os.environ.get("BLENDER") or shutil.which("blender")
    if not app:
        app = next((str(p) for base in ("/Applications", "/Volumes/Blender")
                    if (p := Path(base) / "Blender.app/Contents/MacOS/Blender").is_file()), None)
    if not app:
        raise SystemExit("Set BLENDER to the Blender 4.5 executable.")
    setup = """
import bpy
s = bpy.context.scene
assert (s.frame_start, s.frame_end, s.render.fps) == (1, 300, 24)
assert (s.render.resolution_x, s.render.resolution_y) == (1088, 900)
s.cycles.samples = 7
s.render.use_persistent_data = True
s.render.image_settings.quality = 100
"""
    if metal:
        setup += """
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "METAL"
prefs.refresh_devices()
for device in prefs.devices:
    device.use = device.type == "METAL"
s.cycles.device = "GPU"
s.cycles.denoiser = "OPENIMAGEDENOISE"
s.cycles.denoising_use_gpu = True
"""
    subprocess.run([app, "-b", "--factory-startup", VIEWS / "JetFoil.blend", "-t", "5",
                    "--python-exit-code", "1", "--python-expr", setup,
                    "-o", folder / "mach-####", "-F", "JPEG", "-a"], check=True)


def labels():
    ink, teal, slate = "15344a", "007779", "465e70"
    filters = []
    fonts = Path("/System/Library/Fonts/Supplemental")

    def text(label, x, y, size, color=ink, bold=False, when=None):
        font = fonts / ("Arial Bold.ttf" if bold else "Arial.ttf")
        style = f"fontfile='{font}'" if font.exists() else "font='DejaVu Sans" + (" Bold'" if bold else "'")
        cue = f":enable='{when}'" if when else ""
        filters.append(f"drawtext={style}:text='{label}':fontsize={size}:fontcolor=0x{color}:x={x}:y={y}{cue}")

    def box(x, y, w, h, color):
        filters.append(f"drawbox=x={x}:y={y}:w={w}:h={h}:color=0x{color}:t=fill")

    text("OversetGym Mesh", 42, 45, 26, teal, True)
    text("JetFoil", 39, 103, 78, bold=True)
    text("78-block ducted fan mesh", 43, 191, 30, slate)
    text("Whisper Aero  ·  US 12,291,977 B2  ·  Fig. 2A", "(512-tw)/2", 578, 20, slate)
    for x, y, color, name in [(44, 646, "db6e25", "45 rotor blades"), (277, 646, "2876bb", "28 stator vanes"),
                              (44, 694, "119e98", "Hub"), (277, 694, "8093a7", "Duct cutaway")]:
        box(x, y+3, 15, 15, color)
        text(name, x+26, y, 24)
    box(44, 748, 424, 2, "d8e2e7")
    text("Assembly view", 43, 783, 30, bold=True, when=f"lt(n,{START})")
    text("Parts separated for clarity", 44, 831, 23, slate, when=f"lt(n,{START})")
    phase = f"clip((n-{START})/{TURN},0,1)"
    text("Rotor angle", 43, 783, 30, bold=True, when=f"gte(n,{START})")
    text(r"%{eif\:round(360*" + phase + r")\:d}°", "468-tw", 781, 32, teal, True, f"gte(n,{START})")
    filters.append(f"drawbox=x=44:y=839:w=424:h=6:color=0xd8e2e7:t=fill:enable='gte(n,{START})'")
    return ",".join(filters)


def encode(folder, dest):
    for number in range(1, COUNT+1):
        path = folder / f"mach-{number:04d}.jpg"
        if not path.is_file() or not path.stat().st_size:
            raise SystemExit(f"Missing render {path}")
    # 'overlay' counts frames from 1. The angle and progress strip reach 360 at frame 289.
    graph = (
        "[0:v]scale=1088:900:in_range=full:out_range=tv:out_color_matrix=bt709,"
        "format=yuv444p,pad=1600:900:512:0:white[scene];"
        "[1:v]scale=424:-1:flags=lanczos,format=yuv444p[figure];"
        "[scene][figure]overlay=44:243:format=yuv444," + labels() + "[titled];"
        f"color=0x007779:s=424x6:r={FPS},format=yuv444p[bar];"
        f"[titled][bar]overlay=x='44-424+424*clip((n-{START+1})/{TURN},0,1)':y=839:format=yuv444:shortest=1,"
        "drawbox=x=0:y=837:w=44:h=10:color=white:t=fill,format=yuv420p[out]"
    )
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-n", "-filter_complex_threads", "2",
                    "-framerate", str(FPS), "-start_number", "1", "-i", folder / "mach-%04d.jpg",
                    "-i", ROOT / "references/jetfoil-patent.png", "-filter_complex", graph, "-map", "[out]",
                    "-frames:v", str(COUNT), "-c:v", "libx264", "-threads", "3", "-preset", "medium",
                    "-crf", "15", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_trc", "bt709",
                    "-color_primaries", "bt709", "-movflags", "+faststart",
                    "-metadata", "title=JetFoil | OversetGym Mesh",
                    "-metadata", "comment=Illustrative mesh motion. Drawing: Whisper Aero, US 12,291,977 B2, Fig. 2A.",
                    dest], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=VIEWS / "jetfoil-preview.mp4")
    parser.add_argument("--metal", action="store_true", help="use Apple Metal instead of CPU rendering")
    parser.add_argument("--frames", type=Path, help="encode existing mach-####.jpg frames without rendering")
    parser.add_argument("--preview", type=Path, help="also save a looping WebP of the model for the README")
    args = parser.parse_args()
    if args.output.exists() or (args.preview and args.preview.exists()):
        parser.error("Choose a new output path.")
    if args.frames:
        encode(args.frames, args.output)
    else:
        with tempfile.TemporaryDirectory() as folder:
            render(Path(folder), args.metal)
            encode(Path(folder), args.output)
    if args.preview:
        # The README already shows the drawing in the adjacent column.
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-n", "-threads", "2",
                        "-i", args.output, "-vf", "crop=1088:900:512:0,scale=448:-2:flags=lanczos",
                        "-an", "-c:v", "libwebp_anim", "-quality", "78", "-loop", "0",
                        args.preview], check=True)


if __name__ == "__main__":
    main()
