"""Bounded candidate lookup on stored indices only. Times are detect-clock hints."""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from frigate.record.change_index import (
    GRID_SHAPE,
    MAX_EDGE_GAP_MS,
    MAX_GAP_MS,
    SAMPLE_MS,
    TEXTURE_SHAPE,
    decode_index,
)
from frigate.record.change_search import MIN_SAMPLES, find_changes

if TYPE_CHECKING:
    from peewee import Database

# Scan two minutes at a time with context on both sides of each ownership boundary.
_CHUNK_MS = 120_000
_CONTEXT_MS = 20_000
_MAX_RECORDINGS = 12_000
_READ_BATCH = 32
_TEXTURE_THRESHOLD = 0.05


class InvalidChangeQuery(ValueError):
    """A validation message suitable for an API client."""


@dataclass(frozen=True)
class ChangeCandidate:
    before_at: float
    after_at: float
    middle_at: float | None

    @property
    def time(self) -> float:
        """Use the same event time for window ownership and result order."""
        if self.middle_at is not None:
            return self.middle_at
        return (self.before_at + self.after_at) / 2


@dataclass(frozen=True)
class ChangeResults:
    candidates: list[ChangeCandidate]
    indexed_segments: int
    unindexed_segments: int
    partial: bool
    has_more: bool


def _bounds(
    box: tuple[float, float, float, float], width: int, height: int
) -> tuple[slice, slice]:
    x, y, x2, y2 = box
    return (
        slice(math.floor(y * height), math.ceil(y2 * height)),
        slice(math.floor(x * width), math.ceil(x2 * width)),
    )


class _Run:
    """Keep enough history to see a change across files without joining unrelated runs."""

    def __init__(self, limit: int | None) -> None:
        self.limit = limit
        self.times: list[np.ndarray] = []
        self.deltas: list[np.ndarray] = []
        self.texture: list[np.ndarray] = []
        self.upper = math.inf
        self.insufficient_samples = False
        self.matches: list[ChangeCandidate] = []

    def flush(self, final: bool = True) -> None:
        if not self.times:
            return
        # Segments arrive newest first. Samples inside a block are chronological.
        t = np.concatenate(self.times[::-1])
        delta = np.concatenate(self.deltas[::-1])
        strength = np.concatenate(self.texture[::-1])
        lower = 0 if final else int(t[0]) + _CONTEXT_MS
        # One extra hit establishes has_more. Keep checking coverage even once
        # older chunks cannot displace any of the requested results.
        needs_results = self.limit is None or len(self.matches) <= self.limit
        if len(t) < MIN_SAMPLES:
            self.insufficient_samples = True
        elif needs_results and strength.max() >= _TEXTURE_THRESHOLD:
            # The first absolute image is unknown by design. Differences cancel that baseline.
            levels = np.cumsum(delta, axis=0, dtype=np.int32) * 4
            for window in find_changes(levels, t / 1000):
                a = t[window.before]
                b = t[window.after]
                m = t[window.middle] if window.middle is not None else None
                candidate = ChangeCandidate(
                    float(a / 1000),
                    float(b / 1000),
                    float(m / 1000) if m is not None else None,
                )
                if not lower / 1000 <= candidate.time < self.upper / 1000:
                    continue
                context = (t >= a - 1000) & (t <= b + 1000)
                if strength[context].max() >= _TEXTURE_THRESHOLD:
                    self.matches.append(candidate)
        self.times.clear()
        self.deltas.clear()
        self.texture.clear()
        self.upper = math.inf
        if not final:
            keep = t < lower + _CONTEXT_MS
            self.times.append(t[keep])
            self.deltas.append(delta[keep])
            self.texture.append(strength[keep])
            self.upper = lower

    def append(self, t: np.ndarray, delta: np.ndarray, texture: float) -> None:
        # The buffer starts a new baseline after a gap. Finish the newer
        # run before considering any evidence on the other side.
        end = len(t)
        for i in np.flatnonzero(np.diff(t) > MAX_GAP_MS)[::-1]:
            start = int(i) + 1
            self._append_chunk(t[start:end], delta[start:end], texture)
            self.flush()
            end = start
        self._append_chunk(t[:end], delta[:end], texture)

    def _append_chunk(self, t: np.ndarray, delta: np.ndarray, texture: float) -> None:
        self.times.append(t)
        self.deltas.append(delta)
        self.texture.append(np.full(len(t), texture))
        if self.times[0][-1] - t[0] >= _CHUNK_MS:
            self.flush(final=False)


