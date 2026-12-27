"""Regression tests for detector evidence and idle coverage."""

import unittest
from types import SimpleNamespace

from frigate.config.camera.objects import (
    FilterConfig,
    FreshConfirmationConfig,
    FreshConfirmationMotionConfig,
    WideBoxFilterConfig,
)
from frigate.config.camera.review import ReviewConfig
from frigate.track.tracked_object import TrackedObject
from frigate.util.image import is_better_thumbnail
from frigate.util.object import is_object_filtered
from frigate.video.detect import idle_scan_regions


class TestDetectionEvidence(unittest.TestCase):
    def setUp(self):
        self.initial = {
            "id": "test",
            "label": "person",
            "score": 0.9,
            "score_history": [0.55] * 5,
            "frame_time": 1.0,
            "start_time": 1.0,
            "motionless_count": 0,
            "position_changes": 0,
            "box": (1, 1, 40, 80),
            "centroid": (20, 40),
            "area": 3081,
            "ratio": 0.49,
            "region": (0, 0, 416, 416),
            "attributes": [],
        }
        self.model = SimpleNamespace(
            colormap={}, all_attribute_logos=[], attributes_map={}
        )
        camera = SimpleNamespace(
            name="test",
            frame_shape=(480, 640),
            objects=SimpleNamespace(
                filters={"person": FilterConfig(threshold=0.7)}, fresh_confirmation={}
            ),
            detect=SimpleNamespace(
                stationary=SimpleNamespace(threshold=5), width=640, height=480
            ),
            zones={},
            review=ReviewConfig(),
        )
        self.obj = TrackedObject(self.model, camera, None, {}, self.initial.copy())

    def test_cached_observations_do_not_confirm_a_track(self):
        for frame in range(2, 8):
            self.obj.update(
                frame,
                {**self.initial, "frame_time": frame, "detector_evidence": False},
                False,
            )
        self.assertEqual(self.obj.score_history, [0.55] * 5)
        self.assertAlmostEqual(self.obj.top_score, 0.55)
        self.assertTrue(self.obj.false_positive)
        self.assertNotIn("detector_evidence", self.obj.to_dict())

    def test_fresh_observations_can_confirm_a_track(self):
        for frame in range(2, 8):
            self.obj.update(
                frame,
                {**self.initial, "frame_time": frame, "detector_evidence": True},
                False,
            )
        self.assertFalse(self.obj.false_positive)
        self.assertAlmostEqual(self.obj.top_score, 0.9)

    def test_confirmation_area_applies_to_median_and_fresh_rules(self):
        camera = self.obj.camera_config
        camera.objects.filters["person"].min_confirmation_area = 3081
        small = {**self.initial, "area": 3000, "box": (1, 1, 31, 101)}
        self.obj.score_history = [0.8] * 5
        self.obj.update(1.0, small, False)
        self._observe(self.obj, 1.25, fresh=False)
        self.obj.update(1.5, self.initial.copy(), False)
        self.assertGreater(self.obj.computed_score, 0.7)
        self.assertTrue(self.obj.false_positive)
        self._observe(self.obj, 1.75)
        self.assertFalse(self.obj.false_positive)

        for motion in (
            None,
            FreshConfirmationMotionConfig(
                min_score=0.6, min_strong_hits=2, min_span_seconds=0.4
            ),
        ):
            with self.subTest(motion=motion):
                camera.objects.fresh_confirmation["person"] = FreshConfirmationConfig(
                    mode="enabled", min_hits=2, motion=motion
                )
                obj = TrackedObject(
                    self.model,
                    camera,
                    None,
                    {},
                    {**small, "score_history": [0.62] * 10},
                    initial_frame_time=1.0,
                )
                obj.update(1.25, {**small, "frame_time": 1.25}, False)
                self._observe(obj, 1.75)
                self.assertTrue(obj.false_positive)
                self._observe(obj, 2.25)
                self.assertLess(obj.computed_score, 0.7)
                self.assertFalse(obj.false_positive)

    def test_only_large_enough_boxes_contribute_to_motion_confirmation(self):
        camera = self.obj.camera_config
        camera.objects.filters["person"].min_confirmation_area = 4000
        camera.objects.fresh_confirmation["person"] = FreshConfirmationConfig(
            mode="enabled",
            min_hits=3,
            motion=FreshConfirmationMotionConfig(min_score=0.6),
        )
        self.obj.score_history = [0.62] * 5
        for frame, width in enumerate((30, 30, 40, 40, 40), 1):
            left = frame * 15
            self.obj.update(
                frame / 2 + 1,
                {
                    **self.initial,
                    "frame_time": frame / 2 + 1,
                    "box": (left, 10, left + width, 110),
                    "area": width * 100,
                    "score": 0.62,
                },
                False,
            )
            self.assertEqual(self.obj.false_positive, frame < 5)

    def test_weak_larger_box_does_not_replace_a_clear_thumbnail(self):
        for frame in range(2, 8):
            self.obj.update(frame, {**self.initial, "frame_time": frame}, True)
        before = self.obj.to_dict()["snapshot"].copy()
        self.assertEqual(before["box"], self.initial["box"])
        larger = {
            **self.initial,
            "frame_time": 8,
            "box": (20, 20, 100, 160),
            "area": 11200,
            "centroid": (60, 90),
            "score": 0.52,
        }
        changed, *_ = self.obj.update(8, larger, True)
        event = self.obj.to_dict()
        self.assertFalse(changed)
        self.assertEqual(event["snapshot"], before)
        self.assertEqual(event["box"], larger["box"])
        self.assertEqual(event["score"], 0.52)
        self.assertFalse(event["false_positive"])

    def test_thumbnail_size_only_breaks_close_score_ties(self):
        current = {**self.initial, "score": 0.8, "area": 1000}
        for score, area, expected in (
            (0.75, 1200, True),
            (0.74, 1200, False),
            (0.8, 1100, False),
            (0.8, 1101, True),
            (0.86, 900, True),
        ):
            with self.subTest(score=score, area=area):
                candidate = {**current, "score": score, "area": area}
                self.assertEqual(
                    is_better_thumbnail([], current, candidate, (480, 640)), expected
                )

    def test_thumbnail_keeps_attribute_and_frame_edge_priorities(self):
        clipped = {**self.initial, "score": 0.99, "box": (0, 0, 90, 160)}
        self.assertFalse(is_better_thumbnail([], self.initial, clipped, (480, 640)))

        with_attribute = {
            **self.initial,
            "score": 0.55,
            "attributes": [{"label": "face", "box": (10, 10, 25, 30)}],
        }
        self.assertTrue(
            is_better_thumbnail(["face"], self.initial, with_attribute, (480, 640))
        )
        self.assertFalse(
            is_better_thumbnail(["face"], with_attribute, self.initial, (480, 640))
        )

    def test_missed_observation_still_counts_as_zero(self):
        self.obj.update(2.0, self.initial.copy(), False)
        self.assertEqual(self.obj.score_history[-1], 0.0)

    def test_fresh_confirmation_is_off_by_default(self):
        self.obj.update(1.2, {**self.initial, "frame_time": 1.2}, False)
        self.obj.update(1.4, {**self.initial, "frame_time": 1.4}, False)

        self.assertTrue(self.obj.false_positive)
        self.assertFalse(self.obj.shadow_only_confirmation)

    def test_fresh_confirmation_excludes_cached_and_repeated_frames(self):
        camera = self.obj.camera_config
        camera.objects.fresh_confirmation["person"] = FreshConfirmationConfig(
            mode="enabled"
        )
        obj = TrackedObject(
            self.model,
            camera,
            None,
            {},
            self.initial.copy(),
            initial_frame_time=1.0,
        )
        obj.update(1.0, self.initial.copy(), False)
        obj.update(1.2, self.initial.copy(), False)
        obj.update(
            1.4,
            {**self.initial, "frame_time": 1.4, "detector_evidence": False},
            False,
        )
        obj.update(1.6, {**self.initial, "frame_time": 1.6}, False, record_score=False)
        self.assertTrue(obj.false_positive)

        _, significant_change, _, _ = obj.update(
            2.0, {**self.initial, "frame_time": 2.0}, False
        )
        self.assertFalse(obj.false_positive)
        self.assertTrue(significant_change)
        self.assertLess(obj.top_score, 0.7)

    def test_fresh_confirmation_uses_the_configured_window_and_hit_count(self):
        self.obj.camera_config.objects.fresh_confirmation["person"] = (
            FreshConfirmationConfig(mode="enabled", min_hits=3, window_seconds=1.0)
        )
        for frame in (1.1, 1.5, 2.2):
            self.obj.update(frame, {**self.initial, "frame_time": frame}, False)

        self.assertTrue(self.obj.false_positive)
        self.obj.update(2.4, {**self.initial, "frame_time": 2.4}, False)
        self.assertFalse(self.obj.false_positive)

    def test_shadow_match_clears_after_standard_confirmation(self):
        self.obj.camera_config.objects.fresh_confirmation["person"] = (
            FreshConfirmationConfig(mode="shadow")
        )
        for frame in (1.2, 1.4):
            self.obj.update(frame, {**self.initial, "frame_time": frame}, False)

        self.assertTrue(self.obj.false_positive)
        self.assertTrue(self.obj.shadow_only_confirmation)

        for frame in (1.6, 1.8, 2.0):
            self.obj.update(frame, {**self.initial, "frame_time": frame}, False)

        self.assertFalse(self.obj.false_positive)
        self.assertFalse(self.obj.shadow_only_confirmation)

    def _still_track(self, *, mode="enabled", strong_hits=4, median=0.62):
        camera = self.obj.camera_config
        camera.objects.fresh_confirmation["person"] = FreshConfirmationConfig(
            mode=mode,
            min_hits=3,
            window_seconds=2.0,
            motion=FreshConfirmationMotionConfig(
                min_score=0.6,
                min_span_seconds=0.5,
                min_strong_hits=strong_hits,
            ),
        )
        return TrackedObject(
            self.model,
            camera,
            None,
            {},
            {**self.initial, "score_history": [median] * 10},
        )

    def _observe(self, obj, frame, score=0.74, *, fresh=True):
        return obj.update(
            frame,
            {
                **self.initial,
                "frame_time": frame,
                "score": score,
                "detector_evidence": fresh,
            },
            False,
        )

    def test_confirmation_ceiling_bounds_fresh_hits_and_resets_the_window(self):
        obj = self._still_track(strong_hits=2)
        settings = obj.camera_config.objects.filters["person"]
        settings.max_confirmation_area = 3081
        large = {**self.initial, "area": 3160, "box": (1, 1, 41, 80)}
        obj.update(1.0, large, False)
        self._observe(obj, 1.5)
        self.assertTrue(obj.false_positive)

        settings.max_confirmation_area = 3500
        self._observe(obj, 2.0)
        self.assertTrue(obj.false_positive)
        self._observe(obj, 2.5)
        self.assertFalse(obj.false_positive)
        self.assertLess(obj.computed_score, 0.7)

    def test_confirmation_ceiling_requires_a_current_detection(self):
        self.obj.camera_config.objects.filters["person"].max_confirmation_area = 3081
        self.obj.score_history = [0.8] * 5
        self._observe(self.obj, 1.5, fresh=False)
        self.obj.update(2.0, self.initial.copy(), False)
        self.assertTrue(self.obj.false_positive)

        self._observe(self.obj, 2.5)
        self.assertFalse(self.obj.false_positive)

    def test_fresh_area_ceiling_preserves_standard_confirmation(self):
        obj = self._still_track(strong_hits=2)
        rule = obj.camera_config.objects.fresh_confirmation["person"]
        rule.max_frame_area = 0.01
        # The box is 3,081 pixels in a 640 by 480 frame. It exceeds 1%.
        for frame in (1, 1.5, 2, 2.5):
            self._observe(obj, frame)
        self.assertTrue(obj.false_positive)
        self._observe(obj, 3)
        self._observe(obj, 3.5)
        self.assertGreater(obj.computed_score, 0.7)
        self.assertFalse(obj.false_positive)

    def test_changing_fresh_area_ceiling_resets_the_window(self):
        camera = self.obj.camera_config
        rule = FreshConfirmationConfig(mode="shadow", max_frame_area=0.2)
        camera.objects.fresh_confirmation["person"] = rule
        self._observe(self.obj, 1.25)
        rule.max_frame_area = self.initial["area"] / (640 * 480)
        self._observe(self.obj, 1.5)
        self.assertFalse(self.obj.shadow_only_confirmation)
        self._observe(self.obj, 1.75)
        self.assertTrue(self.obj.shadow_only_confirmation)

    def test_strong_hits_can_confirm_a_slow_track_when_configured(self):
        for mode, hits in (("enabled", None), ("shadow", 4), ("enabled", 4)):
            with self.subTest(mode=mode, hits=hits):
                obj = self._still_track(mode=mode, strong_hits=hits)
                for frame in (1.0, 1.25, 1.5):
                    self._observe(obj, frame)
                self.assertTrue(obj.false_positive)
                self.assertFalse(obj.shadow_only_confirmation)
                _, changed, *_ = self._observe(obj, 1.75, score=0.7)
                self.assertLess(obj.top_score, 0.7)
                enabled = mode == "enabled" and hits is not None
                self.assertEqual(changed, enabled)
                self.assertEqual(obj.false_positive, not enabled)
                self.assertEqual(obj.shadow_only_confirmation, mode == "shadow")

    def test_strong_hits_require_fresh_spaced_evidence_and_the_median_floor(self):
        for reason, times, scores, median in (
            ("short span", (1, 1.1, 1.2, 1.3), (0.74,) * 4, 0.62),
            ("expired hit", (1, 2, 2.5, 3.1), (0.74,) * 4, 0.62),
            ("weak median", (1, 1.25, 1.5, 1.75), (0.74,) * 4, 0.55),
            ("one weak hit", (1, 1.25, 1.5, 2), (0.74, 0.65, 0.74, 0.74), 0.62),
            ("duplicate", (1, 1.25, 1.25, 1.75), (0.74,) * 4, 0.62),
        ):
            with self.subTest(reason=reason):
                obj = self._still_track(median=median)
                for t, score in zip(times, scores, strict=True):
                    self._observe(obj, t, score)
                self._observe(obj, times[-1] + 0.1, fresh=False)
                self.assertTrue(obj.false_positive)

    def test_strong_hits_use_the_configured_threshold_and_their_own_span(self):
        obj = self._still_track(strong_hits=2)
        obj.camera_config.objects.filters["person"].threshold = 0.8
        self._observe(obj, 1.0, 0.76)
        self._observe(obj, 1.75, 0.81)
        self._observe(obj, 2.0, 0.82)
        self.assertTrue(obj.false_positive)
        self._observe(obj, 2.25, 0.80)
        self.assertFalse(obj.false_positive)

    def test_changing_strong_hit_count_resets_pending_observations(self):
        obj = self._still_track()
        self._observe(obj, 1)
        self._observe(obj, 1.25)
        obj.camera_config.objects.fresh_confirmation[
            "person"
        ].motion.min_strong_hits = 3
        self._observe(obj, 1.5)
        self.assertTrue(obj.false_positive)

    def test_motion_confirmation_uses_fresh_movement_and_the_weak_median(self):
        self.obj.camera_config.objects.fresh_confirmation["person"] = (
            FreshConfirmationConfig(
                mode="enabled",
                min_hits=3,
                motion=FreshConfirmationMotionConfig(min_score=0.6),
            )
        )
        self.obj.score_history = [0.65] * 5
        for frame, x in ((1.2, 1), (1.4, 17), (1.6, 32)):
            self.obj.update(
                frame,
                {
                    **self.initial,
                    "frame_time": frame,
                    "score": 0.65,
                    "box": (x, 1, x + 39, 80),
                },
                False,
            )
            if frame < 1.6:
                self.assertTrue(self.obj.false_positive)
        self.assertFalse(self.obj.false_positive)
        self.assertAlmostEqual(self.obj.top_score, 0.65)

    def test_motion_confirmation_rejects_jitter(self):
        self.obj.camera_config.objects.fresh_confirmation["person"] = (
            FreshConfirmationConfig(
                mode="enabled",
                min_hits=3,
                motion=FreshConfirmationMotionConfig(min_score=0.6),
            )
        )
        self.obj.score_history = [0.65] * 5
        for frame, x in ((1.2, 1), (1.4, 33), (1.6, 1)):
            self.obj.update(
                frame,
                {
                    **self.initial,
                    "frame_time": frame,
                    "score": 0.65,
                    "box": (x, 1, x + 39, 80),
                },
                False,
            )
        self.assertTrue(self.obj.false_positive)

    def test_wide_box_filter_requires_both_area_and_aspect_ratio(self):
        rules = {
            "person": SimpleNamespace(
                **FilterConfig().model_dump(exclude={"wide_box_filter"}),
                wide_box_filter=WideBoxFilterConfig(
                    min_frame_area=0.2, min_aspect_ratio=0.95
                ),
                rasterized_mask=None,
            )
        }
        for area, ratio, filtered in (
            (200, 0.95, True),
            (199, 1.2, False),
            (260, 0.8, False),
        ):
            with self.subTest(area=area, ratio=ratio):
                self.assertEqual(
                    is_object_filtered(
                        ("person", 0.8, (1, 1, 40, 50), area, ratio),
                        ["person"],
                        rules,
                        frame_area=1000,
                    ),
                    filtered,
                )


class TestIdleScanRegions(unittest.TestCase):
    def test_tiles_cover_edges_and_overlap(self):
        for height, width in ((1080, 1920), (1944, 2592), (1920, 1080), (480, 640)):
            with self.subTest(height=height, width=width):
                tiles = idle_scan_regions((height, width), 416)
                self.assertLessEqual(len(tiles), 4)
                for x in (0, width // 2, width - 1):
                    for y in (0, height // 2, height - 1):
                        self.assertTrue(
                            any(
                                x0 <= x < x1 and y0 <= y < y1
                                for x0, y0, x1, y1 in tiles
                            ),
                            (x, y),
                        )
