"""SPIKE (throwaway): run every test through baseline ORS (raw data, raw points) and aware ORS
(preprocessed data, level-aware snapped points), then classify route segments (draft) and derive
draft level-change cues. Writes one JSON for the comparison page.

Usage: compare.py <raw.pbf> <fixed.pbf> <issues.json> <out.json>
"""
import json, math, os, re, sys, urllib.request
from collections import defaultdict
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from osmdata import load
from preprocess import is_connector, level_class
from tests import TESTS, LEVELS

BASELINE, AWARE = "http://127.0.0.1:8082/ors", "http://127.0.0.1:8083/ors"
NOT_WALKABLE = {"motorway", "motorway_link", "trunk", "trunk_link", "construction", "proposed", "raceway", "bus_guideway"}
ROADS = {"primary", "primary_link", "secondary", "secondary_link", "tertiary", "tertiary_link", "residential",
         "unclassified", "service", "living_street", "trunk", "trunk_link"}
BRIDGE_NAME = re.compile(r"Broo(kl|lk|ky)l?yn Bridge|Brookyln Bridge", re.I)

def xy(lat, lon, lat0):
    return lon * 111_320 * math.cos(math.radians(lat0)), lat * 111_320

class Net:
    def __init__(self, pbf):
        self.nodes, ways = load(pbf)
        self.ways = {k: v for k, v in ways.items() if "highway" in v["tags"]}
        self.node_ways, self.grid = defaultdict(set), defaultdict(list)
        for wid, w in self.ways.items():
            for r in w["refs"]:
                self.node_ways[r].add(wid)
                n = self.nodes[r]; self.grid[(round(n["lat"], 4), round(n["lon"], 4))].append(r)

    def candidates(self, lat, lon):
        """All OSM nodes within 1 m (split nodes share a position, so there can be two)."""
        out = []
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for r in self.grid[(round(lat, 4) + dy * 1e-4, round(lon, 4) + dx * 1e-4)]:
                    n = self.nodes[r]
                    d = math.hypot((n["lat"] - lat) * 111_320, (n["lon"] - lon) * 111_320 * math.cos(math.radians(lat)))
                    if d < 1.0: out.append(r)
        return out

    def snap(self, lat, lon, level):
        """Nearest point on a walkable, non-connector way of the requested level class."""
        px, py = xy(lat, lon, lat)
        best = None
        for wid, w in self.ways.items():
            t = w["tags"]
            if t["highway"] in NOT_WALKABLE or t.get("foot") == "no" or t.get("access") in ("no", "private") or is_connector(t):
                continue
            if (level_class(t) == "elevated") != (level == "elevated"): continue
            for a, b in zip(w["refs"], w["refs"][1:]):
                A, B = self.nodes[a], self.nodes[b]
                if abs(A["lat"] - lat) > 0.003 and abs(B["lat"] - lat) > 0.003: continue
                ax, ay = xy(A["lat"], A["lon"], lat); bx, by = xy(B["lat"], B["lon"], lat)
                dx, dy = bx - ax, by - ay; L2 = dx * dx + dy * dy
                k = 0 if L2 == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L2))
                qx, qy = ax + k * dx, ay + k * dy; d = math.hypot(px - qx, py - qy)
                if best is None or d < best[0]:
                    best = (d, A["lat"] + k * (B["lat"] - A["lat"]), A["lon"] + k * (B["lon"] - A["lon"]), wid)
        return {"lat": best[1], "lon": best[2], "way": best[3], "dist_m": round(best[0], 1)}

def seg_class(t):
    h = t.get("highway")
    if t.get("jaunt:connector") == "elevator" or h == "elevator": return "elevator"
    if h == "steps": return "stairs"
    if t.get("ramp") == "yes": return "ramp"
    lc = level_class(t)
    if lc == "elevated": return "bridge" if BRIDGE_NAME.search(t.get("name", "")) else "elevated-path"
    if lc == "below": return "underpass"
    if h in ROADS: return "street (roadway)"
    return "street"

LEVEL_OF = {"elevated-path": "elevated", "bridge": "elevated", "underpass": "below",
            "street": "ground", "street (roadway)": "ground"}

def ors(base, o, d):
    body = json.dumps({"coordinates": [[o[1], o[0]], [d[1], d[0]]], "instructions": True}).encode()
    req = urllib.request.Request(f"{base}/v2/directions/foot-walking/geojson", data=body, headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=60))["features"][0]

