import React from "react";
import Link from "@docusaurus/Link";
import { useDocsVersion, useDocVersionSuggestions } from "@docusaurus/plugin-content-docs/client";

export default function DocVersionBadge() {
  const { label, version } = useDocsVersion();
  const { latestDocSuggestion, latestVersionSuggestion } = useDocVersionSuggestions();
  const archived = version !== "current" && version !== latestVersionSuggestion.name;

  return (
    <div className="margin-bottom--sm">
      <span className="badge badge--secondary">{label}</span>
      {archived && (
        <Link className="margin-left--sm" to={latestDocSuggestion?.path ?? latestVersionSuggestion.path}>
          Open the latest guide
        </Link>
      )}
    </div>
  );
}
