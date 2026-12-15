"""Check the download sizes of tracked videos and display assets, without decoding them."""

import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
FILE_LIMIT = 6_500_000
VIDEO_LIMIT = 40_000_000
VIDEO = (".mp4", ".m4v", ".mov", ".webm", ".ogv", ".mkv", ".avi", ".mpg", ".mpeg")
# Browser assets and downloads. Exclude authoring files and raw research data.
ASSETS = VIDEO + (".gif", ".webp", ".apng", ".png", ".jpg", ".jpeg", ".avif",
                  ".svg", ".pdf", ".htm", ".html", ".glb", ".gltf", ".zip", ".cgns.gz", ".js")


def sizes(root, staged=False):
    """Include newly added files and exclude untracked renders and staged deletions."""
    entries = subprocess.check_output(["git", "ls-files", "--stage", "-z"], cwd=root)
    objects = {}
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        mode, oid, stage = meta.split()
        path = os.fsdecode(name)
        if not mode.startswith(b"100") or not path.lower().endswith(ASSETS):
            continue
        if stage != b"0":
            raise ValueError(f"Resolve the merge conflict in {path} first")
        objects[path] = oid
    if not staged:
        return {name: (root / name).stat().st_size for name in objects}

    # Query the exact index blobs, even when the working files have changed again.
    data = b"".join(oid + b"\n" for oid in objects.values())
    lengths = subprocess.check_output(["git", "cat-file", "--batch-check=%(objectsize)"],
                                      input=data, cwd=root).splitlines()
    if len(lengths) != len(objects) or not all(n.isdigit() for n in lengths):
        raise ValueError("Git could not read all staged assets")
    return dict(zip(objects, map(int, lengths)))


def report(files):
    videos = [size for name, size in files.items() if name.lower().endswith(VIDEO)]
    total = sum(videos)
    print(f"{len(files)} assets, {sum(files.values()):,} bytes including videos")
    print(f"{len(videos)} videos, {total:,} of {VIDEO_LIMIT:,} bytes")
    print(f"Largest assets ({FILE_LIMIT:,} bytes per file)")
    ordered = sorted(files.items(), key=lambda item: item[1], reverse=True)
    for name, size in ordered[:10]:
        print(f"{size:>12,}  {name}")
    failed = False

    def excess(n):
        return f"{n:,} byte" if n == 1 else f"{n:,} bytes"

    for name, size in ordered:
        if size > FILE_LIMIT:
            failed = True
            print(f"Reduce {name} by at least {excess(size - FILE_LIMIT)}", file=sys.stderr)
    if total > VIDEO_LIMIT:
        failed = True
        print(f"Reduce total video size by at least {excess(total - VIDEO_LIMIT)}", file=sys.stderr)
    return int(failed)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", action="store_true",
                        help="measure the full Git index instead of current working files")
    args = parser.parse_args(argv)
    try:
        return report(sizes(ROOT, args.staged))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(f"Cannot measure tracked assets. {exc}")


if __name__ == "__main__":
    sys.exit(main())
