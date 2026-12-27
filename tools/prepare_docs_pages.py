"""Add license notices and legacy redirects to the Docusaurus build."""

import argparse
import json
import shutil
from html import escape
from pathlib import Path

from build_public_site import package_demo, source_revision

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DOCS_URL = "https://docs.heisen.cam/"
DEMO_URL = "https://demo.heisen.cam/"
DEMO_ROUTES = ("", "birdseye/", "events/", "sources/")


def redirect(destination: str, label: str = "Continue to the documentation") -> str:
    """Keep query parameters and anchors when redirecting old links."""
    href = escape(destination, quote=True)
    return (
        '<!doctype html>\n<html lang="en">\n'
        '<meta charset="utf-8">\n'
        "<title>HeisenCam documentation</title>\n"
        f'<link rel="canonical" href="{href}">\n'
        f'<noscript><meta http-equiv="refresh" content="0;url={href}"></noscript>\n'
        f"<script>location.replace({json.dumps(destination)}"
        " + location.search + location.hash)</script>\n"
        f'<a href="{href}">{escape(label)}</a>\n'
    )


def prepare(build: Path, docs_url: str, *, demo_preview: bool = False) -> None:
    """Ship the license and redirect old URLs to their current destinations."""
    if not (build / "guides/heisencam-demo/index.html").is_file():
        raise SystemExit("Build the HeisenCam documentation first.")

    docs_url = docs_url.rstrip("/") + "/"
    pages = [
        page.relative_to(build)
        for page in build.rglob("*.html")
        if page.relative_to(build).parts[0] not in {"docs", "demo"}
    ]

    revision = source_revision()
    (build / "source-revision.json").write_text(
        json.dumps({"revision": revision}) + "\n", encoding="utf-8"
    )
    shutil.copyfile(ROOT / "LICENSE", build / "LICENSE.txt")

    for relative in pages:
        if relative == Path("404.html"):
            continue
        route = relative.as_posix().removesuffix("index.html")
        legacy_page = build / "docs" / relative
        legacy_page.parent.mkdir(parents=True, exist_ok=True)
        legacy_page.write_text(redirect(docs_url + route), encoding="utf-8")

    # The latest guide lives at the root until the next snapshot archives it.
    latest = json.loads((ROOT / "docs/versions.json").read_text())[0]
    upgrade = Path("frigate/updating/index.html")
    if not (build / upgrade).is_file():
        raise SystemExit("The release upgrade guide is missing.")
    permalink = build / latest / upgrade
    permalink.parent.mkdir(parents=True, exist_ok=True)
    permalink.write_text(redirect(docs_url + "frigate/updating/"), encoding="utf-8")

    demo = build / "demo"
    if demo.exists():
        shutil.rmtree(demo)
    if demo_preview:
        package_demo(demo, docs_url + "demo/", revision)
        return
    for route in DEMO_ROUTES:
        page = demo / route / "index.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(
            redirect(DEMO_URL + route, "Continue to the demo"), encoding="utf-8"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("--docs-url", default=DEFAULT_DOCS_URL)
    parser.add_argument(
        "--demo-preview",
        action="store_true",
        help="Bundle the demo for local browser verification",
    )
    args = parser.parse_args()
    prepare(
        args.build, args.docs_url or DEFAULT_DOCS_URL, demo_preview=args.demo_preview
    )
