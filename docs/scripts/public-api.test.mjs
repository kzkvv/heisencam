import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import yaml from "js-yaml";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const [latest] = JSON.parse(read("versions.json"));
const stable = read(`versioned_docs/version-${latest}/integrations/api/frigate-api.yaml`);
const next = read(".generated/frigate-api.yaml");

test("the local server and production build publish the latest release schema", () => {
  assert.equal(read(".generated/static/frigate-api.yaml"), stable);
  assert.equal(read("build/frigate-api.yaml"), stable);
});

for (const [version, schema] of [["stable", stable], ["Next", next]]) {
  test(`${version} API reference excludes Frigate+ submission data`, () => {
    const spec = yaml.load(schema);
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
