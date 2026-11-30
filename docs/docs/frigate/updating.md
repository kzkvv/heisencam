---
id: updating
title: Updating
---

import { ReleaseLink, ReleaseCodeBlock, ReleaseImage } from "@site/src/components/Release";

# Updating HeisenCam

Each verified build publishes images for AMD64 and ARM64. System → General displays the build channel and commit. The `/api/version` endpoint returns the version as plain text.

See the <ReleaseLink href="https://github.com/kzkvv/heisencam/tree/{ref}">source for this release</ReleaseLink> and the [upstream 0.18.3 release notes](https://github.com/blakeblackshear/frigate/releases/tag/v0.18.3).

## Before you begin

Record your current image digest, configuration file, model selection and volume locations. Back up the database using SQLite's backup operation, or stop the recorder before copying its database files. Test an upgrade against copies of both the configuration and the database before switching a recorder that holds important footage.

The archive build suppressed manual event deletion. On the current release, an administrator can delete events and their media even with capture controls locked. Assign review-only accounts to users who must preserve evidence and verify a separate backup before switching.

Before updating, replace any hosted model IDs in `model.path` or detector-specific `model_path` settings with local file paths.

## Updating with Docker

Run these commands from the example Compose directory to use <ReleaseImage />.

<ReleaseCodeBlock language="sh">
{[
  "export HEISENCAM_IMAGE={image}",
  "docker compose pull",
  "docker compose up -d",
  "docker compose ps",
].join("\n")}
</ReleaseCodeBlock>

Check the camera wall, open a recent recording and inspect detector activity in System. Substitute an image digest to pin the exact build. A custom deployment can use the digest reference directly in the service's `image` setting.

## Home Assistant

The [Frigate integration](../integrations/home-assistant.md) can connect to a HeisenCam server. Home Assistant's app store installs the upstream Frigate app and has its own update cycle. The Docker commands above update a separate HeisenCam server. The integration's release notes link points to upstream Frigate. Find calendar release notes on the [HeisenCam releases page](https://github.com/kzkvv/heisencam/releases).

## Rolling back

Stop the updated recorder, restore the matching configuration and database backup, select the previous image digest, and start the recorder with its original volume mappings. Keep recordings captured since the backup available until you have verified your archive. The <ReleaseLink href="https://github.com/kzkvv/heisencam/blob/{branch}/docs/heisencam-compatibility.md#migration-and-rollback">migration and rollback notes</ReleaseLink> describe the rehearsal on a 0.12.1 database copy.
