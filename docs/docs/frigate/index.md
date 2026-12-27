---
id: index
title: HeisenCam
slug: /
---

import DemoLink from "@site/src/components/DemoLink";

HeisenCam is a local network video recorder (NVR) for IP cameras focused on recognition quality, speed & performance, reliability and UI/UX.

HeisenCam is an independent fork of [Frigate](https://github.com/blakeblackshear/frigate).

## Get started

Open a camera from the classic dashboard, play a tracked object's recording in Events, or use History to find the minute you need.

- <DemoLink>Open the browser demo</DemoLink> to explore six public street cameras and play recorded detections.
- [Run the same six sources in Docker](../guides/heisencam-demo.md) to try the full recorder with local detection and recording.
- [Install HeisenCam](../guides/getting_started.md#installing-frigate), [add your first camera](../configuration/cameras.md#adding-a-camera-with-the-add-camera-wizard) and [check a recording](../guides/getting_started.md#step-7-complete-config).
- [Upgrade an existing recorder](./updating.md) and review the migration and rollback steps.

## Measure changes

Use [quality replay](../guides/heisencam-demo.md#compare-detection-settings) to compare settings on the same labeled clips. The reference also covers [recording retention](../configuration/record.md), [MQTT](../integrations/mqtt.md) and the [HTTP API](./integrations/api/frigate-http-api/).
