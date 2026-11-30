import { spawnSync } from "node:child_process";
import { copyFileSync, readFileSync } from "node:fs";

const release = readFileSync(new URL("../../VERSION", import.meta.url), "utf8").trim();
if (!/^\d{4}\.([1-9]|1[0-2])\.[1-9]\d*$/.test(release)) {
  throw new Error("Expected a stable calendar version in the root VERSION file.");
}

const releases = JSON.parse(readFileSync(new URL("../releases.json", import.meta.url), "utf8"));
if (!releases[release]?.ref || !releases[release]?.image) {
  throw new Error(`Set the Git ref and Docker image for ${release} in releases.json before taking its snapshot.`);
}

// Keep the release schema alongside the generated API pages in the snapshot.
copyFileSync(
  ".generated/frigate-api.yaml",
  "docs/integrations/api/frigate-api.yaml",
);

const snapshot = spawnSync(
  process.execPath,
  ["node_modules/@docusaurus/core/bin/docusaurus.mjs", "docs:version", release],
  {
    env: { ...process.env, HEISENCAM_DOCS_PREVIEW: "1" },
    stdio: "inherit",
  },
);

if (snapshot.error) {
  throw snapshot.error;
}
process.exitCode = snapshot.status ?? 1;
