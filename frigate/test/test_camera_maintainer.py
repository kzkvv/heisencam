"""Tests for CameraMaintainer SHM cleanup on camera remove.

Regression coverage for the case where a camera is removed and then a
new camera is added with the same name. Without unlinking the per-frame
YUV SHM slots, the maintainer's frame_manager.create call hits
FileExistsError and falls back to reopening the existing segment at the
*old* size, which the new ffmpeg process then writes mismatched-size
frames into.
"""

import pickle
import queue
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

import numpy as np

from frigate.camera.maintainer import CameraMaintainer
from frigate.camera.state import CameraState
from frigate.config import FrigateConfig
from frigate.config.camera.updater import (
    CameraConfigUpdateEnum,
    CameraConfigUpdatePublisher,
    CameraConfigUpdateSubscriber,
    CameraConfigUpdateTopic,
)
from frigate.track.object_processing import TrackedObjectProcessor
from frigate.util.image import SharedMemoryFrameManager


class TestCameraLifecycleBatch(unittest.TestCase):
    def _subscriber(self, config, changes):
        with patch("frigate.config.camera.updater.ConfigSubscriber") as receiver:
            subscriber = CameraConfigUpdateSubscriber(
                config,
                config.cameras,
                [CameraConfigUpdateEnum.add, CameraConfigUpdateEnum.remove],
            )
        messages = [
            (f"config/cameras/{name}/{action}", value)
            for name, action, value in changes
        ]
        receiver.return_value.check_for_update.side_effect = [*messages, (None, None)]
        return subscriber

    def test_capture_drain_cannot_erase_the_tracker_replacement(self):
        boot = FrigateConfig(mqtt={"enabled": False}, cameras={})
        old, replacement = object(), object()
        with (
            patch("frigate.config.camera.updater.ConfigSubscriber"),
            patch("frigate.track.object_processing.InterProcessRequestor"),
            patch("frigate.track.object_processing.DetectionPublisher"),
            patch("frigate.track.object_processing.EventUpdatePublisher"),
            patch("frigate.track.object_processing.EventEndSubscriber"),
            patch("frigate.track.object_processing.EventMetadataSubscriber"),
        ):
            tracker = TrackedObjectProcessor(boot, Mock(), Mock(), Mock(), Mock())
            capture = CameraConfigUpdateSubscriber(
                boot, {}, [CameraConfigUpdateEnum.add, CameraConfigUpdateEnum.remove]
            )
        remove = ("config/cameras/front/remove", old)
        add = ("config/cameras/front/add", replacement)
        capture.subscriber = Mock()
        capture.subscriber.check_for_update.side_effect = [
            remove,
            (None, None),
            add,
            (None, None),
        ]
        changes = iter([remove, add])

        def drain_tracker():
            message = next(changes, None)
            if message:
                return message
            # Capture drains its first message after the tracker received both.
            self.assertEqual(capture.check_for_updates(), {"remove": ["front"]})
            return None, None

        updates = tracker.camera_config_subscriber
        updates.subscriber.check_for_update.side_effect = drain_tracker
        self.assertEqual(
            updates.check_for_updates(), {"remove": ["front"], "add": ["front"]}
        )
        self.assertIs(tracker.config.cameras["front"], replacement)
        self.assertEqual(capture.check_for_updates(), {"add": ["front"]})
        self.assertIs(capture.camera_configs["front"], replacement)

    def test_only_surviving_adds_start_after_the_old_source_stops(self):
        for actions, survives in (
            (("add", "remove"), False),
            (("remove", "add", "remove"), False),
            (("remove", "add"), True),
            (("add", "remove", "add"), True),
        ):
            with self.subTest(actions=actions):
                maintainer = MagicMock()
                maintainer.config = SimpleNamespace(cameras={})
                changes = [("front", action, object()) for action in actions]
                changes.insert(1, ("back", "add", object()))
                maintainer.update_subscriber = self._subscriber(
                    maintainer.config, changes
                )
                maintainer.stop_event.wait.side_effect = [False, True]
                maintainer.camera_processes = {}
                maintainer.capture_processes = {}

                def start(camera, config, runtime):
                    maintainer.capture_processes[camera] = config

                maintainer._CameraMaintainer__start_camera_capture.side_effect = start
                CameraMaintainer.run(maintainer)
                expected = {"back": changes[1][2]}
                if survives:
                    expected["front"] = changes[-1][2]
                self.assertEqual(maintainer.capture_processes, expected)
                maintainer._CameraMaintainer__unlink_camera_frame_slots.assert_called_once_with(
                    "front"
                )

    def test_object_processing_retires_old_state_before_recreating_the_same_id(self):
        old_state = Mock()
        replacement = SimpleNamespace(enabled_in_config=False)
        processor = MagicMock()
        processor.config = SimpleNamespace(cameras={"front": object()})
        processor.camera_states = {"front": old_state}
        processor.camera_config_subscriber = self._subscriber(
            processor.config,
            [("front", "remove", object()), ("front", "add", replacement)],
        )
        processor.stop_event.is_set.side_effect = [False, True]
        processor.sub_label_subscriber.check_for_update.return_value = None
        processor.tracked_objects_queue.get.side_effect = queue.Empty
        replacement_state = Mock()
        processor.create_camera_state.side_effect = lambda name: (
            processor.camera_states.update({name: replacement_state})
        )
        TrackedObjectProcessor.run(processor)
        old_state.shutdown.assert_called_once()
        self.assertIs(processor.camera_states["front"], replacement_state)
        self.assertIs(processor.config.cameras["front"], replacement)

    def test_late_event_for_removed_camera_does_not_stop_remaining_camera(self):
        processor = MagicMock()
        processor.config = SimpleNamespace(
            cameras={
                "back": SimpleNamespace(
                    enabled=True, enabled_in_config=True, source_key=("back", 0)
                )
            }
        )
        processor.camera_states = {
            "back": Mock(tracked_objects={"current-event": Mock()})
        }
        processor.stop_event.is_set.side_effect = [
            False,
            False,
            False,
            False,
            False,
            True,
        ]
        processor.camera_config_subscriber.check_for_updates.return_value = {
            "remove": ["front"]
        }
        processor.sub_label_subscriber.check_for_update.return_value = None
        processor.tracked_objects_queue.get.return_value = (
            ("back", 0),
            "frame",
            1.0,
            {},
            [],
            [],
        )
        processor.event_end_subscriber.check_for_update.side_effect = [
            ("retired-event", "front", None),
            ("previous-generation", "back", None),
            ("current-event", "back", None),
            None,
        ]
        TrackedObjectProcessor.run(processor)
        processor.camera_states["back"].finished.assert_called_once_with(
            "current-event"
        )

    def test_queued_detection_does_not_belong_to_same_name_replacement(self):
        config = FrigateConfig(
            mqtt={"enabled": False},
            cameras={
                "front": {
                    "ffmpeg": {
                        "inputs": [
                            {"path": "rtsp://example.invalid/live", "roles": ["detect"]}
                        ]
                    },
                    "detect": {"height": 360, "width": 640},
                }
            },
        )
        with patch("frigate.config.camera.updater.ConfigPublisher") as transport:
            publisher = CameraConfigUpdatePublisher()
            topic = CameraConfigUpdateTopic(CameraConfigUpdateEnum.add, "front")
            source = config.cameras["front"]
            original_config = source.model_dump()
            publisher.publish_update(topic, source)
            old_key = source.source_key
            publisher.publish_update(topic, source)
            current = pickle.loads(
                pickle.dumps(transport.return_value.publish.call_args.args[1])
            )
        self.assertNotEqual(old_key, current.source_key)
        self.assertEqual(original_config, current.model_dump())
        processor = MagicMock()
        processor.config = SimpleNamespace(cameras={"front": current})
        state = Mock(tracked_objects={})
        processor.camera_states = {"front": state}
        processor.camera_config_subscriber.check_for_updates.return_value = {}
        processor.sub_label_subscriber.check_for_update.return_value = None
        processor.event_end_subscriber.check_for_update.return_value = None
        processor.stop_event.is_set.side_effect = lambda: (
            processor.tracked_objects_queue.get.call_count == 2
        )
        processor.tracked_objects_queue.get.side_effect = [
            (old_key, "old_frame", 1.0, {}, [], []),
            (current.source_key, "new_frame", 2.0, {}, [], []),
        ]
        TrackedObjectProcessor.run(processor)
        state.update.assert_called_once_with("new_frame", 2.0, {}, [], [])


