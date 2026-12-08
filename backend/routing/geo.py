"""Spherical distances and projections for longitude/latitude coordinates."""
from math import asin, atan2, cos, degrees, pi, radians, sin, sqrt

EARTH_RADIUS = 6_371_008.8


def angular(a, b):
    lon1, lat1 = map(radians, a)
    lon2, lat2 = map(radians, b)
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * asin(sqrt(min(1, h)))


def distance(a, b):
    return EARTH_RADIUS * angular(a, b)


def bearing(a, b):
    lon1, lat1 = map(radians, a)
    lon2, lat2 = map(radians, b)
    delta = lon2 - lon1
    return atan2(sin(delta) * cos(lat2), cos(lat1) * sin(lat2) - sin(lat1) * cos(lat2) * cos(delta))


def project(point, start, end):
    """Return minimum distance and position in metres on a finite great-circle segment."""
    length = angular(start, end)
    delta = angular(start, point)
    if length == 0 or delta == 0:
        return delta * EARTH_RADIUS, 0.0
    angle = bearing(start, point) - bearing(start, end)
    along = atan2(sin(delta) * cos(angle), cos(delta))
    if along <= 0:
        return delta * EARTH_RADIUS, 0.0
    if along >= length:
        return distance(point, end), length * EARTH_RADIUS
    cross = abs(asin(max(-1, min(1, sin(delta) * sin(angle)))))
    return cross * EARTH_RADIUS, along * EARTH_RADIUS


def bounds(points, metres=0):
    lon, lat = zip(*points)
    south, north = min(lat), max(lat)
    # Spherical interpolation can bow poleward beyond both segment endpoints.
    for a, b in zip(points, points[1:]):
        theta = angular(a, b)
        if theta <= 1e-12:
            continue
        u = sin(radians(a[1]))
        v = (sin(radians(b[1])) - u * cos(theta)) / sin(theta)
        maximum = atan2(v, u)
        for angle in (maximum, maximum - pi, maximum + pi):
            if 0 < angle < theta:
                extremum = degrees(asin(max(-1, min(1, u * cos(angle) + v * sin(angle)))))
                south, north = min(south, extremum), max(north, extremum)
    dy = degrees(metres / EARTH_RADIUS)
    dx = dy / max(.01, cos(radians(max(abs(south), abs(north)) + dy)))
    return south - dy, min(lon) - dx, north + dy, max(lon) + dx
