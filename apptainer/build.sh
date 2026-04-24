#!/usr/bin/env bash
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/.." && pwd)
DEF_FILE=${DEF_FILE:-$HERE/usgs-lidar-download.def}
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

cd "$ROOT"
echo "[build] $IMAGE"
eval "$APPTAINER_BIN build --fakeroot -F \"$IMAGE\" \"$DEF_FILE\""
echo "[done] built image at $IMAGE"

if [[ "$OS_NAME" == "Darwin" ]]; then
  echo "[note] Darwin/Lima default image path is /tmp to avoid macOS-mounted filesystem write issues"
fi
