"""Tests for the guest camera catalog and WebSocket authorization."""

import unittest
from copy import deepcopy
from unittest.mock import patch

from fastapi.testclient import TestClient

from frigate.api.auth import hash_password
from frigate.config import FrigateConfig
from frigate.config.auth import GUEST_LIVE_ROLE
from frigate.const import JWT_SECRET_ENV_VAR
from frigate.models import Event, Recordings, ReviewSegment, User
from frigate.test.http_api.base_http_test import BaseTestHttp


@patch.dict("os.environ", {JWT_SECRET_ENV_VAR: "test-secret"})
class TestGuestLive(BaseTestHttp):
    def setUp(self):
        super().setUp([Event, Recordings, ReviewSegment, User])
        self.minimal_config["cameras"]["back_door"] = deepcopy(
            self.minimal_config["cameras"]["front_door"]
        )
        self.minimal_config["auth"] = {
            "guest_live_enabled": True,
            "guest_live_cameras": ["front_door"],
        }

    def _client(self):
        return TestClient(self.create_app(enforce_default_admin=True))

    def _auth(self, client, path, *, guest=False, method="GET"):
        headers = {
            "x-original-url": path,
            "x-original-method": method,
            "x-server-port": "8971",
        }
        if guest:
            headers["x-guest-live"] = "1"
        return client.get("/auth", headers=headers)

    def test_only_shared_camera_is_listed_and_can_open_guest_stream(self):
        with self._client() as client:
            self.assertEqual(
                self._auth(client, "/api/guest/cameras", guest=True).status_code, 202
            )
            response = client.get("/guest/cameras")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(
                response.json(), [{"name": "front_door", "width": 1920, "height": 1080}]
            )
            response = self._auth(client, "/live/guest/jsmpeg/front_door", guest=True)
            self.assertEqual(response.status_code, 202)
            self.assertEqual(response.headers["remote-role"], GUEST_LIVE_ROLE)
            self.assertNotIn("set-cookie", response.headers)

            for name in ("back_door", "missing", "birdseye"):
                with self.subTest(camera=name):
                    response = self._auth(
                        client, f"/live/guest/jsmpeg/{name}", guest=True
                    )
                    self.assertEqual(response.status_code, 403)

    def test_guest_video_uses_the_same_origin_policy_on_both_ports(self):
        headers = {
            "x-original-url": "/live/guest/jsmpeg/front_door",
            "x-original-method": "GET",
            "x-original-upgrade": "websocket",
            "x-original-host": "recorder.local",
            "x-forwarded-host": "cameras.example",
            "x-guest-live": "1",
        }
        with self._client() as client:
            for port in ("8971", "5000"):
                for origin, expected in (
                    ("https://recorder.local", 202),
                    ("https://cameras.example", 202),
                    ("https://other.example", 403),
                ):
                    with self.subTest(port=port, origin=origin):
                        response = client.get(
                            "/auth",
                            headers={
                                **headers,
                                "x-server-port": port,
                                "origin": origin,
                            },
                        )
                        self.assertEqual(response.status_code, expected)
                        if expected == 202:
                            self.assertEqual(
                                response.headers["remote-role"], GUEST_LIVE_ROLE
                            )
                        else:
                            self.assertNotIn("remote-role", response.headers)

    def test_normal_routes_still_require_login(self):
        with self._client() as client:
            for path, method in (
                ("/api/events", "GET"),
                ("/api/review", "GET"),
                ("/api/timeline", "GET"),
                ("/api/config", "GET"),
                ("/api/front_door/latest.jpg", "GET"),
                ("/recordings/front_door/clip.mp4", "GET"),
                ("/vod/front_door/index.m3u8", "GET"),
                ("/exports/front_door.mp4", "GET"),
                ("/api/config/set", "PUT"),
                ("/api/restart", "POST"),
                ("/ws", "GET"),
                ("/live/jsmpeg/front_door", "GET"),
                ("/live/mse/api/ws?src=front_door", "GET"),
            ):
                with self.subTest(path=path):
                    self.assertEqual(
                        self._auth(client, path, method=method).status_code, 401
                    )
                    self.assertEqual(
                        self._auth(client, path, guest=True, method=method).status_code,
                        403,
                    )

    def test_disabled_mode_and_empty_list(self):
        self.minimal_config["auth"]["guest_live_cameras"] = []
        with self._client() as client:
            self.assertEqual(client.get("/guest/cameras").json(), [])
            result = self._auth(client, "/live/guest/jsmpeg/front_door", guest=True)
            self.assertEqual(result.status_code, 403)

        del self.minimal_config["auth"]
        with self._client() as client:
            self.assertEqual(client.get("/guest/cameras").status_code, 403)
            result = self._auth(client, "/live/guest/jsmpeg/front_door", guest=True)
            self.assertEqual(result.status_code, 403)

    def test_admin_can_still_log_in_with_password(self):
        password = "test-admin-password"
        User.create(
            username="admin", password_hash=hash_password(password), role="admin"
        )
        with self._client() as client:
            result = client.post("/login", json={"user": "admin", "password": password})
            self.assertEqual(result.status_code, 200)
            result = self._auth(client, "/api/config")
            self.assertEqual(result.status_code, 202)
            self.assertEqual(result.headers["remote-role"], "admin")


class TestGuestLiveConfig(unittest.TestCase):
    def test_safe_mode_keeps_auth_but_never_activates_guest_cameras(self):
        config = """
        mqtt: {enabled: false}
        auth:
          enabled: true
          cookie_name: custom_session
          roles: {staff: [front]}
          guest_live_enabled: true
          guest_live_cameras: [front]
        proxy: {default_role: none}
        cameras:
          front:
            ffmpeg:
              inputs: [{path: "rtsp://example.invalid/live", roles: [detect]}]
            detect: {width: 640, height: 360}
        """
        self.assertTrue(
            FrigateConfig.parse_yaml(config).auth.allows_guest_live("front")
        )
        broken = config + "invalid_setting: true\n"
        with self.assertRaisesRegex(ValueError, "invalid_setting"):
            FrigateConfig.parse_yaml(broken)

        recovered = FrigateConfig.parse_yaml(broken, safe_load=True)
        self.assertTrue(recovered.safe_mode)
        self.assertEqual(recovered.cameras, {})
        self.assertTrue(recovered.auth.enabled)
        self.assertEqual(recovered.auth.cookie_name, "custom_session")
        self.assertEqual(recovered.auth.roles["staff"], ["front"])
        self.assertEqual(recovered.proxy.default_role, "none")
        self.assertFalse(recovered.auth.guest_live_enabled)
        self.assertEqual(recovered.auth.guest_live_cameras, [])

    def test_invalid_camera_id_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "non-existent cameras"):
            FrigateConfig(
                mqtt={"enabled": False},
                cameras={},
                auth={"guest_live_cameras": ["unknown"]},
            )

    def test_guest_mode_requires_native_authentication(self):
        with self.assertRaisesRegex(ValueError, "requires native authentication"):
            FrigateConfig(
                mqtt={"enabled": False},
                cameras={},
                auth={"enabled": False, "guest_live_enabled": True},
            )
