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

## Publish a CalVer release

Run **CalVer release** on `dev` in GitHub Actions to publish the next stable version. The workflow uses the UTC year and month, increments that month's highest stable tag, and starts at `1` in a new month. It pushes the annotated `v<version>` tag and `release/<version>` branch together on the same release commit. The release commit sets `VERSION` and pins the default image in `examples/demo/compose.yml`. Validation compares the example with the same file on the selected `dev` revision, allowing only the image tag to change.

To choose the version yourself, set `VERSION`, run `python3 tools/pin_demo_image.py` at the repository root, and commit both files before pushing the matching annotated tag. The same workflow verifies the tag, builds and tests the images, creates the GitHub Release, and publishes to GHCR. A tag with an `aN`, `bN`, or `rcN` suffix produces a prerelease. The stable update check uses the readiness asset uploaded after the images are available.

## Release a documentation version

Update the guides in `docs/docs/` and the API schema in `docs/static/frigate-api.yaml` for the upcoming release. Keep version-specific data and images beside the guide that uses them, and link to other guides by their Markdown file paths.

Set the full Git ref and Docker image for the release in `releases.json`. Use a tag ref such as `refs/tags/v2026.11.1` for a calendar release. The `current` entry applies to Next. The `{ref}` placeholder expands to the full Git ref, `{branch}` to its short name and `{version}` to the documentation version. Use those placeholders with `ReleaseLink`, or use them with `{image}` in `ReleaseCodeBlock` examples. Use a placeholder like `{image-tensorrt}` for a hardware variant. The detector catalogue supports `{encodedBranch}` for Colab URLs. Before publishing, CI checks that the latest release's Git ref and image exist.

From `docs/`, run `npm run snapshot` for a stable release. It reads the release number from the root `VERSION` file, generates the Docker Compose settings and API reference, and copies the documentation, data, API schema, and sidebar into versioned files. Commit the resulting `versions.json` and the new directories and sidebar under `versioned_docs/` and `versioned_sidebars/`.

When publishing a GitHub Release, use the rendered upgrade link at `https://docs.heisen.cam/<version>/frigate/updating/`. While a version is latest, Pages redirects that address to the root guide. When a later version takes its place, the original address serves the archived guide. Check the published URL before using it. The [2026.11.1 release text](release-notes/2026.11.1.md) includes the migration and local demo instructions.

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
