"""Cache public Census TIGER boundary, secondary-road and local-street ZIP files."""
from argparse import ArgumentParser
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from time import sleep
from zipfile import is_zipfile

import httpx
import shapefile

from backend.config import ROOT
from backend.routing.geography import US_STATES
from scripts.import_us_geography import records

TIGER = "https://www2.census.gov/geo/tiger/"
RELEASE = "TIGER2025"


def acquire(client, url, path):
    if is_zipfile(path):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".partial")
    target = url
    for attempt in range(3):
        try:
            with client.stream("GET", target) as response:
                response.raise_for_status()
                with temporary.open("wb") as stream:
                    for chunk in response.iter_bytes():
                        stream.write(chunk)
                        if stream.tell() > 400_000_000:
                            raise ValueError(f"Unexpectedly large road archive {path.name}")
            if not is_zipfile(temporary):
                target = url + "?download=1"
                raise ValueError(f"Census response was not a ZIP file for {path.name}")
            temporary.replace(path)
            return
        except (httpx.HTTPError, ValueError):
            if attempt == 2:
                temporary.unlink(missing_ok=True)
                raise
            sleep(1 << attempt)


def batches(client, entries, workers=10):
    with ThreadPoolExecutor(max_workers=workers) as workers:
        tasks = {workers.submit(acquire, client, url, path): path for url, path in entries}
        failures = []
        for index, future in enumerate(as_completed(tasks), 1):
            try:
                future.result()
            except (httpx.HTTPError, ValueError) as exc:
                failures.append((tasks[future].name, str(exc)))
            if index % 100 == 0 or index == len(tasks):
                print(f"Checked {index}/{len(tasks)} Census archives ({len(failures)} failed)", flush=True)
    if failures:
        for file, error in failures:
            print(file, error, flush=True)
        raise SystemExit("Retry to finish downloading the missing Census files.")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=ROOT / "data/us-road-points")
    parser.add_argument("--states", nargs="+", choices=sorted(US_STATES), default=US_STATES)
    parser.add_argument("--local-streets", action="store_true",
                        help="Also cache the per-county archives of local streets. Requires several GB.")
    parser.add_argument("--workers", type=int, choices=range(1, 15), default=10)
    args = parser.parse_args()
    state_file = ROOT / "data/us-geography/state.zip"
    with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(70, connect=15),
                      limits=httpx.Limits(max_connections=args.workers)) as client:
        filenames = [f"cb_2025_us_{name}_500k.zip" for name in ("place", "cousub", "county")]
        batches(client, [(f"{TIGER}GENZ2025/shp/{name}", args.directory / "boundaries" / name) for name in filenames])
        sources = []
        for row in records(state_file):
            if row["USPS"] in args.states:
                name = f'tl_2025_{row["GEOID"]}_prisecroads.zip'
                sources.append((f"{TIGER}{RELEASE}/PRISECROADS/{name}", args.directory / "prisecroads" / name))
        batches(client, sources)
        if args.local_streets:
            with shapefile.Reader(str(args.directory / "boundaries" / filenames[-1])) as counties:
                entries = defaultdict(list)
                for record in counties.iterRecords(fields=["GEOID", "STUSPS"]):
                    state = record["STUSPS"]
                    if state in args.states:
                        name = f'tl_2025_{record["GEOID"]}_roads.zip'
                        path = args.directory / "roads" / name
                        if not is_zipfile(path):
                            entries[state].append((f"{TIGER}{RELEASE}/ROADS/{name}", path))
            order = sorted(entries, key=lambda state: (len(entries[state]), state))
            todo = [entry for state in order for entry in entries[state]]
            if todo:
                batches(client, todo, args.workers)
            else:
                print("All requested county archives are cached.", flush=True)


if __name__ == "__main__":
    main()
