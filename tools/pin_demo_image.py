"""Pin the Compose example to VERSION while keeping HEISENCAM_IMAGE overridable."""

import argparse
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "examples/demo/compose.yml"


def pin_image(source: str, version: str) -> str:
    """Replace only the example image tag, rejecting ambiguous templates."""
    if not re.fullmatch(r"\d{4}\.([1-9]|1[0-2])\.[1-9]\d*((a|b|rc)(0|[1-9]\d*))?", version):
        raise ValueError(f"Invalid calendar version: {version!r}")
    prefix = "    image: ${HEISENCAM_IMAGE:-ghcr.io/kzkvv/heisencam:"
    updated, count = re.subn(
        rf"^{re.escape(prefix)}[\w.-]+\}}$",
        prefix + version + "}",
        source,
        flags=re.MULTILINE,
    )
    if count != 1:
        raise ValueError("Expected one HeisenCam image in examples/demo/compose.yml")
    return updated


def main() -> None:
    """Update the example or verify it against a known source from stdin."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare against stdin")
    args = parser.parse_args()
    version = (ROOT / "VERSION").read_text().strip()
    source = sys.stdin.read() if args.check else COMPOSE.read_text()
    expected = pin_image(source, version)
    if args.check:
        if expected != COMPOSE.read_text():
            raise SystemExit("The release example must match its source pinned to VERSION")
    else:
        COMPOSE.write_text(expected)


if __name__ == "__main__":
    main()
