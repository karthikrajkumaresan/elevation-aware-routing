"""Fix an OSM extract before ORS builds its graph (decision D2, option A).

1. Classify each highway way: connector, elevated, below or ground (app/osm.py).
2. Cut illegal joins. A node shared by an elevated non-connector way and a ground/below non-connector way
   is split, and the elevated ways get a copy of the node, UNLESS
     - a connector way or a highway=elevator node is at that node, or
     - it is an abutment: the node is an end of both ways and neither way is closed (bridge ends meet the street).
     - or measured heights show the deck is at street height there (app/heights.py, at_street_height).
   overrides.yaml can force a decision for a node: `cut` or `keep`.
   Before this, ways OSM shows as street level but that were measured at deck height are marked elevated.
3. Link orphan elevators. A highway=elevator node on no way gets one footway link to the nearest elevated
   node and one to the nearest ground pedestrian node, each within MAX_LINK_M.

Every cut, kept join and link is written to issues.json with its OSM IDs and whether a person has reviewed it.

Usage: python -m app.prep <in.pbf> <out.pbf> <issues.json> [overrides.yaml] [heights.json.gz]
"""
import json
import sys

import osmium
import yaml
from osmium.osm.mutable import Node, Way

from app.heights import Heights
from app.osm import is_connector, level_class, load, metres

MAX_LINK_M = 25.0
NEW_ID_BASE = 90_000_000_000_000  # ids we create; far above current OSM ids
PED_GROUND = {"footway", "path", "pedestrian", "living_street", "corridor", "cycleway"}


def load_overrides(path):
    if not path:
        return {}
    data = yaml.safe_load(open(path)) or {}
    out = {}
    for j in data.get("joins", []):
        if j["decision"] not in ("cut", "keep"):
            raise ValueError(f"overrides: node {j['node']}: decision must be cut or keep")
        out[int(j["node"])] = j
    return out


