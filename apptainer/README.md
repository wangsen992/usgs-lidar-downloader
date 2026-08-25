# Apptainer packaging

This folder contains a minimal Apptainer packaging flow for the standalone lidar downloader.

## Files
- `usgs-lidar-download.def` — Apptainer definition file
- `build.sh` — builds the container image
- `run.sh` — runs the image and binds the repo root at `/workspace`

## Linux / HPC-first usage

```bash
cd apptainer
./build.sh
./run.sh --bbox -105.3 39.9 -105.2 40.0 --dry-run
./run.sh --bbox -105.3 39.9 -105.2 40.0 --download --outdir /workspace/downloads
```

Typical HPC pattern:

```bash
# build once
./build.sh

# then run against project or scratch storage
./run.sh --bbox -86.94 40.415 -86.905 40.435 --download --outdir /workspace/downloads
```

On Linux, the default image path is:

```text
apptainer/usgs-lidar-download.sif
```

## macOS / Lima development

On Darwin, the scripts automatically use:

- `APPTAINER_BIN="limactl shell apptainer apptainer"`
- image path `/tmp/usgs-lidar-download.sif`

This avoids Lima/macOS mounted-filesystem write issues when building SIF images.

## Overrides

You can always override the defaults:

```bash
IMAGE=/path/to/custom.sif ./build.sh
IMAGE=/path/to/custom.sif ./run.sh --bbox -105.3 39.9 -105.2 40.0 --dry-run
APPTAINER_BIN=/full/path/to/apptainer ./build.sh
```

## Notes
- The container executes `python3 -m usgs_lidar_downloader.cli` from the packaged source tree.
- The repo root is bind-mounted to `/workspace`, so downloads can be written to `/workspace/downloads`.
- On HPC, set `IMAGE` if you want the SIF somewhere other than the default path.
- The packaging is designed for normal Linux/HPC Apptainer first, with Darwin/Lima as a local-development fallback.
