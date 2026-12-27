"""Regression tests for video detections during the alert cutoff."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import cv2
import numpy as np

from frigate.config import FrigateConfig
from frigate.const import UPSERT_REVIEW_SEGMENT
from frigate.review.maintainer import ReviewSegmentMaintainer


class TestReviewSegments(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.clips = Path(directory.name)
        self.enterContext(patch("frigate.review.maintainer.CLIPS_DIR", directory.name))
        self.maintainer = ReviewSegmentMaintainer.__new__(ReviewSegmentMaintainer)
        self.maintainer.config = FrigateConfig.parse_object(
            {
                "mqtt": {"enabled": False},
                "cameras": {
                    "entry": {
                        "ffmpeg": {"inputs": [{"path": "/test", "roles": ["detect"]}]},
                        "detect": {"width": 640, "height": 480},
                        "objects": {"track": ["person", "cat", "dog"]},
                        "review": {
                            "alerts": {"cutoff_time": 10},
                            "detections": {"cutoff_time": 6},
                        },
                    }
                },
            }
        )
        self.maintainer.active_review_segments = {}
        self.maintainer.indefinite_events = {}
        self.maintainer.requestor = Mock()
        self.maintainer.review_publisher = Mock()
        self.maintainer.frame_manager = Mock()
        self.frame = np.full((720, 640), 128, dtype=np.uint8)
        self.maintainer.frame_manager.get.return_value = self.frame

    def _frame(self, time: float, *objects: dict) -> None:
        current = [
            {
                "label": "person",
                "start_time": time,
                "frame_time": time,
                "motionless_count": 0,
                "position_changes": 1,
                "false_positive": False,
                "current_zones": [],
                "sub_label": None,
                "box": (20, 10, 90, 130),
                **obj,
            }
            for obj in objects
        ]
        segment = self.maintainer.active_review_segments.get("entry")
        if segment:
            self.maintainer.update_existing_segment(segment, str(time), time, current)
        else:
            self.maintainer.check_if_new_segment("entry", str(time), time, current)

    def _saved(self) -> list[dict]:
        return [
            call.args[1]
            for call in self.maintainer.requestor.send_data.call_args_list
            if call.args[0] == UPSERT_REVIEW_SEGMENT
        ]

    def _ended(self) -> list[dict]:
        return [row for row in self._saved() if row["end_time"] is not None]

    def test_short_detection_survives_alert_cutoff(self) -> None:
        self._frame(1, {"id": "person"})
        self.frame[:480] = 220
        self._frame(
            3,
            {
                "id": "pet",
                "label": "cat",
                "sub_label": ("tabby", 0.9),
                "current_zones": ["porch"],
            },
        )
        self.frame[:480] = 16
        self._frame(4, {"id": "pet", "label": "cat", "start_time": 3})
        self._frame(11)
        self.assertEqual(len(self._saved()), 1)
        self._frame(12)

        self.assertEqual(len(self._ended()), 2)
        alert, detection = self._ended()
        self.assertEqual(alert["data"]["detections"], ["person"])
        self.assertEqual(alert["end_time"], 1)
        self.assertEqual(detection["severity"], "detection")
        self.assertEqual((detection["start_time"], detection["end_time"]), (3, 4))
        self.assertEqual(detection["data"]["detections"], ["pet"])
        self.assertEqual(detection["data"]["sub_labels"], ["tabby"])
        self.assertEqual(detection["data"]["zones"], ["porch"])
        thumbnail = cv2.imread(detection["thumb_path"])
        self.assertIsNotNone(thumbnail)
        self.assertGreater(thumbnail.mean(), 200)
        self.assertIsNone(self.maintainer.active_review_segments["entry"])

    def test_resumed_alert_keeps_intervening_detection(self) -> None:
        self._frame(1, {"id": "one"})
        self._frame(3, {"id": "pet", "label": "dog", "current_zones": ["yard"]})
        self._frame(4)
        self._frame(9, {"id": "two"})
        self._frame(20)

        self.assertEqual(len(self._ended()), 1)
        alert = self._ended()[0]
        self.assertEqual(alert["severity"], "alert")
        self.assertEqual((alert["start_time"], alert["end_time"]), (1, 9))
        self.assertCountEqual(alert["data"]["detections"], ["one", "pet", "two"])
        self.assertEqual(alert["data"]["zones"], ["yard"])
        self.assertEqual(len(list(self.clips.rglob("*.webp"))), 1)
        self.assertEqual(
            [
                c.args[0]["type"]
                for c in self.maintainer.review_publisher.publish.call_args_list
            ].count("new"),
            1,
        )

    def test_continuing_detection_becomes_active_at_cutoff(self) -> None:
        self._frame(1, {"id": "one"})
        pet = {"id": "pet", "label": "cat", "start_time": 8}
        self._frame(8, pet)
        self._frame(11, pet)
        self._frame(12, pet)

        self.assertEqual(len(self._ended()), 1)
        self.assertEqual(self._ended()[0]["end_time"], 1)
        self.assertEqual(self._saved()[-1]["severity"], "detection")
        self.assertEqual(self._saved()[-1]["start_time"], 8)
        self.assertIsNone(self._saved()[-1]["end_time"])
        self._frame(18)
        self.assertEqual(len(self._ended()), 1)
        self._frame(19)
        self.assertEqual(self._ended()[-1]["end_time"], 12)
        self.assertEqual(self._ended()[-1]["data"]["detections"], ["pet"])

    def test_simultaneous_objects_stay_in_the_alert(self) -> None:
        self._frame(1, {"id": "one"})
        self._frame(3, {"id": "one", "start_time": 1}, {"id": "pet", "label": "cat"})
        self._frame(4, {"id": "pet", "label": "cat", "start_time": 3})
        self._frame(15)
        self.assertEqual(len(self._ended()), 1)
        self.assertCountEqual(self._ended()[0]["data"]["detections"], ["one", "pet"])

    def test_excluded_detection_does_not_create_a_segment(self) -> None:
        self.maintainer.config.cameras["entry"].review.detections.required_zones = [
            "yard"
        ]
        self._frame(1, {"id": "one"})
        self._frame(3, {"id": "outside", "label": "dog"})
        self._frame(
            4,
            {
                "id": "unconfirmed",
                "label": "cat",
                "false_positive": True,
                "current_zones": ["yard"],
            },
        )
        self._frame(15)
        self.assertEqual([r["data"]["detections"] for r in self._ended()], [["one"]])

    def test_zero_cutoff_does_not_split_continuous_activity(self) -> None:
        review = self.maintainer.config.cameras["entry"].review
        review.alerts.cutoff_time = review.detections.cutoff_time = 0
        for time in (1, 2, 3):
            self._frame(time, {"id": "person", "start_time": 1})
        self._frame(4)
        for time in (5, 6, 7):
            self._frame(time, {"id": "pet", "label": "cat", "start_time": 5})
        self._frame(8)
        self.assertEqual(
            [(r["start_time"], r["end_time"]) for r in self._ended()],
            [(1, 3), (5, 7)],
        )

    def test_zero_detection_cutoff_preserves_a_continuous_follow_up(self) -> None:
        self.maintainer.config.cameras["entry"].review.detections.cutoff_time = 0
        self._frame(1, {"id": "person"})
        pet = {"id": "pet", "label": "cat", "start_time": 2}
        for time in range(2, 14):
            self._frame(time, pet)
        self._frame(14)
        self.assertEqual(
            [
                (r["start_time"], r["end_time"], r["data"]["detections"])
                for r in self._ended()
            ],
            [(1, 1, ["person"]), (2, 13, ["pet"])],
        )

    def test_different_objects_after_a_video_gap_start_separate_reviews(self) -> None:
        self._frame(1, {"id": "one"})
        self._frame(2)
        self._frame(12, {"id": "two"})
        self._frame(23)
        self._frame(24, {"id": "cat", "label": "cat"})
        self._frame(25)
        self._frame(31, {"id": "dog", "label": "dog"})
        self._frame(38)
        self.assertEqual(
            [(r["start_time"], r["data"]["detections"]) for r in self._ended()],
            [(1, ["one"]), (12, ["two"]), (24, ["cat"]), (31, ["dog"])],
        )

    def test_missing_initial_frame_preserves_notification_order(self) -> None:
        obj = {"id": "person", "start_time": 1}
        self.maintainer.frame_manager.get.return_value = None
        self._frame(1, obj)
        self._frame(2, obj)
        self.maintainer.frame_manager.get.return_value = self.frame
        self._frame(3, obj)
        self._frame(14)
        self.assertEqual(
            [
                call.args[0]["type"]
                for call in self.maintainer.review_publisher.publish.call_args_list
            ],
            ["new", "update", "end"],
        )
        self.assertEqual(len({r["id"] for r in self._saved()}), 1)
        self.assertEqual(self._saved()[0]["data"]["detections"], ["person"])
        self.assertTrue(Path(self._ended()[0]["thumb_path"]).is_file())
        self.maintainer.frame_manager.close.assert_called_once_with("3")

    def test_upgrade_without_a_frame_publishes_the_alert(self) -> None:
        self._frame(1, {"id": "pet", "label": "cat"})
        self.maintainer.frame_manager.get.side_effect = FileNotFoundError
        self._frame(2, {"id": "person"})
        self._frame(3, {"id": "person", "start_time": 2})
        self.assertEqual(len(self._saved()), 2)
        self.assertEqual(self._saved()[-1]["severity"], "alert")
        self.assertCountEqual(
            self._saved()[-1]["data"]["detections"], ["pet", "person"]
        )
        self.assertIsNone(self._saved()[-1]["end_time"])

    def test_separate_detections_keep_their_own_cutoffs(self) -> None:
        self._frame(1, {"id": "one"})
        self._frame(2, {"id": "cat", "label": "cat"})
        self._frame(9)
        self._frame(10, {"id": "dog", "label": "dog"})
        self._frame(12)
        self._frame(17)
        self.assertEqual(
            [(r["start_time"], r["data"]["detections"]) for r in self._ended()],
            [(1, ["one"]), (2, ["cat"]), (10, ["dog"])],
        )

    def test_force_end_flushes_a_short_detection_once(self) -> None:
        self._frame(1, {"id": "one"})
        self._frame(4, {"id": "pet", "label": "cat"})
        self.maintainer.forcibly_end_segment("entry")
        self.maintainer.forcibly_end_segment("entry")
        self.assertEqual(
            [(r["end_time"], r["data"]["detections"]) for r in self._ended()],
            [(1, ["one"]), (4, ["pet"])],
        )
        self.assertIsNone(self.maintainer.active_review_segments["entry"])

    def test_missing_frame_does_not_lose_detection_metadata(self) -> None:
        self._frame(1, {"id": "one"})
        self.maintainer.frame_manager.get.return_value = None
        self._frame(3, {"id": "pet", "label": "dog"})
        self._frame(12)
        self.assertEqual(self._ended()[-1]["data"]["detections"], ["pet"])

    def test_same_object_count_publishes_the_new_id(self) -> None:
        self._frame(1, {"id": "one"})
        self._frame(2, {"id": "two"})
        self.assertCountEqual(self._saved()[-1]["data"]["detections"], ["one", "two"])
        self.assertEqual(len(self._saved()), 2)
        self._frame(3, {"id": "two", "start_time": 2})
        self.assertEqual(len(self._saved()), 2)
        self.assertEqual(self.maintainer.frame_manager.get.call_count, 1)

    def test_external_alert_extension_absorbs_deferred_objects(self) -> None:
        self._frame(1, {"id": "one"})
        self._frame(4, {"id": "pet", "label": "dog"})
        segment = self.maintainer.active_review_segments["entry"]
        segment.last_alert_time = 7
        self._frame(18)
        self.assertEqual(len(self._ended()), 1)
        self.assertCountEqual(self._ended()[0]["data"]["detections"], ["one", "pet"])

    def test_external_alert_between_two_detections_splits_only_the_tail(self) -> None:
        self._frame(1, {"id": "one"})
        self._frame(3, {"id": "early", "label": "cat"})
        segment = self.maintainer.active_review_segments["entry"]
        segment.last_alert_time = 5
        self._frame(6, {"id": "late", "label": "dog"})
        self._frame(17)
        alert, tail = self._ended()
        self.assertCountEqual(alert["data"]["detections"], ["one", "early"])
        self.assertEqual(tail["data"]["detections"], ["late"])
        self.assertGreater(tail["start_time"], alert["end_time"])

    def test_deferred_detection_keeps_its_verified_label(self) -> None:
        self._frame(1, {"id": "one"})
        pet = {"id": "pet", "label": "cat", "start_time": 3}
        self._frame(3, {**pet, "sub_label": ("tabby", 0.9)})
        self._frame(4, pet)
        self._frame(12)
        detection = self._ended()[-1]["data"]
        self.assertEqual(detection["objects"], ["cat-verified"])
        self.assertEqual(detection["verified_objects"], ["cat-verified"])
        self.assertEqual(detection["sub_labels"], ["tabby"])

    def test_explicitly_cleared_sub_label_is_not_restored(self) -> None:
        self._frame(1, {"id": "one"})
        pet = {"id": "pet", "label": "cat", "start_time": 3}
        self._frame(3, {**pet, "sub_label": ("tabby", 0.9)})
        self._frame(4, {**pet, "sub_label": (None, None)})
        self._frame(12)
        detection = self._ended()[-1]["data"]
        self.assertEqual(detection["objects"], ["cat"])
        self.assertEqual(detection["verified_objects"], [])
        self.assertEqual(detection["sub_labels"], [])

    def test_review_messages_are_independent_snapshots(self) -> None:
        self._frame(1, {"id": "person", "current_zones": ["entry"]})
        segment = self.maintainer.active_review_segments["entry"]
        before = self._saved()[0]["data"]
        segment.audio.add("bark")
        self._frame(
            2,
            {"id": "person", "start_time": 1, "current_zones": ["yard"]},
            {"id": "pet", "label": "cat", "sub_label": ("tabby", 0.9)},
        )
        self.assertEqual(before["detections"], ["person"])
        self.assertEqual(before["objects"], ["person"])
        self.assertEqual(before["zones"], ["entry"])
        self.assertEqual(before["audio"], [])
        self.assertEqual(before["sub_labels"], [])
        self.assertEqual(before["verified_objects"], [])
        after = self._saved()[-1]["data"]
        self.assertEqual(after["zones"], ["entry", "yard"])
        self.assertEqual(after["audio"], ["bark"])
        self.assertEqual(after["sub_labels"], ["tabby"])
        self.assertEqual(after["verified_objects"], ["cat-verified"])
        after["zones"].clear()
        self.assertEqual(segment.zones, ["entry", "yard"])