def fix(nodes, ways, overrides, heights=None):
    """Apply steps 2 and 3 in place. heights is optional: without it, only the OSM tags are used.
    Returns the issues report."""
    missing_tags = []
    if heights:
        for wid, ev in heights.untagged_decks().items():
            ways[wid]["tags"]["jaunt:level"] = "elevated"
            missing_tags.append({"way": wid, "name": ways[wid]["tags"].get("name"), **ev,
                                 "reason": "tagged as street level in OSM, measured at deck height"})
        heights.refresh()
    ways_by_node = {}
    for wid, w in ways.items():
        for r in set(w["refs"]):
            ways_by_node.setdefault(r, []).append(wid)

    def ends(wid):
        r = ways[wid]["refs"]
        return set() if r[0] == r[-1] else {r[0], r[-1]}

    def summary(wid, keys):
        return {"id": wid, **{k: ways[wid]["tags"].get(k) for k in keys}}

    cuts, kept, next_id = [], [], NEW_ID_BASE
    for n, wids in sorted(ways_by_node.items()):
        if len(wids) < 2:
            continue
        tags = {w: ways[w]["tags"] for w in wids}
        elev = [w for w in wids if not is_connector(tags[w]) and level_class(tags[w]) == "elevated"]
        other = [w for w in wids if not is_connector(tags[w]) and level_class(tags[w]) != "elevated"]
        if not elev or not other:
            continue
        info = {"node": n, "lat": nodes[n]["lat"], "lon": nodes[n]["lon"],
                "elevated_ways": [summary(w, ("highway", "name", "bridge", "layer", "area")) for w in elev],
                "ground_ways": [summary(w, ("highway", "name", "layer", "tunnel", "area")) for w in other]}

        override = overrides.get(n)
        if override:
            info["review"] = {k: override.get(k) for k in ("decision", "reason", "source", "checked_by")}
            do_cut = override["decision"] == "cut"
        elif any(is_connector(t) for t in tags.values()) or nodes[n]["tags"].get("highway") == "elevator":
            kept.append({**info, "reason": "connector at node"})
            continue
        elif any(n in ends(e) and n in ends(g) for e in elev for g in other):
            kept.append({**info, "reason": "abutment (end-to-end continuation)"})
            continue
        elif heights and (ev := heights.at_street_height(n, elev)):
            kept.append({**info, "reason": "measured: deck is at street height here", "heights": ev})
            continue
        else:
            info["review"] = None  # rule decision, not yet checked by a person
            do_cut = True

        if not do_cut:
            kept.append({**info, "reason": "override: keep"})
            continue
        info["heights"] = heights.gap_at(n, elev) if heights else None
        new = next_id
        next_id += 1
        nodes[new] = {"lat": nodes[n]["lat"], "lon": nodes[n]["lon"], "tags": {}}
        for w in elev:
            ways[w]["refs"] = [new if r == n else r for r in ways[w]["refs"]]
        cuts.append({**info, "new_node_for_elevated": new})

    # Orphan elevators: a highway=elevator node that no way uses.
    on_way = {r for w in ways.values() for r in w["refs"]}
    candidates = {"elevated": set(), "ground": set()}
    for w in ways.values():
        t = w["tags"]
        if is_connector(t) or "highway" not in t:
            continue
        c = level_class(t)
        if c == "elevated":
            candidates["elevated"].update(w["refs"])
        elif c == "ground" and t["highway"] in PED_GROUND and t.get("foot") != "no":
            candidates["ground"].update(w["refs"])

    links, unlinked = [], []
    for n, nd in sorted(nodes.items()):
        if nd["tags"].get("highway") != "elevator" or n in on_way:
            continue
        found = {}
        for side in ("elevated", "ground"):
            best = min(((metres(nd["lat"], nd["lon"], nodes[c]["lat"], nodes[c]["lon"]), c) for c in candidates[side]),
                       default=None)
            if best and best[0] <= MAX_LINK_M:
                found[side] = best
        rec = {"elevator": n, "lat": nd["lat"], "lon": nd["lon"], "tags": nd["tags"],
               **{f"{s}_node": found[s][1] for s in found},
               **{f"{s}_dist_m": round(found[s][0], 1) for s in found}}
        if len(found) < 2:
            rec["reason"] = f"no elevated and ground node both within {MAX_LINK_M:.0f} m"
            unlinked.append(rec)
            continue
        rec["new_ways"] = []
        for side in ("elevated", "ground"):
            ways[next_id] = {"refs": [found[side][1], n],
                             "tags": {"highway": "footway", "jaunt:connector": "elevator", "jaunt:side": side}}
            rec["new_ways"].append(next_id)
            next_id += 1
        links.append(rec)

    unused = sorted(set(overrides) - {c["node"] for c in cuts} - {k["node"] for k in kept})
    return {"cuts": cuts, "missing_level_tags": missing_tags, "kept": kept, "elevator_links": links, "elevators_not_linked": unlinked,
            "overrides_not_matched": unused,
            "summary": {"cuts": len(cuts), "cuts_reviewed": sum(1 for c in cuts if c["review"]),
                        "cuts_measured_apart": sum(1 for c in cuts if (c["heights"] or {}).get("gap_m", 0) >= 2.5),
                        "kept": len(kept), "missing_level_tags": len(missing_tags), "elevator_links": len(links), "elevators_not_linked": len(unlinked)}}


def write_pbf(nodes, ways, path):
    w = osmium.SimpleWriter(path, overwrite=True)
    used = {r for x in ways.values() for r in x["refs"]} | {n for n, x in nodes.items() if x["tags"]}
    for n in sorted(used):
        x = nodes[n]
        w.add_node(Node(id=n, location=(x["lon"], x["lat"]), tags=x["tags"]))
    for wid in sorted(ways):
        x = ways[wid]
        w.add_way(Way(id=wid, nodes=x["refs"], tags=x["tags"]))
    w.close()


def main(src, dst, issues_path, overrides_path=None, heights_path=None):
    nodes, ways = load(src)
    ways = {k: v for k, v in ways.items() if "highway" in v["tags"]}
    heights = Heights(heights_path, nodes, ways) if heights_path else None
    report = fix(nodes, ways, load_overrides(overrides_path), heights)
    write_pbf(nodes, ways, dst)
    with open(issues_path, "w") as f:
        json.dump(report, f, indent=1)
    s = report["summary"]
    print(f"prep: {s['cuts']} joins cut ({s['cuts_reviewed']} reviewed, {s['cuts_measured_apart']} measured apart), {s['kept']} kept, "
          f"{s['missing_level_tags']} missing level tags, "
          f"{s['elevator_links']} elevators linked, {s['elevators_not_linked']} not linked -> {dst}")
    if report["overrides_not_matched"]:
        print(f"prep: WARNING overrides for nodes not found as level joins: {report['overrides_not_matched']}")


if __name__ == "__main__":
    main(*sys.argv[1:6])
