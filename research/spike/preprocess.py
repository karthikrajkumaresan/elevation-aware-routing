"""SPIKE (throwaway): option A preprocessing of an OSM extract before ORS builds its graph.

1. Classify each highway way: connector (steps, elevator, ramp=yes, conveying) or a level class
   elevated (bridge!=no or layer>=1), below (tunnel or layer<0) or ground.
2. Cut illegal joins: a node shared by an elevated non-connector way and a ground/below non-connector way
   is split (the elevated ways get a copy of the node) UNLESS
     - a connector way or a highway=elevator node is at that node, or
     - it is an abutment: the node is an end of both ways and neither way is closed (bridge ends meet the street).
3. Link orphan elevators: a highway=elevator node on no way gets one footway link to the nearest elevated
   node and one to the nearest ground pedestrian node, each within MAX_LINK_M.

Usage: preprocess.py <in.pbf> <out.pbf> <issues.json>
"""
import json, math, sys
import osmium
from osmium.osm.mutable import Node, Way
from osmdata import load

MAX_LINK_M = 25.0
NEW_NODE_BASE = 90_000_000_000_000
NEW_WAY_BASE = 90_000_000_000_000
PED_GROUND = {"footway", "path", "pedestrian", "living_street", "corridor", "cycleway"}

def layer_of(t):
    try: return int(str(t.get("layer", "0")).split(";")[0])
    except ValueError: return 0

def is_connector(t):
    return t.get("highway") in ("steps", "elevator") or t.get("ramp") == "yes" or "conveying" in t

def level_class(t):
    if t.get("bridge", "no") != "no" or layer_of(t) >= 1: return "elevated"
    if t.get("tunnel", "no") != "no" or layer_of(t) < 0: return "below"
    return "ground"

def metres(a, b):
    dy = (a["lat"] - b["lat"]) * 111_320
    dx = (a["lon"] - b["lon"]) * 111_320 * math.cos(math.radians(a["lat"]))
    return math.hypot(dx, dy)

def main(src, dst, issues_path):
    nodes, ways = load(src)
    ways = {k: v for k, v in ways.items() if "highway" in v["tags"]}
    node_ways = {}
    for wid, w in ways.items():
        for r in set(w["refs"]): node_ways.setdefault(r, []).append(wid)

    def ends(wid):
        r = ways[wid]["refs"]
        return set() if r[0] == r[-1] else {r[0], r[-1]}

    cuts, kept, next_node = [], [], NEW_NODE_BASE
    for n, wids in sorted(node_ways.items()):
        if len(wids) < 2: continue
        elev = [w for w in wids if not is_connector(ways[w]["tags"]) and level_class(ways[w]["tags"]) == "elevated"]
        other = [w for w in wids if not is_connector(ways[w]["tags"]) and level_class(ways[w]["tags"]) != "elevated"]
        if not elev or not other: continue
        info = {"node": n, "lat": nodes[n]["lat"], "lon": nodes[n]["lon"],
                "elevated_ways": [{"id": w, **{k: ways[w]["tags"].get(k) for k in ("highway", "name", "bridge", "layer", "area")}} for w in elev],
                "ground_ways": [{"id": w, **{k: ways[w]["tags"].get(k) for k in ("highway", "name", "layer", "footway", "tunnel")}} for w in other]}
        if any(is_connector(ways[w]["tags"]) for w in wids) or nodes[n]["tags"].get("highway") == "elevator":
            kept.append({**info, "reason": "connector at node"}); continue
        if any(n in ends(e) and n in ends(g) for e in elev for g in other):
            kept.append({**info, "reason": "abutment (end-to-end continuation)"}); continue
        new = next_node; next_node += 1
        nodes[new] = {"lat": nodes[n]["lat"], "lon": nodes[n]["lon"], "tags": {}}
        for w in elev:
            ways[w]["refs"] = [new if r == n else r for r in ways[w]["refs"]]
        cuts.append({**info, "new_node_for_elevated": new})

    # orphan elevators
    on_way = {r for w in ways.values() for r in w["refs"]}
    cand = {"elevated": set(), "ground": set()}
    for wid, w in ways.items():
        t = w["tags"]
        if is_connector(t): continue
        c = level_class(t)
        if c == "elevated": cand["elevated"].update(w["refs"])
        elif c == "ground" and t.get("highway") in PED_GROUND and t.get("foot") != "no": cand["ground"].update(w["refs"])
    links, unlinked, next_way = [], [], NEW_WAY_BASE
    for n, nd in sorted(nodes.items()):
        if nd["tags"].get("highway") != "elevator" or n in on_way: continue
        found = {}
        for side in ("elevated", "ground"):
            best = min(((metres(nd, nodes[c]), c) for c in cand[side]), default=(None, None))
            if best[0] is not None and best[0] <= MAX_LINK_M: found[side] = best
        rec = {"elevator": n, "lat": nd["lat"], "lon": nd["lon"], "tags": nd["tags"],
               **{f"{s}_node": found[s][1] for s in found}, **{f"{s}_dist_m": round(found[s][0], 1) for s in found}}
        if len(found) < 2: unlinked.append(rec); continue
        rec["new_ways"] = []
        for side in ("elevated", "ground"):
            ways[next_way] = {"refs": [found[side][1], n], "tags": {"highway": "footway", "jaunt:connector": "elevator", "jaunt:side": side}}
            rec["new_ways"].append(next_way); next_way += 1
        links.append(rec)

    w = osmium.SimpleWriter(dst, overwrite=True)
    used = {r for x in ways.values() for r in x["refs"]} | {n for n, x in nodes.items() if x["tags"]}
    for n in sorted(used):
        x = nodes[n]; w.add_node(Node(id=n, location=(x["lon"], x["lat"]), tags=x["tags"]))
    for wid in sorted(ways):
        x = ways[wid]; w.add_way(Way(id=wid, nodes=x["refs"], tags=x["tags"]))
    w.close()
    json.dump({"cuts": cuts, "kept": kept, "elevator_links": links, "elevators_not_linked": unlinked},
              open(issues_path, "w"), indent=1)
    print(f"cuts {len(cuts)}  kept (connector/abutment) {len(kept)}  elevator links {len(links)}  orphan elevators left {len(unlinked)}")

if __name__ == "__main__":
    main(*sys.argv[1:4])
