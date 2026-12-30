"""Integration checks for opt-in recording change candidates."""

from unittest.mock import patch

from fastapi.testclient import TestClient

from frigate.api.auth import get_current_user
from frigate.models import Recordings
from frigate.record.change_index import ChangeBuffer
from frigate.record.change_indexer import Recording, store_index
from frigate.test.http_api.base_http_test import AuthTestClient, BaseTestHttp
from frigate.test.test_change_index import sample_sequence

URL = "/front_door/search/change-candidates"
BODY = {"start_time": 1000, "end_time": 1010, "box": [0, 0, 1, 1]}


class TestChangeSearch(BaseTestHttp):
    def setUp(self):
        super().setUp([Recordings])
        self.minimal_config["auth"] = {
            "roles": {"restricted": ["other"], "front_only": ["front_door"]}
        }
        self.minimal_config["cameras"]["front_door"]["record"] = {
            "enabled": True,
            "change_index": True,
        }
        self.minimal_config["cameras"]["other"] = {
            "ffmpeg": {"inputs": [{"path": "other.mp4", "roles": ["detect"]}]},
            "detect": {"width": 432, "height": 324},
        }
        self.app = self.create_app(enforce_default_admin=True)
        self.app.dependency_overrides.pop(get_current_user, None)

    def test_camera_access(self):
        self.insert_mock_recording("private-fixture", 1000, 1010)
        buf = ChangeBuffer()
        for i, image in enumerate(sample_sequence()):
            buf.add(1000 + i / 4, image)
        store_index(
            self.db,
            Recording("private-fixture", "front_door", 1000, 1010),
            buf.encode(1000, 1010),
        )
        with TestClient(self.app) as client:
            response = client.post(URL, json=BODY)
            self.assertEqual(response.status_code, 401, response.text)
            denied = client.post(
                URL,
                json=BODY,
                headers={"remote-user": "operator", "remote-role": "restricted"},
            )
            self.assertEqual(denied.status_code, 403)
            allowed = client.post(
                URL,
                json=BODY,
                headers={"remote-user": "operator", "remote-role": "front_only"},
            )
            self.assertEqual(allowed.status_code, 200, allowed.text)
            result = allowed.json()
            self.assertEqual(result["indexed_segments"], 1)
            self.assertFalse(result["partial"])
            self.assertEqual(len(result["candidates"]), 1)
            self.assertNotIn("private-fixture", allowed.text)
            self.assertNotIn("payload", allowed.text)
            self.assertNotIn("path", allowed.text)
            self.assertEqual(
                set(result["candidates"][0]), {"before_at", "middle_at", "after_at"}
            )

    def test_disabled_and_bounds(self):
        with AuthTestClient(self.app) as client:
            self.assertEqual(
                client.post("/other/search/change-candidates", json=BODY).status_code,
                400,
            )
            for invalid in [
                {"box": [0.6, 0, 0.4, 1]},
                {"box": [0, 0, 1.1, 1]},
                {"box": [0, 0, 0.01, 1]},
                {"end_time": 1000},
                {"end_time": 90000},
                {"limit": 0},
                {"limit": 101},
                {"anchor_at": 1010},
                {"later": True},
            ]:
                with self.subTest(invalid=invalid):
                    self.assertEqual(
                        client.post(URL, json={**BODY, **invalid}).status_code, 422
                    )

    def test_busy_search_rejects_work_without_scanning(self):
        with (
            AuthTestClient(self.app) as client,
            patch("frigate.api.motion_search._change_search_slots") as slots,
            patch("frigate.api.motion_search.query_changes") as search,
        ):
            slots.acquire.return_value = False
            self.assertEqual(client.post(URL, json=BODY).status_code, 429)
            slots.acquire.assert_called_once_with(blocking=False)
            search.assert_not_called()
            slots.release.assert_not_called()

    def test_legacy_recordings_are_unknown(self):
        self.insert_mock_recording("old", 1000, 1010)
        with AuthTestClient(self.app) as client:
            result = client.post(URL, json=BODY).json()
            self.assertTrue(result["partial"])
            self.assertEqual(result["unindexed_segments"], 1)
            self.assertEqual(result["candidates"], [])
