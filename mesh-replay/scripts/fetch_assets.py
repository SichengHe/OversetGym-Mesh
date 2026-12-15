"""Restore selected optional files from OversetGym Mesh releases."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[2]
REPO = "SichengHe/OversetGym-Mesh"
GH = ["gh", "api", "--hostname", "github.com"]
API = f"repos/{REPO}/releases"
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+-]*")


def select(root, selectors):
    manifest = root / "assets.json"
    if manifest.is_symlink() or not manifest.is_file():
        raise ValueError("Run ./mesh fetch from a checkout containing assets.json")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 1 or data.get("repository") != REPO:
        raise ValueError("Expected the version 1 OversetGym-Mesh asset manifest")
    tag, files = data.get("tag"), data.get("files")
    if not isinstance(tag, str) or not NAME.fullmatch(tag) or not isinstance(files, list):
        raise ValueError("Invalid release tag or file list in assets.json")
    paths, assets, groups = set(), set(), {"all"}
    for item in files:
        if not isinstance(item, dict) or any(not isinstance(item.get(k), str)
                                             for k in ("path", "asset", "sha256", "group")):
            raise ValueError("Invalid file record in assets.json")
        path, name, group = item["path"], item["asset"], item["group"]
        if (not all(NAME.fullmatch(part) for part in path.split("/"))
                or not NAME.fullmatch(name) or not NAME.fullmatch(group) or group == "all"
                or type(item.get("size")) is not int or item["size"] < 0
                or not re.fullmatch("[0-9a-f]{64}", item["sha256"])):
            raise ValueError(f"Invalid asset record for {path!r}")
        if path.lower() in paths or name.lower() in assets:
            raise ValueError(f"Duplicate path or asset for {path}")
        paths.add(path.lower())
        assets.add(name.lower())
        groups.update((group, path))
    unknown = set(selectors) - groups
    if unknown:
        raise ValueError(f"Unknown group or path {sorted(unknown)}. Run ./mesh fetch --list")
    return tag, [f for f in files if not selectors or "all" in selectors
                 or f["group"] in selectors or f["path"] in selectors]


@contextmanager
def directory(root, path, create=False):
    """Anchor all file operations to directory handles. Never follow a symlink."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(root, flags)
    try:
        for part in path.split("/")[:-1]:
            if create:
                try:
                    os.mkdir(part, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd, Path(path).name
    finally:
        os.close(fd)


def verify(source, item, output=None):
    sha = hashlib.sha256()
    left = item["size"]
    while True:
        chunk = source.read(min(1024 * 1024, left + 1))
        if not chunk:
            break
        left -= len(chunk)
        if left < 0:
            break
        sha.update(chunk)
        if output is not None:
            output.write(chunk)
    if left or sha.hexdigest() != item["sha256"]:
        raise ValueError(f"Size or SHA-256 mismatch for {item['path']}")


def exists(root, item):
    try:
        with directory(root, item["path"]) as (fd, name):
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode) or info.st_size != item["size"]:
                raise ValueError(f"Unexpected local file at {item['path']}")
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            with os.fdopen(os.open(name, flags, dir_fd=fd), "rb") as source:
                verify(source, item)
            return True
    except FileNotFoundError:
        return False


def release(tag, missing):
    """Compare every remote size before requesting any file contents."""
    if not shutil.which("gh"):
        raise ValueError("Install GitHub CLI (gh) and run gh auth login --hostname github.com")
    info = json.loads(subprocess.check_output([*GH, f"{API}/tags/{tag}"]))
    assets = {a["name"]: a for a in info["assets"]}
    ids = {}
    for item in missing:
        name = item["asset"]
        remote = assets.get(name, {})
        if (info.get("tag_name") != tag or remote.get("size") != item["size"]
                or type(remote.get("id")) is not int or remote["id"] < 1):
            raise ValueError(f"Missing file or incorrect size for {name} in release {tag}")
        ids[name] = remote["id"]
    return ids


def download(root, item, asset_id):
    command = [*GH, "-H", "Accept: application/octet-stream", f"{API}/assets/{asset_id}"]
    with directory(root, item["path"], create=True) as (fd, name):
        tmp = ".fetch-" + secrets.token_hex(12)
        handle = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=fd)
        try:
            with os.fdopen(handle, "wb") as output, subprocess.Popen(command, stdout=subprocess.PIPE) as proc:
                try:
                    verify(proc.stdout, item, output)
                except BaseException:
                    proc.kill()
                    raise
                if proc.wait():
                    raise ValueError(f"GitHub download failed for {name}")
            # Publish only fully verified files, even if another process created name.
            os.link(tmp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        finally:
            os.unlink(tmp, dir_fd=fd)


def main(argv=None, root=ROOT):
    parser = argparse.ArgumentParser(prog="./mesh fetch", description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="list sizes without downloading (default with no arguments)")
    mode.add_argument("--check", action="store_true", help="verify local files without downloading")
    parser.add_argument("items", nargs="*", help="group, repository-relative path, or all")
    args = parser.parse_args(argv)
    try:
        tag, files = select(root, args.items)
        print(f"{tag} · {len(files)} files · {sum(f['size'] for f in files):,} bytes")
        if args.list or (not args.items and not args.check):
            for item in files:
                print(f"{item['group']:<12} {item['size']:>12,}  {item['path']}")
            return 0
        missing = []
        for item in files:
            if exists(root, item):
                print("Verified", item["path"])
            else:
                missing.append(item)
        if args.check:
            for item in missing:
                print("Missing", item["path"], file=sys.stderr)
            return int(bool(missing))
        if missing:
            required = sum(f["size"] for f in missing)
            print(f"Downloading {len(missing)} files · {required:,} bytes", flush=True)
            if required > shutil.disk_usage(root).free:
                raise ValueError("Insufficient free disk space for the selected files")
            ids = release(tag, missing)
            for item in missing:
                download(root, item, ids[item["asset"]])
                print("Installed", item["path"], flush=True)
        return 0
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"Fetch failed. {exc}. Existing files are never overwritten.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
