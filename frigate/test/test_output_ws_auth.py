"""Tests for JSMPEG websocket authorization."""

import multiprocessing as mp
import socket
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from types import SimpleNamespace
from unittest.mock import Mock, patch

from frigate.comms.ws import WebSocket
from frigate.config import AuthConfig, FrigateConfig
from frigate.config.auth import GUEST_LIVE_ROLE
from frigate.output.camera import JsmpegCamera
from frigate.output.output import OutputProcess
from frigate.output.ws_auth import ws_has_camera_access


class TestWsHasCameraAccess(unittest.TestCase):
    def setUp(self):
        self.config = FrigateConfig(
            mqtt={"host": "mqtt"},
            auth={"roles": {"limited_user": ["front_door"]}},
            cameras={
                "front_door": {
                    "ffmpeg": {
                        "inputs": [
                            {"path": "rtsp://10.0.0.1:554/video", "roles": ["detect"]}
                        ]
                    },
                    "detect": {"height": 1080, "width": 1920, "fps": 5},
                },
                "back_door": {
                    "ffmpeg": {
                        "inputs": [
                            {"path": "rtsp://10.0.0.2:554/video", "roles": ["detect"]}
                        ]
                    },
                    "detect": {"height": 1080, "width": 1920, "fps": 5},
                },
            },
        )

    def _make_ws(self, role: str):
        return SimpleNamespace(environ={"HTTP_REMOTE_ROLE": role})

    def test_restricted_role_only_gets_allowed_camera(self):
        ws = self._make_ws("limited_user")
        self.assertTrue(ws_has_camera_access(ws, "front_door", self.config))
        self.assertFalse(ws_has_camera_access(ws, "back_door", self.config))

    def test_unrestricted_role_can_access_any_camera(self):
        ws = self._make_ws("viewer")
        self.assertTrue(ws_has_camera_access(ws, "front_door", self.config))
        self.assertTrue(ws_has_camera_access(ws, "back_door", self.config))

    def test_birdseye_requires_unrestricted_access(self):
        self.assertTrue(
            ws_has_camera_access(self._make_ws("admin"), "birdseye", self.config)
        )
        self.assertTrue(
            ws_has_camera_access(self._make_ws("viewer"), "birdseye", self.config)
        )
        self.assertFalse(
            ws_has_camera_access(self._make_ws("limited_user"), "birdseye", self.config)
        )

    def test_guest_requires_enabled_mode_and_exact_camera_path(self):
        ws = self._make_ws(GUEST_LIVE_ROLE)
        ws.environ["PATH_INFO"] = "/front_door"
        self.config.auth.guest_live_cameras = ["front_door"]
        self.assertFalse(ws_has_camera_access(ws, "front_door", self.config))

        self.config.auth.guest_live_enabled = True
        self.assertTrue(ws_has_camera_access(ws, "front_door", self.config))
        ws.environ["PATH_INFO"] = "/other_front_door"
        self.assertFalse(ws_has_camera_access(ws, "front_door", self.config))
        ws.environ["PATH_INFO"] = "/back_door"
        self.assertFalse(ws_has_camera_access(ws, "back_door", self.config))
        ws.environ["PATH_INFO"] = "/birdseye"
        self.assertFalse(ws_has_camera_access(ws, "birdseye", self.config))

    def test_removal_does_not_wait_for_slow_guest_or_viewer(self):
        for role in (GUEST_LIVE_ROLE, "viewer"):
            with self.subTest(role=role):
                self._check_slow_reader(role)

    def _check_slow_reader(self, role):
        self.config.auth.guest_live_enabled = True
        self.config.auth.guest_live_cameras = ["back_door"]
        if role == GUEST_LIVE_ROLE:
            self.config.auth.guest_live_cameras.append("front_door")
        stop = mp.Event()
        process = OutputProcess(self.config, stop)
        sender, reader = socket.socketpair()
        with sender, reader, ThreadPoolExecutor(max_workers=1) as pool:
            ws = WebSocket(
                sender,
                environ={"HTTP_REMOTE_ROLE": role, "PATH_INFO": "/front_door"},
            )
            server = Mock()
            server.manager.lock = Lock()
            server.manager.websockets = {sender.fileno(): ws}
            sender.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
            sender.setblocking(False)
            with self.assertRaises(BlockingIOError):
                for _ in range(64):
                    sender.send(bytes(4096))
            sender.setblocking(True)
            sending = Event()
            send = ws.send

            def signal_send(*args, **kwargs):
                sending.set()
                send(*args, **kwargs)

            with (
                patch.object(ws, "send", side_effect=signal_send),
                patch("frigate.output.camera.FFMpegConverter") as converter,
            ):
                converter.return_value.read.side_effect = [b"video", b""]
                converter.return_value.process.poll.return_value = 0
                stream = JsmpegCamera(
                    self.config.cameras["front_door"], self.config, stop, server
                )
                self.assertTrue(sending.wait(timeout=2))

            def remove_stream():
                process.retire_camera_connections("front_door", server)
                stream.stop()

            try:
                pool.submit(remove_stream).result(timeout=2)
                self.assertFalse(stream.broadcaster.is_alive())
                self.assertEqual(self.config.auth.guest_live_cameras, ["back_door"])
                with self.assertRaises(OSError):
                    reader.send(b"x")
            finally:
                reader.close()
                stream.broadcaster.join(timeout=2)

    def test_guest_grant_is_revoked_when_camera_is_removed(self):
        self.config.auth.guest_live_enabled = True
        self.config.auth.guest_live_cameras = ["front_door", "back_door"]
        self.config.birdseye.enabled = False
        stop = Mock()
        stop.is_set.side_effect = [False, False, False, True]
        process = OutputProcess(self.config, stop)
        camera = self.config.cameras["front_door"]

        removed_guest = Mock(
            environ={"HTTP_REMOTE_ROLE": GUEST_LIVE_ROLE, "PATH_INFO": "/front_door"}
        )
        other_guest = Mock(
            environ={"HTTP_REMOTE_ROLE": GUEST_LIVE_ROLE, "PATH_INFO": "/back_door"}
        )
        viewer = Mock(
            environ={"HTTP_REMOTE_ROLE": "viewer", "PATH_INFO": "/front_door"}
        )
        other_viewer = Mock(
            environ={"HTTP_REMOTE_ROLE": "viewer", "PATH_INFO": "/back_door"}
        )
        server = Mock()
        server.manager.lock = Lock()
        server.manager.websockets = dict(
            enumerate((removed_guest, other_guest, viewer, other_viewer))
        )
        updates = Mock()
        updates.check_for_update.side_effect = [
            ("config/cameras/front_door/remove", camera),
            (None, None),
            ("config/cameras/front_door/add", camera),
            (None, None),
            (None, None),
        ]
        birdseye_updates = Mock()
        birdseye_updates.check_for_update.return_value = (None, None)
        auth_updates = Mock()
        # A role edit can carry an older guest list after the camera was replaced.
        role_edit = AuthConfig(
            roles={"limited_user": ["back_door"]},
            guest_live_enabled=True,
            guest_live_cameras=["front_door"],
        )
        auth_updates.check_for_update.side_effect = [
            (None, None),
            (None, None),
            ("config/auth", role_edit),
            (None, None),
        ]
        grants = []
        old_stream, remaining_stream, replacement_stream = Mock(), Mock(), Mock()
        old_preview, remaining_preview, replacement_preview = Mock(), Mock(), Mock()

        def capture_grants(*, timeout):
            if timeout == 1:
                grants.append(list(self.config.auth.guest_live_cameras))
                if len(grants) == 1:
                    # The next frame for a surviving camera triggers the offline check.
                    return "video", ("back_door", "frame", 7.0, [], [], [])
            return None

        with (
            patch.object(process, "pre_run_setup"),
            patch("frigate.output.output.datetime") as clock,
            patch("frigate.output.output.SharedMemoryFrameManager") as frames,
            patch("frigate.output.output.make_server", return_value=server),
            patch(
                "frigate.output.output.ConfigSubscriber",
                side_effect=[birdseye_updates, auth_updates],
            ),
            patch(
                "frigate.config.camera.updater.ConfigSubscriber", return_value=updates
            ),
            patch("frigate.output.output.DetectionSubscriber") as detections,
            patch(
                "frigate.output.output.JsmpegCamera",
                side_effect=[old_stream, remaining_stream, replacement_stream],
            ),
            patch(
                "frigate.output.output.PreviewRecorder",
                side_effect=[old_preview, remaining_preview, replacement_preview],
            ),
            patch("frigate.output.output.move_preview_frames"),
        ):
            clock.datetime.now.return_value.timestamp.side_effect = [0, 7, 7]
            frames.return_value.get.return_value = None
            detections.return_value.check_for_update.side_effect = capture_grants
            process.run()

        self.assertEqual(grants, [["back_door"], ["back_door"], ["back_door"]])
        self.assertFalse(ws_has_camera_access(removed_guest, "front_door", self.config))
        self.assertTrue(ws_has_camera_access(other_guest, "back_door", self.config))
        limited = self._make_ws("limited_user")
        self.assertFalse(ws_has_camera_access(limited, "front_door", self.config))
        self.assertTrue(ws_has_camera_access(limited, "back_door", self.config))
        old_stream.stop.assert_called_once()
        old_preview.stop.assert_called_once()
        removed_guest.sock.shutdown.assert_called_once_with(socket.SHUT_RDWR)
        other_guest.sock.shutdown.assert_not_called()
        viewer.sock.shutdown.assert_called_once_with(socket.SHUT_RDWR)
        other_viewer.sock.shutdown.assert_not_called()

    def test_replaced_auth_config_revokes_camera(self):
        ws = self._make_ws("limited_user")
        self.assertTrue(ws_has_camera_access(ws, "front_door", self.config))

        self.config.auth = AuthConfig(roles={"limited_user": ["back_door"]})
        self.assertFalse(ws_has_camera_access(ws, "front_door", self.config))
        self.assertTrue(ws_has_camera_access(ws, "back_door", self.config))
