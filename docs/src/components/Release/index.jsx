import React from "react";
import Link from "@docusaurus/Link";
import useDocusaurusContext from "@docusaurus/useDocusaurusContext";
import { useDocsVersion } from "@docusaurus/plugin-content-docs/client";
import CodeBlock from "@theme/CodeBlock";

export function useReleaseMetadata() {
  const { version } = useDocsVersion();
  const { siteConfig } = useDocusaurusContext();
  const release = siteConfig.customFields.releases[version];

  if (!release?.branch || !release.image) {
    throw new Error(`Missing release metadata for documentation version ${version}.`);
  }
  return release;
}

export function useReleaseTemplate() {
  const { branch, image } = useReleaseMetadata();
  return (template) =>
    template
      .replaceAll("{branch}", branch)
      .replaceAll("{encodedBranch}", encodeURIComponent(branch))
      .replaceAll("{image}", image);
}

export function ReleaseLink({ href, children }) {
  const resolve = useReleaseTemplate();
  return <Link href={resolve(href)}>{children}</Link>;
}

export function ReleaseCodeBlock({ language, metastring, children }) {
  const resolve = useReleaseTemplate();
  return (
    <CodeBlock language={language} metastring={metastring}>
      {resolve(children)}
    </CodeBlock>
  );
}

export function ReleaseImage() {
  const { image } = useReleaseMetadata();
  return <code>{image}</code>;
}
