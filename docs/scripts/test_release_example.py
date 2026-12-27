"""Verify the image that a fresh Compose checkout will run."""

import os
from pathlib import Path
import subprocess
import unittest

from tools.pin_demo_image import pin_image

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples/demo/compose.yml"


class ReleaseExampleTests(unittest.TestCase):
    def resolved_image(self, source, override=None):
        """Read the actual Compose interpolation result without starting services."""
        env = os.environ.copy()
        env.pop("HEISENCAM_IMAGE", None)
        if override is not None:
            env["HEISENCAM_IMAGE"] = override
        return subprocess.check_output(
            ["docker", "compose", "-f", "-", "config", "--images"],
            cwd=ROOT,
            env=env,
            text=True,
            input=source,
        ).strip()

    def test_default_and_override(self):
        version = (ROOT / "VERSION").read_text().strip()
        source = EXAMPLE.read_text()
        expected = f"ghcr.io/kzkvv/heisencam:{version}"
        self.assertEqual(self.resolved_image(source), expected)
        self.assertEqual(self.resolved_image(source, ""), expected)
        override = "ghcr.io/kzkvv/heisencam:candidate"
        self.assertEqual(self.resolved_image(source, override), override)

    def test_release_changes_only_the_image_tag(self):
        source = EXAMPLE.read_text()
        current = (ROOT / "VERSION").read_text().strip()
        for version in ("2030.1.3", "2030.12.45rc1"):
            with self.subTest(version=version):
                pinned = pin_image(source, version)
                expected = source.replace(f":{current}}}", f":{version}}}")
                self.assertEqual(pinned, expected)
                self.assertEqual(pin_image(pinned, version), pinned)
                self.assertEqual(
                    self.resolved_image(pinned), f"ghcr.io/kzkvv/heisencam:{version}"
                )

    def test_fail_closed_on_unexpected_source(self):
        source = EXAMPLE.read_text()
        for value in (source + source, source.replace("kzkvv/", "other/")):
            with self.assertRaises(ValueError):
                pin_image(value, "2030.1.3")
        with self.assertRaises(ValueError):
            pin_image(source, "2030.1.3\n  privileged: true")
