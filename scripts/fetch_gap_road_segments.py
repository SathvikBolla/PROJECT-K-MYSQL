"""Cache the OSM-derived Overture road segments around the remaining catalogue gaps."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path

import pyarrow.parquet as parquet
import requests
from shapely import from_wkb

from scripts.resolve_citizen_road_gaps import window

COLUMNS = ["id", "class", "subclass", "names.primary", "sources", "access_restrictions", "road_flags",
           "road_surface", "geometry", "connectors"]
BOUND_FIELDS = ("xmin", "ymin", "xmax", "ymax")


def bounds(coordinates):
    return tuple(coordinates[key] for key in BOUND_FIELDS)


def overlaps(a, b):
    return a[0] <= b[2] and a[2] >= b[0] and a[1] <= b[3] and a[3] >= b[1]


class Archive(io.RawIOBase):
    def __init__(self, url, size):
        self.url = url
        self.size = size
        self.offset = 0
        self.session = requests.Session()
        self.session.mount("https://", requests.adapters.HTTPAdapter(max_retries=2))

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.offset

    def seek(self, position, whence=io.SEEK_SET):
        origin = {io.SEEK_SET: 0, io.SEEK_CUR: self.offset, io.SEEK_END: self.size}
        self.offset = position + origin[whence]
        return self.offset

    def read(self, length=-1):
        available = self.size - self.offset
        length = available if length < 0 else min(length, available)
        if length <= 0:
            return b""
        end = self.offset + length - 1
        with self.session.get(self.url, timeout=(10, 45), headers={"Range": f"bytes={self.offset}-{end}"}) as reply:
            reply.raise_for_status()
            if reply.status_code != 206 or len(reply.content) != length:
                raise IOError(f"Invalid byte range response from {self.url}")
            self.offset = end + 1
            return reply.content

    def close(self):
        self.session.close()
        super().close()


def matching_groups(dataset, windows):
    fields = {dataset.schema.column(i).path.rsplit(".", 1)[-1]: i
              for i in range(len(dataset.schema.names)) if dataset.schema.column(i).path.startswith("bbox.")}
    for number in range(dataset.num_row_groups):
        group = dataset.metadata.row_group(number)
        stats = {key: group.column(fields[key]).statistics for key in BOUND_FIELDS}
        extent = (stats["xmin"].min, stats["ymin"].min, stats["xmax"].max, stats["ymax"].max)
        matched = [candidate for candidate in windows if overlaps(extent, candidate)]
        if matched:
            yield number, matched


def cache_archive(job):
    asset, windows, output = job
    url = asset["href"]
    shard = url.rsplit("/", 1)[-1].split("-")[1]
    target = output / f"{shard}.json"
    if target.exists():
        return
    records = []
    with Archive(url, asset["file:size"]) as stream:
        dataset = parquet.ParquetFile(stream, pre_buffer=True)
        for index, matched in matching_groups(dataset, windows):
            metadata = dataset.read_row_group(index, columns=["bbox", "subtype"])
            selected = [i for i, segment in enumerate(metadata.to_pylist())
                        if segment["subtype"] == "road" and any(overlaps(bounds(segment["bbox"]), box) for box in matched)]
            if not selected:
                continue
            table = dataset.read_row_group(index, columns=COLUMNS).take(selected)
            for road in table.to_pylist():
                records.append(dict(id=road["id"], kind=road["class"], subclass=road["subclass"],
                                    name=(road["names"] or {}).get("primary") or "", sources=road["sources"],
                                    access=road["access_restrictions"], flags=road["road_flags"],
                                    surface=road["road_surface"], vertices=list(from_wkb(road["geometry"]).coords),
                                    connectors=road["connectors"]))
    temporary = target.with_suffix(".pending")
    temporary.write_text(json.dumps({"url": url, "records": records}, separators=(",", ":")))
    temporary.replace(target)
    print(f"{shard}: {len(records)} road segments in the affected windows", flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--scan", type=Path, required=True, help="Output of the first Census and local OSM scan")
    parser.add_argument("--index", type=Path, required=True, help="Pinned Overture collections.parquet archive")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--covered-by-pbf", nargs="*", default=[])
    args = parser.parse_args()
    localities = json.loads(args.scan.read_text())["localities"]
    windows = [window(row["longitude"], row["latitude"]).bounds for row in localities
               if (row["latitude"] is not None and not row["selected"] and not row.get("access_review")
                   and row["state"] not in args.covered_by_pbf)]
    items = parquet.read_table(args.index, columns=["collection", "assets", "bbox"]).to_pylist()
    args.output.mkdir(parents=True, exist_ok=True)
    jobs = []
    for item in items:
        if item["collection"] != "segment":
            continue
        matched = [candidate for candidate in windows if overlaps(bounds(item["bbox"]), candidate)]
        if matched:
            jobs.append((item["assets"]["azure"], matched, args.output))
    print(f"Reading {len(jobs)} public archive shards for {len(windows)} affected localities", flush=True)
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(cache_archive, jobs))


if __name__ == "__main__":
    main()
