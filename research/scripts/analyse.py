"""Analyse elevated pedestrian structures in an Overpass JSON dump.

Usage: analyse.py <net.json> <seed-name-regex> <out.json>
Seed = pedestrian ways whose name matches and that are elevated (bridge!=no or layer>=1).
Deck = connected flood fill over elevated pedestrian ways (excluding steps/elevators).
Reports: deck ways, every attachment of the deck to non-deck ways (access points or
suspicious direct joins), elevator nodes, and geometric crossings without a shared node.
"""
import gzip, json, re, sys
from collections import defaultdict
from shapely.geometry import LineString

PED = {"footway", "path", "pedestrian", "cycleway", "corridor", "living_street", "track", "bridleway"}

def elevated(t):
    try: layer = int(t.get("layer", "0"))
    except ValueError: layer = 0
    return t.get("bridge", "no") != "no" or layer >= 1

src, rx, out = sys.argv[1], re.compile(sys.argv[2], re.I), sys.argv[3]
data = json.load(gzip.open(src) if src.endswith(".gz") else open(src))
ways = {e["id"]: e for e in data["elements"] if e["type"] == "way"}
nodes = {e["id"]: e for e in data["elements"] if e["type"] == "node"}
node_ways = defaultdict(set)
for w in ways.values():
    for n in w["nodes"]: node_ways[n].add(w["id"])

def is_deck_candidate(w):
    t = w.get("tags", {})
    return t.get("highway") in PED and elevated(t)

seed = [w["id"] for w in ways.values() if rx.search(w.get("tags", {}).get("name", "")) and is_deck_candidate(w)]
deck, stack = set(seed), list(seed)
while stack:
    wid = stack.pop()
    for n in ways[wid]["nodes"]:
        for o in node_ways[n]:
            if o not in deck and is_deck_candidate(ways[o]):
                deck.add(o); stack.append(o)

deck_nodes = {n for wid in deck for n in ways[wid]["nodes"]}
attach = []
for n in sorted(deck_nodes):
    for o in sorted(node_ways[n] - deck):
        t = ways[o].get("tags", {})
        attach.append({"node": n, "way": o, "highway": t.get("highway"), "bridge": t.get("bridge"),
                       "layer": t.get("layer"), "level": t.get("level"), "incline": t.get("incline"),
                       "name": t.get("name"), "conveying": t.get("conveying"),
                       "lat": ways[o]["geometry"][ways[o]["nodes"].index(n)]["lat"],
                       "lon": ways[o]["geometry"][ways[o]["nodes"].index(n)]["lon"]})
elev_nodes = [{"node": n, "tags": nodes[n].get("tags", {}), "on_deck": n in deck_nodes,
               "ways": sorted(node_ways.get(n, []))}
              for n in nodes if nodes[n].get("tags", {}).get("highway") == "elevator"]

def line(w): return LineString([(g["lon"], g["lat"]) for g in w["geometry"]])
crossings = []
others = [w for w in ways.values() if w["id"] not in deck and "highway" in w.get("tags", {})]
for wid in deck:
    dl = line(ways[wid])
    for o in others:
        if set(ways[wid]["nodes"]) & set(o["nodes"]): continue
        ol = line(o)
        if dl.crosses(ol):
            crossings.append({"deck_way": wid, "other_way": o["id"], "highway": o["tags"].get("highway"),
                              "name": o["tags"].get("name"), "layer": o["tags"].get("layer"),
                              "tunnel": o["tags"].get("tunnel")})

deck_info = [{"id": w, **{k: ways[w].get("tags", {}).get(k) for k in
             ("name", "highway", "bridge", "layer", "level", "incline", "ele", "foot", "access", "opening_hours")}}
             for w in sorted(deck)]
json.dump({"source": src, "osm_base": data["osm3s"]["timestamp_osm_base"], "seed": sorted(seed),
           "deck": deck_info, "attachments": attach, "elevators": elev_nodes, "crossings": crossings},
          open(out, "w"), indent=1)
print(f"seed {len(seed)}  deck ways {len(deck)}  deck nodes {len(deck_nodes)}")
print(f"attachments {len(attach)}  elevators in bbox {len(elev_nodes)} (on deck {sum(e['on_deck'] for e in elev_nodes)})")
print(f"crossings without shared node {len(crossings)}")
