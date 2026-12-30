"""Find spatial changes within a contiguous run of relative tile levels."""

from dataclasses import dataclass

import cv2
import numpy as np

MIN_SAMPLES = 4


@dataclass(frozen=True)
class ChangeWindow:
    before: int
    after: int
    middle: int | None


def _state(frames: np.ndarray) -> tuple[np.ndarray, int]:
    median = np.median(frames, axis=0).astype(np.float32)
    closest = int(np.argmin(np.abs(frames - median).mean(axis=(1, 2))))
    return median, closest


def _detail(
    before: np.ndarray, after: np.ndarray, kernel: int
) -> tuple[float, float, float]:
    delta = before - after
    centered = delta - np.median(delta)
    residual = delta - cv2.blur(delta, (kernel, kernel))
    return (
        float((np.abs(delta) > 22).mean()),
        float((np.abs(centered) > 19).mean()),
        float((np.abs(residual) > 10).mean()),
    )


def _geometry(
    before: np.ndarray, after: np.ndarray, kernel: int
) -> tuple[float, float]:
    delta = before - after
    residual = delta - cv2.blur(delta, (kernel, kernel))
    rms = float(np.sqrt(np.mean(residual * residual)))
    contrast = float(residual.std()) / max(float(delta.std()), 12.0)
    return rms, contrast


def _peak(
    levels: np.ndarray,
    first: int,
    last: int,
    before: np.ndarray,
    after: np.ndarray,
    kernel: int,
) -> tuple[float, int] | None:
    low = np.minimum(before, after) - 20
    high = np.maximum(before, after) + 20
    best: tuple[float, int] | None = None
    for start in range(first, last - 1):
        frames = levels[start : start + 3]
        persistent = float(
            ((frames.min(axis=0) > high) | (frames.max(axis=0) < low)).mean()
        )
        if persistent < 0.125:
            continue
        middle, index = _state(frames)
        raw, centered, edge = (
            min(left, right)
            for left, right in zip(
                _detail(middle, before, kernel), _detail(middle, after, kernel)
            )
        )
        score = 0.5 * persistent + 0.3 * centered + 0.2 * edge
        if raw >= 0.225 and centered >= 0.16 and edge >= 0.12 and score >= 0.21:
            if best is None or score > best[0]:
                best = (score, start + index)
    return best


def _candidates(levels: np.ndarray, times: np.ndarray) -> list[ChangeWindow]:
    # Adjacent comparisons find abrupt shifts, while the lagged ones pick up gradual shifts.
    adjacent = (np.abs(np.diff(levels, axis=0)) > 20).mean(axis=(1, 2))
    lagged = (np.abs(levels[4:] - levels[:-4]) > 22).mean(axis=(1, 2))
    active = np.union1d(
        np.flatnonzero(adjacent > 0.04) + 1, np.flatnonzero(lagged > 0.10) + 2
    )
    if not active.size:
        return []

    groups = np.split(active, np.flatnonzero(np.diff(times[active]) > 1.5001) + 1)
    kernel = 3 if min(levels.shape[1:]) < 15 else 5
    candidates = []
    for group in groups:
        first, last = int(group[0]), int(group[-1])
        start, stop = max(0, first - 4), min(len(levels), last + 4)
        left, right = levels[start:first], levels[last:stop]
        before, left_index = _state(left)
        after, right_index = _state(right)
        outer_left = levels[max(0, start - 8) : start]
        outer_right = levels[stop : stop + 8]
        prior = _state(outer_left)[0] if len(outer_left) >= 4 else before
        later = _state(outer_right)[0] if len(outer_right) >= 4 else after

        raw, centered, edge = _detail(before, after, kernel)
        _, outer_centered, outer_edge = _detail(prior, later, kernel)
        drift = max(
            (np.abs(before - prior) > 24).mean(), (np.abs(after - later) > 24).mean()
        )
        settling = (np.abs(left[0] - left[-1]) > 24).mean() + (
            np.abs(right[0] - right[-1]) > 24
        ).mean()
        stable = (
            centered > 0.15
            and outer_centered > 0.11
            and edge > 0.09
            and outer_edge > 0.075
            and drift <= max(0.15, 0.55 * raw)
            and settling < 0.42
        )
        peak = None
        if last - first >= 3 and (centered <= 0.43 or edge <= 0.39):
            peak = _peak(levels, first, last, before, after, kernel)
        score = 0.6 * min(centered, outer_centered) + 0.4 * min(edge, outer_edge)
        before_index, after_index = start + left_index, last + right_index
        if peak is not None and (not stable or peak[0] > score):
            candidates.append(ChangeWindow(before_index, after_index, peak[1]))
        elif stable:
            candidates.append(ChangeWindow(before_index, after_index, None))
    return candidates


