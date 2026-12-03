<p align="center"><img src="web/images/branding/favicon.svg" width="76" height="76" alt="HeisenCam lens"></p>

# HeisenCam

> **I saw who knocked** 📹

> [!WARNING]
> This fork is in active development and is still unstable.

## Why HeisenCam?

HeisenCam is a local network video recorder (NVR) for IP cameras and an independent fork of Frigate. The goal is to make it easy to see what happened, find the footage, and tune detection for each camera. HeisenCam pairs a camera-first interface for everyday use with tools for engineers to measure detection quality and verify that footage is being recorded.

- **Camera interface.** Watch live feeds in a classic camera grid, play event clips in one click, and hide camera groups for your account. Inspect configuration, logs, and system health from the same interface.
- **Performance.** Load views as needed and limit concurrent snapshot generation to keep the dashboard responsive.
- **Detection accuracy and speed.** Tune how each camera confirms objects and scans low-motion scenes. Replay labeled clips to compare missed detections, confidence scores, and detector calls before changing a live setup.
- **Recording reliability.** Keep recording controls in configuration and check that each camera is producing recent, valid video segments. Monitor camera health independently of the recorder as a whole.
- **Updates and fixes.** Use an independent release cycle to ship bug fixes and relevant upstream backports promptly.

## Demo

[Open the browser demo](https://demo.heisen.cam/)

![HeisenCam demo dashboard showing six public traffic camera feeds](site/assets/demo-dashboard.png)

## Documentation

[Read the installation, configuration, and usage guides](https://docs.heisen.cam/)

Existing local configurations use the same common keys, `FRIGATE_*` environment variables, MQTT topics and storage paths. See the [upgrade guide](docs/docs/frigate/updating.md) for removed hosted-model API routes and model migration. The default detector and hardware dependencies depend on the configuration and image.

[Build and benchmark instructions](docker/classic/README.md) · [Archive, backport and rollback](docs/heisencam-compatibility.md)

## About the name

Our name nods to Walter White's line in *Cornered*. Camera footage once helped our founder identify people leaving drug drops. We kept the camera's answer as our tagline. The graphite lens and its faceted blue reflection are original HeisenCam artwork.

---

[MIT license and copyright notice](LICENSE)
