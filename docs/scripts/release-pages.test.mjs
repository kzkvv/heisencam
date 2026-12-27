import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const read = (file) => readFileSync(new URL(`../${file}`, import.meta.url), "utf8");
const [latest, ...archive] = JSON.parse(read("versions.json"));
const releases = JSON.parse(read("releases.json"));
const page = (route) => read(`build/${route}index.html`).replace(/<[^>]+>/g, "");

test("the published guide pins a matching release and image before startup", () => {
  const guide = page("guides/heisencam-demo/");
  assert.match(latest, /^\d{4}\.\d+\.\d+$/);
  assert.equal(releases[latest].ref, `refs/tags/v${latest}`);
  assert.equal(releases[latest].image, `ghcr.io/kzkvv/heisencam:${latest}`);
  assert.ok(guide.includes(`--branch v${latest}`));
  assert.ok(guide.includes(`export HEISENCAM_IMAGE=${releases[latest].image}`));
  const badge = guide.indexOf(`${latest} · Latest release`);
  assert.ok(badge >= 0 && badge < guide.indexOf("git clone"));
  assert.match(guide, /docker compose config --images.*docker compose up -d/s);
  const html = read("build/guides/heisencam-demo/index.html");
  assert.ok(html.includes('href="http://127.0.0.1:8972/api/ready/cameras"'));
  assert.match(guide, /docker compose down/);
  assert.doesNotMatch(guide, /:candidate|{image}/);
});

test("archived guides retain their own image and version", () => {
  assert.ok(archive.includes("0.18.3"));
  for (const version of archive) {
    const guide = page(`${version}/guides/heisencam-demo/`);
    assert.ok(guide.includes(`${version} · Previous version`));
    assert.ok(guide.includes("Open the latest guide"));
    assert.ok(guide.includes(`export HEISENCAM_IMAGE=${releases[version].image}`));
    assert.ok(!guide.includes(`export HEISENCAM_IMAGE=${releases[latest].image}`));
    if (version === "0.18.3") {
      const html = read(`build/${version}/guides/heisencam-demo/index.html`);
      assert.doesNotMatch(html, /\/api\/ready\/cameras/);
    }
  }
});

test("installation distinguishes HTTPS from the loopback sample", () => {
  for (const prefix of ["", "0.18.3/"]) {
    const installation = page(`${prefix}frigate/installation/`);
    const sample = page(`${prefix}guides/heisencam-demo/`);
    assert.ok(installation.includes("HTTPS is enabled by default"));
    assert.ok(installation.includes("Internal UI and API with no login"));
    assert.doesNotMatch(installation, /-p 5000:5000|access without TLS/);
    assert.ok(sample.includes("http://127.0.0.1:8972"));
    assert.ok(sample.includes("Keep the loopback binding"));
  }
});

test("the permanent upgrade address leads to rendered instructions", () => {
  const redirect = read(`build/${latest}/frigate/updating/index.html`);
  assert.match(redirect, /location\.replace\("[^"]+\/frigate\/updating\/"/);
  assert.match(redirect, /location\.search \+ location\.hash/);
  const guide = page("frigate/updating/");
  assert.ok(guide.includes(releases[latest].image));
  assert.match(guide, /docker compose config --images.*docker compose pull/s);
  assert.match(guide, /Rolling back/);
  assert.doesNotMatch(guide, /{image}|\.join\(|import \{ Release/);
});
