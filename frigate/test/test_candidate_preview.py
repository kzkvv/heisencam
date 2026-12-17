"""Exercise rolling preview selection without contacting GitHub or GHCR."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from ruamel.yaml import YAML


@unittest.skipUnless(
    shutil.which("bash") and shutil.which("jq"), "Requires bash and jq"
)
class TestCandidatePreview(unittest.TestCase):
    def test_promotes_only_the_current_mergeable_pr_revision(self) -> None:
        root = Path(__file__).resolve().parents[2]
        workflow = YAML(typ="safe").load(
            (root / ".github/workflows/heisencam-candidate.yml").read_text()
        )
        script = next(
            step["run"]
            for step in workflow["jobs"]["manifest"]["steps"]
            if step.get("name") == "Update the rolling preview tag"
        )
        merge, head = "a" * 40, "b" * 40
        with tempfile.TemporaryDirectory() as workdir:
            fixture = Path(workdir)
            (fixture / "VERSION").write_text("2026.11.1\n")
            (fixture / "gh").write_text("#!/bin/sh\ncat pr.json\n")
            (fixture / "docker").write_text(
                "#!/bin/sh\ncase $3 in\n"
                "  inspect) echo sha256:preview;;\n"
                '  create) printf \'%s\\n\' "$4" "$5" > promotion;;\n'
                "esac\n"
            )
            for command in ("gh", "docker"):
                (fixture / command).chmod(0o700)
            env = {
                "PATH": f"{fixture}{os.pathsep}{os.environ['PATH']}",
                "IMAGE": "example.invalid/preview",
                "IMAGE_TAG": f"pr-23-sha-{merge}",
                "PR_NUMBER": "23",
                "PR_BRANCH": "feature/test",
                "PR_HEAD_SHA": head,
                "REVISION": merge,
                "GITHUB_REPOSITORY": "kzkvv/heisencam",
                "GITHUB_STEP_SUMMARY": str(fixture / "summary"),
            }
            for current_merge, current_head, mergeable, promote in (
                (merge, head, True, True),
                ("c" * 40, head, True, False),
                (merge, "d" * 40, True, False),
                (merge, head, False, False),
                (merge, head, None, False),
            ):
                with self.subTest(
                    merge=current_merge, head=current_head, mergeable=mergeable
                ):
                    published = fixture / "promotion"
                    published.unlink(missing_ok=True)
                    (fixture / "pr.json").write_text(
                        json.dumps(
                            {
                                "state": "open",
                                "base": {"ref": "dev"},
                                "merge_commit_sha": current_merge,
                                "mergeable": mergeable,
                                "head": {
                                    "sha": current_head,
                                    "ref": "feature/test",
                                    "repo": {"full_name": "kzkvv/heisencam"},
                                },
                            }
                        )
                    )
                    subprocess.run(
                        ["bash", "-eo", "pipefail", "-c", script],
                        cwd=fixture,
                        env=env,
                        check=True,
                        capture_output=True,
                    )
                    self.assertEqual(published.exists(), promote)
                    if promote:
                        self.assertEqual(
                            published.read_text().splitlines(),
                            [
                                "-t",
                                "example.invalid/preview:2026.11.1-feature-test-pr-23",
                            ],
                        )
