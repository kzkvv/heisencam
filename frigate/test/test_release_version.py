import unittest
from unittest.mock import Mock, patch

from requests.exceptions import RequestException

from frigate.stats.util import get_latest_version

RELEASES_URL = "https://api.github.com/repos/kzkvv/heisencam/releases"


def release(version, marker_version=None, *, state="uploaded", prerelease=False):
    assets = []
    if marker_version:
        assets.append(
            {
                "name": f"heisencam-images-ready-{marker_version}.txt",
                "state": state,
            }
        )
    return {"tag_name": f"v{version}", "prerelease": prerelease, "assets": assets}


def response(data, *, status=200, next_url=None):
    result = Mock(
        ok=status < 400,
        status_code=status,
        links={"next": {"url": next_url}} if next_url else {},
    )
    result.json.return_value = data
    return result


class TestReleaseVersion(unittest.TestCase):
    def setUp(self):
        self.config = Mock()
        self.config.telemetry.version_check = True

    @patch("frigate.stats.util.requests.get")
    def test_prefers_github_latest_over_first_ready_release(self, get):
        first = release("2026.11.1", "2026.11.1")
        latest = release("2026.11.2", "2026.11.2")
        for item in (first, latest):
            item["assets"].append(
                {"name": "heisencam-images-ready.txt", "state": "uploaded"}
            )
        responses = {
            f"{RELEASES_URL}/latest": response(latest),
            f"{RELEASES_URL}?per_page=100": response([first, latest]),
        }
        get.side_effect = lambda url, **_: responses[url]
        self.assertEqual(get_latest_version(self.config), "2026.11.2")
        get.assert_called_once_with(f"{RELEASES_URL}/latest", timeout=10)

    @patch("frigate.stats.util.requests.get")
    def test_retagged_release_cannot_reuse_older_readiness_marker(self, get):
        retagged = release("2026.11.2", "2026.11.1")
        retagged["assets"].append(
            {"name": "heisencam-images-ready.txt", "state": "uploaded"}
        )
        responses = {
            f"{RELEASES_URL}/latest": response(retagged),
            f"{RELEASES_URL}?per_page=100": response(
                [retagged, release("2026.11.1", "2026.11.1")]
            ),
        }
        get.side_effect = lambda url, **_: responses[url]
        self.assertEqual(get_latest_version(self.config), "2026.11.1")

    @patch("frigate.stats.util.requests.get")
    def test_selects_highest_older_ready_version_across_pages(self, get):
        next_url = f"{RELEASES_URL}?per_page=100&page=2"
        get.side_effect = [
            response(release("2026.11.12")),
            response(
                [
                    release("2026.11.13", "2026.11.13"),
                    release("2026.11.11", "2026.11.11", state="starter"),
                    release("2026.11.11b1", "2026.11.11b1", prerelease=True),
                    release("2026.11.9", "2026.11.9"),
                ],
                next_url=next_url,
            ),
            response([release("2026.11.10", "2026.11.10")]),
        ]
        self.assertEqual(get_latest_version(self.config), "2026.11.10")
        get.assert_called_with(next_url, timeout=10)

    @patch("frigate.stats.util.requests.get")
    def test_detects_latest_that_finishes_publishing_during_lookup(self, get):
        get.side_effect = [
            response(release("2026.11.2")),
            response([release("2026.11.2", "2026.11.2")]),
        ]
        self.assertEqual(get_latest_version(self.config), "2026.11.2")

    @patch("frigate.stats.util.requests.get")
    def test_no_ready_release_returns_unknown(self, get):
        get.side_effect = [
            response({}, status=404),
            response([release("2026.11.1")]),
        ]
        self.assertEqual(get_latest_version(self.config), "unknown")
        self.assertEqual(get.call_count, 2)

    @patch("frigate.stats.util.requests.get")
    def test_api_error_returns_unknown_without_fallback(self, get):
        get.return_value = response({}, status=429)
        self.assertEqual(get_latest_version(self.config), "unknown")
        get.assert_called_once()
        get.side_effect = RequestException
        self.assertEqual(get_latest_version(self.config), "unknown")

    @patch("frigate.stats.util.requests.get")
    def test_disabled_version_check_avoids_network(self, get):
        self.config.telemetry.version_check = False
        self.assertEqual(get_latest_version(self.config), "disabled")
        get.assert_not_called()
