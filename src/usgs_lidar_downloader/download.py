#!/usr/bin/env python3
"""
USGS Lidar Download — TNM Access API client

Programmatic download of USGS 3DEP lidar point cloud (LAZ) tiles for a
specified bounding box using The National Map (TNM) Access API v1.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

API_BASE = "https://tnmaccess.nationalmap.gov/api/v1/products"
PAGE_SIZE = 5000  # max allowed by API
DEFAULT_TIMEOUT = 60
DEFAULT_RETRIES = 3
DEFAULT_RETRY_DELAY = 1.0
MAX_RETRY_DELAY = 32.0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download USGS 3DEP lidar point cloud tiles via TNM Access API.",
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
        help="Filter to tiles of a specific quality level.",
    )
    parser.add_argument(
        "--skip-missing",
        action="store_true",
        help="Skip tiles that have no download URL (no direct link in TNM API).",
    )
    parser.add_argument(
        "--max-per-page",
        type=int,
        default=PAGE_SIZE,
        dest="max_per_page",
        help=f"Results per API page (max {PAGE_SIZE}, default {PAGE_SIZE}).",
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
        help=f"Number of retries for failed API requests (default {DEFAULT_RETRIES}).",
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
        help=f"Timeout for API requests in seconds (default {DEFAULT_TIMEOUT}).",
    )
    return parser.parse_args()


def validate_json_response(resp: urllib.request.HTTPResponse, url: str) -> dict | None:
    """Validate that response is valid JSON, not an error page."""
    content_type = resp.headers.get("Content-Type", "").lower()

    if "application/json" not in content_type:
        raw = resp.read(200).decode("utf-8", errors="replace")
        print(
            f"[ERROR] Expected JSON but got Content-Type: {content_type}\n"
            f"  URL: {url}\n"
            f"  Response preview: {raw[:200]}",
            file=sys.stderr,
        )
        return None

    return json.load(resp)


def fetch_products_with_retry(
    minx: float,
    miny: float,
    maxx: float,
    maxy: float,
    max_per_page: int = PAGE_SIZE,
    offset: int = 0,
    retries: int = DEFAULT_RETRIES,
    retry_delay: float = DEFAULT_RETRY_DELAY,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict | None:
    """Fetch one page of products from TNM Access API with retry logic."""
    params = {
        "datasets": "Lidar Point Cloud (LPC)",
        "bbox": f"{minx},{miny},{maxx},{maxy}",
        "max": max_per_page,
        "offset": offset,
    }
    url = f"{API_BASE}?{urllib.parse.urlencode(params)}"

    last_exc = None
    current_delay = retry_delay

    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                data = validate_json_response(resp, url)
                if data is not None:
                    if attempt > 0:
                        print(
                            f"[RETRY OK] API request succeeded on attempt {attempt + 1}",
                            file=sys.stderr,
                        )
                    return data
                raise ValueError("Invalid JSON response")

        except (urllib.error.HTTPError, urllib.error.URLError, json.JSONDecodeError, ValueError) as exc:
            last_exc = exc
            if attempt < retries:
                print(
                    f"[RETRY {attempt + 1}/{retries}] API request failed: {exc}\n"
                    f"  Waiting {current_delay:.1f}s before retry...",
                    file=sys.stderr,
                )
                time.sleep(current_delay)
                current_delay = min(current_delay * 2, MAX_RETRY_DELAY)
            else:
                print(
                    f"[ERROR] API request failed after {retries + 1} attempts: {exc}",
                    file=sys.stderr,
                )

    print(f"[ERROR] API request failed (offset={offset}): {last_exc}", file=sys.stderr)
    return None


def fetch_products(
    minx: float,
    miny: float,
    maxx: float,
    maxy: float,
    max_per_page: int = PAGE_SIZE,
    offset: int = 0,
    retries: int = DEFAULT_RETRIES,
    retry_delay: float = DEFAULT_RETRY_DELAY,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict:
    """Fetch one page of products from TNM Access API."""
    result = fetch_products_with_retry(
        minx, miny, maxx, maxy, max_per_page, offset,
        retries, retry_delay, timeout
    )
    if result is None:
        sys.exit(1)
    return result


def collect_all_products(
    minx: float,
    miny: float,
    maxx: float,
    maxy: float,
    max_per_page: int = PAGE_SIZE,
    retries: int = DEFAULT_RETRIES,
    retry_delay: float = DEFAULT_RETRY_DELAY,
    timeout: int = DEFAULT_TIMEOUT,
) -> list[dict]:
    """Paginate through all matching products and return a flat list."""
    all_items: list[dict] = []
    offset = 0

    while True:
        data = fetch_products(minx, miny, maxx, maxy, max_per_page, offset, retries, retry_delay, timeout)
        items = data.get("items", [])
        all_items.extend(items)

        total = data.get("total", 0)
        fetched = offset + len(items)

        print(
            f"  page offset {offset}: got {len(items)} items ({fetched}/{total} total)",
            file=sys.stderr,
        )

        if fetched >= total or not items:
            break
        offset += len(items)

    return all_items


def filter_tiles(tiles: list[dict], quality_level: str | None = None, skip_missing: bool = False) -> list[dict]:
    """Apply optional filters to the raw tile list."""
    ql_keywords = {
        "QL 0": ["_0_", "_QL0", "QL0"],
        "QL 1": ["_1_", "_QL1", "QL1"],
        "QL 2": ["_2_", "_QL2", "QL2"],
        "QL 3": ["_3_", "_QL3", "QL3"],
        "QL 4": ["_4_", "_QL4", "QL4"],
        "Other": ["DNC", "_5_", "_QL5"],
    }

    filtered: list[dict] = []
    for tile in tiles:
        url = tile.get("downloadLazURL") or tile.get("downloadURL")
        if skip_missing and not url:
            continue
        if quality_level:
            title = tile.get("title", "") or ""
            if not any(kw in title for kw in ql_keywords.get(quality_level, [])):
                continue
        filtered.append(tile)
    return filtered


def tiles_by_project(tiles: list[dict]) -> dict[str, list[dict]]:
    """Group tiles by project name."""
    groups: dict[str, list[dict]] = {}
    for tile in tiles:
        title = tile.get("title", "Unknown")
        parts = title.rsplit(" ", 1)
        project = parts[0] if len(parts) == 2 else title
        groups.setdefault(project, []).append(tile)
    return groups


def human_size(n: int | float) -> str:
    for unit in ["B", "KB", "MB", "GB"]:
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def print_summary(tiles: list[dict], minx: float, miny: float, maxx: float, maxy: float) -> None:
    total_bytes = sum(t.get("sizeInBytes", 0) or 0 for t in tiles)
    projects = tiles_by_project(tiles)

    print(f"\nBounding box: {minx},{miny},{maxx},{maxy}")
    print(f"Total tiles : {len(tiles)}")
    print(f"Total size  : {human_size(total_bytes)}")
    print(f"Projects    : {len(projects)}")
    print()

    for project, project_tiles in sorted(projects.items()):
        proj_bytes = sum(t.get("sizeInBytes", 0) or 0 for t in project_tiles)
        ql = project_tiles[0].get("lpc_category", "?")
        dates = [t.get("publicationDate", "") for t in project_tiles if t.get("publicationDate")]
        date_str = f" ({dates[0][:10]})" if dates else ""
        print(f"  [{ql}] {project}  —  {len(project_tiles)} tiles ({human_size(proj_bytes)}){date_str}")

    missing = [t for t in tiles if not (t.get("downloadLazURL") or t.get("downloadURL"))]
    if missing:
        print(f"\n  Tiles with no download URL (skipped without --download): {len(missing)}")


def derive_output_path(tile: dict, outdir: str | os.PathLike[str]) -> Path:
    title = tile.get("title", "unknown")
    parts = title.rsplit(" ", 1)
    project = parts[0].replace("USGS Lidar Point Cloud ", "").strip()
    filename = (
        f"USGS_LPC_{project.replace(' ', '_')}_{parts[1]}.laz"
        if len(parts) == 2
        else f"{title}.laz"
    )
    return Path(outdir) / project / filename


def download_tile(
    tile: dict,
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

    last_exc = None
    current_delay = retry_delay

    for attempt in range(retries + 1):
        try:
            if attempt > 0:
                print(
                    f"[RETRY {attempt}/{retries}] Retrying download: {title}",
                    file=sys.stderr,
                )
                time.sleep(current_delay)
                current_delay = min(current_delay * 2, MAX_RETRY_DELAY)

            print(f"[DOWNLOAD] {url}\n  → {filepath}")
            urllib.request.urlretrieve(url, filepath)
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

    print(
        f"Querying TNM Access API for lidar tiles in bbox {minx},{miny},{maxx},{maxy} ...",
        file=sys.stderr,
    )
    if args.retries > 0:
        print(
            f"  (with {args.retries} retries, {args.retry_delay}s initial delay, {args.api_timeout}s timeout)",
            file=sys.stderr,
        )

    tiles = collect_all_products(
        minx, miny, maxx, maxy, args.max_per_page,
        retries=args.retries,
        retry_delay=args.retry_delay,
        timeout=args.api_timeout,
    )
    print(f"\nTotal tiles returned: {len(tiles)}", file=sys.stderr)

    tiles = filter_tiles(tiles, quality_level=args.ql, skip_missing=args.skip_missing)
    if args.ql:
        print(f"After QL filter ({args.ql}): {len(tiles)} tile(s) remain\n", file=sys.stderr)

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
    skipped = 0

    for tile in tiles:
        url = tile.get("downloadLazURL") or tile.get("downloadURL")
        if not url and args.skip_missing:
            skipped += 1
            continue
        ok = download_tile(
            tile, args.outdir, args.delay, args.dry_run,
            retries=args.retries,
            retry_delay=args.retry_delay,
            timeout=args.api_timeout,
        )
        if ok:
            success += 1
        else:
            failed += 1

    print(f"\nDone — {success} downloaded, {failed} failed, {skipped} skipped", file=sys.stderr)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()