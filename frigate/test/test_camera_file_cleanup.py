import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from frigate.util.camera_cleanup import cleanup_camera_files


class TestCameraFileCleanup(unittest.TestCase):
    def test_only_exact_camera_artifacts_are_deleted(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            removed = (
                "recordings/2026-12-27/08/door/00.mp4",
                "clips/door-123.0-abcd-clean.webp",
                "clips/review/thumb-door-123.0-abcd.webp",
                "clips/thumbs/door/123.0-abcd.webp",
            )
            kept = (
                "recordings/2026-12-27/08/door-side/00.mp4",
                "recordings/other/08/door/00.mp4",
                "clips/door-side-123.0-abcd-clean.webp",
                "clips/review/thumb-door-side-123.0-abcd.webp",
                "clips/thumbs/door-side/123.0-abcd.webp",
                "exports/door.mp4",
            )
            for name in (*removed, *kept):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()

            with patch.multiple(
                "frigate.util.camera_cleanup",
                CLIPS_DIR=str(root / "clips"),
                RECORD_DIR=str(root / "recordings"),
                THUMB_DIR=str(root / "clips/thumbs"),
            ):
                cleanup_camera_files("door")

            self.assertTrue(all(not (root / name).exists() for name in removed))
            self.assertTrue(all((root / name).is_file() for name in kept))
