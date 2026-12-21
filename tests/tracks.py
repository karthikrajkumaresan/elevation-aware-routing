"""Synthetic GPS tracks for testing level detection (decision D2a).

We have no real GPS tracks from either site. A synthetic track is the geometry of a real route on the
fixed OSM network (from the elevation-aware ORS), resampled every STEP_M metres, with random noise of up
to NOISE_M metres added from a fixed seed so runs repeat. It stands in for "the last few minutes of
positions" and is labelled synthetic wherever it is used.
"""
import math
import random

import httpx

STEP_M = 10.0
NOISE_M = 5.0


def walk(api, start, start_level, end, end_level):
    """Geometry [lat, lon] of the elevation-aware route between two points on known levels."""
    r = httpx.post(f"{api}/route", json={"origin": start, "destination": end, "mode": "elevation-aware",
                                         "origin_level": start_level, "destination_level": end_level},
                   timeout=60).json()
    return [(lat, lon) for lon, lat in r["features"][0]["geometry"]["coordinates"]]


def resample(coords, step_m=STEP_M):
    out = [coords[0]]
    carry = 0.0
    for (la1, lo1), (la2, lo2) in zip(coords, coords[1:]):
        cos = math.cos(math.radians(la1))
        seg = math.hypot((la2 - la1) * 111_320, (lo2 - lo1) * 111_320 * cos)
        d = step_m - carry
        while d <= seg:
            k = d / seg
            out.append((la1 + k * (la2 - la1), lo1 + k * (lo2 - lo1)))
            d += step_m
        carry = seg - (d - step_m)
    return out


def noisy(points, noise_m=NOISE_M, seed=1):
    rnd = random.Random(seed)
    out = []
    for lat, lon in points:
        a, r = rnd.uniform(0, 2 * math.pi), rnd.uniform(0, noise_m)
        out.append((round(lat + r * math.sin(a) / 111_320, 6),
                    round(lon + r * math.cos(a) / (111_320 * math.cos(math.radians(lat))), 6)))
    return out


def synthetic_track(api, start, start_level, end, end_level, last_m=300, seed=1):
    """The last `last_m` metres of a noisy walk towards `end`, oldest first, without `end` itself."""
    pts = resample(walk(api, start, start_level, end, end_level))
    pts = pts[-int(last_m / STEP_M) - 1:-1]
    return noisy(pts, seed=seed)
