"""Run test routes through the public OSRM foot router and map the used OSM nodes back to ways.

Usage: route_osrm.py <out.json>
"""
import gzip, json, os, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(__file__))
from collections import defaultdict

S = "research/snapshots/"
nets = [json.load(gzip.open(S + f + ".gz")) for f in ("hl_net.json", "bb_net.json")]
node_ways = defaultdict(set); ways = {}
for d in nets:
    for e in d["elements"]:
        if e["type"] == "way":
            ways[e["id"]] = e
            for n in e["nodes"]: node_ways[n].add(e["id"])

from tests import TESTS

def ways_for_path(nodes):
    seq = []
    for a, b in zip(nodes, nodes[1:]):
        common = node_ways[a] & node_ways[b]
        w = next(iter(sorted(common)), None)
        if w and (not seq or seq[-1] != w): seq.append(w)
    return seq

out = []
for name, o, d in TESTS:
    url = (f"https://routing.openstreetmap.de/routed-foot/route/v1/foot/{o[1]},{o[0]};{d[1]},{d[0]}"
           "?overview=full&geometries=geojson&annotations=nodes&steps=true")
    req = urllib.request.Request(url, headers={"User-Agent": "elevation-routing-research/0.1"})
    r = json.load(urllib.request.urlopen(req, timeout=60))
    rt = r["routes"][0]
    nodes = [n for leg in rt["legs"] for n in leg["annotation"]["nodes"]]
    seq = ways_for_path(nodes)
    rows = []
    for w in seq:
        t = ways[w].get("tags", {})
        rows.append({"way": w, "highway": t.get("highway"), "name": t.get("name"), "bridge": t.get("bridge"),
                     "layer": t.get("layer"), "area": t.get("area"), "footway": t.get("footway")})
    snaps = [{"name": wp.get("name"), "location": wp["location"], "distance": round(wp.get("distance", 0), 1)} for wp in r["waypoints"]]
    steps = [f'{s["maneuver"]["type"]} {s["maneuver"].get("modifier","")} {s.get("name","")} ({round(s["distance"])} m)'
             for leg in rt["legs"] for s in leg["steps"]]
    out.append({"test": name, "distance_m": round(rt["distance"]), "snaps": snaps, "ways": rows,
                "unmapped_nodes": sum(1 for n in nodes if n not in node_ways), "steps": steps,
                "geometry": rt["geometry"]})
    print(f"\n## {name}\n  {round(rt['distance'])} m; snapped to: {[(s['name'], s['distance']) for s in snaps]}")
    for x in rows:
        print(f"   {x['way']:>11} {x['highway']:<11} br={x['bridge'] or '-':<8} L={x['layer'] or '-':<2} area={x['area'] or '-':<3} {x['name'] or ''}")
    print("  steps:", " | ".join(steps))
    time.sleep(1.5)
json.dump(out, open(sys.argv[1], "w"), indent=1)
