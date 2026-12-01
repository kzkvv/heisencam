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

const eventResponse = spec.components.schemas.EventResponse;
const excludedFields = ["false_positive"];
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
