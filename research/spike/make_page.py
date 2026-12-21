"""SPIKE: build docs/spike-compare.html from compare.json + the raw/fixed PBFs (self-contained, no map tiles).

Usage: make_page.py <raw.pbf> <fixed.pbf> <compare.json> <out.html>
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from osmdata import load
from preprocess import is_connector, level_class

NOTES = {
 "T1": "Both modes stay on the deck. The baseline passes through area 279829745, which has no <code>layer</code> tag, so per-way tags call 8 m of the deck \"street\" and flag a false level jump. The aware run cut that area off the deck, so its route stays on tagged deck ways.",
 "T2": "<b>The key case.</b> The start is on the street at 10th Ave &amp; W 17th St. The baseline snaps it onto the High Line deck, then drops onto 10th Avenue through area 277945780 (red ✕ marks the two cut nodes). Elevation-aware snaps to the sidewalk and stays at street level.",
 "T3": "A street-to-street trip. The baseline ends with \"Arrive at High Line\": it climbs onto the deck through the same 10th Avenue join. Elevation-aware ends on the street corner.",
 "T4": "Both modes cross the Brooklyn Bridge the same way (it's correct in OSM). The segment strip shows a <b>classification problem</b>: OSM tags only the spans over streets as <code>bridge=yes</code>. The approach sections between them aren't tagged, so per-way rules flip bridge ↔ street. That is decision 4's job.",
 "T5": "Control case: walking under the bridge. Both stay at street level. Nothing should change, and nothing does.",
 "T6": "Entering the High Line mid-route from W 14th St. Both use the same real stairs. The difference is the cue: \"Take the stairs up to High Line\".",
}

def main(raw_pbf, fixed_pbf, cmp_path, out):
    data = json.load(open(cmp_path))
    nodes, ways = load(raw_pbf)
    fnodes, fways = load(fixed_pbf)
    bg = []
    for wid, w in ways.items():
        t = w.get("tags", {}); h = t.get("highway")
        if not h or h in ("construction", "proposed"): continue
        if h == "steps": c = "stairs"
        elif is_connector(t): c = "connector"
        elif level_class(t) == "elevated": c = "deck"
        elif h in ("footway", "path", "pedestrian", "cycleway", "corridor", "living_street"): c = "foot"
        else: c = "road"
        bg.append([c, [[round(nodes[r]["lat"], 6), round(nodes[r]["lon"], 6)] for r in w["refs"]], wid, t.get("name", "")])
    links = [[[round(fnodes[r]["lat"], 6), round(fnodes[r]["lon"], 6)] for r in w["refs"]]
             for wid, w in fways.items() if w["tags"].get("jaunt:connector") == "elevator"]
    issues = data["issues"]
    payload = {"tests": data["tests"], "bg": bg, "links": links,
               "cuts": [{"lat": c["lat"], "lon": c["lon"], "node": c["node"],
                         "elev": [f'{w["id"]} {w.get("name") or ""} ({w["highway"]}{", area" if w.get("area") else ""})' for w in c["elevated_ways"]],
                         "ground": [f'{w["id"]} {w.get("name") or ""} ({w["highway"]})' for w in c["ground_ways"]]} for c in issues["cuts"]],
               "elevators": [{"lat": e["lat"], "lon": e["lon"], "id": e["elevator"]} for e in issues["elevator_links"]],
               "notes": NOTES}
    html = open(os.path.join(os.path.dirname(__file__), "page_template.html")).read()
    open(out, "w").write(html.replace("/*__DATA__*/null", json.dumps(payload, separators=(",", ":"))))
    print(f"wrote {out} ({os.path.getsize(out)//1024} KB)")

if __name__ == "__main__":
    main(*sys.argv[1:5])
