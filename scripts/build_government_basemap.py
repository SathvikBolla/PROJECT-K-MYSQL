"""Build a lightweight contiguous-US context layer from official Natural Earth archives."""
import argparse
from gzip import compress
from hashlib import sha256
import json
from math import hypot
from pathlib import Path
from struct import unpack, unpack_from
from zipfile import ZipFile

SOURCES = {"roads": "ne_10m_roads", "boundaries": "ne_10m_admin_1_states_provinces_lines",
           "coast": "ne_10m_coastline", "lakes": "ne_10m_lakes"}
BBOX = (-126, 23, -65, 51)


def intersects(a, b):
    return a[0] <= b[2] and a[2] >= b[0] and a[1] <= b[3] and a[3] >= b[1]


def shapes(archive):
    with ZipFile(archive) as zipped:
        shapefile = next(name for name in zipped.namelist() if name.endswith(".shp"))
        with zipped.open(shapefile) as stream:
            stream.read(100)
            while header := stream.read(8):
                _, words = unpack(">2i", header)
                record = stream.read(words * 2)
                kind = unpack_from("<i", record)[0]
                if kind not in (3, 5):
                    continue
                extents = unpack_from("<4d", record, 4)
                if not intersects(extents, BBOX):
                    continue
                parts, count = unpack_from("<2i", record, 36)
                indices = unpack_from(f"<{parts}i", record, 44) + (count,)
                points = [unpack_from("<2d", record, 44 + 4 * parts + i * 16) for i in range(count)]
                for a, b in zip(indices, indices[1:]):
                    yield points[a:b]


def simplify(points, tolerance):
    if len(points) < 3:
        return points
    a, b = points[0], points[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx*dx + dy*dy
    maximum, index = 0.0, 0
    for i, (x, y) in enumerate(points[1:-1], 1):
        f = min(1, max(0, ((x-a[0])*dx+(y-a[1])*dy)/length)) if length else 0
        value = hypot(x-a[0]-dx*f, y-a[1]-dy*f)
        if value > maximum:
            maximum, index = value, i
    if maximum <= tolerance:
        return [a, b]
    return simplify(points[:index+1], tolerance)[:-1] + simplify(points[index:], tolerance)


def build(directory, output):
    result = {"bounds": BBOX, "source": "Natural Earth 1:10m", "sha256": {}, "layers": {}}
    for layer, filename in SOURCES.items():
        archive = directory / (filename + ".zip")
        result["sha256"][filename] = sha256(archive.read_bytes()).hexdigest()
        lines = []
        for points in shapes(archive):
            if len(points) < 2:
                continue
            lons, lats = zip(*points)
            extent = [min(lons), min(lats), max(lons), max(lats)]
            if not intersects(extent, BBOX):
                continue
            if layer == "roads" and max(extent[2]-extent[0], extent[3]-extent[1]) < .023:
                continue
            if layer in {"coast", "lakes"} and max(extent[2]-extent[0], extent[3]-extent[1]) < .034:
                continue
            kept = simplify(points, .0025 if layer == "roads" else .0015)
            lines.append([[round(value, 4) for value in point] for point in kept])
        result["layers"][layer] = lines
        print(layer, len(lines), sum(map(len, lines)))
    output.write_bytes(compress((json.dumps(result, separators=(",", ":")) + "\n").encode(), mtime=0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    build(options.directory, options.output)
