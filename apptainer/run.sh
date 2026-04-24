#!/usr/bin/env bash
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/.." && pwd)
OS_NAME=$(uname -s)

DEFAULT_IMAGE="$HERE/usgs-lidar-download.sif"
if [[ "$OS_NAME" == "Darwin" ]]; then
  DEFAULT_IMAGE="/tmp/usgs-lidar-download.sif"
fi
IMAGE=${IMAGE:-$DEFAULT_IMAGE}

if [[ "$OS_NAME" == "Darwin" ]]; then
  APPTAINER_BIN=${APPTAINER_BIN:-"limactl shell apptainer apptainer"}
else
  APPTAINER_BIN=${APPTAINER_BIN:-$(command -v apptainer || true)}
fi

if [ -z "$APPTAINER_BIN" ]; then
  echo "apptainer not found; set APPTAINER_BIN if needed" >&2
  exit 1
fi

if [[ "$OS_NAME" == "Darwin" ]]; then
  if ! limactl shell apptainer sh -lc "test -f \"$IMAGE\""; then
    echo "Container image not found inside Lima VM: $IMAGE" >&2
    echo "Build it first with: ./build.sh" >&2
    exit 1
  fi
else
  if [ ! -f "$IMAGE" ]; then
    echo "Container image not found: $IMAGE" >&2
    echo "Build it first with: ./build.sh" >&2
    exit 1
  fi
fi

ARGS=$(printf ' %q' "$@")
eval "$APPTAINER_BIN run --bind \"$ROOT:/workspace\" \"$IMAGE\"$ARGS"
