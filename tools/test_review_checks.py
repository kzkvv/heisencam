"""Regression checks for playback validation and replay provenance."""

import unittest
from subprocess import CompletedProcess
from unittest.mock import patch

from check_demo_capture import decode_frame
from quality_replay import PROFILE_FIELDS, check_baseline


class TestReviewChecks(unittest.TestCase):
    @patch("check_demo_capture.subprocess.run")
    def test_playback_requires_a_decoded_frame(self, run):
        run.return_value = CompletedProcess([], 1, b"<html>Not a video</html>")
        self.assertIsNone(decode_frame("demo", "/ffmpeg", "/vod/test/index.m3u8"))
        run.return_value = CompletedProcess([], 0, bytes(256))
        self.assertEqual(
            decode_frame("demo", "/ffmpeg", "/vod/test/index.m3u8"), bytes(256)
        )

    def test_baseline_rejects_provider_change_by_default(self):
        profile = dict.fromkeys(PROFILE_FIELDS)
        original = {
            "id": "clip",
            "expected": "tp",
            "confirmed": True,
            "detector_calls": 1,
            "input": {"decoded_sha256": "same"},
            "profile": {**profile, "execution_provider": ["CPU"]},
        }
        candidate = {**original, "profile": {**profile, "execution_provider": ["GPU"]}}
        with self.assertRaisesRegex(SystemExit, "execution_provider"):
            check_baseline([candidate], [original], 0)
        check_baseline([candidate], [original], 0, ["execution_provider"])
