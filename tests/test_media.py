"""Media size checks need only Python and a temporary Git index."""

from contextlib import redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_media as media


class MediaTests(unittest.TestCase):
    def test_file_and_video_limits_are_inclusive(self):
        files = {"clip.mp4": media.VIDEO_LIMIT // 2}
        files["last.MOV"] = media.VIDEO_LIMIT - sum(files.values())
        files["mesh.webp"] = media.FILE_LIMIT
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(media.report(files), 0)
            self.assertIn(f"2 videos, {media.VIDEO_LIMIT:,}", out.getvalue())
            self.assertEqual(err.getvalue(), "")
            files["last.MOV"] += 1
            files["mesh.webp"] += 10
            self.assertEqual(media.report(files), 1)
        self.assertIn("mesh.webp by at least 10 bytes", err.getvalue())
        self.assertIn("total video size", err.getvalue())

    @unittest.skipUnless((media.ROOT / ".git").exists(), "Needs the Git file list")
    def test_project_assets(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(media.report(media.sizes(media.ROOT)), 0)

    def test_index_and_worktree(self):
        env = {key: val for key, val in os.environ.items() if not key.startswith("GIT_")}
        with patch.dict(os.environ, env, clear=True), tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            files = {"new clip.MP4": 7, "wing.cgns.gz": 16, "view.html": 4, "demo.ZIP": 3,
                     "frame.PNG": 8, "poster.jpg": 11, "loop.gif": 2}
            for name, length in files.items():
                (root / name).write_bytes(b"x" * length)
            (root / "notes.txt").write_bytes(b"notes")
            subprocess.run(["git", "add", "--", *files, "notes.txt"], cwd=root, check=True)
            (root / "new clip.MP4").write_bytes(b"changed file")
            (root / "untracked.mp4").write_bytes(b"draft")
            initial = media.archive_size(root)
            self.assertGreater(initial, 0)
            self.assertEqual(media.sizes(root, staged=True), files)
            self.assertEqual(media.sizes(root), {**files, "new clip.MP4": 12})
            subprocess.run(["git", "rm", "--cached", "-q", "frame.PNG"], cwd=root, check=True)
            self.assertNotIn("frame.PNG", media.sizes(root, staged=True))
            self.assertLess(media.archive_size(root), initial)


if __name__ == "__main__":
    unittest.main()
