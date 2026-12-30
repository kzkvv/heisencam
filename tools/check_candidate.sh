#!/usr/bin/env bash
set -euo pipefail

image="${1:?Pass the image under test}"
revision="${2:?Pass its source revision}"
test "$(docker image inspect "$image" --format '{{ index .Config.Labels "org.opencontainers.image.revision" }}')" = "$revision"
docker run --rm --network none --entrypoint cat "$image" /opt/frigate/LICENSE | cmp - LICENSE
if [[ "$(docker image inspect "$image" --format '{{.Architecture}}')" == amd64 ]]; then
  # Resolve iHD and its VA 1.22 entry point in the final runtime without a GPU.
  docker run --rm --network none --entrypoint python3 "$image" \
    -c 'from ctypes import CDLL; CDLL("/usr/lib/x86_64-linux-gnu/dri/iHD_drv_video.so").__vaDriverInit_1_22'
fi
docker run --rm --network none --entrypoint python3 \
  -e EXPECTED_VERSION="$(cat VERSION)-${revision:0:7}" "$image" \
  -c 'import os; from frigate.version import VERSION; assert VERSION == os.environ["EXPECTED_VERSION"], VERSION'

export HEISENCAM_IMAGE="$image" HEISENCAM_PORT="${HEISENCAM_PORT:-8974}"
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-candidate-sample-$(date +%s)-$$}"
compose=(docker compose -f examples/demo/compose.yml)
existing_containers=$("${compose[@]}" ps --all --quiet)
existing_volumes=$(docker volume ls --quiet --filter "label=com.docker.compose.project=$COMPOSE_PROJECT_NAME")
if [[ -n "$existing_containers" || -n "$existing_volumes" ]]; then
  printf 'Choose an unused Compose project for the sample test: %s\n' "$COMPOSE_PROJECT_NAME" >&2
  exit 1
fi

docker run --rm --network none --entrypoint python3 "$image" -m unittest \
  frigate.test.test_detection_evidence frigate.test.test_debug_replay \
  frigate.test.test_video frigate.test.test_performance \
  frigate.test.test_review_fixes frigate.test.test_person_detection_latency \
  frigate.test.http_api.test_http_event frigate.test.http_api.test_http_event_metadata \
  frigate.test.test_media_auth frigate.test.http_api.test_http_media \
  frigate.test.http_api.test_http_latest_frame
docker run --rm --network none --entrypoint python3 "$image" -c \
  'from importlib.util import find_spec; assert find_spec("frigate.plus") is None'
docker run --rm --network none --entrypoint python3 -v "$PWD/tools:/opt/frigate/tools:ro" "$image" \
  -m unittest discover -s /opt/frigate/tools -p "test_*.py"
docker run --rm --network none --entrypoint python3 \
  -v "$PWD/generate_api_auth_spec.py:/opt/frigate/generate_api_auth_spec.py:ro" \
  -v "$PWD/docs/static:/opt/frigate/docs/static:ro" "$image" /opt/frigate/generate_api_auth_spec.py --check
# Use the bundled decoder that reproduces the baseline frame hashes.
docker run --rm --network none --entrypoint python3 -v "$PWD/examples/demo:/sample:ro" \
  "$image" -m tools.quality_replay --config /sample/config.yml \
  --manifest /sample/replay/manifest.json --root /sample --idle-scan 2 \
  --ffmpeg /usr/lib/ffmpeg/5.0/bin/ffmpeg \
  --baseline /sample/replay/baseline-cpu.json --output /tmp/replay.json

cleanup() {
  "${compose[@]}" logs --tail 60 || true
  "${compose[@]}" down -v
}
trap cleanup EXIT
started=$(date +%s)
"${compose[@]}" up -d --wait --wait-timeout 120
container=$("${compose[@]}" ps -q heisencam)
docker exec "$container" nginx -t
ffmpeg=$(docker exec "$container" python3 /usr/local/ffmpeg/get_ffmpeg_path.py)
python3 tools/check_demo_capture.py --base-url "http://127.0.0.1:$HEISENCAM_PORT" \
  --started "$started" --container "$container" --ffmpeg "$ffmpeg"
