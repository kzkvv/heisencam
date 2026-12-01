"""Check that the six-camera Docker sample captures and publishes recordings."""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from urllib.error import HTTPError
from urllib.parse import quote

from performance_smoke import check_api, fetch


def decode_frame(container: str, ffmpeg: str, path: str) -> bytes | None:
    """Decode one small frame using the candidate's FFmpeg."""
    try:
        result = subprocess.run(
            [
                "docker",
                "exec",
                container,
                ffmpeg,
                "-nostdin",
                "-v",
                "error",
                "-rw_timeout",
                "4000000",
                "-i",
                f"http://127.0.0.1:5000{path}",
                "-map",
                "0:v:0",
                "-frames:v",
                "1",
                "-vf",
                "scale=16:16,format=gray",
                "-f",
                "rawvideo",
                "pipe:1",
            ],
            capture_output=True,
            timeout=12,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None
    return (
        result.stdout if result.returncode == 0 and len(result.stdout) == 256 else None
    )


def check_preview_pixels(cameras: list[str], container: str, ffmpeg: str) -> None:
    paths = [
        f"/api/{quote(camera, safe='')}/latest.webp?height=360" for camera in cameras
    ]
    original = {path: decode_frame(container, ffmpeg, path) for path in paths}
    if any(frame is None for frame in original.values()):
        raise RuntimeError("One or more camera previews did not decode")

    deadline = time.monotonic() + 12
    while original and time.monotonic() < deadline:
        time.sleep(0.25)
        for path, first in list(original.items()):
            frame = decode_frame(container, ffmpeg, path)
            if frame is not None and frame != first:
                del original[path]
    if original:
        raise RuntimeError(f"Unchanged pixels in demo previews: {list(original)}")


def wait_for_captures(base: str, cameras: list[str]) -> None:
    """Wait for the enabled demo cameras after the recorder becomes ready."""
    until = time.monotonic() + 120
    missing = set(cameras)
    while time.monotonic() < until:
        status = json.loads(fetch(base, "/api/ready/cameras")[0])["cameras"]
        missing = {
            name for name in cameras if status.get(name, {}).get("capture") != "online"
        }
        if not missing:
            return
        time.sleep(1)
    raise RuntimeError(f"Cameras did not start capturing: {sorted(missing)}")


def check_recordings(
    base: str, cameras: list[str], started: float, container: str, ffmpeg: str
) -> None:
    """Wait for new recording intervals and a playable event playlist."""
    until = time.monotonic() + 150
    cameras_left = set(cameras)
    recording_offline = set(cameras)
    clip_ready = False
    while time.monotonic() < until:
        for camera in list(cameras_left):
            path = f"/api/{quote(camera, safe='')}/recordings?after={started}"
            if json.loads(fetch(base, path)[0]):
                cameras_left.remove(camera)
        if not clip_ready:
            events = json.loads(
                fetch(base, "/api/events?limit=30&has_clip=1&include_thumbnails=0")[0]
            )
            for event in events:
                if event["start_time"] < started or not event.get("end_time"):
                    continue
                camera = quote(event["camera"], safe="")
                first, last = event["start_time"], event["end_time"]
                clip_path = f"/vod/{camera}/start/{first}/end/{last}/index.m3u8"
                try:
                    playlist = fetch(base, clip_path)[0]
                    if b"#EXTINF:" in playlist and decode_frame(
                        container, ffmpeg, clip_path
                    ):
                        clip_ready = True
                        break
                except HTTPError as exc:
                    if exc.code not in (400, 404, 502):
                        raise
        if not cameras_left and clip_ready:
            status = json.loads(fetch(base, "/api/ready/cameras")[0])["cameras"]
            recording_offline = {
                name
                for name in cameras
                if status.get(name, {}).get("recording") != "online"
            }
            if not recording_offline:
                return
        time.sleep(3)
    raise RuntimeError(
        f"Missing recordings: {sorted(cameras_left)}. Playable event: {clip_ready}. "
        f"Cameras without online recording status: {sorted(recording_offline)}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8974")
    parser.add_argument("--started", type=float, required=True)
    parser.add_argument("--container", required=True, help="Running demo container")
    parser.add_argument(
        "--ffmpeg", required=True, help="FFmpeg path inside the container"
    )
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    config = json.loads(fetch(base, "/api/config")[0])
    cameras = [name for name, camera in config["cameras"].items() if camera["enabled"]]
    if len(cameras) != 6:
        raise ValueError(f"Expected six demo inputs. Found {len(cameras)}.")
    wait_for_captures(base, cameras)
    check_api(base, 3)
    check_preview_pixels(cameras, args.container, args.ffmpeg)
    check_recordings(base, cameras, args.started, args.container, args.ffmpeg)
    print("Verified fresh frames, six recordings and a playable event")


if __name__ == "__main__":
    main()
