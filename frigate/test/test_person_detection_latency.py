"""Regression tests for timely person review and bounded calibration scans."""

import unittest
from queue import Queue
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock, patch

import numpy as np
from norfair.camera_motion import TranslationTransformation

from frigate.camera import PTZMetrics
from frigate.camera.state import CameraState
from frigate.config import FrigateConfig
from frigate.config.camera.objects import (
    FreshConfirmationConfig,
    FreshConfirmationMotionConfig,
)
from frigate.config.camera.zone import ZoneConfig
from frigate.detectors.detector_config import ModelConfig
from frigate.events.maintainer import EventProcessor
from frigate.events.types import EventStateEnum, EventTypeEnum
from frigate.models import Event
from frigate.motion import MotionDetector
from frigate.motion.improved_motion import ImprovedMotionDetector
from frigate.review.maintainer import ActiveObjects
from frigate.track.norfair_tracker import NorfairTracker
from frigate.track.object_processing import TrackedObjectProcessor
from frigate.util.image import SharedMemoryFrameManager
from frigate.util.object import create_empty_regions_grid, create_tensor_input
from frigate.video.detect import process_frames

Box = tuple[int, int, int, int]
Detection = tuple[str, float, Box, int, float, Box]
PERSON_PATH = ((260, 150, 300, 250), (272, 150, 312, 250), (284, 150, 324, 250))


def person_detection(box: Box, score: float, region: Box) -> Detection:
    """Return a detector result in camera coordinates."""
    width, height = box[2] - box[0], box[3] - box[1]
    return ("person", score, box, width * height, width / height, region)


