import React from "react";
import Link from "@docusaurus/Link";
import useDocusaurusContext from "@docusaurus/useDocusaurusContext";
import { useDocsVersion } from "@docusaurus/plugin-content-docs/client";
import CodeBlock from "@theme/CodeBlock";

export function useGitBranchTemplate() {
  const { version } = useDocsVersion();
  const { siteConfig } = useDocusaurusContext();
  const { draft, releasePrefix } = siteConfig.customFields.gitBranches;
  const branch = version === "current" ? draft : releasePrefix + version;

  return (template) =>
    template
      .replaceAll("{branch}", branch)
      .replaceAll("{encodedBranch}", encodeURIComponent(branch));
}

export function GitBranchLink({ href, children }) {
  const resolve = useGitBranchTemplate();
  return <Link href={resolve(href)}>{children}</Link>;
}

export function GitBranchCodeBlock({ language, children }) {
  const resolve = useGitBranchTemplate();
  return <CodeBlock language={language}>{resolve(children)}</CodeBlock>;
}
