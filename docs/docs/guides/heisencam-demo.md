---
title: Try HeisenCam
description: Run six sample camera feeds, play their recordings and test detection settings.
---

import { ReleaseLink, ReleaseCodeBlock, ReleaseImage } from "@site/src/components/Release";

import DemoLink from "@site/src/components/DemoLink";

The <DemoLink>browser demo</DemoLink> plays recorded street scenes from California and Calgary. Select a camera for playback, open Birdseye for a six-camera overview, or select a detection in Events. It works without an account.

## Run the full recorder

Use Git and Docker Compose on the same host. Start in a new directory. This example uses six bundled recordings and requires no camera credentials.

**Image for this guide**

<ReleaseImage />

<ReleaseCodeBlock language="sh">
{[
  "git clone --depth 1 --branch {branch} \\",
  "  https://github.com/kzkvv/heisencam.git heisencam-{version} &&",
  "cd heisencam-{version}/examples/demo &&",
  "export HEISENCAM_IMAGE={image} &&",
  "docker compose config --images",
].join("\n")}
</ReleaseCodeBlock>

Continue only if the printed image matches <ReleaseImage />. In a new shell, set `HEISENCAM_IMAGE` again before running Compose.

```sh
docker compose up -d && docker compose ps
```

Open [http://127.0.0.1:8972](http://127.0.0.1:8972/) on the Docker host. This sample has no login. Keep the loopback binding. If the port is busy, run `HEISENCAM_PORT=8974 docker compose up -d` and open [port 8974](http://127.0.0.1:8974/).

Wait for six camera tiles. Check [recording status](http://127.0.0.1:8972/api/ready/cameras) on your chosen port. Look for `"recording":"online"` on each camera after the first valid segments arrive. The recorder can be ready before all six cameras have saved video. Open **Events** and play a completed event.

Detection runs on the CPU. Each camera keeps one day of continuous recordings. To change capture settings, edit `config.yml` and restart the service. Run `docker compose down` to stop the example and keep its Docker volumes.

## Connect your cameras

Use the [camera setup guide](../frigate/camera_setup.md) to assign your camera's streams to detection and recording. Set [retention](../configuration/record.md) to fit your storage. The sample binds its administrator port to loopback. Use the [authenticated interface](../configuration/authentication.md) when other machines need access.

## Compare detection settings

Keep a set of labeled clips with people or cars and a second set of false alerts. Run the same clips before and after changing the model or `detect.idle_scan_interval`. The replay reports confirmed objects, detector calls and per-frame scores. See the <ReleaseLink href="https://github.com/kzkvv/heisencam/blob/{branch}/docker/classic/README.md#measure-detection-quality-on-local-recordings">replay command and input format</ReleaseLink>.

Run the <ReleaseLink href="https://github.com/kzkvv/heisencam/tree/{branch}/examples/demo#public-detection-replay">public replay fixtures</ReleaseLink> to compare a small baseline for people and cars.

The <DemoLink sources>demo sources and credits</DemoLink> identify each camera, its publisher and how the recording was prepared.
