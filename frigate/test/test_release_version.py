import unittest
from unittest.mock import Mock, patch

from requests.exceptions import RequestException

from frigate.stats.util import get_latest_version


class TestReleaseVersion(unittest.TestCase):
    def setUp(self):
        self.config = Mock()
        self.config.telemetry.version_check = True
        self.ready_asset = {"name": "heisencam-images-ready.txt", "state": "uploaded"}

    @patch("frigate.stats.util.requests.get")
    def test_latest_ready_release_requires_uploaded_images(self, get):
        get.return_value = Mock(
            ok=True,
            **{
                "json.return_value": [
                    {"tag_name": "v2026.11.4"},
                    {
                        "tag_name": "v2026.11.3",
                        "assets": [{**self.ready_asset, "state": "starter"}],
                    },
                    {
                        "tag_name": "v2026.11.2b1",
                        "prerelease": True,
                        "assets": [self.ready_asset],
                    },
                    {"tag_name": "v2026.11.1", "assets": [self.ready_asset]},
                ]
            },
        )
        self.assertEqual(get_latest_version(self.config), "2026.11.1")

    @patch("frigate.stats.util.requests.get")
    def test_follows_pagination_to_previous_ready_release(self, get):
        next_url = "https://api.github.com/repos/kzkvv/heisencam/releases?page=2"
        get.side_effect = [
            Mock(
                ok=True,
                links={"next": {"url": next_url}},
                **{"json.return_value": [{"tag_name": "v2026.11.2"}]},
            ),
            Mock(
                ok=True,
                **{
                    "json.return_value": [
                        {"tag_name": "v2026.11.1", "assets": [self.ready_asset]}
                    ]
                },
            ),
        ]
        self.assertEqual(get_latest_version(self.config), "2026.11.1")
        get.assert_called_with(next_url, timeout=10)

    @patch("frigate.stats.util.requests.get")
    def test_no_ready_release_or_api_error_returns_unknown(self, get):
        get.return_value = Mock(
            ok=True, links={}, **{"json.return_value": [{"tag_name": "v2026.11.1"}]}
        )
        self.assertEqual(get_latest_version(self.config), "unknown")
        get.side_effect = RequestException
        self.assertEqual(get_latest_version(self.config), "unknown")

    @patch("frigate.stats.util.requests.get")
    def test_disabled_version_check_avoids_network(self, get):
        self.config.telemetry.version_check = False
        self.assertEqual(get_latest_version(self.config), "disabled")
        get.assert_not_called()
