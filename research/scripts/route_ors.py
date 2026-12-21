"""Run the same test routes through a local ORS (foot-walking) and map route vertices back to OSM ways.

ORS does not return OSM way ids for foot-walking, so each route vertex is matched to the OSM node at
the same coordinate (within 1 m) in the Overpass snapshots, then consecutive nodes are mapped to the
way they share.

Usage: route_ors.py <out.json> [ors_base_url]   (default http://127.0.0.1:8082/ors)
"""
import gzip, json, math, os, sys, urllib.request
from collections import defaultdict

sys.path.insert(0, os.path.dirname(__file__))
from tests import TESTS  # same origins/destinations as the OSRM run

S = "research/snapshots/"
BASE = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8082/ors"
node_ways, ways, grid = defaultdict(set), {}, defaultdict(list)
for f in ("hl_net.json.gz", "bb_net.json.gz"):
    for e in json.load(gzip.open(S + f))["elements"]:
        if e["type"] != "way": continue
        ways[e["id"]] = e
        for n, g in zip(e["nodes"], e["geometry"]):
            node_ways[n].add(e["id"])
            grid[(round(g["lat"], 4), round(g["lon"], 4))].append((n, g["lat"], g["lon"]))

def metres(a, b):
    dy = (a[0] - b[0]) * 111_320; dx = (a[1] - b[1]) * 111_320 * math.cos(math.radians(a[0]))
    return math.hypot(dx, dy)

def match(lat, lon):
    best = None
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            for n, la, lo in grid[(round(lat, 4) + dy * 1e-4, round(lon, 4) + dx * 1e-4)]:
                d = metres((lat, lon), (la, lo))
                if d < 1.0 and (best is None or d < best[1]): best = (n, d)
    return best[0] if best else None

def label(w):
    t = ways[w].get("tags", {})
    bits = [t.get("highway")] + [f"{k}={t[k]}" for k in ("bridge", "layer", "area", "footway") if k in t]
    return f'{w}:{",".join(bits)}' + (f' "{t["name"]}"' if "name" in t else "")

out = []
for name, o, d in TESTS:
    body = json.dumps({"coordinates": [[o[1], o[0]], [d[1], d[0]]], "instructions": True,
                       "extra_info": ["waytype", "steepness"]}).encode()
    req = urllib.request.Request(f"{BASE}/v2/directions/foot-walking/geojson", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        r = json.load(urllib.request.urlopen(req, timeout=60))
    except urllib.error.HTTPError as e:
        err = e.read().decode()[:300]; print(f"\n## {name}\n  ERROR {e.code}: {err}")
        out.append({"test": name, "error": err}); continue
    feat = r["features"][0]; coords = feat["geometry"]["coordinates"]
    snap_o = metres((o[0], o[1]), (coords[0][1], coords[0][0]))
    snap_d = metres((d[0], d[1]), (coords[-1][1], coords[-1][0]))
    nodes = [m for m in (match(c[1], c[0]) for c in coords) if m]
    seq = []
    for a, b in zip(nodes, nodes[1:]):
        common = sorted(node_ways[a] & node_ways[b])
        lab = " / ".join(label(w) for w in common) or "(no shared way in snapshot)"
        if not seq or seq[-1] != lab: seq.append(lab)
    steps = [f'{s["instruction"]} ({round(s["distance"])} m)' for seg in feat["properties"]["segments"] for s in seg["steps"]]
    dist = round(feat["properties"]["summary"].get("distance", 0))
    out.append({"test": name, "distance_m": dist, "snap_m": [round(snap_o, 1), round(snap_d, 1)],
                "matched_vertices": f"{len(nodes)}/{len(coords)}", "ways": seq, "steps": steps,
                "geometry": feat["geometry"]})
    print(f"\n## {name}\n  {dist} m; snap distances {round(snap_o,1)} / {round(snap_d,1)} m; vertices matched {len(nodes)}/{len(coords)}")
    for s in seq: print("   ", s)
    print("  steps:", " | ".join(steps))
json.dump(out, open(sys.argv[1], "w"), indent=1)
