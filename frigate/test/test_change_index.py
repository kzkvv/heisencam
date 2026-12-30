"""Checks for indexing the existing detection frames of retained recordings."""

import importlib
import tempfile
import threading
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from peewee import SqliteDatabase

from frigate.camera.state import CameraState
from frigate.comms.dispatcher import Dispatcher
from frigate.config import FrigateConfig, RecordConfig
from frigate.const import INSERT_MANY_RECORDINGS
from frigate.models import Recordings
from frigate.record.change_index import ChangeBuffer, decode_index
from frigate.record.change_indexer import ChangeIndexer, Recording, store_index
from frigate.record.change_query import InvalidChangeQuery, query_changes
from frigate.record.change_search import find_changes
from frigate.track.object_processing import TrackedObjectProcessor


def yuv(value: int, chroma: int = 128) -> np.ndarray:
    image = np.full((486, 432), chroma, np.uint8)
    image[:324] = value
    return image


def sample_sequence() -> list[np.ndarray]:
    images = [yuv(16) for _ in range(40)]
    for image in images[16:]:
        for col in range(0, 216, 18):
            image[:324, col : col + 9] = 235
    return images


MIGRATION = importlib.import_module("migrations.036_add_recording_change_index")


class TestChangeIndex(unittest.TestCase):
    def _database(self) -> SqliteDatabase:
        db = SqliteDatabase(":memory:")
        db.connect()
        self.addCleanup(db.close)
        db.execute_sql(
            "CREATE TABLE recordings (id TEXT PRIMARY KEY, camera TEXT, start_time REAL, end_time REAL)"
        )
        MIGRATION.migrate(SimpleNamespace(sql=db.execute_sql), db)
        return db

    def test_retained_batch_survives_one_failed_index_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SqliteDatabase(str(Path(tmp) / "recordings.db"))
            with db.bind_ctx([Recordings]):
                db.create_tables([Recordings])
                MIGRATION.migrate(SimpleNamespace(sql=db.execute_sql), db)
                db.execute_sql(
                    """CREATE TRIGGER reject_one BEFORE INSERT ON recording_change_index
                       WHEN NEW.recording_id = 'first'
                       BEGIN SELECT RAISE(FAIL, 'test write failure'); END"""
                )
                config = FrigateConfig(
                    mqtt={"enabled": False},
                    cameras={
                        "front": {
                            "ffmpeg": {
                                "inputs": [
                                    {
                                        "path": "fixture.mp4",
                                        "roles": ["detect", "record"],
                                    }
                                ]
                            },
                            "detect": {"width": 432, "height": 324},
                            "record": {"enabled": True, "change_index": True},
                        }
                    },
                )
                worker = ChangeIndexer(db)
                with (
                    patch("frigate.comms.dispatcher.CameraActivityManager"),
                    patch("frigate.comms.dispatcher.AudioActivityManager"),
                ):
                    dispatcher = Dispatcher(
                        config, Mock(), Mock(), {}, [], change_index=worker
                    )
                processor = SimpleNamespace(
                    config=config,
                    dispatcher=dispatcher,
                    frame_manager=Mock(),
                    ptz_autotracker_thread=Mock(),
                    camera_states={},
                    camera_activity={},
                    requestor=Mock(),
                )
                TrackedObjectProcessor.create_camera_state(processor, "front")
                state = processor.camera_states["front"]
                rows = [
                    dict(
                        id=name,
                        camera="front",
                        path=f"{name}.mp4",
                        start_time=10 + i * 0.75,
                        end_time=10.75 + i * 0.75,
                        duration=0.75,
                    )
                    for i, name in enumerate(("first", "second"))
                ]
                with self.assertLogs("frigate.record.change_indexer", level="ERROR"):
                    worker.start()
                    try:
                        for k in range(6):
                            processor.frame_manager.get.return_value = yuv(16 + k * 20)
                            state.update("slot", 10 + k / 4, {}, [], [])
                        dispatcher._receive(INSERT_MANY_RECORDINGS, rows)
                    finally:
                        worker.stop()
                self.assertEqual(Recordings.select().count(), 2)
                self.assertEqual(
                    db.execute_sql(
                        "SELECT recording_id FROM recording_change_index"
                    ).fetchall(),
                    [("second",)],
                )
            db.close()

    def test_camera_replacement_or_pause_breaks_continuity(self) -> None:
        for interruption in ("pause", "replacement", "resolution"):
            with self.subTest(interruption=interruption):
                db = Mock()
                worker = ChangeIndexer(db)
                camera = SimpleNamespace(
                    name="front",
                    source_key=("front", 1),
                    record=RecordConfig(enabled=True, change_index=True),
                )
                worker.start()
                try:
                    frame = yuv(16)
                    worker.on_frame(camera, 10.0, frame)
                    worker.on_frame(camera, 10.25, frame)
                    if interruption == "replacement":
                        camera.source_key = ("front", 2)
                    elif interruption == "pause":
                        camera.record.enabled = False
                        worker.on_frame(camera, 10.5, frame)
                        camera.record.enabled = True
                    else:
                        frame = np.zeros((360, 320), np.uint8)
                    for t in (10.75, 11.0, 11.25):
                        worker.on_frame(camera, t, frame)
                    worker.on_recordings(
                        [
                            dict(
                                camera="front",
                                id="interrupted",
                                start_time=10,
                                end_time=11.5,
                            )
                        ],
                        {"front": camera},
                    )
                finally:
                    worker.stop()
                db.execute_sql.assert_not_called()

    def test_chunk_boundary_and_anchor_order(self) -> None:
        db = self._database()
        buf = ChangeBuffer()
        empty, occupied = sample_sequence()[0], sample_sequence()[-1]
        for start in range(100, 250, 10):
            db.execute_sql(
                "INSERT INTO recordings VALUES (?, 'front', ?, ?)",
                (str(start), start, start + 10),
            )
            for i in range(40):
                t = start + i / 4
                buf.add(
                    t,
                    occupied if 125 <= t < 127 or 209 <= t < 211 or 232 <= t else empty,
                )
            store_index(
                db,
                Recording(str(start), "front", start, start + 10),
                buf.encode(start, start + 10),
            )
        full = (0, 0, 1, 1)
        result = query_changes(db, "front", 100, 250, full)
        self.assertFalse(result.partial)
        self.assertEqual(len(result.candidates), 3)
        latest, boundary, earliest = result.candidates
        self.assertTrue(latest.before_at < 232 <= latest.after_at)
        self.assertTrue(209 <= boundary.middle_at < 211)
        self.assertTrue(125 <= earliest.middle_at < 127)
        earlier = query_changes(db, "front", 100, 250, full, 1, anchor=225)
        self.assertEqual(earlier.candidates, [boundary])
        self.assertTrue(earlier.has_more)
        later = query_changes(db, "front", 100, 250, full, 2, anchor=150, later=True)
        self.assertEqual(later.candidates, [boundary, latest])
        self.assertFalse(later.has_more)

    def test_latest_results_stop_scoring_but_still_report_older_gaps(self) -> None:
        db = self._database()
        buf = ChangeBuffer()
        empty, occupied = sample_sequence()[0], sample_sequence()[-1]
        for i in range(-1, 40):
            buf.add(100 + i / 4, occupied if 15 <= i < 22 else empty)
        repeated = buf.encode(100, 110)
        for start in range(100, 460, 10):
            db.execute_sql(
                "INSERT INTO recordings VALUES (?, 'front', ?, ?)",
                (str(start), start, start + 10),
            )
            store_index(
                db,
                Recording(str(start), "front", start, start + 10),
                repeated if start > 100 else b"invalid",
            )
        with patch(
            "frigate.record.change_query.find_changes", wraps=find_changes
        ) as scorer:
            result = query_changes(db, "front", 100, 460, (0, 0, 1, 1), limit=1)
        self.assertEqual(len(result.candidates), 1)
        self.assertGreater(result.candidates[0].before_at, 450)
        self.assertTrue(result.has_more)
        self.assertTrue(result.partial)
        self.assertEqual(result.indexed_segments, 35)
        self.assertEqual(result.unindexed_segments, 1)
        self.assertEqual(scorer.call_count, 1)
        all_results = query_changes(db, "front", 100, 460, (0, 0, 1, 1), limit=100)
        self.assertEqual(len(all_results.candidates), 35)
        self.assertEqual(result.candidates, all_results.candidates[:1])

    def test_multiple_shared_samples_do_not_repeat_a_change(self) -> None:
        db = self._database()
        buf = ChangeBuffer()
        empty, occupied = sample_sequence()[0], sample_sequence()[-1]
        for i in range(100):
            buf.add(100 + i / 4, occupied if 109 <= 100 + i / 4 < 111 else empty)
        for name, start, end in (("a", 100, 118), ("b", 103, 116), ("c", 105, 125)):
            db.execute_sql(
                "INSERT INTO recordings VALUES (?, 'front', ?, ?)", (name, start, end)
            )
            store_index(
                db, Recording(name, "front", start, end), buf.encode(start, end)
            )
        result = query_changes(db, "front", 100, 125, (0, 0, 1, 1))
        self.assertEqual(len(result.candidates), 1)
        self.assertFalse(result.partial)
        self.assertEqual(result.indexed_segments, 3)

    def test_overlap_uses_shared_sample_once(self) -> None:
        db = self._database()
        db.execute_sql(
            "INSERT INTO recordings VALUES ('a','front',100,110.11),('b','front',110,120)"
        )
        buf = ChangeBuffer()
        empty, occupied = sample_sequence()[0], sample_sequence()[-1]
        for i in range(40):
            buf.add(100 + i / 4, empty if i < 36 else occupied)
        buf.add(110.01, occupied)
        store_index(db, Recording("a", "front", 100, 110.11), buf.encode(100, 110.11))
        for i in range(40):
            buf.add(110 + i / 4, occupied if i < 5 else empty)
        store_index(db, Recording("b", "front", 110, 120), buf.encode(110, 120))
        result = query_changes(db, "front", 100, 120, (0, 0, 1, 1))
        self.assertFalse(result.partial)
        self.assertEqual(len(result.candidates), 1)
        hit = result.candidates[0]
        self.assertLess(hit.before_at, 109)
        self.assertGreaterEqual(hit.after_at, 111.25)
        self.assertTrue(109 <= hit.middle_at < 111.25)

    def test_region_and_fallback(self) -> None:
        db = self._database()
        db.execute_sql(
            "INSERT INTO recordings VALUES ('a','front',100,110),('b','front',110,120),('c','front',120,130),('unrelated','back',100,110)"
        )
        buf = ChangeBuffer()
        for i, image in enumerate(sample_sequence()):
            buf.add(100 + i / 4, image)
        store_index(db, Recording("a", "front", 100, 110), buf.encode(100, 110))
        store_index(db, Recording("b", "front", 110, 120), b"invalid")
        changes = query_changes(db, "front", 100, 130, (0, 0, 1, 1))
        self.assertEqual(changes.indexed_segments, 1)
        self.assertEqual(changes.unindexed_segments, 2)
        self.assertTrue(changes.partial)
        self.assertEqual(len(changes.candidates), 1)
        self.assertLess(changes.candidates[0].before_at, 104)
        self.assertGreaterEqual(changes.candidates[0].after_at, 104)
        quiet = query_changes(db, "front", 100, 110, (0.6, 0, 1, 1))
        self.assertEqual(quiet.candidates, [])
        self.assertFalse(quiet.partial)
        short = query_changes(db, "front", 100, 100.5, (0, 0, 1, 1))
        self.assertTrue(short.partial)
        empty = query_changes(db, "front", 180, 190, (0, 0, 1, 1))
        self.assertTrue(empty.partial)
        self.assertEqual(empty.unindexed_segments, 0)

    def test_recording_limit_is_checked_before_scoring(self) -> None:
        db = self._database()
        db.execute_sql(
            "INSERT INTO recordings VALUES ('a','front',1,2),('b','front',2,3)"
        )
        with (
            patch("frigate.record.change_query._MAX_RECORDINGS", 1),
            patch("frigate.record.change_query.decode_index") as decode,
            self.assertRaises(InvalidChangeQuery),
        ):
            query_changes(db, "front", 1, 3, (0, 0, 1, 1))
        decode.assert_not_called()

    def test_restart_does_not_invent_a_change_between_files(self) -> None:
        db = self._database()
        empty, occupied = sample_sequence()[0], sample_sequence()[-1]
        for start, frame in ((100, empty), (110, occupied)):
            db.execute_sql(
                "INSERT INTO recordings VALUES (?, 'front', ?, ?)",
                (str(start), start, start + 10),
            )
            buf = ChangeBuffer()
            for i in range(40):
                buf.add(start + i / 4, frame)
            store_index(
                db,
                Recording(str(start), "front", start, start + 10),
                buf.encode(start, start + 10),
            )
        result = query_changes(db, "front", 100, 120, (0, 0, 1, 1))
        self.assertEqual(result.indexed_segments, 2)
        self.assertTrue(result.partial)
        self.assertEqual(result.candidates, [])

    def test_snapshot_is_owned_and_missing_frames_are_not_repeated(self) -> None:
        config = FrigateConfig(
            mqtt={"enabled": False},
            cameras={
                "front": {
                    "ffmpeg": {
                        "inputs": [{"path": "fixture.mp4", "roles": ["detect"]}]
                    },
                    "detect": {"width": 432, "height": 324},
                }
            },
        )
        frame = yuv(16)
        manager = Mock()
        manager.get.side_effect = [frame, None, frame]
        state = CameraState("front", config, manager, Mock())
        observed = Mock()
        state.on("frame", observed)
        state.update("slot", 10, {}, [], [])
        frame.fill(235)
        state.update("missing", 10.2, {}, [], [])
        state.update("next", 10.4, {}, [], [])
        self.assertEqual(observed.call_count, 2)
        self.assertEqual([call.args[1] for call in observed.call_args_list], [10, 10.4])
        first_frame = observed.call_args_list[0].args[2]
        self.assertFalse(np.shares_memory(first_frame, frame))
        self.assertEqual(first_frame[0, 0], 16)
        self.assertIs(observed.call_args.args[2], state._current_frame)

    def test_worker_stores_only_retained_frames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = SqliteDatabase(str(Path(tmp) / "test.db"))
            db.execute_sql(
                "CREATE TABLE recordings (id TEXT PRIMARY KEY, camera TEXT, start_time REAL, end_time REAL)"
            )
            db.execute_sql(
                "INSERT INTO recordings VALUES ('kept','front',10,11),('other','back',10,11)"
            )
            MIGRATION.migrate(SimpleNamespace(sql=db.execute_sql), db)
            indexer = ChangeIndexer(db)
            config = SimpleNamespace(
                name="front",
                source_key=("front", 1),
                record=RecordConfig(enabled=True, change_index=True),
            )
            indexer.start()
            try:
                for i in range(5):
                    indexer.on_frame(config, 10 + i / 4, yuv(16 if i < 2 else 235))
                indexer.on_recordings(
                    [
                        dict(camera="front", id="kept", start_time=10, end_time=11),
                        dict(camera="front", id="gone", start_time=10, end_time=11),
                        dict(camera="back", id="other", start_time=10, end_time=11),
                    ],
                    {"front": config},
                )
            finally:
                indexer.stop()
            self.assertFalse(indexer.is_alive())
            stored = db.execute_sql(
                "SELECT recording_id,payload FROM recording_change_index"
            ).fetchall()
            self.assertEqual([r[0] for r in stored], ["kept"])
            self.assertEqual(decode_index(stored[0][1]).deltas[2, 0, 0], 63)
            db.close()

    def test_full_queue_does_not_block(self) -> None:
        db = Mock()
        indexer = ChangeIndexer(db)
        done = threading.Event()
        camera = SimpleNamespace(
            name="front",
            source_key=("front", 1),
            record=RecordConfig(enabled=True, change_index=True),
        )

        def flood() -> None:
            frame = yuv(16)
            for i in range(100):
                indexer.on_frame(camera, i / 4, frame)
            done.set()

        source = threading.Thread(target=flood, daemon=True)
        source.start()
        self.assertTrue(done.wait(2))
        source.join()
        self.assertGreater(indexer.dropped, 0)
        db.execute_sql.assert_not_called()

    def test_retention_and_stale_insert(self) -> None:
        db = self._database()
        db.execute_sql(
            "INSERT INTO recordings VALUES ('a','front',1,3), ('b','back',1,3)"
        )
        segment = Recording("a", "front", 1, 3)
        store_index(db, segment, b"example")
        store_index(db, Recording("b", "front", 1, 3), b"wrong camera")
        self.assertEqual(
            db.execute_sql(
                "SELECT recording_id, payload FROM recording_change_index"
            ).fetchall(),
            [("a", b"example")],
        )
        db.execute_sql("DELETE FROM recordings WHERE id='a'")
        store_index(db, segment, b"late")
        self.assertEqual(
            db.execute_sql("SELECT count(*) FROM recording_change_index").fetchone()[0],
            0,
        )
        self.assertEqual(
            db.execute_sql("SELECT id FROM recordings").fetchall(), [("b",)]
        )
        MIGRATION.rollback(SimpleNamespace(sql=db.execute_sql), db)
        self.assertFalse(db.table_exists("recording_change_index"))

    def test_default_disabled(self) -> None:
        self.assertFalse(RecordConfig(enabled=True).change_index)
        self.assertTrue(RecordConfig(enabled=True, change_index=True).change_index)

    def test_owned_luma(self) -> None:
        buf = ChangeBuffer()
        with patch("cv2.VideoCapture", side_effect=AssertionError("new decoder")):
            for i, t in enumerate([0.0, 0.2, 0.4, 0.6, 0.8, 1.0]):
                frame = yuv(16, 255 if i % 2 else 0)
                if i >= 3:
                    frame[:162, :216] = 235
                buf.add(100.0 + t, frame)
                frame.fill(70)
        block = decode_index(buf.encode(100, 101))
        np.testing.assert_array_equal(block.offsets_ms, [0, 400, 600, 800])
        self.assertEqual(block.deltas.shape, (4, 36, 48))
        self.assertEqual(block.texture.shape, (18, 24))
        self.assertEqual(int(block.deltas[2, 0, 0]), 63)
        self.assertEqual(int(block.deltas[2, -1, -1]), 0)
        self.assertEqual(np.count_nonzero(block.deltas), 18 * 24)

    def test_segment_coverage(self) -> None:
        buf = ChangeBuffer()
        for i in range(13):
            buf.add(10 + i / 4, yuv(16 if i < 4 else 235))
        first = decode_index(buf.encode(10, 11))
        second = decode_index(buf.encode(11, 12))
        self.assertFalse(first.deltas.any())
        self.assertEqual(second.deltas[0, 0, 0], 63)
        self.assertEqual(second.previous_ms, -250)
        self.assertIsNone(buf.encode(9, 11))
        self.assertIsNone(buf.encode(12, 14))
        buf.add(14, yuv(16))
        partial = decode_index(buf.encode(12, 14.1))
        self.assertTrue(partial.sparse)
        self.assertFalse(partial.deltas[-1].any())
        self.assertIsNone(buf.encode(13, 14.1))
        self.assertIsNone(buf.encode(12, 12))

    def test_only_observed_changes_survive_an_interior_outage(self) -> None:
        db = self._database()
        db.execute_sql("INSERT INTO recordings VALUES ('a','front',100,110)")
        empty, occupied = sample_sequence()[0], sample_sequence()[-1]
        buf = ChangeBuffer()
        for i in range(40):
            if 16 <= i < 24:
                continue
            # Two observed arrivals. The disappearance between them takes
            # place while the camera is offline and cannot be located.
            buf.add(100 + i / 4, occupied if 8 <= i < 16 or i >= 32 else empty)
        payload = buf.encode(100, 110)
        self.assertIsNotNone(payload)
        store_index(db, Recording("a", "front", 100, 110), payload)
        result = query_changes(db, "front", 100, 110, (0, 0, 1, 1))
        self.assertTrue(result.partial)
        self.assertEqual(len(result.candidates), 2)
        recent, earlier = result.candidates
        self.assertTrue(106 <= recent.before_at < 108 <= recent.after_at)
        self.assertTrue(earlier.before_at < 102 <= earlier.after_at < 104)
        gap = query_changes(db, "front", 103, 107, (0, 0, 1, 1))
        self.assertTrue(gap.partial)
        self.assertEqual(gap.candidates, [])

    def test_isolated_missed_frame_preserves_candidates_and_warns(self) -> None:
        db = self._database()
        db.execute_sql("INSERT INTO recordings VALUES ('a','front',100,110)")
        empty, occupied = sample_sequence()[0], sample_sequence()[-1]
        # A dropped input at 5 FPS can leave 600 ms between selected samples.
        buf = ChangeBuffer()
        for i in range(50):
            if i != 2:
                buf.add(100 + i / 5, empty if i < 20 else occupied)
        payload = buf.encode(100, 110)
        self.assertIsNotNone(payload)
        store_index(db, Recording("a", "front", 100, 110), payload)
        result = query_changes(db, "front", 100, 110, (0, 0, 1, 1))
        self.assertTrue(result.partial)
        self.assertEqual(result.indexed_segments, 1)
        self.assertEqual(len(result.candidates), 1)
        self.assertLess(result.candidates[0].before_at, 104)
        self.assertGreaterEqual(result.candidates[0].after_at, 104)

    def test_bad_index(self) -> None:
        buf = ChangeBuffer()
        for i in range(6):
            buf.add(10 + i / 4, yuv(16))
        payload = buf.encode(10, 11)
        self.assertIsNotNone(payload)
        for invalid in [
            None,
            b"",
            b"bad",
            payload[:-2],
            payload + b"bad",
            b"v002" + payload[4:],
            payload[:4] + zlib.compress(bytes(1_000_000)),
        ]:
            with self.subTest(payload=invalid), self.assertRaises(ValueError):
                decode_index(invalid)
