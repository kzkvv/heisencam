"""Compact change samples from the luma plane of already decoded I420 frames."""

import math
import struct
import zlib
from collections import deque
from dataclasses import dataclass

import cv2
import numpy as np

# The sampling cadence, grids and quantization belong to this version of the format.
_MAGIC = b"HC01"
_RATE = 4
_WINDOW_SECONDS = 120
_MAX_SAMPLES = _RATE * _WINDOW_SECONDS
SAMPLE_MS = 1000 // _RATE
# At 5 FPS one missed input can leave 600 ms between selected observations.
# Keep that evidence with a coverage warning, but never span a longer outage.
MAX_EDGE_GAP_MS = 550
MAX_GAP_MS = 3 * SAMPLE_MS
GRID_SHAPE = (36, 48)
TEXTURE_SHAPE = (18, 24)
_TEXTURE_BYTES = math.prod(TEXTURE_SHAPE) // 2
_HEADER = struct.Struct("<Hh")
_SAMPLE_BYTES = 4 + math.prod(GRID_SHAPE)
_MAX_BYTES = _HEADER.size + _TEXTURE_BYTES + _MAX_SAMPLES * _SAMPLE_BYTES
_LUMA = np.clip(np.rint((np.arange(256) - 16) * 255 / 219), 0, 255).astype(np.uint8)


@dataclass(frozen=True)
class ChangeBlock:
    """Relative times in milliseconds and signed changes in 6-bit brightness."""

    offsets_ms: np.ndarray
    deltas: np.ndarray
    texture: np.ndarray
    previous_ms: int | None
    sparse: bool


@dataclass(frozen=True)
class _Sample:
    time_ms: int
    delta: np.ndarray
    texture: np.ndarray
    previous_ms: int | None


def _tiles(values: np.ndarray) -> np.ndarray:
    return cv2.resize(values, TEXTURE_SHAPE[::-1], interpolation=cv2.INTER_AREA)


def _texture(current: np.ndarray, previous: np.ndarray) -> np.ndarray:
    """Contrast-normalized local detail change, ignoring uniform brightness shifts."""

    def highpass(image: np.ndarray) -> np.ndarray:
        return cv2.subtract(image, cv2.blur(image, (11, 11)), dtype=cv2.CV_32F)

    a, b = highpass(current), highpass(previous)
    # The noise floor stabilizes the ratio on nearly flat surfaces.
    distance = 1 - (2 * _tiles(a * b) + 110) / (_tiles(a * a) + _tiles(b * b) + 110)
    mask = cv2.threshold(cv2.absdiff(current, previous), 20, 255, cv2.THRESH_BINARY)[1]
    return np.where(
        _tiles(mask) > 12, np.rint((distance - 0.08) * 16).clip(0, 15), 0
    ).astype(np.uint8)


