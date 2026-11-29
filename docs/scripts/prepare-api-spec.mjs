import { copyFileSync, cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import yaml from "js-yaml";

const staticSource = new URL("../static/", import.meta.url);
const sourceSpec = new URL("frigate-api.yaml", staticSource);
const generated = new URL("../.generated/", import.meta.url);
const publicStatic = new URL("static/", generated);
const [latest] = JSON.parse(readFileSync(new URL("../versions.json", import.meta.url), "utf8"));
const stableSpec = new URL(
  `../versioned_docs/version-${latest}/integrations/api/frigate-api.yaml`,
  import.meta.url,
);
const spec = yaml.load(readFileSync(sourceSpec, "utf8"));

spec.servers = spec.servers?.filter(({ url }) => url !== "https://demo.frigate.video/api");

const excludedPaths = [
  "/plus/models",
  "/events/{event_id}/plus",
  "/events/{event_id}/false_positive",
  "/{camera_name}/plus/{frame_time}",
];
for (const endpoint of excludedPaths) {
  delete spec.paths[endpoint];
}

for (const path of ["/events", "/events/search"]) {
  const operation = spec.paths[path].get;
  operation.parameters = operation.parameters.filter(
    (parameter) => parameter.name !== "is_submitted",
  );
}

const schemas = spec.components.schemas;
delete schemas.EventUploadPlusResponse;
delete schemas.SubmitPlusBody;
const eventResponse = schemas.EventResponse;
const excludedFields = ["plus_id", "false_positive"];
for (const field of excludedFields) {
  delete eventResponse.properties[field];
}
eventResponse.required = eventResponse.required.filter((field) => !excludedFields.includes(field));

rmSync(publicStatic, { recursive: true, force: true });
mkdirSync(publicStatic, { recursive: true });
cpSync(staticSource, publicStatic, {
  recursive: true,
  filter: (source) => source !== fileURLToPath(sourceSpec),
});
writeFileSync(new URL("frigate-api.yaml", generated), yaml.dump(spec, { lineWidth: -1 }));
copyFileSync(stableSpec, new URL("frigate-api.yaml", publicStatic));