class TestMaintainerUnlinkFrameSlotsOnRemove(unittest.TestCase):
    def test_replacement_at_same_resolution_reads_its_own_frame(self):
        config = FrigateConfig(
            mqtt={"enabled": False},
            cameras={
                "front": {
                    "ffmpeg": {
                        "inputs": [
                            {"path": "rtsp://example.invalid/live", "roles": ["detect"]}
                        ]
                    },
                    "detect": {"height": 360, "width": 640},
                }
            },
        )
        shape = config.cameras["front"].frame_shape_yuv
        size = int(np.prod(shape))
        for missing in (False, True):
            with self.subTest(last_frame_missing=missing):
                slot = f"test_{uuid4().hex[:12]}_frame0"
                owner = SharedMemoryFrameManager()
                reader = SharedMemoryFrameManager()
                try:
                    old = CameraState("front", config, reader, Mock())
                    owner.create(slot, size)[:] = bytes([32]) * size
                    old.update(slot, 1.0, {}, [], [])
                    before = old.get_current_frame()
                    if missing:
                        old.update(f"{slot}_missing", 2.0, {}, [], [])
                    owner.delete(slot)
                    owner.create(slot, size)[:] = bytes([200]) * size
                    old.shutdown()

                    replacement = CameraState("front", config, reader, Mock())
                    replacement.update(slot, 3.0, {}, [], [])
                    after, timestamp = replacement.get_current_frame_with_time({})
                    self.assertEqual(timestamp, 3.0)
                    self.assertFalse(np.array_equal(before, after))
                    self.assertEqual(int(replacement._current_frame[0, 0]), 200)
                    replacement.shutdown()
                    self.assertNotIn(slot, reader.shm_store)
                finally:
                    reader.close(slot)
                    owner.delete(slot)

    def _make_maintainer(self) -> CameraMaintainer:
        """Build a maintainer without invoking __init__ (avoids needing real
        FrigateConfig, queues, multiprocessing manager, etc.). We're only
        exercising the SHM-cleanup helper, so the surrounding init is
        irrelevant."""
        maintainer = CameraMaintainer.__new__(CameraMaintainer)
        maintainer.frame_manager = MagicMock()
        return maintainer

    def test_unlinks_only_segments_with_matching_prefix(self) -> None:
        maintainer = self._make_maintainer()
        maintainer.frame_manager.shm_store = {
            "front_frame0": object(),
            "front_frame1": object(),
            "front_frame2": object(),
            # Different camera; must not be touched.
            "side_frame0": object(),
            "front_frame_side_frame0": object(),
            "front_frame2_frame1": object(),
            # Detector input/output buffers are sized by the model and
            # cached by the long-lived DetectorRunner — must not be
            # touched even when their owning camera is removed.
            "front": object(),
            "out-front": object(),
        }

        # __name-mangled access from outside the class.
        maintainer._CameraMaintainer__unlink_camera_frame_slots("front")

        deleted = [c.args[0] for c in maintainer.frame_manager.delete.call_args_list]
        self.assertEqual(
            sorted(deleted),
            ["front_frame0", "front_frame1", "front_frame2"],
        )

    def test_handles_camera_with_no_slots(self) -> None:
        """Cameras that were removed before any frame slot was ever
        created (e.g. cancelled during preparing_clip) should be a no-op."""
        maintainer = self._make_maintainer()
        maintainer.frame_manager.shm_store = {"other_frame0": object()}

        maintainer._CameraMaintainer__unlink_camera_frame_slots("front")

        maintainer.frame_manager.delete.assert_not_called()

    def test_swallows_delete_errors(self) -> None:
        """Unlink failures shouldn't abort the remove loop — best-effort."""
        maintainer = self._make_maintainer()
        maintainer.frame_manager.shm_store = {
            "front_frame0": object(),
            "front_frame1": object(),
        }
        maintainer.frame_manager.delete.side_effect = OSError("simulated")

        # Both slots are attempted; the OSError on the first doesn't
        # prevent the second from being tried.
        with patch("frigate.camera.maintainer.logger"):
            maintainer._CameraMaintainer__unlink_camera_frame_slots("front")

        self.assertEqual(maintainer.frame_manager.delete.call_count, 2)


if __name__ == "__main__":
    unittest.main()
