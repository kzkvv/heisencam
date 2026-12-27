import type * as Preset from "@docusaurus/preset-classic";
import * as path from "node:path";
import type { Config, PluginConfig } from "@docusaurus/types";
import type * as OpenApiPlugin from "docusaurus-plugin-openapi-docs";
import releases from "./releases.json";
import versions from "./versions.json";

const docsAddress = process.env.HEISENCAM_DOCS_URL || "https://docs.heisen.cam/";
const docsUrl = new URL(docsAddress.endsWith("/") ? docsAddress : docsAddress + "/");
const demoUrl = "https://demo.heisen.cam/";
const includeDraftDocs =
  process.env.NODE_ENV !== "production" || process.env.HEISENCAM_DOCS_PREVIEW === "1";

const config: Config = {
  title: "HeisenCam",
  tagline: "NVR With Realtime Object Detection for IP Cameras",
  url: docsUrl.origin,
  baseUrl: docsUrl.pathname,
  customFields: { demoUrl, releases },
  staticDirectories: [".generated/static"],
  onBrokenLinks: "throw",
  onBrokenMarkdownLinks: "warn",
  favicon: "img/branding/favicon.ico",
  organizationName: "kzkvv",
  projectName: "heisencam",
  themes: [
    "@docusaurus/theme-mermaid",
    "docusaurus-theme-openapi-docs",
    [
      "@easyops-cn/docusaurus-search-local",
      { hashed: true, language: ["en"], indexBlog: false, docsRouteBasePath: "/" },
    ],
  ],
  markdown: {
    mermaid: true,
  },
  i18n: {
    defaultLocale: "en",
    locales: ["en"],
    localeConfigs: {
      en: {
        label: "English",
      },
    },
  },
  themeConfig: {
    docs: {
      sidebar: {
        hideable: true,
      },
    },
    prism: {
      magicComments: [
        {
          className: "theme-code-block-highlighted-line",
          line: "highlight-next-line",
          block: { start: "highlight-start", end: "highlight-end" },
        },
        {
          className: "code-block-error-line",
          line: "highlight-error-line",
        },
      ],
      additionalLanguages: ["bash", "json"],
    },
    languageTabs: [
      {
        highlight: "python",
        language: "python",
        logoClass: "python",
      },
      {
        highlight: "javascript",
        language: "nodejs",
        logoClass: "nodejs",
      },
      {
        highlight: "javascript",
        language: "javascript",
        logoClass: "javascript",
      },
      {
        highlight: "bash",
        language: "curl",
        logoClass: "curl",
      },
      {
        highlight: "rust",
        language: "rust",
        logoClass: "rust",
      },
    ],
    navbar: {
      title: "HeisenCam",
      logo: {
        alt: "HeisenCam",
        src: "img/branding/logo.svg",
        srcDark: "img/branding/logo-dark.svg",
      },
      items: [
        {
          type: "docsVersionDropdown",
          position: "left",
        },
        {
          to: "/",
          activeBasePath: "docs",
          label: "Docs",
          position: "left",
        },
        {
          href: demoUrl,
          label: "Demo",
          position: "right",
        },
        {
          href: "https://github.com/kzkvv/heisencam",
          label: "GitHub",
          position: "right",
        },
      ],
    },
    footer: {
      style: "dark",
      links: [
        {
          title: "Community",
          items: [
            {
              label: "GitHub",
              href: "https://github.com/kzkvv/heisencam",
            },
            {
              label: "Report an issue",
              href: "https://github.com/kzkvv/heisencam/issues/new/choose",
            },
            {
              label: "Contribute",
              href: "https://github.com/kzkvv/heisencam/blob/dev/CONTRIBUTING.md",
            },
          ],
        },
      ],
      copyright: "HeisenCam contributors.",
    },
  },
  plugins: [
    path.resolve(__dirname, "plugins", "raw-loader"),
    path.resolve(__dirname, "plugins", "yaml-loader"),
    [
      "docusaurus-plugin-openapi-docs",
      {
        id: "openapi",
        docsPluginId: "classic", // configured for preset-classic
        config: {
          frigateApi: {
            specPath: ".generated/frigate-api.yaml",
            outputDir: "docs/integrations/api",
            sidebarOptions: {
              groupPathsBy: "tag",
              categoryLinkSource: "tag",
              sidebarCollapsible: true,
              sidebarCollapsed: true,
            },
            showSchemas: true,
          } satisfies OpenApiPlugin.Options,
        },
      },
    ],
  ] as PluginConfig[],
  presets: [
    [
      "classic",
      {
        docs: {
          routeBasePath: "/",
          includeCurrentVersion: includeDraftDocs,
          versions: Object.fromEntries(
            versions.map((version, index) => [
              version,
              {
                label: `${version} · ${index === 0 ? "Latest release" : "Previous version"}`,
                banner: "none",
              },
            ]),
          ),
          sidebarPath: "./sidebars.ts",
          // Please change this to your repo.
          editUrl:
            "https://github.com/kzkvv/heisencam/edit/dev/docs/",
          sidebarCollapsible: false,
          docItemComponent: "@theme/ApiItem", // Derived from docusaurus-theme-openapi
        },

        theme: {
          customCss: "./src/css/custom.css",
        },
      } satisfies Preset.Options,
    ],
  ],
};

export default async function createConfig() {
  return config;
}
