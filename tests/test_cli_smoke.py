"""Offline smoke tests for local download helper logic."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from usgs_lidar_downloader import download


SAMPLE_TILE = {
    "title": "USGS Lidar Point Cloud CO_DENVER_2008 000016",
    "downloadLazURL": "https://rockyweb.usgs.gov/vdelivery/Datasets/Staged/Elevation/LPC/Projects/CO_DENVER_2008/USGS_LPC_CO_DENVER_2008_000016.laz",
    "sizeInBytes": 123456,
    "format": "LAZ",
    "boundingBox": {"minX": -105.1, "minY": 39.7, "maxX": -105.0, "maxY": 39.8},
}


def test_derive_output_path() -> None:
    path = download.derive_output_path(SAMPLE_TILE, "./downloads")
    assert str(path).endswith("downloads/CO_DENVER_2008/USGS_LPC_CO_DENVER_2008_000016.laz")



def test_filter_skip_missing() -> None:
    tiles = [SAMPLE_TILE, {"title": "missing", "downloadLazURL": None}]
    filtered = download.filter_tiles(tiles, skip_missing=True)
    assert len(filtered) == 1
    assert filtered[0]["title"] == SAMPLE_TILE["title"]



def test_download_tile_dry_run() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        ok = download.download_tile(SAMPLE_TILE, tmpdir, dry_run=True)
        assert ok is True
        assert not list(Path(tmpdir).rglob("*.laz"))


if __name__ == "__main__":
    test_derive_output_path()
    test_filter_skip_missing()
    test_download_tile_dry_run()
    print("All offline smoke tests passed.")
