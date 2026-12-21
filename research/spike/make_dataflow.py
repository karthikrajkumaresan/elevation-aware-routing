"""SPIKE: build docs/dataflow.html, a step-by-step view of the real data for test T2
(OSM -> ORS request/response -> our layer -> proposed API response). All JSON shown is captured, except the
last block, which is a proposed shape and is labelled so.

Usage: make_dataflow.py <dataflow_dir> <compare.json> <out.html>
"""
import html, json, sys

d, cmp_path, out = sys.argv[1:4]
J = lambda f: json.load(open(f"{d}/{f}"))
t2 = next(t for t in json.load(open(cmp_path))["tests"] if t["key"] == "T2")

def short_coords(resp, keep=3):
    r = json.loads(json.dumps(resp))
    c = r["features"][0]["geometry"]["coordinates"]
    r["features"][0]["geometry"]["coordinates"] = c[:keep] + [f"… {len(c) - keep} more [lon, lat] points …"]
    return r

def block(obj, marks=(), lang="json"):
    txt = obj if isinstance(obj, str) else json.dumps(obj, indent=2, ensure_ascii=False)
    h = html.escape(txt)
    for m in marks:
        h = h.replace(html.escape(m), f"<mark>{html.escape(m)}</mark>")
    return f'<pre class="{lang}">{h}</pre>'

def api(mode, t, resp):
    r = t[mode]
    out = {"mode": "2d" if mode == "baseline" else "elevation-aware",
           "origin": {"requested": list(t["origin"]), "routed_from": r["start"][::-1]},
           "destination": {"requested": list(t["destination"]), "routed_to": r["end"][::-1]},
           "distance_m": r["distance_m"],
           "geometry": {"type": "LineString", "coordinates": resp["features"][0]["geometry"]["coordinates"][:2] + ["…"]},
           "segments": [{"class": s["class"], "name": s["name"] or None, "length_m": s["length_m"], "osm_ways": s["ways"][:3] + (["…"] if len(s["ways"]) > 3 else [])} for s in r["segments"]],
           "elevation_profile": "not built yet (decision 3: elevation source)",
           "cues": r.get("draft_cues", []),
           "instructions": [s["instruction"] for g in resp["features"][0]["properties"]["segments"] for s in g["steps"]],
           "warnings": [{"type": "level_change_without_connector", "from": j["from"], "to": j["to"], "at": j["at"][::-1]} for j in r["jumps"]]}
    if mode == "aware":
        out["origin"]["snapped_level"], out["destination"]["snapped_level"] = t["levels"]
    return out

rb, ra = J("resp_baseline.json"), J("resp_aware.json")
P = dict(
    osm_deck=block(J("osm_ways.json")[0], ['"layer": "2"', '"area": "yes"', "8261123510", "8261123509"]),
    osm_hl=block({**J("osm_ways.json")[1], "nodes": J("osm_ways.json")[1]["nodes"][:4] + ["…"]}, ['"bridge": "viaduct"', '"layer": "2"']),
    osm_10th=block({**J("osm_10th.json")[0], "nodes": [n for n in J("osm_10th.json")[0]["nodes"] if n in (8261123509, 8261123510)] and J("osm_10th.json")[0]["nodes"]},
                   ["8261123510", "8261123509", '"highway": "primary"']),
    curl_b=block("curl -X POST http://127.0.0.1:8082/ors/v2/directions/foot-walking/geojson \\\n  -H 'Content-Type: application/json' \\\n  -d '" + json.dumps(J("req_baseline.json")) + "'", lang="sh"),
    resp_b=block(short_coords(rb), ['"Head north on High Line"', '"Turn right onto 10th Avenue"', '"distance": 314.0']),
    snap=block(J("snap.json"), ['"dist_m": 9.7', "974189985"]),
    cut=block(J("cut.json"), ["8261123509", "90000000000007"]),
    curl_a=block("curl -X POST http://127.0.0.1:8083/ors/v2/directions/foot-walking/geojson \\\n  -H 'Content-Type: application/json' \\\n  -d '" + json.dumps(J("req_aware.json")) + "'", lang="sh"),
    resp_a=block(short_coords(ra), ['"Head northeast"', '"distance": 287.7']),
    seg=block(J("segments.json"), ['"elevated-path"', '"street (roadway)"']),
    api_b=block(api("baseline", t2, rb), ['"level_change_without_connector"']),
    api_a=block(api("aware", t2, ra), ['"snapped_level": "ground"']),
)
tpl = open(__file__.replace("make_dataflow.py", "dataflow_template.html")).read()
for k, v in P.items(): tpl = tpl.replace("{{" + k + "}}", v)
open(out, "w").write(tpl)
print("wrote", out)
