import React from "react";
import Link from "@docusaurus/Link";
import useDocusaurusContext from "@docusaurus/useDocusaurusContext";
import { useActiveDocContext, useDocsVersion } from "@docusaurus/plugin-content-docs/client";
import CodeBlock from "@theme/CodeBlock";
import { resolveHardwareImage } from "./image";

export function useReleaseMetadata() {
  const { version } = useDocsVersion();
  const { siteConfig } = useDocusaurusContext();
  const release = siteConfig.customFields.releases[version];

  if (!release?.ref || !release.image) {
    throw new Error(`Missing release metadata for documentation version ${version}.`);
  }
  return release;
}

export function useReleaseTemplate() {
  const { version } = useDocsVersion();
  const { ref, image } = useReleaseMetadata();
  const sourceName = ref.replace(/^refs\/(heads|tags)\//, "");
  return (template) =>
    template
      .replaceAll("{version}", version)
      .replaceAll("{ref}", ref)
      .replaceAll("{branch}", sourceName)
      .replaceAll("{encodedBranch}", encodeURIComponent(sourceName))
      .replaceAll("{image}", image)
      .replaceAll(/\{image-([a-z0-9-]+)\}/g, (_, variant) =>
        resolveHardwareImage(image, variant)
      );
}

export function ReleaseLink({ href, children }) {
  const resolve = useReleaseTemplate();
  return <Link href={resolve(href)}>{children}</Link>;
}

export function ApiReferenceLink({ children }) {
  const { activeVersion } = useActiveDocContext();
  const path = (activeVersion?.path ?? "").replace(/\/$/, "");
  return (
    <Link to={`${path}/integrations/api/frigate-http-api/`}>
      {children}
    </Link>
  );
}

export function ReleaseCodeBlock({ language, metastring, children }) {
  const resolve = useReleaseTemplate();
  return (
    <CodeBlock language={language} metastring={metastring}>
      {resolve(children)}
    </CodeBlock>
  );
}

export function ReleaseImage({ variant }) {
  const { image } = useReleaseMetadata();
  return <code>{variant ? resolveHardwareImage(image, variant) : image}</code>;
}