def _recordings(
    db: Database, camera: str, start: float, end: float
) -> Iterator[tuple[float, float, bytes | None]]:
    # Sort metadata only. Including blobs in a sort can buffer an entire
    # camera-day of index data in SQLite's temporary storage.
    rows = db.execute_sql(
        """SELECT id, start_time, end_time FROM recordings
           WHERE camera = ? AND start_time < ? AND end_time > ?
           ORDER BY end_time DESC, start_time LIMIT ?""",
        (camera, end, start, _MAX_RECORDINGS + 1),
    ).fetchall()
    if len(rows) > _MAX_RECORDINGS:
        raise InvalidChangeQuery("Too many recordings. Narrow the search interval.")
    for offset in range(0, len(rows), _READ_BATCH):
        batch = rows[offset : offset + _READ_BATCH]
        ids = [row[0] for row in batch]
        placeholders = ",".join("?" for _ in ids)
        # A purge can run after the metadata query. Look up by index key
        # first and check ownership again without rescanning the camera.
        blocks = dict(
            db.execute_sql(
                f"""SELECT i.recording_id, i.payload FROM recording_change_index i
                WHERE i.recording_id IN ({placeholders}) AND EXISTS (
                    SELECT 1 FROM recordings r
                    WHERE r.id = i.recording_id AND r.camera = ?
                )""",
                (*ids, camera),
            )
        )
        for recording_id, begin, stop in batch:
            yield begin, stop, blocks.get(recording_id)


def query_changes(
    db: Database,
    camera: str,
    start: float,
    end: float,
    box: tuple[float, float, float, float],
    limit: int = 10,
    anchor: float | None = None,
    later: bool = False,
) -> ChangeResults:
    """Report unindexed video explicitly and never bridge a break in coverage."""
    x, y, x2, y2 = box
    if not (0 <= x < x2 <= 1 and 0 <= y < y2 <= 1):
        raise InvalidChangeQuery("Invalid change search rectangle")
    if not (
        0 <= start < end
        and math.isfinite(end)
        and end - start <= 86400
        and 1 <= limit <= 100
    ):
        raise InvalidChangeQuery("Invalid change search range")
    if (anchor is not None and not start <= anchor < end) or (later and anchor is None):
        raise InvalidChangeQuery("Invalid change search anchor")
    height, width = GRID_SHAPE
    selected = (
        slice(round(y * height), round(y2 * height)),
        slice(round(x * width), round(x2 * width)),
    )
    if any(s.stop - s.start < 2 for s in selected):
        raise InvalidChangeQuery("Change search rectangle is too small")
    texture_roi = _bounds(box, *TEXTURE_SHAPE[::-1])
    run = _Run(limit if anchor is None else None)
    indexed = unknown = 0
    covered_from = end
    predecessor: int | None = None
    newer_first_ms: int | None = None
    partial = False
    for seg_start, seg_end, payload in _recordings(db, camera, start, end):
        gap = seg_end < covered_from - SAMPLE_MS / 1000
        partial = partial or gap
        covered_from = min(covered_from, seg_start)
        try:
            block = decode_index(payload)
        except ValueError:
            unknown += 1
            run.flush()
            newer_first_ms = None
            continue
        origin = round(seg_start * 1000)
        times = block.offsets_ms + origin
        if not 0 < round(seg_end * 1000) - times[-1] <= MAX_EDGE_GAP_MS:
            unknown += 1
            run.flush()
            newer_first_ms = None
            continue
        indexed += 1
        partial = partial or block.sparse
        # Skip nested files. For overlapping files, join only through a known
        # predecessor. A restart can leave independent recordings at the same time.
        if newer_first_ms is not None and times[0] >= newer_first_ms:
            continue
        joined = (
            newer_first_ms is not None
            and predecessor is not None
            and not gap
            and predecessor in times
        )
        if not joined:
            if newer_first_ms is not None:
                partial = True
            run.flush()
        valid = (times >= start * 1000) & (times < end * 1000)
        if not valid.any():
            partial = True
        if joined and predecessor is not None:
            valid &= times <= predecessor
        newer_first_ms = int(times[0])
        predecessor = (
            origin + block.previous_ms if block.previous_ms is not None else None
        )
        if valid.any():
            run.append(
                times[valid],
                block.deltas[(valid, *selected)],
                float(block.texture[texture_roi].mean() / 15),
            )
    run.flush()
    matches = run.matches
    if anchor is not None:
        matches = [
            h
            for h in matches
            if (h.after_at > anchor if later else h.before_at < anchor)
        ]
    matches.sort(key=lambda hit: hit.time, reverse=not later)
    return ChangeResults(
        matches[:limit],
        indexed,
        unknown,
        partial
        or run.insufficient_samples
        or unknown > 0
        or covered_from > start + SAMPLE_MS / 1000
        or indexed == 0,
        len(matches) > limit,
    )