def analyse(net, feat):
    coords = feat["geometry"]["coordinates"]
    cands = [net.candidates(c[1], c[0]) for c in coords]
    segs = []
    for i in range(len(coords) - 1):
        common = sorted({w for a in cands[i] for b in cands[i + 1] for w in net.node_ways[a] & net.node_ways[b]})
        # ORS inserts virtual vertices only at snapped ends; interior vertices are OSM nodes, so a shared way exists
        wid = common[0] if common else (segs[-1]["ways"] and next(iter(segs[-1]["ways"])) if segs and not cands[i + 1] else None)
        t = net.ways[wid]["tags"] if wid else {}
        cls = seg_class(t) if wid else "unknown"
        name = t.get("name", "")
        L = math.hypot((coords[i + 1][1] - coords[i][1]) * 111_320,
                       (coords[i + 1][0] - coords[i][0]) * 111_320 * math.cos(math.radians(coords[i][1])))
        if segs and segs[-1]["class"] == cls and segs[-1]["name"] == name:
            segs[-1]["coords"].append(coords[i + 1]); segs[-1]["length_m"] += L; segs[-1]["ways"].add(wid)
        else:
            segs.append({"class": cls, "name": name, "ways": {wid}, "coords": [coords[i], coords[i + 1]], "length_m": L,
                         "level": LEVEL_OF.get(cls)})
    # the first/last partial edges (ORS cuts into a way at the snapped point) belong to the neighbouring segment
    for i_end, i_nb in ((0, 1), (-1, -2)):
        if len(segs) > 1 and segs[i_end]["class"] == "unknown":
            e = segs.pop(i_end)
            nb = segs[0] if i_end == 0 else segs[-1]
            nb["coords"] = (e["coords"][:-1] + nb["coords"]) if i_end == 0 else (nb["coords"] + e["coords"][1:])
            nb["length_m"] += e["length_m"]
    for s in segs: s["ways"] = sorted(w for w in s["ways"] if w); s["length_m"] = round(s["length_m"])
    # impossible jumps: level changes between consecutive non-connector segments with no stairs/elevator/ramp between
    jumps, last = [], None
    for s in segs:
        if s["level"] is None: last = None if s["class"] in ("stairs", "elevator", "ramp") else last; continue
        if last and last["level"] != s["level"]:
            jumps.append({"at": s["coords"][0], "from": f'{last["class"]} {last["name"]}'.strip(), "to": f'{s["class"]} {s["name"]}'.strip()})
        last = s
    return segs, jumps

def draft_cues(segs):
    cues, prev_level = [], None
    for i, s in enumerate(segs):
        nxt = next((x for x in segs[i + 1:] if x["level"]), None)
        if s["class"] in ("stairs", "elevator", "ramp"):
            frm, to = prev_level, nxt["level"] if nxt else None
            direction = "up" if (frm, to) in (("ground", "elevated"), ("below", "ground")) else "down" if (frm, to) in (("elevated", "ground"), ("ground", "below")) else ""
            where = (nxt["name"] or ("street level" if to == "ground" else "the upper level")) if nxt else "your destination"
            if to == "ground": where = "street level"
            what = {"stairs": "the stairs", "elevator": "the elevator", "ramp": "the ramp"}[s["class"]]
            cues.append(f"Take {what} {direction} to {where}.".replace("  ", " "))
        elif s["class"] in ("elevated-path", "bridge") and prev_level != "elevated":
            cues.append(f"You're now on {s['name'] or 'an elevated walkway'}" + (" (bridge)." if s["class"] == "bridge" else "."))
        elif s["level"] == "ground" and prev_level == "elevated":
            cues.append("You're back at street level.")
        if s["level"]: prev_level = s["level"]
    return cues

def main(raw_pbf, fixed_pbf, issues_path, out_path):
    raw, fixed = Net(raw_pbf), Net(fixed_pbf)
    results = []
    for name, o, d in TESTS:
        key = name.split()[0]
        lv = LEVELS[key]
        so, sd = fixed.snap(*o, lv[0]), fixed.snap(*d, lv[1])
        fb = ors(BASELINE, o, d)
        fa = ors(AWARE, (so["lat"], so["lon"]), (sd["lat"], sd["lon"]))
        segs_b, jumps_b = analyse(raw, fb)
        segs_a, jumps_a = analyse(fixed, fa)
        def steps(f): return [f'{s["instruction"]} ({round(s["distance"])} m)' for g in f["properties"]["segments"] for s in g["steps"]]
        results.append({"key": key, "name": name, "origin": o, "destination": d, "levels": lv,
            "baseline": {"distance_m": round(fb["properties"]["summary"]["distance"]), "start": fb["geometry"]["coordinates"][0],
                         "end": fb["geometry"]["coordinates"][-1], "segments": segs_b, "jumps": jumps_b, "instructions": steps(fb)},
            "aware": {"distance_m": round(fa["properties"]["summary"]["distance"]), "snap": [so, sd],
                      "start": fa["geometry"]["coordinates"][0], "end": fa["geometry"]["coordinates"][-1],
                      "segments": segs_a, "jumps": jumps_a, "instructions": steps(fa), "draft_cues": draft_cues(segs_a)}})
        print(f"{key}: baseline {results[-1]['baseline']['distance_m']} m, jumps {len(jumps_b)} | aware {results[-1]['aware']['distance_m']} m, jumps {len(jumps_a)}")
        print("   baseline classes:", " > ".join(f"{s['class']}({s['length_m']})" for s in segs_b))
        print("   aware classes:   ", " > ".join(f"{s['class']}({s['length_m']})" for s in segs_a))
        print("   draft cues:", results[-1]["aware"]["draft_cues"])
    json.dump({"tests": results, "issues": json.load(open(issues_path))}, open(out_path, "w"), default=list)

if __name__ == "__main__":
    main(*sys.argv[1:5])
