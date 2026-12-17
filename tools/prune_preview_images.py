"""Prune test builds that carry only HeisenCam PR preview tags."""

import json
import os
import re
import subprocess
from collections import defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

IMMUTABLE_TAG = re.compile(r"pr-(\d+)-sha-([0-9a-f]{40})(-amd64|-arm64)?")
ROLLING_TAG = re.compile(r"[0-9]{4}\.[0-9]{2}\.[0-9]+-[a-z0-9_-]+-pr-(\d+)")
VERSIONS_ENDPOINT = "users/kzkvv/packages/container/heisencam/versions"


def tags(version: dict) -> list[str]:
    """Return the tags reported for this package version."""
    return version["metadata"]["container"]["tags"]


def preview_builds(versions: list[dict]) -> dict:
    """Group manifest and architecture versions by PR number and build SHA."""
    builds = defaultdict(lambda: defaultdict(list))
    for version in versions:
        for tag in tags(version):
            if match := IMMUTABLE_TAG.fullmatch(tag):
                pr, sha, architecture = match.groups()
                builds[pr][sha].append((tag, architecture, version))
    return builds


def expired_versions(builds: dict, pr: dict, now: datetime) -> Iterator[dict]:
    """Yield deletable versions, with the index before its platform images."""
    number = str(pr["number"])
    state = pr["state"]
    if state not in {"open", "closed"}:
        return
    closed = state == "closed"
    if closed and datetime.fromisoformat(pr["closed_at"]) > now - timedelta(days=7):
        return

    indexes = sorted(
        (version["created_at"], sha)
        for sha, artifacts in builds.items()
        for _, architecture, version in artifacts
        if architecture is None
    )
    retained = {sha for _, sha in indexes[-2:]} if not closed else set()
    for sha, artifacts in builds.items():
        if sha in retained:
            continue
        # Leave recent uploads alone so concurrent builds can finish publishing.
        if any(
            datetime.fromisoformat(version["updated_at"]) > now - timedelta(days=1)
            for _, _, version in artifacts
        ):
            continue
        if any(
            other != immutable
            and (
                not closed
                or not (alias := ROLLING_TAG.fullmatch(other))
                or alias[1] != number
            )
            for immutable, _, version in artifacts
            for other in tags(version)
        ):
            continue
        for _, _, version in sorted(artifacts, key=lambda item: item[1] is not None):
            yield version


def github_api(endpoint: str, *args: str):
    """Read or mutate the requested GitHub REST API endpoint."""
    result = subprocess.run(
        ["gh", "api", endpoint, *args],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    if result.stdout:
        return json.loads(result.stdout)


def main() -> None:
    """Apply retention to the explicitly tagged PR preview builds."""
    now = datetime.now(UTC)
    repo = os.environ["GITHUB_REPOSITORY"]
    if repo != "kzkvv/heisencam":
        raise ValueError(f"Unexpected repository {repo}")

    pages = github_api(f"{VERSIONS_ENDPOINT}?per_page=100", "--paginate", "--slurp")
    for number, builds in preview_builds([v for page in pages for v in page]).items():
        pr = github_api(f"repos/{repo}/pulls/{number}")
        for version in expired_versions(builds, pr, now):
            endpoint = f"{VERSIONS_ENDPOINT}/{version['id']}"
            current = github_api(endpoint)
            if (
                tags(current) != tags(version)
                or current["updated_at"] != version["updated_at"]
            ):
                break
            print(f"Deleting PR #{number} preview version {version['id']}", flush=True)
            github_api(endpoint, "--method", "DELETE")


if __name__ == "__main__":
    main()
