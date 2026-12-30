#!/bin/bash

set -euxo pipefail

# Intel media driver is x86_64-only. Create empty rootfs on other arches so
# the downstream COPY --from has a valid source.
if [ "$(uname -m)" != "x86_64" ]; then
    mkdir -p /rootfs
    exit 0
fi

MEDIA_DRIVER_VERSION="intel-media-25.2.6"
MEDIA_DRIVER_SHA256="ba0f124c8e08e0675725f9631b7b1b1c371944b31b7a58a62d2c99338e7ce230"
GMMLIB_VERSION="intel-gmmlib-22.9.0"
GMMLIB_SHA256="6ae262b95540681ad5478c63affb880135f772c95410b092009a6f7dfc04a5ba"
LIBVA_VERSION="2.22.0"
LIBVA_SHA256="467c418c2640a178c6baad5be2e00d569842123763b80507721ab87eb7af8735"

apt-get -qq update
apt-get -qq install -y --no-install-recommends \
    ca-certificates cmake g++ libdrm-dev meson ninja-build patch pkg-config wget

fetch_source() {
    local repo="$1" tag="$2" sha="$3"
    local archive="/tmp/$repo.tar.gz"
    wget -qO "$archive" "https://github.com/intel/$repo/archive/refs/tags/$tag.tar.gz"
    echo "$sha  $archive" | sha256sum -c -
    mkdir "/tmp/$repo"
    tar -xf "$archive" -C "/tmp/$repo" --strip-components=1
}

fetch_source media-driver "$MEDIA_DRIVER_VERSION" "$MEDIA_DRIVER_SHA256"
patch --batch --forward --fuzz=0 -d /tmp/media-driver -p1 < /deps/intel-hevc-status.patch
fetch_source libva "$LIBVA_VERSION" "$LIBVA_SHA256"
fetch_source gmmlib "$GMMLIB_VERSION" "$GMMLIB_SHA256"

# Build against the VA 1.22 headers and the runtime's GMM version. Neither
# build dependency replaces shared libraries in the final image.
prefix=/opt/intel-media-deps
export PKG_CONFIG_PATH="$prefix/lib/pkgconfig"
meson setup /tmp/va-build /tmp/libva --prefix="$prefix" --libdir=lib \
    --buildtype=release -Dwith_x11=no -Dwith_wayland=no -Dwith_glx=no
meson install -C /tmp/va-build
cmake -G Ninja -S /tmp/gmmlib -B /tmp/gmm-build \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$prefix" -DCMAKE_INSTALL_LIBDIR=lib
cmake --build /tmp/gmm-build --target igfx_gmmumd_dll -j"$(nproc)"
cmake --install /tmp/gmm-build

cmake -G Ninja -S /tmp/media-driver -B /tmp/driver-build \
    -DCMAKE_BUILD_TYPE=Release \
    -DENABLE_KERNELS=ON \
    -DENABLE_NONFREE_KERNELS=ON \
    -DCMAKE_SKIP_RPATH=ON \
    -DCMAKE_C_FLAGS="-Wno-error" \
    -DCMAKE_CXX_FLAGS="-Wno-error"
cmake --build /tmp/driver-build --target iHD_drv_video -j"$(nproc)"

install -D -s -m 755 /tmp/driver-build/media_driver/iHD_drv_video.so \
    /rootfs/usr/lib/x86_64-linux-gnu/dri/iHD_drv_video.so
install -D -m 644 /tmp/media-driver/LICENSE.md /rootfs/usr/share/doc/intel-media-driver/LICENSE.md
