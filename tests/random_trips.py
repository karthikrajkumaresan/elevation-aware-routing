"""Random trips through the running service, to find failures nobody picked by hand.

70 trips near the High Line and 70 near the Brooklyn Bridge, between random real OSM nodes on random levels
(fixed seed), each in both modes. Counts impossible steps, missing heights, errors and doubtful-height warnings.
Exits 1 if an elevation-aware trip has an error, an impossible step or a missing height.

Usage: python -m tests.random_trips [seed]      (about 15 s; needs docker compose up)
"""
import random
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx

from app.osm import is_connector, is_walkable, level_class, load
from app.structures import structure_ways

BASE = "http://localhost:8000"
AREAS = {"High Line": (40.7395, 40.7565, -74.0095, -74.0005), "Brooklyn Bridge": (40.6995, 40.7135, -74.006, -73.988)}
DECKS = ("High Line", "Brooklyn Bridge Promenade")
STREET_TYPES = ("footway", "residential", "secondary", "tertiary")
LEVELS = ("ground", "elevated")


def points(nodes, ways, structures, box, level):
    out = set()
    for wid, w in ways.items():
        t = w["tags"]
        if level_class(t) != level:
            continue
        if level == "elevated" and structures.get(wid, {}).get("name") not in DECKS:
            continue
        if level == "ground" and (wid in structures or t["highway"] not in STREET_TYPES or t.get("indoor") == "yes"):
            continue
        for r in w["refs"]:
            n = nodes[r]
            if box[0] < n["lat"] < box[1] and box[2] < n["lon"] < box[3]:
                out.add((n["lat"], n["lon"]))
    return sorted(out)


def trip(job):
    area, (a, b), origin, destination = job
    out = {}
    for mode in ("2d", "elevation-aware"):
        body = {"origin": origin, "destination": destination, "mode": mode}
        if mode != "2d":
            body.update(origin_level=a, destination_level=b)
        r = httpx.post(f"{BASE}/route", json=body, timeout=60)
        out[mode] = r.json() if r.status_code == 200 else {"error": r.text[:200]}
    return job, out


def main(seed=7):
    nodes, ways = load("data/area.osm.pbf")
    ways = {k: w for k, w in ways.items() if is_walkable(w["tags"]) and not is_connector(w["tags"])}
    structures = structure_ways(nodes, ways)
    pools = {(a, lvl): points(nodes, ways, structures, box, lvl) for a, box in AREAS.items() for lvl in LEVELS}
    rnd = random.Random(seed)
    jobs = []
    for area in AREAS:
        for _ in range(70):
            lv = rnd.choice(LEVELS), rnd.choice(LEVELS)
            jobs.append((area, lv, rnd.choice(pools[area, lv[0]]), rnd.choice(pools[area, lv[1]])))

    count, failed = Counter(), []
    with ThreadPoolExecutor(6) as ex:
        for job, replies in ex.map(trip, jobs):
            for mode, r in replies.items():
                key = (job[0], mode)
                count[(*key, "trips")] += 1
                problems = []
                if "error" in r:
                    problems.append("error")
                else:
                    if any(c["kind"] == "no-access" for c in r["level_changes"]):
                        problems.append("impossible step")
                    if any(p["elevation_m"] is None for p in r["elevation_profile"]["points"]):
                        problems.append("missing height")
                    if r["elevation_profile"]["doubtful"]:
                        count[(*key, "doubtful heights, warned")] += 1
                for p in problems:
                    count[(*key, p)] += 1
                    if mode != "2d":
                        failed.append((p, job, r.get("error")))
    for k, v in sorted(count.items()):
        print(f"{k[0]:16} {k[1]:16} {k[2]:26} {v}")
    for f in failed:
        print("FAILED", *f)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(*map(int, sys.argv[1:2])))
