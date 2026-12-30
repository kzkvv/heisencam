"""Behavior of change search on relative tile levels."""

import unittest

import numpy as np

from frigate.record.change_search import find_changes


class TestChangeWindows(unittest.TestCase):
    def setUp(self) -> None:
        self.levels = np.zeros((96, 8, 8), dtype=np.int16)
        self.times = np.arange(len(self.levels)) / 4

    def test_lasting_change_is_independent_of_baseline(self) -> None:
        self.levels[24:, :, :4] = 100
        expected = find_changes(self.levels, self.times)
        self.assertEqual(len(expected), 1)
        window = expected[0]
        self.assertLess(window.before, 24)
        self.assertGreaterEqual(window.after, 24)
        self.assertIsNone(window.middle)
        baseline = np.arange(64, dtype=np.float32).reshape(8, 8)
        self.assertEqual(find_changes(self.levels + baseline, self.times), expected)

    def test_brief_change_returns_a_frame_from_the_middle(self) -> None:
        self.levels[24:30, 2:6, 2:6] = 120
        windows = find_changes(self.levels, self.times)
        self.assertEqual(len(windows), 1)
        window = windows[0]
        self.assertLess(window.before, 24)
        self.assertIn(window.middle, range(24, 30))
        self.assertGreaterEqual(window.after, 30)

    def test_constant_scene_and_uniform_light_shift(self) -> None:
        self.assertEqual(find_changes(self.levels, self.times), [])
        self.levels[24:] = 100
        self.assertEqual(find_changes(self.levels, self.times), [])

    def test_separate_changes_are_unique_and_newest_first(self) -> None:
        self.levels[24:64, :, :4] = 100
        windows = find_changes(self.levels, self.times)
        self.assertEqual(len(windows), 2)
        newest, oldest = windows
        self.assertLess(oldest.before, 24)
        self.assertGreaterEqual(oldest.after, 24)
        self.assertLess(newest.before, 64)
        self.assertGreaterEqual(newest.after, 64)
        self.assertLess(oldest.after, newest.before)

    def test_first_transition_keeps_available_flanks(self) -> None:
        self.levels[1:, :, :4] = 100
        windows = find_changes(self.levels[:4], self.times[:4])
        self.assertEqual(len(windows), 1)
        self.assertEqual(windows[0].before, 0)
        self.assertIn(windows[0].after, range(1, 4))
        self.assertEqual(find_changes(self.levels[:1], self.times[:1]), [])
