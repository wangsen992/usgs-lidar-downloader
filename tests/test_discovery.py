"""Live smoke tests for TNM API discovery."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))


def test_api_returns_structured_data():
    import urllib.parse
    import urllib.request

    minx, miny, maxx, maxy = -105.3, 39.9, -105.2, 40.0
    params = {
        "datasets": "Lidar Point Cloud (LPC)",
        "bbox": f"{minx},{miny},{maxx},{maxy}",
        "max": 5,
    }
    url = f"https://tnmaccess.nationalmap.gov/api/v1/products?{urllib.parse.urlencode(params)}"

    with urllib.request.urlopen(url, timeout=30) as resp:
        data = json.load(resp)

    assert "total" in data
    assert "items" in data
    assert isinstance(data["items"], list)

    if data["items"]:
        tile = data["items"][0]
        for field in ["title", "boundingBox", "sizeInBytes", "format"]:
            assert field in tile, f"Tile missing required field: {field}"
        assert tile["format"] == "LAZ"



def test_bbox_filtering():
    import urllib.parse
    import urllib.request

    minx, miny, maxx, maxy = -105.001, 39.751, -105.0, 39.752
    params = {
        "datasets": "Lidar Point Cloud (LPC)",
        "bbox": f"{minx},{miny},{maxx},{maxy}",
        "max": 100,
    }
    url = f"https://tnmaccess.nationalmap.gov/api/v1/products?{urllib.parse.urlencode(params)}"

    with urllib.request.urlopen(url, timeout=30) as resp:
        data = json.load(resp)

    assert data["total"] >= 0
    for tile in data.get("items", []):
        bb = tile.get("boundingBox", {})
        assert (
            bb.get("maxX", -999) >= minx
            and bb.get("minX", 999) <= maxx
            and bb.get("maxY", -999) >= miny
            and bb.get("minY", 999) <= maxy
        ), f"Tile {tile.get('title')} bbox does not intersect query bbox"


if __name__ == "__main__":
    test_api_returns_structured_data()
    test_bbox_filtering()
    print("All live discovery tests passed.")
