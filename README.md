<p align="center"><img src="web/images/branding/favicon.svg" width="76" height="76" alt="HeisenCam lens"></p>

# HeisenCam

> **I saw who knocked**

HeisenCam is a local network video recorder with the classic camera dashboard, single-click event playback, and the Review, History and Explore views. It is based on the [upstream 0.18.3 release](https://github.com/blakeblackshear/frigate/tree/v0.18.3).

Our name nods to Walter White's line in *Cornered*. Camera footage once helped our founder identify people leaving drug drops. We kept the camera's answer as our tagline. The graphite lens and its faceted blue reflection are original HeisenCam artwork. [Background on the scene at ACMI](https://www.acmi.net.au/stories-and-ideas/breaking-bad-i-am/)

## Run the Docker demo

```sh
git clone --depth 1 --branch dev https://github.com/kzkvv/heisencam.git
cd heisencam/examples/demo
docker compose up -d
```

Open [the local dashboard](http://127.0.0.1:8972). The demo replays six public traffic-camera samples from California and Calgary and stores its recordings and database in dedicated Docker volumes. AMD64 and ARM64 images are published to `ghcr.io/kzkvv/heisencam`. To pin an image, use `sha-<full commit SHA>` or the image digest.

## Versioning

HeisenCam uses calendar versions in the form `YYYY.M.N`. The month is unpadded, and the release counter starts at `1` each month. For example, `2026.11.1` and `2026.11.2` are the first two releases of November 2026. The release notes describe API changes and any migration steps.

1. Set the version in [VERSION](VERSION), merge the release changes into `dev`, and wait for **CI** and **HeisenCam candidate** to pass on that commit.
2. Push an annotated Git tag for that exact commit. For example, use `v2026.11.1` when `VERSION` is `2026.11.1`.
3. Publish a GitHub Release from that tag. **On release** publishes the Docker images and adds `heisencam-images-ready-2026.11.1.txt` when they are ready. A release marked as latest updates `ghcr.io/kzkvv/heisencam:stable`.
4. For a stable release, take a documentation snapshot from the tagged source and merge it after the images are ready. [Documentation release steps](docs/README.md#release-a-documentation-version)

For a prerelease, put the full version in `VERSION` with an `aN`, `bN`, or `rcN` suffix, such as `2026.11.1b1`. Build that commit on `dev`, then publish its matching Git tag `v2026.11.1b1` as a GitHub prerelease. Build a commit with `2026.11.1` in `VERSION` for the final release.

## What changes

- **Review footage** from a classic camera grid and play a tracked object's clip inline. Existing camera groups can be hidden per user.
- **Tune confirmation** using fresh detector evidence and an optional `detect.idle_scan_interval` per camera. Replay labelled recordings and compare confirmed tracks, scores and inference calls before choosing a setting.
- **Keep capture running** with `HEISENCAM_CONFIG_ONLY_CAMERA_CONTROLS=true`. The file sets camera, motion, recording and detection enablement.
- **Load on demand** with deferred views, gzip after ingress path substitution and a bounded worker pool for dashboard snapshots.

Existing local configurations use the same common keys, `FRIGATE_*` environment variables, MQTT topics and storage paths. See the [upgrade guide](docs/docs/frigate/updating.md) for removed hosted-model API routes and model migration. The default detector and hardware dependencies depend on the configuration and image.

[Browser demo](https://demo.heisen.cam/) · [Documentation](https://docs.heisen.cam/) · [Docker demo and camera credits](examples/demo/README.md) · [Build and benchmark instructions](docker/classic/README.md) · [Archive, backport and rollback](docs/heisencam-compatibility.md)

HeisenCam is an independent fork. [MIT license and copyright notice](LICENSE) · [Upstream trademark policy](TRADEMARK.md)
