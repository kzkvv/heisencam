# syntax=docker/dockerfile:1
ARG FRIGATE_BASE=ghcr.io/blakeblackshear/frigate:0.18.4@sha256:8fb6d291e58e6ace8bf597a88090b54a4227f01f52573f3c7aec421e3de9821b
FROM --platform=$BUILDPLATFORM node:24-bookworm-slim@sha256:873f586f3794f52281bd039bf02c048a0be08fde619338f9941bad1eb6b34530 AS web-build
ENV NODE_OPTIONS=--max-old-space-size=4096
WORKDIR /work
COPY web/package.json web/package-lock.json ./
COPY web/patches/ patches/
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN export VITE_GIT_COMMIT_HASH="$(find public/locales -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-12)" \
    && npm run build \
    && mv dist/BASE_PATH/monacoeditorwork/* dist/assets/ \
    && rm -rf dist/BASE_PATH

FROM --platform=$BUILDPLATFORM debian:12-slim AS go2rtc
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates wget \
    && rm -rf /var/lib/apt/lists/*
ARG TARGETARCH
COPY docker/main/install_go2rtc.sh /tmp/install_go2rtc.sh
RUN bash /tmp/install_go2rtc.sh

# The upstream runtime ships the unpatched iHD driver on amd64.
FROM debian:12 AS intel-media-driver
ARG DEBIAN_FRONTEND=noninteractive
RUN --mount=type=bind,source=docker/main/build_intel_media_driver.sh,target=/deps/build_intel_media_driver.sh \
    --mount=type=bind,source=docker/main/intel-hevc-status.patch,target=/deps/intel-hevc-status.patch \
    /deps/build_intel_media_driver.sh

FROM ${FRIGATE_BASE}
COPY --from=intel-media-driver /rootfs/ /
ARG HEISENCAM_REVISION=development
ARG HEISENCAM_CHANNEL=development
ENV HEISENCAM_REVISION=$HEISENCAM_REVISION HEISENCAM_CHANNEL=$HEISENCAM_CHANNEL
LABEL org.opencontainers.image.title="HeisenCam" \
      org.opencontainers.image.source="https://github.com/kzkvv/heisencam" \
      org.opencontainers.image.revision="${HEISENCAM_REVISION}" \
      org.opencontainers.image.licenses="MIT"
WORKDIR /opt/frigate
COPY LICENSE ./
COPY frigate/ frigate/
RUN --mount=type=bind,source=VERSION,target=/tmp/heisencam-version \
    printf 'VERSION = "%s-%.7s"\n' "$(cat /tmp/heisencam-version)" "$HEISENCAM_REVISION" > frigate/version.py
COPY tools/quality_replay.py tools/
COPY docker/main/rootfs/usr/local/nginx/conf/nginx.conf \
     docker/main/rootfs/usr/local/nginx/conf/proxy.conf \
     docker/main/rootfs/usr/local/nginx/conf/auth_location.conf \
     /usr/local/nginx/conf/
COPY --from=go2rtc /rootfs/usr/local/go2rtc/bin/go2rtc /usr/local/go2rtc/bin/go2rtc
COPY docker/main/rootfs/usr/local/go2rtc/create_config.py /usr/local/go2rtc/create_config.py
COPY docker/main/rootfs/etc/s6-overlay/s6-rc.d/frigate/run /etc/s6-overlay/s6-rc.d/frigate/run
COPY docker/main/rootfs/etc/s6-overlay/s6-rc.d/frigate/finish /etc/s6-overlay/s6-rc.d/frigate/finish
RUN rm -rf web && rm -f frigate/plus.py frigate/__pycache__/plus.*.pyc
ENV PYTHONPATH=/opt/frigate
COPY --from=web-build /work/dist/ web/
HEALTHCHECK --start-period=120s --start-interval=5s --interval=15s --timeout=5s --retries=3 \
    CMD test -f /dev/shm/.frigate-is-stopping || curl --fail --silent http://127.0.0.1:5001/ready
