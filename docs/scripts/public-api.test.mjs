import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { inflateSync } from "node:zlib";
import yaml from "js-yaml";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const [latest] = JSON.parse(read("versions.json"));
const stableReference = `versioned_docs/version-${latest}/integrations/api`;
const stable = read(`${stableReference}/frigate-api.yaml`);
const next = read(".generated/frigate-api.yaml");

test("the local server and production build publish the latest release schema", () => {
  assert.equal(read(".generated/static/frigate-api.yaml"), stable);
  assert.equal(read("build/frigate-api.yaml"), stable);
});

for (const [version, schema, reference] of [
  ["stable", stable, stableReference],
  ["Next", next, "docs/integrations/api"],
]) {
  const spec = yaml.load(schema);
  test(`${version} API Explorer omits the upstream demo and retains the local server`, () => {
    assert.deepEqual(spec.servers?.map(({ url }) => url), ["http://localhost:5001/api"]);
    const packed = read(`${reference}/events-events-get.api.mdx`).match(/^api: (\S+)$/m)?.[1];
    assert.ok(packed, "The generated Get events page must contain API Explorer data.");
    const operation = JSON.parse(inflateSync(Buffer.from(packed, "base64")));
    assert.deepEqual(operation.servers, spec.servers);
  });

  test(`${version} API reference excludes Frigate+ submission data`, () => {
    for (const path of [
      "/plus/models",
      "/events/{event_id}/plus",
      "/events/{event_id}/false_positive",
      "/{camera_name}/plus/{frame_time}",
    ]) {
      assert.ok(!Object.hasOwn(spec.paths, path), path);
    }
    for (const path of ["/events", "/events/search"]) {
      assert.ok(
        !spec.paths[path].get.parameters.some(({ name }) => name === "is_submitted"),
        path,
      );
    }
    const event = spec.components.schemas.EventResponse;
    for (const field of ["plus_id", "false_positive"]) {
      assert.ok(!Object.hasOwn(event.properties, field), field);
      assert.ok(!event.required.includes(field), field);
    }
  });
}