class ChangeBuffer:
    """A rolling, camera-local history. No references to source frames survive add()."""

    def __init__(self) -> None:
        self.samples: deque[_Sample] = deque(maxlen=_MAX_SAMPLES)
        self._recent: deque[np.ndarray] = deque(maxlen=_RATE)
        self._level: np.ndarray | None = None

    def add(self, timestamp: float, yuv: np.ndarray) -> None:
        """Keep the first actual frame in each quarter-second bucket."""
        now = round(timestamp * 1000)
        last = self.samples[-1].time_ms if self.samples else None
        if last is not None:
            if now // SAMPLE_MS == last // SAMPLE_MS:
                # Overlapping containers can deliver the same slot slightly
                # out of order. Always keep its first observation.
                return
            if now < last:
                self.samples.clear()
                last = None
        if last is None or now - last > MAX_GAP_MS:
            self._recent.clear()
            self._level = None
            last = None

        # FFmpeg's detection frames are planar yuv420p. Never convert or copy chroma.
        height = yuv.shape[0] * 2 // 3
        small = cv2.resize(yuv[:height], (432, 324), interpolation=cv2.INTER_AREA)
        gray = cv2.LUT(small, _LUMA)
        level = (
            cv2.resize(gray, GRID_SHAPE[::-1], interpolation=cv2.INTER_AREA) // 4
        ).astype(np.int16)
        if self._level is None:
            self._level = level
            delta = np.zeros(GRID_SHAPE, np.int8)
        else:
            change = level - self._level
            # Keep the old reference for small changes so gradual motion accumulates.
            change[np.abs(change) < 3] = 0
            self._level += change
            delta = change.astype(np.int8)
        texture = (
            _texture(gray, self._recent[0])
            if self._recent
            else np.zeros(TEXTURE_SHAPE, np.uint8)
        )
        self._recent.append(gray)
        self.samples.append(_Sample(now, delta, texture, last))

    def encode(self, start: float, end: float) -> bytes | None:
        """Index a retained interval with covered edges and at least one real pair."""
        begin, stop = round(start * 1000), round(end * 1000)
        if not 0 < stop - begin <= _WINDOW_SECONDS * 1000:
            return None
        data = [s for s in self.samples if begin <= s.time_ms < stop]
        if (
            len(data) < 2
            or data[0].time_ms - begin > MAX_EDGE_GAP_MS
            or stop - data[-1].time_ms > MAX_EDGE_GAP_MS
            or all(s.previous_ms is None for s in data[1:])
        ):
            return None
        predecessor = data[0].previous_ms
        prior = predecessor - begin if predecessor is not None else 0
        offsets = np.asarray([s.time_ms - begin for s in data], dtype="<u4")
        deltas = np.stack([s.delta for s in data])
        peak = np.maximum.reduce([s.texture for s in data]).ravel()
        packed = peak[::2] | (peak[1::2] << 4)
        raw = (
            _HEADER.pack(len(data), prior)
            + offsets.tobytes()
            + packed.tobytes()
            + deltas.tobytes()
        )
        # Most cells do not change. Run-length encoding compresses the zero
        # runs without spending time searching for repeated image patterns.
        compressor = zlib.compressobj(strategy=zlib.Z_RLE)
        return _MAGIC + compressor.compress(raw) + compressor.flush()


def decode_index(payload: bytes | None) -> ChangeBlock:
    """Decode a versioned block with bounded expansion. Unknown/corrupt means unavailable."""
    if (
        not isinstance(payload, bytes)
        or len(payload) > _MAX_BYTES + 1024
        or not payload.startswith(_MAGIC)
    ):
        raise ValueError("Missing or unsupported change index")
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(payload[len(_MAGIC) :], _MAX_BYTES + 1)
    except zlib.error as exc:
        raise ValueError("Corrupt change index") from exc
    if not decoder.eof or decoder.unused_data or len(raw) < _HEADER.size:
        raise ValueError("Incomplete change index")
    count, previous = _HEADER.unpack_from(raw)
    if (
        not 2 <= count <= _MAX_SAMPLES
        or not -MAX_GAP_MS <= previous <= 0
        or len(raw) != _HEADER.size + count * _SAMPLE_BYTES + _TEXTURE_BYTES
    ):
        raise ValueError("Invalid change index size")
    times = np.frombuffer(raw, "<u4", count=count, offset=_HEADER.size).astype(np.int64)
    gaps = np.diff(times)
    if (
        times[0] > MAX_EDGE_GAP_MS
        or (previous < 0 and times[0] - previous > MAX_GAP_MS)
        or times[-1] >= _WINDOW_SECONDS * 1000
        or np.any(gaps <= 0)
    ):
        raise ValueError("Invalid change index timing")
    pos = _HEADER.size + count * 4
    packed = np.frombuffer(raw, np.uint8, count=_TEXTURE_BYTES, offset=pos)
    texture = np.empty(math.prod(TEXTURE_SHAPE), np.uint8)
    texture[::2], texture[1::2] = packed & 15, packed >> 4
    delta = np.frombuffer(raw, np.int8, offset=pos + _TEXTURE_BYTES).reshape(
        count, *GRID_SHAPE
    )
    if delta.min() < -63 or delta.max() > 63:
        raise ValueError("Invalid change index values")
    # A reset always starts with a zero delta and a new baseline.
    if np.any(gaps > MAX_GAP_MS) and np.any(delta[1:][gaps > MAX_GAP_MS]):
        raise ValueError("Invalid change index reset")
    sparse = bool(
        times[0] - previous > MAX_EDGE_GAP_MS or np.any(gaps > MAX_EDGE_GAP_MS)
    )
    return ChangeBlock(
        times, delta, texture.reshape(TEXTURE_SHAPE), previous or None, sparse
    )