def _merge(windows: list[ChangeWindow], times: np.ndarray) -> list[list[ChangeWindow]]:
    groups: list[list[ChangeWindow]] = []
    for window in windows:
        if (
            groups
            and times[window.before] - times[groups[-1][-1].after] <= 1.75
            and times[window.after] - times[groups[-1][0].before] <= 40
        ):
            groups[-1].append(window)
        else:
            groups.append([window])
    return groups


def _middle(levels: np.ndarray, before: int, after: int) -> int | None:
    best_score = 0.25
    best: int | None = None
    for index in range(before + 1, after):
        delta = np.minimum(
            np.abs(levels[index] - levels[before]),
            np.abs(levels[index] - levels[after]),
        )
        score = float((delta > 22).mean() + 0.004 * np.minimum(100, delta).mean())
        if score >= 0.25 and (best is None or score > best_score):
            best, best_score = index, score
    return best


def _bracket(
    levels: np.ndarray, before: int, after: int, middle: int
) -> tuple[int, int]:
    def distance(first: int, second: int) -> float:
        delta = np.abs(levels[first] - levels[second])
        return float((delta > 22).mean() + 0.0018 * np.minimum(100, delta).mean())

    def score(left: int, right: int) -> float:
        return (
            min(distance(left, middle), distance(right, middle))
            - 0.7 * distance(left, right)
            - 0.008 * (abs(left - before) + abs(right - after))
        )

    left = (before, max(0, before - 3), min(middle - 1, before + 2))
    right = (after, min(len(levels) - 1, after + 3), max(middle + 1, after - 2))
    return max(((i, j) for i in left for j in right), key=lambda pair: score(*pair))


def find_changes(levels: np.ndarray, times: np.ndarray) -> list[ChangeWindow]:
    """Return frame indices, newest first, for cropped tile levels and their times."""
    if len(levels) < MIN_SAMPLES:
        return []

    values = levels.astype(np.float32, copy=False)
    kernel = 3 if min(values.shape[1:]) <= 13 else 5
    results = []
    for group in _merge(_candidates(values, times), times):
        before, after = group[0].before, group[-1].after
        middle = group[0].middle if len(group) == 1 else _middle(values, before, after)
        left_start = max(0, before - 12)
        left, left_index = _state(values[left_start : before + 1])
        right, right_index = _state(values[after : after + 13])
        raw, centered, edge = _detail(left, right, 3)

        if middle is not None:
            start, end = _bracket(values, before, after, middle)
            left_rms, left_ratio = _geometry(values[start], values[middle], kernel)
            right_rms, right_ratio = _geometry(values[end], values[middle], kernel)
            rms, ratio = min(left_rms, right_rms), min(left_ratio, right_ratio)
            if (rms > 20 and ratio > 0.40) or (rms > 14 and ratio > 0.65):
                results.append(ChangeWindow(start, end, middle))
                continue
            if centered < 0.18 or edge < 0.10:
                continue
            if len(group) > 1 and centered < 0.28:
                continue

        if centered < 0.12 or raw < 0.13 or edge < 0.08:
            continue
        start, end = left_start + left_index, after + right_index
        rms, _ = _geometry(values[start], values[end], kernel)
        if rms >= 10:
            results.append(ChangeWindow(start, end, None))

    def event_time(window: ChangeWindow) -> float:
        if window.middle is not None:
            return float(times[window.middle])
        return float((times[window.before] + times[window.after]) / 2)

    return sorted(results, key=event_time, reverse=True)
