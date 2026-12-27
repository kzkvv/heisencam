import subprocess as sp
import unittest
from collections import deque
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from frigate.video.ffmpeg import CameraWatchdog


class TestRecordWatchdogStaleness(unittest.TestCase):
    def setUp(self):
        self.state = SimpleNamespace(
            _last_record_status="offline",
            _send_record_status=Mock(),
            record_enable_time=None,
            record_stale_threshold=120,
        )
        CameraWatchdog._start_record_health(self.state, 1000)

    def test_missing_first_segment_is_stale_after_startup(self):
        self.assertIsNone(CameraWatchdog._record_staleness(self.state, 1089))
        self.assertIn(
            "No new recording", CameraWatchdog._record_staleness(self.state, 1121)
        )

    def test_recording_is_healthy_until_segments_stop(self):
        self.state.latest_cache_segment_time = 1110
        self.state.latest_valid_segment_time = 1100
        self.assertIsNone(CameraWatchdog._record_staleness(self.state, 1200))
        self.assertIn(
            "No new valid", CameraWatchdog._record_staleness(self.state, 1221)
        )
        self.assertIn(
            "No new recording", CameraWatchdog._record_staleness(self.state, 1231)
        )

    def test_reenable_resets_deadline_and_requires_new_valid_segment(self):
        self.state.record_enable_time = datetime.fromtimestamp(1500, tz=UTC)
        CameraWatchdog._start_record_health(self.state, 1500)
        self.state.latest_valid_segment_time = 1499
        self.assertIsNone(CameraWatchdog._record_staleness(self.state, 1510))
        CameraWatchdog._update_record_health(self.state, True, 1510)
        self.state._send_record_status.assert_not_called()
        self.state.latest_valid_segment_time = 1501
        CameraWatchdog._update_record_health(self.state, True, 1510)
        self.state._send_record_status.assert_called_once_with("online", 1510)

    def _watchdog(self, latest_segment=1120):
        watchdog = CameraWatchdog.__new__(CameraWatchdog)
        watchdog.config = SimpleNamespace(
            name="front",
            enabled=True,
            record=SimpleNamespace(enabled=True, enabled_in_config=True),
            detect=SimpleNamespace(fps=5),
        )
        watchdog.was_enabled = True
        watchdog.was_record_enabled = True
        watchdog.was_record_enabled_in_config = True
        watchdog.sleeptime = 5
        watchdog.stop_event = Mock()
        watchdog.stop_event.wait.side_effect = [False, True]
        watchdog._update_enabled_state = Mock(return_value=False)
        watchdog._check_config_updates = Mock(return_value={})
        watchdog.segment_subscriber = Mock()
        watchdog.segment_subscriber.check_for_update.return_value = (None, None)
        watchdog.logpipe = Mock()
        watchdog.config_subscriber = Mock()
        watchdog.capture_thread = Mock()
        watchdog.capture_thread.current_frame.value = 1121
        watchdog.camera_fps = SimpleNamespace(value=5)
        watchdog._send_detect_status = Mock()
        watchdog._send_record_status = Mock()
        watchdog._last_record_status = "offline"
        watchdog.logger = Mock()
        watchdog.stop_all_ffmpeg = Mock()
        watchdog.ffmpeg_detect_process = Mock()
        watchdog.ffmpeg_detect_process.poll.return_value = None
        watchdog.detect_records = True
        watchdog.ffmpeg_other_processes = []
        watchdog.reconnect_timestamps = deque()
        watchdog.reconnects = None
        watchdog.detection_frame = None
        watchdog.record_enable_time = None
        watchdog.record_stale_threshold = 120
        watchdog._start_record_health(1000)
        watchdog.latest_valid_segment_time = latest_segment
        watchdog.latest_cache_segment_time = latest_segment

        watchdog.fps_overflow_count = 0
        return watchdog

    def _run_tick(self, watchdog):
        watchdog.reset_capture_thread = Mock()
        with (
            patch("frigate.video.ffmpeg.datetime", wraps=datetime) as clock,
            patch("frigate.video.ffmpeg.time.sleep"),
            patch("frigate.video.ffmpeg.time.monotonic", side_effect=[0, 121]),
        ):
            clock.now.return_value = datetime.fromtimestamp(1121, tz=UTC)
            watchdog.run()

    def test_running_shared_detect_restarts_only_when_recording_is_stale(self):
        for latest_segment in (0, 1000, 1120):
            with self.subTest(latest_segment=latest_segment):
                watchdog = self._watchdog(latest_segment)
                self._run_tick(watchdog)
                watchdog._send_detect_status.assert_called_once_with("online", 1121)
                self.assertEqual(
                    watchdog.reset_capture_thread.call_count, int(latest_segment < 1120)
                )

    def test_high_fps_must_persist_for_three_retry_intervals(self):
        for seconds, resets in ((3, 0), (14, 0), (15, 1)):
            with self.subTest(seconds=seconds):
                watchdog = self._watchdog()
                watchdog.sleeptime = 5
                watchdog.camera_fps.value = 20
                watchdog.fps_overflow_count = seconds - 1
                self._run_tick(watchdog)
                self.assertEqual(watchdog.reset_capture_thread.call_count, resets)

    def test_reset_waits_for_capture_without_buffering_raw_frames(self):
        for timeout in (False, True):
            with self.subTest(timeout=timeout):
                watchdog = self._watchdog()
                watchdog.start_ffmpeg_detect = Mock()
                watchdog.capture_thread.is_alive.return_value = False
                process = watchdog.ffmpeg_detect_process
                if timeout:
                    process.wait.side_effect = [sp.TimeoutExpired("ffmpeg", 30), 0]

                watchdog.reset_capture_thread()

                process.terminate.assert_called_once()
                process.communicate.assert_not_called()
                if timeout:
                    process.kill.assert_called_once()
                    self.assertEqual(
                        process.wait.call_args_list, [call(timeout=30), call()]
                    )
                else:
                    process.kill.assert_not_called()
                    process.wait.assert_called_once_with(timeout=30)
                watchdog.start_ffmpeg_detect.assert_called_once()