class TestPersonDetectionLatency(unittest.TestCase):
    def setUp(self) -> None:
        self.config = FrigateConfig.parse_object(
            {
                "mqtt": {"enabled": False},
                "ffmpeg": {"hwaccel_args": []},
                "objects": {
                    "track": ["person"],
                    "filters": {"person": {"min_score": 0.5, "threshold": 0.7}},
                },
                "motion": {"enabled": True},
                "record": {"enabled": True},
                "snapshots": {"enabled": False},
                "review": {
                    "alerts": {"labels": ["person"]},
                    "detections": {"enabled": False},
                },
                "cameras": {
                    "entry": {
                        "mqtt": {"enabled": False},
                        "ffmpeg": {
                            "inputs": [
                                {"path": "/dev/null", "roles": ["detect", "record"]}
                            ]
                        },
                        "detect": {
                            "enabled": True,
                            "width": 640,
                            "height": 480,
                            "fps": 5,
                            "min_initialized": 2,
                            "idle_scan_interval": 0,
                        },
                    }
                },
            }
        )
        self.camera = self.config.cameras["entry"]
        self.frames = Mock(spec=SharedMemoryFrameManager)
        self.frames.get.return_value = np.zeros(
            self.camera.frame_shape_yuv, dtype=np.uint8
        )
        self.ptz = PTZMetrics(autotracker_enabled=False)
        self.tracker = NorfairTracker(self.camera, self.ptz)
        self.tracker.frame_manager = self.frames
        self.state = CameraState(self.camera.name, self.config, self.frames, Mock())
        self.review_frames: list[int] = []
        self.model_box_frames: set[int] = set()

    def _timestamp(self, frame: int) -> float:
        return 100 + frame / self.camera.detect.fps

    def _frame_number(self, timestamp: float) -> int:
        return round((timestamp - 100) * self.camera.detect.fps)

    def _update_review(
        self,
        frame_name: str,
        timestamp: float,
        tracks: dict[str, dict[str, Any]],
        motion: list[Box],
        regions: list[Box],
    ) -> None:
        self.state.update(frame_name, timestamp, tracks, motion, regions)
        objects = [obj.to_dict() for obj in self.state.tracked_objects.values()]
        if ActiveObjects(timestamp, self.camera, objects).has_active_objects():
            self.review_frames.append(self._frame_number(timestamp))

    def _track_frame(self, index: int, box: Box | None, score: float = 0.9) -> None:
        name, timestamp = str(index), self._timestamp(index)
        detections = [person_detection(box, score, (0, 0, 416, 416))] if box else []
        self.tracker.match_and_update(name, timestamp, detections)
        tracks = {
            key: {**obj, "attributes": []}
            for key, obj in self.tracker.tracked_objects.items()
        }
        self._update_review(name, timestamp, tracks, [], [])

    def _capture_events(self, *, dispatcher: Mock | None = None) -> Mock:
        # Register the real callbacks without starting worker threads or IPC.
        processor = TrackedObjectProcessor.__new__(TrackedObjectProcessor)
        processor.config = self.config
        processor.frame_manager = self.frames
        processor.ptz_autotracker_thread = Mock()
        processor.dispatcher = dispatcher if dispatcher is not None else Mock()
        processor.requestor = Mock()
        event_sender = Mock()
        processor.event_sender = event_sender
        processor.camera_states = {}
        processor.camera_activity = {}
        processor.create_camera_state(self.camera.name)
        self.state = processor.camera_states[self.camera.name]
        return event_sender

    def test_short_moving_person_reaches_review_before_leaving(self) -> None:
        event_sender = self._capture_events()
        for index, (box, score) in enumerate(
            zip(PERSON_PATH, (0.51, 0.73, 0.96), strict=True), 1
        ):
            self._track_frame(index, box, score)
        self._track_frame(4, None)

        self.assertEqual(self.review_frames, [3])
        messages = [call.args[0] for call in event_sender.publish.call_args_list]
        self.assertEqual(
            [message[:4] for message in messages],
            [
                (
                    EventTypeEnum.tracked_object,
                    EventStateEnum.start,
                    self.camera.name,
                    "3",
                ),
                (
                    EventTypeEnum.tracked_object,
                    EventStateEnum.update,
                    self.camera.name,
                    "3",
                ),
            ],
        )
        start, update = (message[-1] for message in messages)
        self.assertEqual(start["id"], update["id"])
        self.assertFalse(update["false_positive"])
        self.assertTrue(update["has_clip"])
        # Duplicating the last score would increase the published median.
        self.assertAlmostEqual(update["computed_score"], 0.73)

        writer = EventProcessor.__new__(EventProcessor)
        writer.config = self.config
        writer.events_in_process = {start["id"]: start}
        with patch.object(Event, "insert") as insert:
            writer.handle_object_detection(
                EventStateEnum.update, self.camera.name, update
            )
        insert.return_value.on_conflict.return_value.execute.assert_called_once_with()
        stored = insert.call_args.args[0]
        self.assertTrue(stored[Event.has_clip])
        self.assertGreaterEqual(stored[Event.start_time], self._timestamp(1))
        self.assertLessEqual(
            stored[Event.start_time], self._timestamp(len(PERSON_PATH))
        )

        self._track_frame(5, (296, 150, 336, 250))
        person = next(iter(self.state.tracked_objects.values()))
        self.assertEqual(
            [timestamp for _, timestamp in person.path_data],
            [self._timestamp(3), self._timestamp(5)],
        )

    def test_confirmation_area_keeps_tracking_until_a_large_enough_frame(self) -> None:
        self.camera.objects.filters["person"].min_confirmation_area = 5000
        self.camera.mqtt.enabled = True
        dispatcher = Mock()
        sender = self._capture_events(dispatcher=dispatcher)

        def snapshots() -> list:
            return [
                call
                for call in dispatcher.publish.call_args_list
                if call.args[0] == f"{self.camera.name}/person/snapshot"
            ]

        for index, box in enumerate(PERSON_PATH, 1):
            self._track_frame(index, box)
        start = sender.publish.call_args_list[0].args[0]
        self.assertEqual(start[1], EventStateEnum.start)
        self.assertEqual(sender.publish.call_count, 1)
        self.assertIsNone(start[-1]["snapshot"])
        self.assertEqual(self.review_frames, [])
        self.assertEqual(snapshots(), [])

        self._track_frame(4, (296, 150, 346, 250), score=0.75)
        update = sender.publish.call_args_list[-1].args[0]
        self.assertEqual(update[1], EventStateEnum.update)
        self.assertEqual(update[-1]["id"], start[-1]["id"])
        self.assertTrue(update[-1]["has_clip"])
        self.assertEqual(update[-1]["snapshot"]["area"], 5000)
        self.assertEqual(self.review_frames, [4])
        self.assertEqual(len(snapshots()), 1)

        self._track_frame(5, (312, 150, 352, 250))
        self.assertEqual(self.review_frames, [4, 5])

    def test_confirmation_ceiling_keeps_the_track_and_delays_the_snapshot(self) -> None:
        self.camera.objects.filters["person"].max_confirmation_area = 3500
        sender = self._capture_events()
        for index, box in enumerate(PERSON_PATH, 1):
            self._track_frame(index, box)
        start = sender.publish.call_args_list[0].args[0][-1]
        self.assertIsNone(start["snapshot"])
        self.assertEqual(self.review_frames, [])

        self._track_frame(4, (296, 150, 331, 250))
        update = sender.publish.call_args_list[-1].args[0][-1]
        self.assertEqual(update["id"], start["id"])
        self.assertEqual(update["snapshot"]["area"], 3500)
        self.assertTrue(update["has_clip"])
        self._track_frame(5, (308, 150, 348, 250))
        self.assertEqual(self.review_frames, [4, 5])

    def test_confirmation_ceiling_applies_on_zone_entry(self) -> None:
        zone = ZoneConfig(
            coordinates="0.4,0.4,0.6,0.4,0.6,0.6,0.4,0.6",
            filters={"person": {"max_confirmation_area": 3500}},
            inertia=1,
        )
        zone.generate_contour(self.camera.frame_shape)
        self.camera.zones = {"entry_zone": zone}
        self.camera.review.alerts.required_zones = ["entry_zone"]
        self._capture_events()
        for index, box in enumerate(PERSON_PATH, 1):
            self._track_frame(index, box)
        person = next(iter(self.state.tracked_objects.values()))
        self.assertFalse(person.false_positive)
        self.assertEqual(person.entered_zones, [])

        self._track_frame(4, (296, 150, 331, 250))
        self.assertEqual(person.entered_zones, ["entry_zone"])
        self.assertTrue(person.has_clip)
        self._track_frame(5, (308, 150, 348, 250))
        self.assertEqual(person.current_zones, ["entry_zone"])

    def test_zone_confirmation_area_checks_the_entry_frame(self) -> None:
        zone = ZoneConfig(
            coordinates="0.4,0.4,0.6,0.4,0.6,0.6,0.4,0.6",
            filters={"person": {"min_area": 4500, "min_confirmation_area": 5000}},
            inertia=1,
        )
        zone.generate_contour(self.camera.frame_shape)
        self.camera.zones = {"entry_zone": zone}
        self.camera.review.alerts.required_zones = ["entry_zone"]
        self._capture_events()
        for index, box in enumerate(PERSON_PATH, 1):
            self._track_frame(index, box)
        person = next(iter(self.state.tracked_objects.values()))
        self.assertFalse(person.false_positive)
        self._track_frame(4, (296, 150, 342, 250))
        self._track_frame(5, (308, 150, 348, 250))
        self.assertEqual(person.entered_zones, [])
        self._track_frame(6, (320, 150, 370, 250))
        self.assertEqual(person.entered_zones, ["entry_zone"])
        self.assertTrue(person.has_clip)
        self._track_frame(7, (332, 150, 372, 250))
        self.assertEqual(person.current_zones, ["entry_zone"])

    def test_weak_moving_person_does_not_trigger_review(self) -> None:
        # Include an update after registration while the person is still visible.
        for index, box in enumerate((*PERSON_PATH, (296, 150, 336, 250)), 1):
            self._track_frame(index, box, score=0.55)

        self.assertEqual(len(self.state.tracked_objects), 1)
        self.assertTrue(next(iter(self.state.tracked_objects.values())).false_positive)
        self.assertEqual(self.review_frames, [])

    def test_fresh_confirmation_publishes_a_sparse_person_track(self) -> None:
        self.camera.objects.fresh_confirmation["person"] = FreshConfirmationConfig(
            mode="enabled"
        )
        event_sender = self._capture_events()

        for index, score in enumerate((0.55, 0.55, 0.55, 0.8, 0.55, 0.8), 1):
            x = 260 + index * 6
            self._track_frame(index, (x, 150, x + 40, 250), score)

        self.assertEqual(self.review_frames, [6])
        updates = [
            call.args[0][-1]
            for call in event_sender.publish.call_args_list
            if call.args[0][1] == EventStateEnum.update
        ]
        self.assertEqual(len(updates), 1)
        self.assertFalse(updates[0]["false_positive"])
        self.assertLess(updates[0]["computed_score"], 0.7)

    def test_motion_confirmation_uses_the_initial_fresh_track_observation(self) -> None:
        self.camera.objects.fresh_confirmation["person"] = FreshConfirmationConfig(
            mode="enabled",
            min_hits=3,
            motion=FreshConfirmationMotionConfig(min_score=0.6),
        )
        event_sender = self._capture_events()

        # Norfair exposes this track on frame 3. Frames 3 through 5 are the
        # only fresh observations that reach CameraState for this track.
        for index in range(1, 6):
            left = 230 + index * 16
            self._track_frame(index, (left, 150, left + 40, 250), 0.65)
        self._track_frame(6, None)

        updates = [
            call.args[0]
            for call in event_sender.publish.call_args_list
            if call.args[0][1] == EventStateEnum.update
            and not call.args[0][-1]["false_positive"]
        ]
        self.assertIn(5, self.review_frames)
        self.assertEqual([update[3] for update in updates], ["5"])

    def test_weak_motion_can_be_limited_to_distant_subjects(self) -> None:
        self.camera.objects.fresh_confirmation["person"] = FreshConfirmationConfig(
            mode="enabled",
            min_hits=3,
            max_frame_area=0.02,
            motion=FreshConfirmationMotionConfig(min_score=0.6),
        )
        sender = self._capture_events()
        for index in range(1, 6):
            name, timestamp = str(index), self._timestamp(index)
            left = 60 + 16 * index
            right = 320 + 24 * index
            boxes = [(left, 50, left + 40, 150), (right, 200, right + 75, 350)]
            self.tracker.match_and_update(
                name,
                timestamp,
                [person_detection(box, 0.65, (0, 0, 640, 480)) for box in boxes],
            )
            tracks = {
                key: {**obj, "attributes": []}
                for key, obj in self.tracker.tracked_objects.items()
            }
            self._update_review(name, timestamp, tracks, [], [])

        self.assertEqual(len(self.state.tracked_objects), 2)
        self.assertEqual(self.review_frames, [5])
        self.assertEqual(
            [
                call.args[0][-1]["area"]
                for call in sender.publish.call_args_list
                if call.args[0][1] == EventStateEnum.update
            ],
            [4000],
        )

    def test_slow_person_reaches_review_on_the_fourth_strong_frame(self) -> None:
        self.camera.objects.fresh_confirmation["person"] = FreshConfirmationConfig(
            mode="enabled",
            min_hits=3,
            motion=FreshConfirmationMotionConfig(min_score=0.6, min_strong_hits=4),
        )
        event_sender = self._capture_events()

        # The subject enters and stops. Only the last four scores are strong.
        for index in range(1, 13):
            box = PERSON_PATH[min(index, 3) - 1]
            self._track_frame(index, box, 0.62 if index <= 8 else 0.74)

        self.assertEqual(self.review_frames, [12])
        updates = [
            call.args[0]
            for call in event_sender.publish.call_args_list
            if call.args[0][1] == EventStateEnum.update
            and not call.args[0][-1]["false_positive"]
        ]
        self.assertEqual([update[3] for update in updates], ["12"])
        self.assertLess(updates[0][-1]["computed_score"], 0.7)

    def test_strong_hits_do_not_bypass_the_review_movement_requirement(self) -> None:
        self.camera.objects.fresh_confirmation["person"] = FreshConfirmationConfig(
            mode="enabled",
            motion=FreshConfirmationMotionConfig(min_score=0.6, min_strong_hits=4),
        )
        for index in range(1, 13):
            self._track_frame(index, PERSON_PATH[0], 0.62 if index <= 8 else 0.74)
        self.assertFalse(next(iter(self.state.tracked_objects.values())).false_positive)
        self.assertEqual(self.review_frames, [])

    def test_shadow_confirmation_reports_only_at_track_end(self) -> None:
        self.camera.objects.fresh_confirmation["person"] = FreshConfirmationConfig(
            mode="shadow"
        )
        event_sender = self._capture_events()

        for index, score in enumerate((0.55, 0.55, 0.55, 0.8, 0.55, 0.8), 1):
            x = 260 + index * 6
            self._track_frame(index, (x, 150, x + 40, 250), score)

        self.assertEqual(self.review_frames, [])
        self.assertTrue(next(iter(self.state.tracked_objects.values())).false_positive)
        with self.assertLogs("frigate.camera.state", level="INFO") as logs:
            self._update_review("7", self._timestamp(7), {}, [], [])
            self._update_review("8", self._timestamp(8), {}, [], [])

        self.assertEqual(
            logs.output,
            [
                "INFO:frigate.camera.state:entry: "
                "Fresh confirmation matched an unconfirmed person track"
            ],
        )
        self.assertEqual(
            [call.args[0][1] for call in event_sender.publish.call_args_list],
            [EventStateEnum.start, EventStateEnum.end],
        )

    def test_registration_uses_current_score_even_when_history_omits_it(self) -> None:
        self.camera.detect.min_initialized = 7
        self.tracker = NorfairTracker(self.camera, self.ptz)
        self.tracker.frame_manager = self.frames
        scores = (0.85, 0.72, 0.72, 0.51, 0.51, 0.71, 0.51, 0.91)
        for index, score in enumerate(scores, 1):
            left = 260 + (index - 1) * 6
            self._track_frame(index, (left, 150, left + 40, 250), score)

        self.assertEqual(len(self.state.tracked_objects), 1)
        self.assertEqual(self.review_frames, [len(scores)])
        person = next(iter(self.state.tracked_objects.values()))
        self.assertAlmostEqual(person.computed_score, 0.71)

    def _set_ptz_offsets(self, offsets: tuple[int, ...]) -> None:
        self.camera.onvif.autotracking.enabled_in_config = True
        self.ptz.autotracker_enabled.value = True
        self.tracker = NorfairTracker(self.camera, self.ptz)
        self.tracker.frame_manager = self.frames
        estimator = Mock()
        estimator.motion_estimator.side_effect = [
            TranslationTransformation(np.array([offset, 0])) for offset in offsets
        ]
        self.tracker.ptz_motion_estimator = estimator

    def test_ptz_pan_does_not_confirm_a_stationary_person(self) -> None:
        for stop_frame, offsets in ((None, (0, 12, 24)), (2, (0, 24, 24))):
            with self.subTest(stop_frame=stop_frame):
                self._set_ptz_offsets(offsets)
                self.ptz.start_time.value = self._timestamp(0)
                self.ptz.stop_time.value = 0.0
                self.ptz.motor_stopped.clear()
                self.review_frames.clear()
                event_sender = self._capture_events()
                for index, offset in enumerate(offsets, 1):
                    if stop_frame is not None and index == stop_frame + 1:
                        self.ptz.stop_time.value = self._timestamp(stop_frame)
                        self.ptz.motor_stopped.set()
                    self._track_frame(index, (260 + offset, 150, 300 + offset, 250))

                self.assertEqual(len(self.state.tracked_objects), 1)
                self.assertEqual(self.review_frames, [])
                self.assertEqual(
                    [call.args[0][1] for call in event_sender.publish.call_args_list],
                    [EventStateEnum.start],
                )

    def test_person_movement_after_ptz_settles_reaches_review(self) -> None:
        self._set_ptz_offsets((24, 24, 24))
        self.ptz.start_time.value = self._timestamp(-3)
        self.ptz.stop_time.value = self._timestamp(0)
        for index, box in enumerate(PERSON_PATH, 1):
            self._track_frame(index, box)

        self.assertEqual(self.review_frames, [len(PERSON_PATH)])

    def test_box_resizing_without_displacement_does_not_trigger_review(self) -> None:
        for index, box in enumerate(
            ((260, 150, 300, 250), (256, 137, 304, 250), (252, 124, 308, 250)), 1
        ):
            self._track_frame(index, box)
        self._track_frame(4, None)

        self.assertEqual(len(self.state.tracked_objects), 1)
        self.assertFalse(next(iter(self.state.tracked_objects.values())).false_positive)
        self.assertEqual(self.review_frames, [])

    def test_centered_box_growth_does_not_create_a_review_event(self) -> None:
        event_sender = self._capture_events()
        # Both edges move while the person stays centered at the same position.
        for index, box in enumerate(
            ((260, 150, 300, 250), (257, 137, 303, 263), (253, 124, 307, 276)), 1
        ):
            self._track_frame(index, box)
        self._track_frame(4, None)

        self.assertEqual(len(self.state.tracked_objects), 1)
        self.assertEqual(self.review_frames, [])
        self.assertFalse(
            any(
                call.args[0][-1]["has_clip"]
                for call in event_sender.publish.call_args_list
            )
        )

    def test_vertical_movement_with_box_growth_still_reaches_review(self) -> None:
        for index, box in enumerate(
            ((260, 150, 300, 250), (258, 162, 302, 268), (256, 174, 304, 286)), 1
        ):
            self._track_frame(index, box)
        self._track_frame(4, None)

        self.assertEqual(self.review_frames, [3])

    def test_stationary_short_track_does_not_publish_an_early_update(self) -> None:
        event_sender = self._capture_events()
        for index, score in enumerate((0.55, 0.72, 0.73), 1):
            self._track_frame(index, PERSON_PATH[0], score)
        self._track_frame(4, None)

        self.assertEqual(
            [call.args[0][1] for call in event_sender.publish.call_args_list],
            [EventStateEnum.start],
        )

    def test_missed_frame_cannot_complete_entry_into_required_zone(self) -> None:
        zone = ZoneConfig(
            coordinates="0.465,0.46,0.54,0.46,0.54,0.58,0.465,0.58",
            inertia=2,
        )
        zone.generate_contour(self.camera.frame_shape)
        self.camera.zones = {"entry_zone": zone}
        self.camera.review.alerts.required_zones = ["entry_zone"]
        event_sender = self._capture_events()
        for index, box in enumerate(PERSON_PATH, 1):
            self._track_frame(index, box)
        self._track_frame(4, None)

        person = next(iter(self.state.tracked_objects.values()))
        self.assertEqual(person.entered_zones, [])
        self.assertFalse(
            any(
                call.args[0][-1]["has_clip"]
                for call in event_sender.publish.call_args_list
            )
        )

        self._track_frame(5, (304, 150, 344, 250))
        self._track_frame(6, (305, 150, 345, 250))
        self.assertEqual(person.current_zones, ["entry_zone"])
        self.assertTrue(person.has_clip)

        self._track_frame(7, None)
        self.assertEqual(person.current_zones, ["entry_zone"])

    def test_first_frame_zone_snapshot_is_published_once(self) -> None:
        zone = ZoneConfig(
            coordinates="0.465,0.46,0.54,0.46,0.54,0.58,0.465,0.58",
            inertia=1,
        )
        zone.generate_contour(self.camera.frame_shape)
        self.camera.zones = {"entry_zone": zone}
        self.camera.mqtt.enabled = True
        self.camera.mqtt.required_zones = ["entry_zone"]
        dispatcher = Mock()
        self._capture_events(dispatcher=dispatcher)
        for index, box in enumerate((*PERSON_PATH, None), 1):
            self._track_frame(index, box)
            snapshot_calls = [
                call
                for call in dispatcher.publish.call_args_list
                if call.args[0] == f"{self.camera.name}/person/snapshot"
            ]
            expected_count = 1 if index >= len(PERSON_PATH) else 0
            self.assertEqual(len(snapshot_calls), expected_count, f"frame {index}")

    def _run_camera(
        self,
        calibrating: list[bool] | None,
        visible: tuple[Box | None, ...] = (),
        *,
        model_scores: dict[int, float] | None = None,
    ) -> list[tuple[int, Box]]:
        """Feed marked frames, using real motion analysis when no states are supplied."""
        scores = model_scores or {}
        frame_queue = Queue()
        detected_frames = Queue()
        frame_count = len(visible) if calibrating is None else len(calibrating)
        for index in range(1, frame_count + 1):
            frame_queue.put((str(index), self._timestamp(index)))

        blank = np.full(self.camera.frame_shape_yuv, 128, dtype=np.uint8)
        blank[: self.camera.frame_shape[0]] = 16
        marked_frames = {}
        for index, box in enumerate(visible, 1):
            if box is None:
                continue
            x0, y0, x1, y1 = box
            frame = blank.copy()
            frame[y0:y1, x0:x1] = 235
            marked_frames[str(index)] = frame
        self.frames.get.side_effect = lambda name, _shape: marked_frames.get(
            name, blank
        )

        metrics = SimpleNamespace(
            detection_frame=SimpleNamespace(value=0.0),
            process_fps=SimpleNamespace(value=0.0),
            detection_fps=SimpleNamespace(value=0.0),
        )
        motion: MotionDetector
        if calibrating is None:
            motion = ImprovedMotionDetector(
                self.camera.frame_shape, self.camera.motion, self.camera.detect.fps
            )
        else:
            mock_motion = Mock(spec=MotionDetector, motion_skipped=False)
            mock_motion.detect.return_value = []
            mock_motion.is_calibrating.side_effect = lambda: calibrating[
                self._frame_number(metrics.detection_frame.value) - 1
            ]
            motion = mock_motion
        calls: list[tuple[int, Box]] = []
        active_region: Box | None = None

        def prepare_input(
            frame: np.ndarray, model_config: ModelConfig, region: Box
        ) -> np.ndarray:
            nonlocal active_region
            active_region = region
            return create_tensor_input(frame, model_config, region)

        def infer(tensor: np.ndarray) -> list[tuple[str, float, tuple[float, ...]]]:
            index = self._frame_number(metrics.detection_frame.value)
            assert active_region is not None
            calls.append((index, active_region))
            y, x = np.nonzero(tensor[0, :, :, 0] > 127)
            if not x.size:
                return []
            _, height, width, _ = tensor.shape
            box = (
                y.min() / height,
                x.min() / width,
                (y.max() + 1) / height,
                (x.max() + 1) / width,
            )
            self.model_box_frames.add(index)
            return [("person", scores.get(index, 0.9), box)]

        detector = Mock()
        detector.detect.side_effect = infer
        with (
            patch("frigate.video.detect.CameraConfigUpdateSubscriber") as subscribe,
            patch("frigate.video.detect.create_tensor_input", new=prepare_input),
        ):
            subscribe.return_value.check_for_updates.return_value = {}
            process_frames(
                requestor=Mock(),
                frame_queue=frame_queue,
                frame_shape=self.camera.frame_shape,
                model_config=self.config.model,
                camera_config=self.camera,
                frame_manager=self.frames,
                motion_detector=motion,
                object_detector=detector,
                object_tracker=self.tracker,
                detected_objects_queue=detected_frames,
                camera_metrics=metrics,
                stop_event=SimpleNamespace(is_set=lambda: False),
                ptz_metrics=self.ptz,
                region_grid=create_empty_regions_grid(),
                exit_on_empty=True,
            )
        while not detected_frames.empty():
            self._update_review(*detected_frames.get_nowait()[1:])
        return calls

    def test_short_pass_reaches_review_while_motion_is_calibrating(self) -> None:
        calls = self._run_camera([True] * 4, PERSON_PATH)

        self.assertEqual(self.review_frames, [3])
        # A single tracking region should not trigger a second, fallback scan.
        self.assertEqual(len(calls), len({frame for frame, _ in calls}))

    def test_scan_respects_the_camera_minimum_score_before_tracking(self) -> None:
        self.camera.objects.filters["person"].min_score = 0.65
        self.camera.detect.idle_scan_interval = 1
        self._run_camera([False] * 4, PERSON_PATH, model_scores={1: 0.60})

        self.assertEqual(self.model_box_frames, {1, 2, 3})
        self.assertFalse(self.state.tracked_objects)
        self.assertEqual(self.review_frames, [])

    def test_configured_idle_scan_resumes_after_calibration(self) -> None:
        self.camera.detect.idle_scan_interval = 2
        calls = self._run_camera([True] * 4 + [False] * 4)

        self.assertEqual([frame for frame, _ in calls if frame > 4], [6, 8])

    def test_calibration_scan_waits_for_ptz_motion_to_stop(self) -> None:
        self.camera.detect.idle_scan_interval = 2
        self.ptz.autotracker_enabled.value = True
        self.ptz.start_time.value = self._timestamp(0)
        self.ptz.stop_time.value = self._timestamp(10)
        with patch(
            "frigate.ptz.autotrack.SharedMemoryFrameManager", return_value=self.frames
        ):
            # A reported stop resets the motion baseline on the first stationary frame.
            calls = self._run_camera([True] * 10 + [False] * 4)

        self.assertEqual([frame for frame, _ in calls], [12, 14])

    def test_calibration_scan_waits_when_ptz_still_reports_motion(self) -> None:
        self.ptz.autotracker_enabled.value = True
        self.ptz.start_time.value = self._timestamp(0)
        # The ONVIF watchdog sets a stop time after ten seconds without an IDLE status.
        self.ptz.stop_time.value = self._timestamp(51)
        self.ptz.motor_stopped.clear()
        with patch(
            "frigate.ptz.autotrack.SharedMemoryFrameManager", return_value=self.frames
        ):
            calls = self._run_camera([True] * 54)

        self.assertEqual(calls, [])

    def test_calibration_scan_skips_suppressed_scene_change(self) -> None:
        self.camera.motion.skip_motion_threshold = 0.4
        self.camera.motion.improve_contrast = False
        width, height = self.camera.detect.width, self.camera.detect.height
        assert width is not None and height is not None
        # A full-frame flash is suppressed. A smaller change can still be scanned.
        calls = self._run_camera(
            None, (None, (0, 0, width, height), (0, 0, width, height // 5))
        )

        self.assertEqual([frame for frame, _ in calls], [3])

    def test_calibration_search_covers_the_view_within_its_budget(self) -> None:
        calls = self._run_camera([True] * 16 + [False] * 4 + [True] * 16)
        self.assertFalse(any(17 <= frame <= 20 for frame, _ in calls))
        for first, last in ((1, 16), (21, 36)):
            with self.subTest(calibration_started_on=first):
                observed = [(i, region) for i, region in calls if first <= i <= last]
                # At most two passes over four tiles, with one extra call per frame.
                self.assertLessEqual(len(observed), 8)
                self.assertEqual(len(observed), len({i for i, _ in observed}))
                covered = np.zeros(self.camera.frame_shape, dtype=bool)
                for _, (x0, y0, x1, y1) in observed:
                    covered[max(0, y0) : max(0, y1), max(0, x0) : max(0, x1)] = True
                self.assertEqual(np.count_nonzero(~covered), 0)
