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

Before updating, copy any cached hosted models from `/config/model_cache/<model-id>` to a mounted model directory. In `model.path` or detector-specific `model_path`, set the path the container can read.

Copy the settings from the accompanying `<model-id>.json` into the global `model` section. Keep `width` and `height`. Map `inputShape`, `pixelFormat`, `inputDataType` and `type` to `input_tensor`, `input_pixel_format`, `input_dtype` and `model_type`, respectively. Keep the effective settings from the old recorder if the metadata omits a value. Use `nhwc` for RKNN. Copy `labelMap` and `attributes` into `labelmap` and `attributes_map`, retaining any existing per-label overrides. Check the detector and tracked labels on a sample recording before switching.

Remove calls to `/api/plus/models`, `/api/events/{event_id}/plus` and `/api/events/{event_id}/false_positive` from clients. Event responses omit the submission ID, and the previous `is_submitted` filter no longer limits results.

## Updating with Docker

For a standard installation, set the service image to <ReleaseImage /> in your existing Compose file. For an accelerator, choose the [matching hardware variant](./installation.md#docker). Keep your existing volume mappings.

If you use the [six-camera example](../guides/heisencam-demo.md), set the image in that directory first.

<ReleaseCodeBlock language="sh">
{[
  "export HEISENCAM_IMAGE={image}",
  "docker compose config --images",
].join("\n")}
</ReleaseCodeBlock>

For a custom installation, run `docker compose config --images` in your deployment directory. Check the resolved image and tag before you proceed.

```sh
docker compose pull && docker compose up -d && docker compose ps
```

Verify the version in **System → General**. Play a recent recording from each camera and check [recording health](../configuration/metrics.md#recorder-and-camera-health). Substitute an image digest to pin the exact build. A custom deployment can use the digest reference directly in the service's `image` setting.

## Home Assistant

The [Frigate integration](../integrations/home-assistant.md) can connect to a HeisenCam server. Home Assistant's app store installs the upstream Frigate app and has its own update cycle. The Docker commands above update a separate HeisenCam server. The integration's release notes link points to upstream Frigate. Find calendar release notes on the [HeisenCam releases page](https://github.com/kzkvv/heisencam/releases).

## Rolling back

Stop the updated recorder, restore the matching configuration and database backup, select the previous image digest, and start the recorder with its original volume mappings. Keep recordings captured since the backup available until you have verified your archive. The <ReleaseLink href="https://github.com/kzkvv/heisencam/blob/{branch}/docs/heisencam-compatibility.md#migration-and-rollback">migration and rollback notes</ReleaseLink> describe the rehearsal on a 0.12.1 database copy.
