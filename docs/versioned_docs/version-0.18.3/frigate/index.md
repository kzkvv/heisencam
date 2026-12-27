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
- [Configure your first camera](./camera_setup.md) and [choose a detector](../configuration/object_detectors.md) for your hardware.

## Measure changes

Use [quality replay](../guides/heisencam-demo.md#compare-detection-settings) to compare settings on the same labeled clips. The reference also covers [recording retention](../configuration/record.md), [MQTT](../integrations/mqtt.md) and the [HTTP API](./integrations/api/frigate-http-api/).
