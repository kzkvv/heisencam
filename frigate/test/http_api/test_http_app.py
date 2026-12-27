import copy
from unittest.mock import Mock, patch

import frigate.genai
from frigate.config import GenAIProviderEnum
from frigate.const import REDACTED_CREDENTIAL_SENTINEL
from frigate.genai import GenAIClient
from frigate.models import Event, Recordings, ReviewSegment
from frigate.stats.emitter import StatsEmitter
from frigate.test.http_api.base_http_test import AuthTestClient, BaseTestHttp


class TestHttpApp(BaseTestHttp):
    def setUp(self):
        super().setUp([Event, Recordings, ReviewSegment])
        self.app = super().create_app()

    ####################################################################################################################
    ###################################  GET /stats Endpoint   #########################################################
    ####################################################################################################################
    def test_stats_endpoint(self):
        stats = Mock(spec=StatsEmitter)
        stats.get_latest_stats.return_value = self.test_stats
        app = super().create_app(stats)

        with AuthTestClient(app) as client:
            response = client.get("/stats")
            response_json = response.json()
            assert response_json == self.test_stats

    def test_recordings_storage_requires_admin(self):
        stats = Mock(spec=StatsEmitter)
        stats.get_latest_stats.return_value = self.test_stats
        app = super().create_app(stats)
        app.storage_maintainer = Mock()
        app.storage_maintainer.calculate_camera_usages.return_value = {
            "front_door": {"usage": 2.0},
        }

        with AuthTestClient(app) as client:
            response = client.get(
                "/recordings/storage",
                headers={"remote-user": "viewer", "remote-role": "viewer"},
            )
            assert response.status_code == 403

            response = client.get("/recordings/storage")
            assert response.status_code == 200
            assert response.json()["front_door"]["usage_percent"] == 25.0

    def test_metrics_requires_admin(self):
        stats = Mock(spec=StatsEmitter)
        stats.get_latest_stats.return_value = self.test_stats
        app = super().create_app(stats)

        with AuthTestClient(app) as client:
            viewer = {"remote-user": "viewer", "remote-role": "viewer"}
            self.assertEqual(client.get("/metrics", headers=viewer).status_code, 403)
            self.assertEqual(client.get("/metrics").status_code, 200)

    def test_config_response_limits_cameras_to_role(self):
        from frigate.api.auth import get_allowed_cameras_for_filter

        back_yard = copy.deepcopy(self.minimal_config["cameras"]["front_door"])
        self.minimal_config["cameras"]["back_yard"] = back_yard
        self.minimal_config["go2rtc"] = {
            "streams": {"front_door": [], "back_yard": [], "standalone": []},
        }
        self.minimal_config["auth"] = {
            "roles": {"front_only": ["front_door"], "other": ["back_yard"]},
            "guest_live_cameras": ["front_door", "back_yard"],
        }
        self.minimal_config["camera_groups"] = {
            "mixed": {"cameras": ["front_door", "back_yard"]},
            "other": {"cameras": ["back_yard"]},
        }
        app = super().create_app()
        # resolve the allow-list from the configured roles
        del app.dependency_overrides[get_allowed_cameras_for_filter]

        with AuthTestClient(app) as client:
            config = client.get(
                "/config",
                headers={"remote-user": "limited", "remote-role": "front_only"},
            ).json()
            assert list(config["cameras"]) == ["front_door"]
            assert list(config["go2rtc"]["streams"]) == ["front_door"]
            assert list(config["camera_groups"]) == ["mixed"]
            assert config["camera_groups"]["mixed"]["cameras"] == ["front_door"]
            assert "other" not in config["auth"]["roles"]
            assert config["auth"]["guest_live_cameras"] == ["front_door"]
            assert "back_yard" not in str(config)

            for headers in ({"remote-user": "viewer", "remote-role": "viewer"}, {}):
                with self.subTest(role=headers.get("remote-role", "admin")):
                    config = client.get("/config", headers=headers).json()
                    assert config["auth"]["guest_live_cameras"] == [
                        "front_door",
                        "back_yard",
                    ]
                    assert set(config["cameras"]) == {"front_door", "back_yard"}
                    assert set(config["go2rtc"]["streams"]) == {
                        "front_door",
                        "back_yard",
                        "standalone",
                    }

    def test_profile_reports_full_camera_access(self):
        back_yard = copy.deepcopy(self.minimal_config["cameras"]["front_door"])
        self.minimal_config["cameras"]["back_yard"] = back_yard
        self.minimal_config["auth"] = {
            "roles": {
                "front_only": ["front_door"],
                "both": ["front_door", "back_yard"],
            }
        }
        app = super().create_app()

        with AuthTestClient(app) as client:
            for role, expected in (
                ("front_only", False),
                ("both", True),
                ("viewer", True),
                ("admin", True),
            ):
                with self.subTest(role=role):
                    profile = client.get(
                        "/profile",
                        headers={"remote-user": "user", "remote-role": role},
                    ).json()
                    assert profile["full_camera_access"] is expected

    def test_viewer_config_keeps_live_stream_names(self):
        self.minimal_config["go2rtc"] = {
            "streams": {"front_door": ["rtsp://camera.local/stream"]},
            "webrtc": {"candidates": ["recorder.local:8555"]},
        }
        app = super().create_app()

        with AuthTestClient(app) as client:
            viewer = {"remote-user": "viewer", "remote-role": "viewer"}
            response = client.get("/config", headers=viewer)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.json()["go2rtc"],
                {
                    "streams": {"front_door": []},
                    "webrtc": {"candidates": ["recorder.local:8555"]},
                },
            )

    def test_camera_name_collision_keeps_admin_default(self):
        self.minimal_config["cameras"]["faces"] = self.minimal_config["cameras"].pop(
            "front_door"
        )
        app = super().create_app(enforce_default_admin=True)
        viewer = {"remote-user": "viewer", "remote-role": "viewer"}

        with AuthTestClient(app) as client:
            assert client.get("/faces", headers=viewer).status_code == 403
            assert client.get("/faces").status_code == 200
            assert (
                client.post("/faces/train/person/classify", headers=viewer).status_code
                == 403
            )

            # Camera routes for the same name stay reachable by viewers
            response = client.get("/faces/recordings/summary", headers=viewer)
            assert response.status_code == 200

    def test_config_set_in_memory_replaces_objects_track_list(self):
        self.minimal_config["cameras"]["front_door"]["objects"] = {
            "track": ["person", "car"],
        }
        app = super().create_app()
        app.config_publisher = Mock()

        with AuthTestClient(app) as client:
            response = client.put(
                "/config/set",
                json={
                    "requires_restart": 0,
                    "skip_save": True,
                    "update_topic": "config/cameras/front_door/objects",
                    "config_data": {
                        "cameras": {
                            "front_door": {
                                "objects": {
                                    "track": ["person"],
                                }
                            }
                        }
                    },
                },
            )

            assert response.status_code == 200
            assert app.frigate_config.cameras["front_door"].objects.track == ["person"]

    ####################################################################################################################
    ###################################  Credential redaction sentinel  ################################################
    ####################################################################################################################
    def test_config_response_masks_nonstandard_camera_credentials(self):
        """Usernames outside [a-zA-Z0-9_-] and reordered query credentials."""
        secret = "hunter2"
        paths = [
            f"rtsp://a.b:{secret}@10.0.0.1/live",
            f"rtsp://a%40b:{secret}@10.0.0.1/live",
            f"rtsp://a+b:{secret}@10.0.0.1/live",
            f"rtsp://a$b:{secret}@10.0.0.1/live",
            f"http://10.0.0.1/snap?password={secret}&user=a",
        ]
        front_door = self.minimal_config["cameras"]["front_door"]
        front_door["ffmpeg"]["inputs"][0]["path"] = paths[0]
        for index, path in enumerate(paths[1:]):
            camera = copy.deepcopy(front_door)
            camera["ffmpeg"]["inputs"][0]["path"] = path
            self.minimal_config["cameras"][f"cam_{index}"] = camera
        self.minimal_config["go2rtc"] = {
            "streams": {"list": paths, "single": paths[0]},
        }
        app = super().create_app()

        with AuthTestClient(app) as client:
            for headers in (
                {"remote-user": "viewer", "remote-role": "viewer"},
                {},
            ):
                with self.subTest(role=headers.get("remote-role", "admin")):
                    response = client.get("/config", headers=headers)
                    assert response.status_code == 200
                    assert secret not in response.text

    def test_config_response_redacts_mqtt_password_with_sentinel(self):
        self.minimal_config["mqtt"]["user"] = "mqttuser"
        self.minimal_config["mqtt"]["password"] = "supersecret"
        app = super().create_app()

        with AuthTestClient(app) as client:
            response = client.get("/config")
            assert response.status_code == 200
            mqtt = response.json()["mqtt"]
            assert mqtt["password"] == REDACTED_CREDENTIAL_SENTINEL

    ####################################################################################################################
    ###################################  POST /genai/probe Endpoint   ##################################################
    ####################################################################################################################
    def test_genai_probe_requires_admin(self):
        app = super().create_app()

        with AuthTestClient(app) as client:
            response = client.post(
                "/genai/probe",
                json={"provider": "openai"},
                headers={"remote-user": "viewer", "remote-role": "viewer"},
            )
            assert response.status_code == 403

    def test_genai_probe_returns_models_from_transient_client(self):
        class FakeClient(GenAIClient):
            def list_models(self):
                return ["fake-model-a", "fake-model-b"]

        app = super().create_app()

        with (
            AuthTestClient(app) as client,
            patch.dict(
                frigate.genai.PROVIDERS,
                {GenAIProviderEnum.openai: FakeClient},
            ),
        ):
            response = client.post(
                "/genai/probe",
                json={
                    "provider": "openai",
                    "api_key": "sk-test",
                    "base_url": "https://example.invalid",
                },
            )
            assert response.status_code == 200
            assert response.json() == {
                "success": True,
                "models": ["fake-model-a", "fake-model-b"],
            }

    def test_genai_probe_resolves_sentinel_to_saved_api_key(self):
        # After a save the UI's api_key field holds the redaction sentinel;
        # the probe must substitute the saved key for the named entry instead
        # of sending the literal sentinel to the provider (GH discussion 23754).
        probed_keys: list[str | None] = []

        class CapturingClient(GenAIClient):
            def list_models(self):
                probed_keys.append(self.genai_config.api_key)
                return ["fake-model"]

        self.minimal_config["genai"] = {
            "llm": {
                "provider": "openai",
                "api_key": "sk-saved",
                "base_url": "https://example.invalid",
                "model": "fake-model",
            }
        }
        app = super().create_app()

        with (
            AuthTestClient(app) as client,
            patch.dict(
                frigate.genai.PROVIDERS,
                {GenAIProviderEnum.openai: CapturingClient},
            ),
        ):
            response = client.post(
                "/genai/probe",
                json={
                    "provider": "openai",
                    "name": "llm",
                    "api_key": REDACTED_CREDENTIAL_SENTINEL,
                    "base_url": "https://example.invalid",
                },
            )
            assert response.status_code == 200
            assert response.json()["success"] is True
            assert probed_keys == ["sk-saved"]

    def test_genai_probe_sentinel_without_saved_entry_sends_no_key(self):
        # If the sentinel arrives for an entry that has no saved config, the
        # probe must drop the key entirely rather than leak the sentinel.
        probed_keys: list[str | None] = []

        class CapturingClient(GenAIClient):
            def list_models(self):
                probed_keys.append(self.genai_config.api_key)
                return ["fake-model"]

        app = super().create_app()

        with (
            AuthTestClient(app) as client,
            patch.dict(
                frigate.genai.PROVIDERS,
                {GenAIProviderEnum.openai: CapturingClient},
            ),
        ):
            response = client.post(
                "/genai/probe",
                json={
                    "provider": "openai",
                    "name": "llm",
                    "api_key": REDACTED_CREDENTIAL_SENTINEL,
                },
            )
            assert response.status_code == 200
            assert probed_keys == [None]

    def test_genai_probe_empty_list_is_treated_as_failure(self):
        # The plugin's list_models() returns [] on connection failure rather
        # than raising. The endpoint should surface that as success=false so
        # the UI can show a meaningful error.
        class EmptyClient(GenAIClient):
            def list_models(self):
                return []

        app = super().create_app()

        with (
            AuthTestClient(app) as client,
            patch.dict(
                frigate.genai.PROVIDERS,
                {GenAIProviderEnum.openai: EmptyClient},
            ),
        ):
            response = client.post(
                "/genai/probe",
                json={"provider": "openai"},
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["success"] is False
            assert "message" in payload

    def test_genai_probe_handles_provider_failure(self):
        class FailingClient(GenAIClient):
            def list_models(self):
                raise RuntimeError("provider unreachable")

        app = super().create_app()

        with (
            AuthTestClient(app) as client,
            patch.dict(
                frigate.genai.PROVIDERS,
                {GenAIProviderEnum.openai: FailingClient},
            ),
        ):
            response = client.post(
                "/genai/probe",
                json={"provider": "openai"},
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["success"] is False
            assert "message" in payload
