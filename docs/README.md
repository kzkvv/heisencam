# Documentation and public site

The [documentation](https://docs.heisen.cam/) uses Docusaurus. The [browser demo](https://demo.heisen.cam/) plays recorded street scenes and sample detections without an account.

## Build

Use Node.js 24 and npm. Run these commands from the repository root.

```sh
cd docs
npm ci
npm run build
```

The build checks internal links. GitHub Actions publishes the latest release at the root of `docs.heisen.cam` and older releases under `/<version>/`. The previous `/docs/` paths redirect to the corresponding documentation, and the old `/demo/` paths redirect to `demo.heisen.cam`.

## Preview

Run `npm run start` from `docs/` to open the release and the working copy at `/next/`. Set `HEISENCAM_DOCS_PREVIEW=1` to include the working copy in a static build. The `HEISENCAM_DOCS_URL` environment variable sets the origin and base path.

## Release a documentation version

Update the guides in `docs/docs/` and the API schema in `docs/static/frigate-api.yaml` for the upcoming release. Keep version-specific data and images beside the guide that uses them, and link to other guides by their Markdown file paths.

Set the Git branch and Docker image for the release in `releases.json`. The `current` entry applies to Next. Use `{branch}` with `ReleaseLink` and `{image}` or `{branch}` in `ReleaseCodeBlock` examples. The detector catalogue supports `{encodedBranch}` for Colab URLs. Before publishing, CI checks that the latest release's branch and image exist.

From `docs/`, run `npm run snapshot` when the release is ready. It reads `VERSION` from the root `Makefile`, generates the Docker Compose settings and API reference, and copies the documentation, data, API schema, and sidebar into versioned files. Commit the resulting `versions.json` and the new directories and sidebar under `versioned_docs/` and `versioned_sidebars/`.

## Test the browser demo with the documentation

Build the documentation, then run these commands from the repository root.

```sh
npm --prefix web ci
HEISENCAM_DEMO_BASE=/demo/ npm --prefix web run build:demo
python3 tools/prepare_docs_pages.py docs/build --demo-preview
cd web
npx playwright install chrome
npx playwright test --config e2e/playwright.pages.config.ts
```

For the published artifact, run the packaging command without `--demo-preview`. It replaces the test application with redirects to the public demo.
