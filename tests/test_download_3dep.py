"""Offline smoke tests for 3DEP Elevation Index downloader helpers."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from usgs_lidar_downloader import download_3dep


def test_metadata_url_from_laz_url() -> None:
    laz_url = (
        "https://rockyweb.usgs.gov/vdelivery/Datasets/Staged/Elevation/LPC/Projects/"
        "IN_Indiana_Statewide_LiDAR_2017_B17/IN_Statewide_Opt2_B2_2017/LAZ/"
        "USGS_LPC_IN_Indiana_Statewide_LiDAR_2017_B17_in2018_29901880_12.laz"
    )
    assert download_3dep.metadata_url_from_laz_url(laz_url).endswith(
        "/metadata/USGS_LPC_IN_Indiana_Statewide_LiDAR_2017_B17_in2018_29901880_12.xml"
    )


def test_parse_fgdc_bbox() -> None:
    xml = b"""
    <metadata><idinfo><spdom><bounding>
      <westbc>-87.0</westbc><eastbc>-86.9</eastbc>
      <northbc>40.5</northbc><southbc>40.4</southbc>
    </bounding></spdom></idinfo></metadata>
    """
    assert download_3dep.parse_fgdc_bbox(xml) == (-87.0, 40.4, -86.9, 40.5)


def test_bboxes_intersect() -> None:
    assert download_3dep.bboxes_intersect((-87.0, 40.4, -86.9, 40.5), (-86.95, 40.45, -86.93, 40.47))
    assert not download_3dep.bboxes_intersect((-87.0, 40.4, -86.9, 40.5), (-86.8, 40.45, -86.7, 40.47))


def test_derive_output_path() -> None:
    tile = {
        "downloadLazURL": "https://example.com/project/LAZ/tile.laz",
        "workunit": "Example_Workunit",
    }
    path = download_3dep.derive_output_path(tile, "./downloads")
    assert str(path).endswith("downloads/Example_Workunit/tile.laz")


if __name__ == "__main__":
    test_metadata_url_from_laz_url()
    test_parse_fgdc_bbox()
    test_bboxes_intersect()
    test_derive_output_path()
    print("All 3DEP helper smoke tests passed.")
