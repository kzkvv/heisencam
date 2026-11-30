"""Regression checks for recorder readiness and retained camera controls."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from frigate.api.app import _camera_controls_conflict, camera_readiness, readiness
from frigate.api.media import _preview_size
from frigate.app import FrigateApp
from frigate.config import FrigateConfig
from frigate.util.object import reduce_with_cached_detections
from frigate.video.ffmpeg import CameraWatchdog


class TestReviewFixes(unittest.TestCase):
    def test_ready_requires_live_workers_and_reports_degraded_cameras_separately(self):
        worker = Mock()
        worker.is_alive.return_value = True
        camera = SimpleNamespace(
            enabled=True,
            record=SimpleNamespace(enabled=True),
            ffmpeg=SimpleNamespace(retry_interval=10),
        )
        config = SimpleNamespace(
            safe_mode=False, cameras={"sample": camera, "hidden": camera}
        )
        processor = Mock()
        dispatcher = Mock()
        dispatcher.recording_stream_status.return_value = "offline"
        request = SimpleNamespace(
            app=SimpleNamespace(
                frigate_config=config,
                state=SimpleNamespace(capture_workers=lambda: (worker,)),
                detected_frames_processor=processor,
                dispatcher=dispatcher,
            )
        )
        processor.get_current_frame_time.return_value = 0
        self.assertEqual(readiness(request).status_code, 200)
        status = json.loads(camera_readiness(request, ["sample"]).body)["cameras"]
        self.assertEqual(
            status,
            {
                "sample": {
                    "capture": "offline",
                    "last_frame_time": None,
                    "recording": "offline",
                },
            },
        )
        processor.get_current_frame_time.return_value = time.time()
        status = json.loads(camera_readiness(request, ["sample"]).body)["cameras"]
        self.assertEqual(status["sample"]["capture"], "online")
        self.assertEqual(status["sample"]["recording"], "offline")
        worker.is_alive.return_value = False
        self.assertEqual(readiness(request).status_code, 503)
        worker.is_alive.side_effect = ValueError("process object is closed")
        self.assertEqual(readiness(request).status_code, 503)
        worker = Mock()
        worker.is_alive.return_value = True
        self.assertEqual(readiness(request).status_code, 200)

    def test_recording_health_requires_a_fresh_segment_from_this_process(self):
        publish = Mock()
        state = SimpleNamespace(
            latest_valid_segment_time=900.0,
            record_process_started_at=1000.5,
            record_stale_threshold=120,
            _send_record_status=publish,
            _last_record_status="online",
        )

        CameraWatchdog._update_record_health(state, True, 1010.0)
        publish.assert_not_called()

        state.latest_valid_segment_time = 1000.0
        CameraWatchdog._update_record_health(state, True, 1010.0)
        publish.assert_not_called()

        state.latest_valid_segment_time = 1001.0
        CameraWatchdog._update_record_health(state, True, 1010.0)
        publish.assert_called_once_with("online", 1010.0)

        CameraWatchdog._update_record_health(state, True, 1121.0)
        publish.assert_called_with("offline", 1121.0)

        CameraWatchdog._update_record_health(state, False, 1011.0)
        publish.assert_called_with("offline", 1011.0)

        CameraWatchdog._start_record_health(state, 1011.5)
        self.assertEqual(state.latest_valid_segment_time, 0)

    def test_corrupt_database_is_rejected_before_maintenance(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "recorder.db"
            path.write_bytes(b"not a SQLite database")
            app = SimpleNamespace(
                config=SimpleNamespace(database=SimpleNamespace(path=str(path)))
            )
            with self.assertRaisesRegex(RuntimeError, "known-good backup"):
                FrigateApp.init_database(app)

    def test_new_observation_wins_over_a_stationary_box(self):
        region = (0, 0, 640, 640)
        box = (320, 200, 420, 480)
        cached = ("person", 0.91, box, 28000, 0.35, region)
        fresh = ("person", 0.76, box, 28000, 0.35, region)
        unmatched = ("person", 0.80, (20, 40, 120, 320), 28000, 0.35, region)
        result = reduce_with_cached_detections(
            (1080, 1920), [cached, unmatched, fresh], {id(cached), id(unmatched)}
        )
        self.assertEqual(result, [fresh, unmatched])

    def test_one_fresh_box_cannot_replace_two_stationary_tracks(self):
        region = (0, 0, 640, 640)
        left = ("person", 0.94, (110, 100, 210, 200), 10000, 1.0, region)
        right = ("person", 0.91, (170, 100, 270, 200), 10000, 1.0, region)
        fresh = ("person", 0.76, (139, 100, 239, 200), 10000, 1.0, region)
        result = reduce_with_cached_detections(
            (1080, 1920), [left, right, fresh], {id(left), id(right)}
        )
        self.assertEqual(result, [fresh, right])
        self.assertIs(result[1], right)

    def test_assignment_replaces_both_matching_stationary_tracks(self):
        region = (0, 0, 640, 640)
        left = ("person", 0.94, (40, 40, 140, 140), 10000, 1.0, region)
        right = ("person", 0.91, (90, 40, 190, 140), 10000, 1.0, region)
        center = ("person", 0.78, (63, 40, 163, 140), 10000, 1.0, region)
        outer = ("person", 0.77, (8, 40, 108, 140), 10000, 1.0, region)
        result = reduce_with_cached_detections(
            (1080, 1920), [left, right, center, outer], {id(left), id(right)}
        )
        self.assertEqual(result, [center, outer])

    def test_preview_limits_pixels_even_on_wide_cameras(self):
        frame = np.empty((480, 1920, 3), dtype=np.uint8)
        self.assertIsNone(_preview_size(frame, 4096))
        self.assertEqual(_preview_size(frame, 360), (1440, 360))

    @patch("frigate.api.app.CAMERA_CONTROLS_LOCKED", True)
    def test_capture_lock_uses_effective_existing_camera_settings(self):
        original = """mqtt:
  enabled: false
detect:
  width: 640
  height: 360
cameras:
  sample:
    ffmpeg:
      inputs:
        - path: /demo/sample.mp4
          roles: [detect]
"""
        explicit = original.replace("  sample:\n", "  sample:\n    enabled: true\n")
        added = explicit + explicit[explicit.index("  sample:") :].replace(
            "sample:", "new_camera:", 1
        )
        disabled = explicit.replace("enabled: true", "enabled: false")
        same = FrigateConfig.parse_yaml(explicit)
        added_camera = FrigateConfig.parse_yaml(added)
        disabled_camera = FrigateConfig.parse_yaml(disabled)
        # Reading the old settings must not invoke full validation or load its model.
        old_unavailable_model = original + "model: {path: 'plus://unavailable'}\n"
        with patch.object(
            FrigateConfig, "parse_yaml", side_effect=AssertionError("full parse")
        ):
            self.assertIsNone(_camera_controls_conflict(old_unavailable_model, same))
            self.assertIsNone(_camera_controls_conflict(original, added_camera))
            response = _camera_controls_conflict(original, disabled_camera)
            self.assertIsNotNone(response)
            self.assertEqual(response.status_code, 403)
