"""Exercise the offline asset manifest and authenticated download path with a fake gh."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mesh-replay" / "scripts"))
import fetch_assets as fetch


def entry(path, group, content=b"grid"):
    return dict(path=path, group=group, asset=path.replace("/", "--"),
                size=len(content), sha256=hashlib.sha256(content).hexdigest())


class FetchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.files = [entry("media/samples/demo.cgns.gz", "meshes"), entry("video/demo.mp4", "videos")]
        self.grid = self.root / self.files[0]["path"]
        self.manifest = dict(version=1, repository=fetch.REPO, tag="assets-v1", files=self.files)
        self.log = self.root / "calls"
        gh = self.root / "gh"
        gh.write_text(f"""#!{sys.executable}
from pathlib import Path
import os, sys
directory = Path(__file__).parent
with (directory / 'calls').open('a') as log:
    print(*sys.argv[1:], file=log)
assert sys.argv[1:4] == ['api', '--hostname', 'github.com']
base = 'repos/SichengHe/OversetGym-Mesh/releases/'
if sys.argv[4:] == [base + 'tags/assets-v1']:
    print((directory / 'release.json').read_text())
else:
    assert sys.argv[4:6] == ['-H', 'Accept: application/octet-stream']
    assert sys.argv[6] in [base + 'assets/1', base + 'assets/2']
    sys.stdout.buffer.write(os.environ.get('FAKE_DATA', 'grid').encode())
    sys.exit(int(os.environ.get('FAKE_STATUS', 0)))
""")
        gh.chmod(0o755)
        self.assets = [dict(name=f["asset"], size=f["size"], id=i) for i, f in enumerate(self.files, 1)]
        self.env = patch.dict(os.environ, PATH=str(self.root))
        self.env.start()
        self.addCleanup(self.env.stop)

    def invoke(self, *args, expected=0):
        (self.root / "assets.json").write_text(json.dumps(self.manifest))
        (self.root / "release.json").write_text(json.dumps(dict(tag_name="assets-v1", assets=self.assets)))
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = fetch.main(list(args), root=self.root)
        self.assertEqual(result, expected, err.getvalue())
        return out.getvalue() + err.getvalue()

    def test_list_and_check_are_offline(self):
        self.assertIn("8 bytes", self.invoke())
        self.assertIn("4 bytes", self.invoke("--list", "meshes"))
        self.assertIn("Missing", self.invoke("--check", "all", expected=1))
        self.assertIn("Unknown", self.invoke("unknown", expected=1))
        self.assertFalse(self.log.exists())
        self.assertFalse(self.grid.parent.exists())

    def test_group_path_all_and_verified_skip(self):
        self.invoke("meshes")
        self.assertEqual(self.grid.read_bytes(), b"grid")
        self.assertFalse((self.root / "video").exists())
        self.invoke("--check", "meshes")
        self.assertIn("Verified", self.invoke(self.files[0]["path"]))
        self.assertEqual(len(self.log.read_text().splitlines()), 2)
        self.invoke("all")
        self.invoke("--check", "all")
        self.assertEqual(len(self.log.read_text().splitlines()), 4)

    def test_check_all_remote_sizes_before_download(self):
        self.assets[1]["size"] += 1
        self.assertIn("incorrect size", self.invoke("all", expected=1))
        self.assertEqual(len(self.log.read_text().splitlines()), 1)
        self.assertFalse(self.grid.exists())

    def test_partial_corrupt_or_failed_transfers_are_never_installed(self):
        for content, code in [("bad!", "0"), ("x", "0"), ("extra", "0"), ("grid", "1")]:
            with self.subTest(content=content), patch.dict(os.environ, FAKE_DATA=content, FAKE_STATUS=code):
                self.invoke(self.files[0]["path"], expected=1)
                self.assertEqual(list(self.grid.parent.iterdir()), [])

    def test_conflicts_and_symlinks_do_not_trigger_downloads(self):
        self.grid.parent.mkdir(parents=True)
        self.grid.write_bytes(b"mine")
        self.assertIn("SHA-256", self.invoke("all", expected=1))
        self.assertEqual(self.grid.read_bytes(), b"mine")
        self.grid.unlink()
        self.grid.symlink_to("missing")
        self.invoke("meshes", expected=1)
        self.grid.unlink()
        self.grid.parent.rmdir()
        self.grid.parent.symlink_to(self.root, target_is_directory=True)
        self.invoke("meshes", expected=1)
        self.assertFalse(self.log.exists())

    def test_bad_manifest_rejected(self):
        for path in ("/tmp/fake", "media/../outside", "media//foo", ".git/config", r"a\..\b"):
            with self.subTest(path=path):
                self.files[0] = entry(path, "meshes")
                self.invoke("all", expected=1)
        self.files[0] = self.files[1]
        self.assertIn("Duplicate", self.invoke("all", expected=1))
        self.manifest["repository"] = "another/repo"
        self.assertIn("manifest", self.invoke("all", expected=1))
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
