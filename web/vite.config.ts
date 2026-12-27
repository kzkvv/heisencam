/// <reference types="vitest" />
import { readFileSync } from "node:fs";
import path, { resolve } from "path";
import { load } from "js-yaml";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react-swc";
import monacoEditorPlugin from "vite-plugin-monaco-editor";

const proxyHost = process.env.PROXY_HOST || "localhost:5000";

// Include only the public sample's label list in the browser demo.
function demoLabels() {
  const file = resolve(__dirname, "../examples/demo/config.yml");
  const config = load(readFileSync(file, "utf8")) as {
    objects?: { track?: unknown };
  };
  const labels = config?.objects?.track;
  if (
    !Array.isArray(labels) ||
    !labels.length ||
    !labels.every((label) => typeof label === "string" && label.length)
  ) {
    throw new Error("The demo needs a list of labels in objects.track");
  }
  return labels;
}

// https://vitejs.dev/config/
export default defineConfig(({ mode }) => ({
  base:
    mode === "demo"
      ? process.env.HEISENCAM_DEMO_BASE || "/heisencam/demo/"
      : "/",
  define: {
    "import.meta.vitest": "undefined",
    __DEMO_TRACKED_LABELS__: JSON.stringify(
      mode === "demo" ? demoLabels() : [],
    ),
  },
  server: {
    proxy: {
      "/api": {
        target: `http://${proxyHost}`,
        ws: true,
      },
      "/vod": {
        target: `http://${proxyHost}`,
      },
      "/clips": {
        target: `http://${proxyHost}`,
      },
      "/exports": {
        target: `http://${proxyHost}`,
      },
      "/ws": {
        target: `ws://${proxyHost}`,
        ws: true,
      },
      "/live": {
        target: `ws://${proxyHost}`,
        changeOrigin: true,
        ws: true,
      },
    },
  },
  esbuild: {
    keepNames: true,
  },
  build: {
    rollupOptions: {
      input: {
        main: resolve(__dirname, "index.html"),
        ...(mode === "demo" ? {} : { login: resolve(__dirname, "login.html") }),
      },
    },
  },
  plugins: [
    react(),
    monacoEditorPlugin.default({
      customWorkers: [{ label: "yaml", entry: "monaco-yaml/yaml.worker" }],
      languageWorkers: ["editorWorkerService"], // we don't use any of the default languages
    }),
  ],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  test: {
    environment: "jsdom",
    alias: {
      "testing-library": path.resolve(
        __dirname,
        "./__test__/testing-library.js",
      ),
    },
    setupFiles: ["./__test__/test-setup.ts"],
    includeSource: ["src/**/*.{js,jsx,ts,tsx}"],
    coverage: {
      reporter: ["text-summary", "text"],
    },
    mockReset: true,
    restoreMocks: true,
    globals: true,
  },
}));
