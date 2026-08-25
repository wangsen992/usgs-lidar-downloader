#!/usr/bin/env python3
"""
USGS Lidar Download — 3DEP Elevation Index client

Programmatic download of USGS 3DEP lidar point cloud (LAZ) tiles for a
specified WGS84 lon/lat bounding box using the 3DEP Elevation Index
ArcGIS REST service instead of the TNM Access /products endpoint.

Discovery flow:
  bbox -> 3DEP Elevation Index workunits -> lpc_link
       -> 0_file_download_links.txt -> per-tile FGDC XML bbox -> LAZ URLs
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

INDEX_QUERY_URL = "https://index.nationalmap.gov/arcgis/rest/services/3DEPElevationIndex/MapServer/8/query"
ARCGIS_PAGE_SIZE = 2000  # service maxRecordCount
DEFAULT_TIMEOUT = 60
DEFAULT_RETRIES = 3
DEFAULT_RETRY_DELAY = 1.0
MAX_RETRY_DELAY = 32.0
DEFAULT_METADATA_WORKERS = 16


BBox = tuple[float, float, float, float]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download USGS 3DEP lidar point cloud tiles via 3DEP Elevation Index.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--bbox",
        type=float,
        nargs=4,
        metavar=("MINX", "MINY", "MAXX", "MAXY"),
        required=True,
        help=(
            "Bounding box in lon/lat (WGS84): minX minY maxX maxY "
            "e.g. --bbox -105.3 39.9 -105.2 40.0"
        ),
    )
    parser.add_argument(
        "--outdir",
        default="./downloads",
        help="Output directory for LAZ files (default: ./downloads)",
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="Actually download files. Without this flag only a summary is printed.",
    )
    parser.add_argument(
        "--ql",
        choices=["QL 0", "QL 1", "QL 2", "QL 3", "QL 4", "Other"],
        help="Filter to workunits of a specific quality level.",
    )
    parser.add_argument(
        "--skip-missing",
        action="store_true",
        help="Skip LAZ URLs whose per-tile metadata XML/bbox cannot be read.",
    )
    parser.add_argument(
        "--max-per-page",
        type=int,
        default=ARCGIS_PAGE_SIZE,
        dest="max_per_page",
        help=f"Results per 3DEP index page (max {ARCGIS_PAGE_SIZE}, default {ARCGIS_PAGE_SIZE}).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.5,
        help="Seconds to wait between download requests (default 0.5).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be downloaded without writing files.",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=DEFAULT_RETRIES,
        dest="retries",
        help=f"Number of retries for failed HTTP requests (default {DEFAULT_RETRIES}).",
    )
    parser.add_argument(
        "--retry-delay",
        type=float,
        default=DEFAULT_RETRY_DELAY,
        dest="retry_delay",
        help=f"Initial delay between retries in seconds (default {DEFAULT_RETRY_DELAY}). Uses exponential backoff.",
    )
    parser.add_argument(
        "--api-timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        dest="api_timeout",
        help=f"Timeout for API/metadata requests in seconds (default {DEFAULT_TIMEOUT}).",
    )
    parser.add_argument(
        "--metadata-workers",
        type=int,
        default=DEFAULT_METADATA_WORKERS,
        dest="metadata_workers",
        help=f"Concurrent workers for per-LAZ XML bbox checks (default {DEFAULT_METADATA_WORKERS}).",
    )
    return parser.parse_args()


def http_get_bytes_with_retry(
    url: str,
    *,
    timeout: int = DEFAULT_TIMEOUT,
    retries: int = DEFAULT_RETRIES,
    retry_delay: float = DEFAULT_RETRY_DELAY,
) -> bytes:
    """Fetch bytes with retry/backoff."""
    current_delay = retry_delay
    last_exc: BaseException | None = None

    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "usgs-lidar-downloader/3dep"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(current_delay)
                current_delay = min(current_delay * 2, MAX_RETRY_DELAY)

    raise RuntimeError(f"HTTP request failed after {retries + 1} attempts: {url}: {last_exc}")


def http_get_json_with_retry(url: str, **kwargs: Any) -> dict[str, Any]:
    data = http_get_bytes_with_retry(url, **kwargs)
    return json.loads(data.decode("utf-8"))


def build_index_query_url(
    bbox: BBox,
    *,
    result_offset: int,
    result_count: int,
    ql: str | None = None,
) -> str:
    minx, miny, maxx, maxy = bbox
    where = "1=1" if not ql else f"ql='{ql.replace("'", "''")}'"
    params = {
        "f": "json",
        "where": where,
        "outFields": ",".join(
            [
                "OBJECTID",
                "workunit",
                "workunit_id",
                "project",
                "project_id",
                "ql",
                "lpc_link",
                "metadata_link",
                "lpc_pub_date",
                "lpc_category",
                "collect_start",
                "collect_end",
                "horiz_crs",
                "vert_crs",
            ]
        ),
        "returnGeometry": "false",
        "geometry": f"{minx},{miny},{maxx},{maxy}",
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "orderByFields": "OBJECTID",
        "resultOffset": result_offset,
        "resultRecordCount": result_count,
    }
    return f"{INDEX_QUERY_URL}?{urllib.parse.urlencode(params)}"


def fetch_workunits(
    bbox: BBox,
    *,
    ql: str | None,
    max_per_page: int,
    retries: int,
    retry_delay: float,
    timeout: int,
) -> list[dict[str, Any]]:
    """Fetch all 3DEP Lidar Point Cloud workunits intersecting bbox."""
    result_count = max(1, min(max_per_page, ARCGIS_PAGE_SIZE))
    offset = 0
    workunits: list[dict[str, Any]] = []
    seen: set[str] = set()

    while True:
        url = build_index_query_url(bbox, result_offset=offset, result_count=result_count, ql=ql)
        data = http_get_json_with_retry(url, timeout=timeout, retries=retries, retry_delay=retry_delay)
        if "error" in data:
            raise RuntimeError(f"3DEP Elevation Index error: {data['error']}")

        features = data.get("features", [])
        for feature in features:
            attrs = feature.get("attributes") or {}
            key = str(attrs.get("lpc_link") or attrs.get("OBJECTID") or attrs)
            if key not in seen:
                seen.add(key)
                workunits.append(attrs)

        fetched = len(features)
        print(f"  workunit page offset {offset}: got {fetched}", file=sys.stderr)
        if fetched < result_count or not data.get("exceededTransferLimit"):
            break
        offset += fetched

    return workunits


def normalize_lpc_link(link: str) -> str:
    return link.rstrip("/")


def download_links_url(lpc_link: str) -> str:
    return f"{normalize_lpc_link(lpc_link)}/0_file_download_links.txt"


def fetch_laz_urls_for_workunit(
    workunit: dict[str, Any],
    *,
    retries: int,
    retry_delay: float,
    timeout: int,
) -> list[str]:
    link = workunit.get("lpc_link")
    if not link:
        return []
    url = download_links_url(str(link))
    text = http_get_bytes_with_retry(url, timeout=timeout, retries=retries, retry_delay=retry_delay).decode(
        "utf-8", errors="replace"
    )
    return [line.strip() for line in text.splitlines() if line.strip().lower().endswith((".laz", ".las"))]


def metadata_url_from_laz_url(laz_url: str) -> str:
    if "/LAZ/" in laz_url:
        return laz_url.replace("/LAZ/", "/metadata/").rsplit(".", 1)[0] + ".xml"
    if "/LAS/" in laz_url:
        return laz_url.replace("/LAS/", "/metadata/").rsplit(".", 1)[0] + ".xml"
    return laz_url.rsplit("/", 1)[0].rstrip("/") + "/metadata/" + Path(urllib.parse.urlparse(laz_url).path).stem + ".xml"


def parse_fgdc_bbox(xml_bytes: bytes) -> BBox:
    root = ET.fromstring(xml_bytes)
    bounding = root.find(".//spdom/bounding")
    if bounding is None:
        raise ValueError("metadata XML has no spdom/bounding element")

    def read_float(tag: str) -> float:
        node = bounding.find(tag)
        if node is None or node.text is None:
            raise ValueError(f"metadata XML missing {tag}")
        return float(node.text.strip())

    west = read_float("westbc")
    east = read_float("eastbc")
    north = read_float("northbc")
    south = read_float("southbc")
    return west, south, east, north


def bboxes_intersect(a: BBox, b: BBox) -> bool:
    aminx, aminy, amaxx, amaxy = a
    bminx, bminy, bmaxx, bmaxy = b
    return amaxx >= bminx and aminx <= bmaxx and amaxy >= bminy and aminy <= bmaxy


def tile_from_laz_url(
    laz_url: str,
    workunit: dict[str, Any],
    bbox: BBox | None = None,
    metadata_url: str | None = None,
) -> dict[str, Any]:
    filename = Path(urllib.parse.urlparse(laz_url).path).name
    title = f"USGS Lidar Point Cloud {Path(filename).stem}"
    tile = {
        "title": title,
        "downloadLazURL": laz_url,
        "downloadURL": laz_url,
        "format": Path(filename).suffix.lstrip(".").upper(),
        "sizeInBytes": 0,
        "workunit": workunit.get("workunit"),
        "project": workunit.get("project"),
        "ql": workunit.get("ql"),
        "lpc_category": workunit.get("lpc_category"),
        "publicationDate": workunit.get("lpc_pub_date"),
        "metadataURL": metadata_url or metadata_url_from_laz_url(laz_url),
        "source_lpc_link": workunit.get("lpc_link"),
    }
    if bbox is not None:
        minx, miny, maxx, maxy = bbox
        tile["boundingBox"] = {"minX": minx, "minY": miny, "maxX": maxx, "maxY": maxy}
    return tile


def enrich_and_filter_tile(
    laz_url: str,
    workunit: dict[str, Any],
    query_bbox: BBox,
    *,
    skip_missing: bool,
    retries: int,
    retry_delay: float,
    timeout: int,
) -> dict[str, Any] | None:
    """Fetch per-tile XML bbox and keep only tiles intersecting query bbox."""
    xml_url = metadata_url_from_laz_url(laz_url)
    try:
        xml_bytes = http_get_bytes_with_retry(xml_url, timeout=timeout, retries=retries, retry_delay=retry_delay)
        tile_bbox = parse_fgdc_bbox(xml_bytes)
    except Exception as exc:
        if skip_missing:
            print(f"[SKIP] metadata/bbox unavailable for {laz_url}: {exc}", file=sys.stderr)
            return None
        print(f"[WARN] metadata/bbox unavailable; keeping candidate: {laz_url}: {exc}", file=sys.stderr)
        return tile_from_laz_url(laz_url, workunit, bbox=None, metadata_url=xml_url)

    if not bboxes_intersect(tile_bbox, query_bbox):
        return None
    return tile_from_laz_url(laz_url, workunit, bbox=tile_bbox, metadata_url=xml_url)


def collect_tiles(
    workunits: list[dict[str, Any]],
    query_bbox: BBox,
    *,
    skip_missing: bool,
    metadata_workers: int,
    retries: int,
    retry_delay: float,
    timeout: int,
) -> list[dict[str, Any]]:
    """Expand workunits into exact per-LAZ tiles intersecting query_bbox."""
    candidates: list[tuple[str, dict[str, Any]]] = []
    seen_urls: set[str] = set()

    for wu in workunits:
        name = wu.get("workunit") or wu.get("project") or wu.get("lpc_link") or "unknown"
        try:
            urls = fetch_laz_urls_for_workunit(wu, retries=retries, retry_delay=retry_delay, timeout=timeout)
        except Exception as exc:
            print(f"[WARN] failed to fetch LAZ URL manifest for {name}: {exc}", file=sys.stderr)
            continue
        print(f"  {name}: {len(urls)} LAZ/LAS URL(s)", file=sys.stderr)
        for url in urls:
            if url not in seen_urls:
                seen_urls.add(url)
                candidates.append((url, wu))

    if not candidates:
        return []

    print(f"Checking per-tile metadata bboxes for {len(candidates)} candidate file(s) ...", file=sys.stderr)
    tiles: list[dict[str, Any]] = []
    workers = max(1, metadata_workers)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        future_to_url = {
            executor.submit(
                enrich_and_filter_tile,
                url,
                wu,
                query_bbox,
                skip_missing=skip_missing,
                retries=retries,
                retry_delay=retry_delay,
                timeout=timeout,
            ): url
            for url, wu in candidates
        }
        done = 0
        for future in concurrent.futures.as_completed(future_to_url):
            done += 1
            if done % 100 == 0 or done == len(future_to_url):
                print(f"  metadata checked: {done}/{len(future_to_url)}", file=sys.stderr)
            tile = future.result()
            if tile is not None:
                tiles.append(tile)

    tiles.sort(key=lambda t: t.get("downloadLazURL") or "")
    return tiles


def tiles_by_project(tiles: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for tile in tiles:
        project = str(tile.get("workunit") or tile.get("project") or "Unknown")
        groups.setdefault(project, []).append(tile)
    return groups


def human_size(n: int | float) -> str:
    if not n:
        return "unknown"
    for unit in ["B", "KB", "MB", "GB"]:
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def print_summary(tiles: list[dict[str, Any]], minx: float, miny: float, maxx: float, maxy: float) -> None:
    total_bytes = sum(t.get("sizeInBytes", 0) or 0 for t in tiles)
    projects = tiles_by_project(tiles)

    print(f"\nBounding box: {minx},{miny},{maxx},{maxy}")
    print(f"Total tiles : {len(tiles)}")
    print(f"Total size  : {human_size(total_bytes)}")
    print(f"Projects    : {len(projects)}")
    print()

    for project, project_tiles in sorted(projects.items()):
        proj_bytes = sum(t.get("sizeInBytes", 0) or 0 for t in project_tiles)
        ql = project_tiles[0].get("ql") or "?"
        category = project_tiles[0].get("lpc_category") or "?"
        print(f"  [{ql}; {category}] {project}  —  {len(project_tiles)} tiles ({human_size(proj_bytes)})")

    missing_bbox = [t for t in tiles if not t.get("boundingBox")]
    if missing_bbox:
        print(f"\n  Tiles kept without per-tile bbox metadata: {len(missing_bbox)}")


def derive_output_path(tile: dict[str, Any], outdir: str | os.PathLike[str]) -> Path:
    url = tile.get("downloadLazURL") or tile.get("downloadURL") or ""
    filename = Path(urllib.parse.urlparse(url).path).name or f"{tile.get('title', 'unknown')}.laz"
    project = str(tile.get("workunit") or tile.get("project") or "Unknown").strip() or "Unknown"
    safe_project = project.replace("/", "_")
    return Path(outdir) / safe_project / filename


def download_tile(
    tile: dict[str, Any],
    outdir: str | os.PathLike[str],
    delay: float = 0.5,
    dry_run: bool = False,
    retries: int = DEFAULT_RETRIES,
    retry_delay: float = DEFAULT_RETRY_DELAY,
    timeout: int = DEFAULT_TIMEOUT,
) -> bool:
    """Download (or log) a single LAZ tile with retry logic."""
    url = tile.get("downloadLazURL") or tile.get("downloadURL")
    title = tile.get("title", "unknown")

    if not url:
        print(f"[SKIP] No URL for: {title}", file=sys.stderr)
        return False

    filepath = derive_output_path(tile, outdir)
    filepath.parent.mkdir(parents=True, exist_ok=True)

    if dry_run:
        print(f"[DRY RUN] {url}\n  → {filepath}")
        return True

    if filepath.exists():
        print(f"[EXISTS] {filepath}  — skipping")
        return True

    current_delay = retry_delay
    last_exc: BaseException | None = None
    for attempt in range(retries + 1):
        try:
            if attempt > 0:
                print(f"[RETRY {attempt}/{retries}] Retrying download: {title}", file=sys.stderr)
                time.sleep(current_delay)
                current_delay = min(current_delay * 2, MAX_RETRY_DELAY)

            print(f"[DOWNLOAD] {url}\n  → {filepath}")
            req = urllib.request.Request(str(url), headers={"User-Agent": "usgs-lidar-downloader/3dep"})
            with urllib.request.urlopen(req, timeout=timeout) as resp, filepath.open("wb") as out:
                while True:
                    chunk = resp.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
            time.sleep(delay)
            return True
        except Exception as exc:
            last_exc = exc
            if filepath.exists():
                filepath.unlink()

    print(f"[ERROR] Download failed for {title} after {retries + 1} attempts: {last_exc}", file=sys.stderr)
    return False


def main() -> None:
    args = parse_args()
    minx, miny, maxx, maxy = args.bbox
    query_bbox: BBox = (minx, miny, maxx, maxy)

    print(
        f"Querying 3DEP Elevation Index for lidar workunits in bbox {minx},{miny},{maxx},{maxy} ...",
        file=sys.stderr,
    )
    if args.retries > 0:
        print(
            f"  (with {args.retries} retries, {args.retry_delay}s initial delay, {args.api_timeout}s timeout)",
            file=sys.stderr,
        )

    try:
        workunits = fetch_workunits(
            query_bbox,
            ql=args.ql,
            max_per_page=args.max_per_page,
            retries=args.retries,
            retry_delay=args.retry_delay,
            timeout=args.api_timeout,
        )
    except Exception as exc:
        print(f"[ERROR] 3DEP Elevation Index query failed: {exc}", file=sys.stderr)
        sys.exit(1)

    print(f"\nTotal workunits returned: {len(workunits)}", file=sys.stderr)
    if not workunits:
        print_summary([], minx, miny, maxx, maxy)
        return

    tiles = collect_tiles(
        workunits,
        query_bbox,
        skip_missing=args.skip_missing,
        metadata_workers=args.metadata_workers,
        retries=args.retries,
        retry_delay=args.retry_delay,
        timeout=args.api_timeout,
    )

    print(f"\nTiles intersecting bbox after per-file XML bbox filter: {len(tiles)}", file=sys.stderr)
    print_summary(tiles, minx, miny, maxx, maxy)

    if not args.download and not args.dry_run:
        print("\nRe-run with --download to download all tiles.", file=sys.stderr)
        print("Add --dry-run to preview downloads without writing files.\n", file=sys.stderr)
        return

    if not tiles:
        print("No tiles to download.", file=sys.stderr)
        return

    action_label = "Previewing" if args.dry_run else "Downloading"
    print(f"\n{'=' * 60}")
    print(f"{action_label} {len(tiles)} tile(s) to: {Path(args.outdir).resolve()}")
    print(f"{'=' * 60}\n")

    success = 0
    failed = 0
    for tile in tiles:
        ok = download_tile(
            tile,
            args.outdir,
            args.delay,
            args.dry_run,
            retries=args.retries,
            retry_delay=args.retry_delay,
            timeout=args.api_timeout,
        )
        if ok:
            success += 1
        else:
            failed += 1

    verb = "previewed" if args.dry_run else "downloaded"
    print(f"\nDone — {success} {verb}, {failed} failed", file=sys.stderr)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
