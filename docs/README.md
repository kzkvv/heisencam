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

Set the full Git ref and Docker image for the release in `releases.json`. Use a tag ref such as `refs/tags/v2026.11.1` for a calendar release. The `current` entry applies to Next. The `{ref}` placeholder expands to the full Git ref, and `{branch}` expands to its short name. Use those placeholders with `ReleaseLink`, or use them with `{image}` in `ReleaseCodeBlock` examples. Use a placeholder like `{image-tensorrt}` for a hardware variant. The detector catalogue supports `{encodedBranch}` for Colab URLs. Before publishing, CI checks that the latest release's Git ref and image exist.

For a stable release, run `npm run snapshot` from `docs/` in a checkout of the tagged source. The command reads the root `VERSION` file and copies the guides, generated API reference, data and sidebar into a versioned snapshot. Commit the updated `releases.json` and `versions.json`, the new `versioned_docs/` directory and the new `versioned_sidebars/` file. Merge those files into `dev` after the release image is available so the Pages verification can resolve both the Git tag and the image.

## Test the browser demo with the documentation

Build the documentation, then run these commands from a Git checkout. Packaging records the source commit in the demo and docs.

```sh
npm --prefix web ci
HEISENCAM_DEMO_BASE=/demo/ npm --prefix web run build:demo
python3 tools/prepare_docs_pages.py docs/build --demo-preview
cd web
npx playwright install chrome
npx playwright test --config e2e/playwright.pages.config.ts
```

For the published artifact, run the packaging command without `--demo-preview`. It replaces the test application with redirects to the public demo.
