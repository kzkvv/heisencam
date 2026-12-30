"""Best-effort indexing off the capture and recording paths."""

from __future__ import annotations

import logging
import queue
import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np

from frigate.record.change_index import ChangeBuffer

if TYPE_CHECKING:
    from peewee import Database

    from frigate.config import CameraConfig

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Recording:
    id: str
    camera: str
    start: float
    end: float
    generation: int = 0


def store_index(db: Database, recording: Recording, payload: bytes) -> None:
    """Write the block only while this exact recording still exists."""
    # Retention can win the race with a queued write. Check the original row
    # and insert in one statement, even with SQLite foreign keys disabled.
    db.execute_sql(
        """INSERT OR IGNORE INTO recording_change_index (recording_id, payload)
           SELECT id, ? FROM recordings
           WHERE id = ? AND camera = ? AND start_time = ? AND end_time = ?""",
        (payload, recording.id, recording.camera, recording.start, recording.end),
    ).fetchall()


@dataclass(frozen=True)
class _Frame:
    camera: str
    generation: int
    timestamp: float
    pixels: np.ndarray
    reset: bool


@dataclass
class _Stream:
    generation: int
    shape: tuple[int, ...]
    buffer: ChangeBuffer
    updated: float


class ChangeIndexer(threading.Thread):
    """Use only owned snapshots. No SHM views, IPC, or decoding in this worker."""

    def __init__(self, database: Database) -> None:
        super().__init__(name="recording_change_index", daemon=True)
        self.database = database
        # The producer never waits behind OpenCV or SQLite. Dropping an
        # optional sample is preferable to buffering a backlog of YUV frames.
        self._queue: queue.Queue[_Frame | list[Recording]] = queue.Queue(maxsize=8)
        self._stopping = threading.Event()
        self._streams: dict[str, _Stream] = {}
        self._interrupted: set[str] = set()
        self.dropped = 0

    def _offer(self, work: _Frame | list[Recording]) -> bool:
        if self._stopping.is_set():
            return False
        try:
            self._queue.put_nowait(work)
            return True
        except queue.Full:
            self.dropped += 1
            if self.dropped == 1:
                logger.warning("Change index queue full, dropping optional work")
            return False

    def on_frame(
        self, camera: CameraConfig, timestamp: float, frame: np.ndarray
    ) -> None:
        """Offer a reference to the current owned snapshot without blocking."""
        name = camera.name
        if not name or not camera.record.change_index:
            return
        if not camera.record.enabled:
            self._interrupted.add(name)
            return
        work = _Frame(
            name, camera.source_key[1], timestamp, frame, name in self._interrupted
        )
        if self._offer(work):
            self._interrupted.discard(name)
        else:
            self._interrupted.add(name)

    def on_recordings(
        self, rows: list[dict[str, Any]], cameras: dict[str, CameraConfig]
    ) -> None:
        """Queue metadata for camera segments already accepted by the recorder."""
        retained = [
            Recording(
                row["id"],
                row["camera"],
                row["start_time"],
                row["end_time"],
                camera.source_key[1],
            )
            for row in rows
            if (camera := cameras.get(row["camera"])) is not None
            and camera.record.change_index
        ]
        if retained:
            self._offer(retained)

    def _sample(self, frame: _Frame) -> None:
        entry = self._streams.get(frame.camera)
        if (
            entry is None
            or frame.reset
            or entry.generation != frame.generation
            or entry.shape != frame.pixels.shape
        ):
            entry = _Stream(
                frame.generation, frame.pixels.shape, ChangeBuffer(), time.monotonic()
            )
            self._streams[frame.camera] = entry
        entry.updated = time.monotonic()
        entry.buffer.add(frame.timestamp, frame.pixels)

    def _save(self, rec: Recording) -> None:
        entry = self._streams.get(rec.camera)
        if entry is None or entry.generation != rec.generation:
            return
        payload = entry.buffer.encode(rec.start, rec.end)
        if payload is not None:
            store_index(self.database, rec, payload)

    def run(self) -> None:
        """Sample snapshots and save eligible blocks in submission order."""
        last_cleanup = time.monotonic()
        while not self._stopping.is_set() or not self._queue.empty():
            now = time.monotonic()
            if now - last_cleanup >= 30:
                self._streams = {
                    c: s for c, s in self._streams.items() if now - s.updated < 120
                }
                last_cleanup = now
            try:
                work = self._queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                if isinstance(work, _Frame):
                    try:
                        self._sample(work)
                    except Exception:
                        # Do not let a bad frame bridge two parts of a recording.
                        self._streams.pop(work.camera, None)
                        logger.exception("Could not sample recording changes")
                else:
                    for row in work:
                        try:
                            self._save(row)
                        except Exception:
                            # A single failed write must not discard the rest of the batch.
                            logger.exception("Could not store recording change index")
            finally:
                del work
                self._queue.task_done()
        self._streams.clear()

    def stop(self) -> None:
        """Stop accepting work and allow pending saves to drain before shutdown."""
        self._stopping.set()
        self.join(timeout=5)
        if self.is_alive():
            logger.warning("Change index worker is still waiting for storage")
