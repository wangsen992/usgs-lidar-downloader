# usgs-lidar-downloader

Clean standalone repo for discovering and downloading USGS 3DEP lidar point-cloud tiles (`.laz`) from The National Map.

This repo intentionally contains **only the download/discovery portion** of the larger prototype.
It does **not** include viewer, repair, or Potree conversion code.

## Features

- Query the USGS TNM Access API by bounding box
- Alternative 3DEP Elevation Index workflow via `usgs_lidar_downloader.download_3dep`
- Paginate through all matching lidar products/workunits
- Summarize results by project
- Optionally dry-run downloads
- Download LAZ tiles into per-project directories
- Optional quality-level filtering (`--ql`)
- Optional Apptainer packaging for portable execution

## Data source

Primary API used by `usgs_lidar_downloader.download`:
- TNM Access API: `https://tnmaccess.nationalmap.gov/api/v1/products`

Alternative API used by `usgs_lidar_downloader.download_3dep`:
- 3DEP Elevation Index layer 8: `https://index.nationalmap.gov/arcgis/rest/services/3DEPElevationIndex/MapServer/8/query`
- For each intersecting workunit, the script reads `{lpc_link}/0_file_download_links.txt`
- It then reads each tile's FGDC XML metadata bbox and keeps only LAZ/LAS files intersecting the requested lon/lat bbox

Dataset filter used by the TNM tool:
- `datasets=Lidar Point Cloud (LPC)`

## Quick start

### Native Python

From a source checkout, set `PYTHONPATH=src` or install the package first.

```bash
PYTHONPATH=src python3 -m usgs_lidar_downloader.download --bbox -105.3 39.9 -105.2 40.0
PYTHONPATH=src python3 -m usgs_lidar_downloader.download --bbox -105.3 39.9 -105.2 40.0 --dry-run
PYTHONPATH=src python3 -m usgs_lidar_downloader.download --bbox -105.3 39.9 -105.2 40.0 --outdir ./downloads --download
```

3DEP Elevation Index fallback with the same core interface:

```bash
PYTHONPATH=src python3 -m usgs_lidar_downloader.download_3dep --bbox -86.94 40.415 -86.905 40.435
PYTHONPATH=src python3 -m usgs_lidar_downloader.download_3dep --bbox -86.94 40.415 -86.905 40.435 --dry-run
PYTHONPATH=src python3 -m usgs_lidar_downloader.download_3dep --bbox -86.94 40.415 -86.905 40.435 --outdir ./downloads --download
```

### Installed CLI

```bash
pip install .
usgs-lidar-downloader --bbox -105.3 39.9 -105.2 40.0 --dry-run
usgs-lidar-downloader-3dep --bbox -86.94 40.415 -86.905 40.435 --dry-run
```

### Apptainer

```bash
cd apptainer
./build.sh
./run.sh --bbox -105.3 39.9 -105.2 40.0 --dry-run
./run.sh --bbox -105.3 39.9 -105.2 40.0 --download --outdir /workspace/downloads
```

The Apptainer runner binds the repo root into the container at `/workspace`.

### HPC quick start

On a Linux HPC system with Apptainer installed:

```bash
git clone https://github.com/wangsen992/usgs-lidar-downloader.git
cd usgs-lidar-downloader/apptainer
./build.sh
./run.sh --bbox -86.94 40.415 -86.905 40.435 --dry-run
./run.sh --bbox -86.94 40.415 -86.905 40.435 --download --outdir /workspace/downloads
```

If your cluster prefers batch jobs, run the same commands inside your scheduler submission script.

## Output layout

Downloaded files are written as:

```text
<outdir>/<project_name>/USGS_LPC_<project>_<tileid>.laz
```

Example:

```text
downloads/CO_DRCOG_2020_B20/USGS_LPC_CO_DRCOG_2020_B20_w0474n4416.laz
```

## Quality-level filtering caveat

`--ql` is a title-keyword heuristic, not a true per-tile QL lookup.
That means it works only when the returned title/workunit encodes the quality level.
For some projects, TNM normalizes names in a way that hides QL distinctions.

## Repo layout

```text
usgs-lidar-downloader/
├── .gitignore
├── LICENSE
├── README.md
├── pyproject.toml
├── apptainer/
│   ├── README.md
│   ├── usgs-lidar-download.def
│   ├── build.sh
│   └── run.sh
├── src/
│   └── usgs_lidar_downloader/
│       ├── __init__.py
│       ├── cli.py
│       ├── download.py
│       └── download_3dep.py
└── tests/
    ├── test_cli_smoke.py
    ├── test_download_3dep.py
    └── test_discovery.py
```

## Testing

This repo includes:
- `tests/test_cli_smoke.py` — local TNM helper checks, no network required
- `tests/test_download_3dep.py` — local 3DEP helper checks, no network required
- `tests/test_discovery.py` — live TNM API smoke test

Run:

```bash
python3 tests/test_cli_smoke.py
python3 tests/test_download_3dep.py
python3 tests/test_discovery.py
```

Or with pytest if installed:

```bash
pytest -q
```

## Notes

- No authentication is required for TNM API access.
- Large bounding boxes can return many tiles and consume significant disk space.
- On HPC systems, prefer writing outputs to project/scratch storage rather than small home quotas.
- LAZ decompression/visualization is intentionally out of scope for this repo.
