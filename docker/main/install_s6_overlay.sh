#!/bin/bash

set -euxo pipefail

s6_version="3.2.1.0"

if [[ "${TARGETARCH}" == "amd64" ]]; then
    s6_arch="x86_64"
elif [[ "${TARGETARCH}" == "arm64" ]]; then
    s6_arch="aarch64"
fi

mkdir -p /rootfs/

archive=$(mktemp)
trap 'rm -f -- "$archive"' EXIT
for arch in noarch "$s6_arch"; do
    url="https://github.com/just-containers/s6-overlay/releases/download/v${s6_version}/s6-overlay-${arch}.tar.xz"
    for attempt in 1 2 3; do
        if wget --quiet --no-cache --timeout=30 --tries=1 -O "$archive" "$url" &&
            tar -tJf "$archive" >/dev/null; then
            tar -C /rootfs/ -Jxpf "$archive"
            break
        fi

        if [[ "$attempt" == 3 ]]; then
            printf 'Could not download a valid s6-overlay archive for %s\n' "$arch" >&2
            exit 1
        fi
        sleep "$attempt"
    done
done
