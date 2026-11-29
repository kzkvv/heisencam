import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";

const [version] = JSON.parse(readFileSync(new URL("../versions.json", import.meta.url), "utf8"));
const releases = JSON.parse(readFileSync(new URL("../releases.json", import.meta.url), "utf8"));
const release = releases[version];
if (!release?.branch || !release.image) {
  throw new Error(`Missing release metadata for documentation version ${version}.`);
}

execFileSync("git", ["ls-remote", "--exit-code", "--heads", "origin", `refs/heads/${release.branch}`], {
  stdio: "inherit",
});
execFileSync("docker", ["buildx", "imagetools", "inspect", release.image, "--format", "{{.Name}}"], {
  stdio: "inherit",
});
