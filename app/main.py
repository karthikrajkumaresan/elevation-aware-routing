"""HTTP API: POST /route with mode 2d or elevation-aware.

- 2d: stock ORS on the raw OSM extract, with the points as given. The honest baseline.
- elevation-aware: the same stock ORS on the fixed extract (app/prep.py), with each end first placed on
  the user's level (app/level.py). If the level can't be worked out, the reply asks instead of guessing.

Coordinates in requests are [lat, lon]. GeoJSON in replies is [lon, lat], as GeoJSON requires.
"""
import json
import math
import os
from contextlib import asynccontextmanager
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from app import cues, ors
from app.access import AccessIndex
from app.heights import Heights
from app.level import DESTINATION_RADII, ORIGIN_RADII, Ambiguous, LevelError, Resolved, resolve
from app.network import Network
from app.profile import RouteDetail
from app.osm import is_walkable, level_class, metres
from app.scenarios import SCENARIOS

RAW_PBF = os.environ.get("RAW_PBF", "data/area.osm.pbf")
FIXED_PBF = os.environ.get("FIXED_PBF", "work/fixed.osm.pbf")
HEIGHTS = os.environ.get("HEIGHTS", "data/heights.json.gz")
ISSUES_JSON = os.environ.get("ISSUES_JSON", "work/issues.json")
ORS_RAW_URL = os.environ.get("ORS_RAW_URL", "http://127.0.0.1:8082/ors")
ORS_AWARE_URL = os.environ.get("ORS_AWARE_URL", "http://127.0.0.1:8083/ors")
AWARE_SNAP_RADIUS_M = 5  # the point we pass is already on a way, so ORS must not move it far
AWARE_RETRY_RADIUS_M = 30
STATIC = os.path.join(os.path.dirname(__file__), "static")
AREA_MARGIN_DEG = 0.01  # about 1 km around each mapped area; points farther out are refused before any lookup
AREA_GAP_DEG = 0.005  # a gap in node latitudes this wide (about 550 m) separates two mapped areas

state = {}


@asynccontextmanager
async def lifespan(_app):
    state["raw"], state["fixed"] = Network(RAW_PBF), Network(FIXED_PBF)
    state["areas"] = _areas(state["fixed"])
    with open(ISSUES_JSON) as f:
        state["issues"] = json.load(f)
    # The raw network is only used to describe the 2d route. It gets the same level corrections, so that a 2d
    # route is judged by where the ways really are, not by the tag OSM is missing.
    for x in state["issues"]["missing_level_tags"]:
        state["raw"].ways[x["way"]]["tags"]["jaunt:level"] = "elevated"
    points = None  # both networks use the ids of the access points found in the fixed one
    for k in ("fixed", "raw"):
        net = state[k]
        heights = Heights(HEIGHTS, net.nodes, net.ways)
        state[f"access_{k}"] = AccessIndex(net, points=points, heights=heights)
        points = state[f"access_{k}"].points
        state[f"detail_{k}"] = RouteDetail(net, state[f"access_{k}"], heights)
    state["overlay"] = _overlay(state["fixed"], state["issues"], state["access_fixed"].points)
    yield


app = FastAPI(title="Elevation-aware pedestrian routing", version="0.1.0", lifespan=lifespan)

LatLon = tuple[float, float]


class RouteRequest(BaseModel):
    origin: LatLon = Field(description="[lat, lon] of the start; for a phone, its current GPS position")
    destination: LatLon = Field(description="[lat, lon] of the end, as picked on a map or from search")
    mode: Literal["2d", "elevation-aware"] = "elevation-aware"
    origin_level: Optional[Literal["ground", "elevated"]] = Field(
        None, description="the user's level, if known; e.g. the user answered the question in an earlier reply")
    destination_level: Optional[Literal["ground", "elevated"]] = None
    preference: Literal["recommended", "shortest"] = Field(
        "recommended", description="ORS weighting, same for both modes: recommended (ORS default) or shortest")
    track: Optional[list[LatLon]] = Field(
        None, max_length=500, description="recent positions before the origin, [lat, lon], oldest first")
    when_unsure: Literal["ask", "nearest"] = Field(
        "ask", description="when both levels are near a point and nothing else settles it: ask (reply with "
                           "level_ambiguous) or nearest (route from/to the exact point, on the nearest way)")

    @field_validator("origin", "destination")
    @classmethod
    def in_range(cls, v):
        if not (-90 <= v[0] <= 90 and -180 <= v[1] <= 180):
            raise ValueError("expected [lat, lon]")
        return v


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/", include_in_schema=False)
def ui():
    return FileResponse(os.path.join(STATIC, "index.html"))


@app.get("/api")
def index():
    return {"service": app.title, "ui": "GET /", "route": "POST /route", "docs": "/docs",
            "data_issues": "GET /issues", "overlay": "GET /overlay", "scenarios": "GET /scenarios",
            "health": "GET /health"}


@app.get("/scenarios")
def scenarios():
    return SCENARIOS


@app.get("/access-points")
def access_points():
    """Every place to get between a deck and the street: stairs, elevators, ramps, with OSM IDs."""
    return state["access_fixed"].points


@app.get("/place")
def place(lat: float, lon: float):
    """A readable name for a point, for the map page's From and To boxes: the streets at the corner,
    else the nearest named path. Names come from OSM."""
    _check_area((lat, lon))
    acc = state["access_fixed"]
    streets = acc.near_streets(lat, lon, 60)
    if streets:
        return {"name": " & ".join(streets), "streets": streets}
    near = state["fixed"].nearest_by_level(lat, lon, 100)
    named = sorted((x for x in near.values() if x.get("name")), key=lambda x: x["dist_m"])
    return {"name": named[0]["name"] if named else None, "streets": []}


@app.get("/overlay")
def overlay():
    """GeoJSON for the map: elevated walkways, stairs, elevators, our elevator links and the joins we cut."""
    return state["overlay"]


@app.get("/health")
def health():
    status = {"ors_raw": ors.healthy(ORS_RAW_URL), "ors_aware": ors.healthy(ORS_AWARE_URL)}
    if not all(status.values()):
        raise HTTPException(503, status)
    return status


@app.get("/sources")
def sources():
    """Where the heights come from."""
    return state["detail_fixed"].heights.meta


@app.get("/issues")
def issues():
    """Every join cut, join kept and elevator linked by preprocessing, with OSM IDs and review status."""
    return state["issues"]


@app.post("/route")
def route(req: RouteRequest):
    _check_trip(req)
    if req.mode == "2d":
        return _baseline(req)
    return _aware(req)


def _areas(net):
    """Boxes around the parts of the extract, plus AREA_MARGIN_DEG. The extract is two areas (High Line, Brooklyn
    Bridge) with no data between them: split where the nodes' latitudes leave a gap wider than AREA_GAP_DEG."""
    pts = sorted((x["lat"], x["lon"]) for x in net.nodes.values())
    groups, cur = [], [pts[0]]
    for a, b in zip(pts, pts[1:]):
        if b[0] - a[0] > AREA_GAP_DEG:
            groups.append(cur)
            cur = []
        cur.append(b)
    groups.append(cur)
    m = AREA_MARGIN_DEG
    return [(g[0][0] - m, g[-1][0] + m, min(p[1] for p in g) - m, max(p[1] for p in g) + m) for g in groups]


def _check_area(*points):
    """Refuse points outside the mapped areas (and NaN or infinity) before any lookup, and trips between two areas
    the data does not join. The nearby-way search grows with 1/cos(latitude): a point near a pole would keep a
    worker busy for hours."""
    inside = []
    for lat, lon in points:
        boxes = {i for i, (s, n, w, e) in enumerate(state["areas"])
                 if math.isfinite(lat) and math.isfinite(lon) and s <= lat <= n and w <= lon <= e}
        if not boxes:
            raise HTTPException(422, f"{lat}, {lon} is outside the map data, which covers the High Line and the "
                                     "Brooklyn Bridge in New York")
        inside.append(boxes)
    return inside


def _check_trip(req):
    origin, destination, *_ = _check_area(req.origin, req.destination, *(req.track or ()))
    if not origin & destination:
        raise HTTPException(422, "The start and end are in different parts of the map data (around the High Line "
                                 "and around the Brooklyn Bridge). They are not joined, so there is no walking route.")


def _baseline(req):
    feat = _call(ORS_RAW_URL, req.origin, req.destination, None, req.preference)
    ends = [_end_report("origin", req.origin, None, feat, 0, state["raw"]),
            _end_report("destination", req.destination, None, feat, -1, state["raw"])]
    return _collection("2d", feat, ends, [], state["detail_raw"])


def _aware(req):
    net = state["fixed"]
    try:
        o = resolve(net, *req.origin, requested=req.origin_level, track=req.track, radii=ORIGIN_RADII)
        d = resolve(net, *req.destination, requested=req.destination_level, radii=DESTINATION_RADII)
    except LevelError as e:
        raise HTTPException(422, str(e))
    if req.when_unsure == "nearest":
        o, d = _nearest(o), _nearest(d)

    asks = [{"end": end, "question": r.question(end), "answer_with": f"{end}_level",
             "options": [{"level": lvl, "name": x.get("nearby_name"), "distance_m": x["dist_m"]}
                         for lvl, x in sorted(r.options.items(), key=lambda kv: kv[1]["dist_m"])]}
            for end, r in (("origin", o), ("destination", d)) if isinstance(r, Ambiguous)]
    if asks:
        return {"mode": "elevation-aware", "level_ambiguous": True, "ask": asks,
                "note": "Not routed: the level could not be worked out from the position"
                        + ("" if req.track else " (no track was sent)")
                        + ". Ask the user, then call again with the *_level field set."}

    ends = (o.snap["lat"], o.snap["lon"]), (d.snap["lat"], d.snap["lon"])
    far = []
    try:
        feat = ors.route(ORS_AWARE_URL, *ends, AWARE_SNAP_RADIUS_M, req.preference)
    except ors.OrsError as e:
        if e.status != 422:
            raise HTTPException(e.status, str(e))
        # the nearest way is not in the ORS graph (it leaves out some ways and unconnected bits): look further
        feat = _call(ORS_AWARE_URL, *ends, AWARE_RETRY_RADIUS_M, req.preference)
        far = [f"a start or end had no routable path within {AWARE_SNAP_RADIUS_M} m, so one up to "
               f"{AWARE_RETRY_RADIUS_M} m away was used"]
    ends = [_end_report("origin", req.origin, o, feat, 0, net),
            _end_report("destination", req.destination, d, feat, -1, net)]
    warnings = far + [f"origin: {w}" for w in o.warnings] + [f"destination: {w}" for w in d.warnings]
    for e in ends:
        got = e["properties"]["snapped_to"]["level"]
        if got and got != e["properties"]["level"]:
            warnings.append(f"ORS placed the {e['properties']['role']} on a {e['properties']['snapped_to']['level']} "
                            f"way, not on the {e['properties']['level']} way we chose")
    return _collection("elevation-aware", feat, ends, warnings, state["detail_fixed"])


def _nearest(r):
    """An ambiguous end placed on the way nearest the exact point; the other level is named in the detail."""
    if not isinstance(r, Ambiguous):
        return r
    (lvl, snap), *others = sorted(r.options.items(), key=lambda kv: kv[1]["dist_m"])
    other = ", ".join(f"{o} way {x['dist_m']} m away" for o, x in others)
    return Resolved(lvl, "nearest way", snap, f"nearest way to the point is {lvl} ({snap['dist_m']} m); "
                                               f"also near: {other}", [], also_near={o: x for o, x in others})


def _call(base, origin, destination, radius, preference):
    try:
        return ors.route(base, origin, destination, radius, preference)
    except ors.OrsError as e:
        raise HTTPException(e.status, str(e))


def _end_report(role, given, resolved, feat, idx, net):
    """Where the route really starts or ends, and on which level that is."""
    lon, lat = feat["geometry"]["coordinates"][idx]
    at = net.nearest_by_level(lat, lon, 1.5)
    lvl = min(at, key=lambda k: at[k]["dist_m"]) if at else None
    snapped = {"level": lvl, "way_id": at[lvl]["way_id"] if lvl else None, "name": at[lvl]["name"] if lvl else None}
    if not at:
        # ORS (2d) may also end on a road we don't count as walkable, e.g. 12th Avenue (highway=trunk) in T8
        acc = state["access_raw"] if net is state["raw"] else state["access_fixed"]
        near = sorted((d, w) for w, d in acc._ways_near(lat, lon, 1.5))
        if near:
            t = net.ways[near[0][1]]["tags"]
            snapped = {"level": level_class(t), "way_id": near[0][1], "name": t.get("name")}
    props = {
        "role": role,
        "given": list(given),
        "moved_m": round(metres(given[0], given[1], lat, lon), 1),
        "snapped_to": snapped,
        "level": resolved.level if resolved else None,
        "level_source": resolved.source if resolved else "not considered in 2d mode",
        "level_detail": resolved.detail if resolved else None,
        "also_near": [{"level": lvl_, "distance_m": x["dist_m"], "name": x.get("nearby_name") or x.get("name")}
                      for lvl_, x in (resolved.also_near.items() if resolved else [])],
    }
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": props}


def _collection(mode, feat, ends, warnings, detail):
    p, coords = feat["properties"], feat["geometry"]["coordinates"]
    steps = [{"text": s["instruction"], "distance_m": round(s["distance"], 1)}
             for seg in p.get("segments", []) for s in seg.get("steps", [])]
    # start and end at one place: ORS gives a single position, not a valid GeoJSON LineString (needs two)
    geometry = feat["geometry"] if len(coords) > 1 else {"type": "LineString", "coordinates": [coords[0], coords[0]]}
    line = {"type": "Feature", "geometry": geometry,
            "properties": {"role": "route", "mode": mode, "distance_m": round(p["summary"]["distance"], 1),
                           "duration_s": round(p["summary"]["duration"])}}
    edges = detail.access.match(coords)
    changes = detail.access.level_changes(coords, edges)
    profile, segments, pts = detail.describe(coords, edges, changes)
    spoken = cues.build(pts, segments, changes, steps)
    segments = [{k: v for k, v in s.items() if k != "edges"} for s in segments]
    changes = [{k: v for k, v in c.items() if k not in ("at_exact_m", "end_exact_m", "edge_from", "edge_to")}
               for c in changes]
    if any(c["kind"] == "no-access" for c in changes):
        warnings = warnings + ["the route changes level where there are no stairs or elevator (see level_changes)"]
    if profile["doubtful"]:
        spots = ", ".join(f"{x['at_m']} m" for x in profile["doubtful"])
        warnings = warnings + [f"heights are doubtful at {spots}: they jump where the path is walkable; the height "
                               "survey is from 2014 and the place may have been rebuilt since"]
    return {"type": "FeatureCollection", "mode": mode, "level_ambiguous": False,
            "features": [line, *ends], "elevation_profile": profile, "segments": segments, "cues": spoken,
            "level_changes": changes, "instructions": steps, "warnings": warnings}


def _overlay(net, issues, access_points):
    feats = []
    for wid, w in net.ways.items():
        t = w["tags"]
        if not is_walkable(t):
            continue
        if t.get("jaunt:connector"):
            kind = "elevator-link"
        elif t.get("highway") == "steps":
            kind = "stairs"
        elif t.get("highway") == "elevator":
            kind = "elevator"
        elif t.get("ramp") == "yes" or "conveying" in t:
            kind = "ramp"
        elif level_class(t) == "elevated":
            kind = "elevated"
        else:
            continue
        feats.append({"type": "Feature",
                      "geometry": {"type": "LineString",
                                   "coordinates": [[net.nodes[r]["lon"], net.nodes[r]["lat"]] for r in w["refs"]]},
                      "properties": {"kind": kind, "way_id": wid, "name": t.get("name"),
                                     **{k: t[k] for k in ("layer", "bridge", "level") if k in t}}})
    for n, x in net.nodes.items():
        if x["tags"].get("highway") == "elevator":
            feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [x["lon"], x["lat"]]},
                          "properties": {"kind": "elevator", "node_id": n, "name": x["tags"].get("name"),
                                         "level": x["tags"].get("level")}})
    for a in access_points:
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [a["lon"], a["lat"]]},
                      "properties": {**{k: v for k, v in a.items() if k not in ("lat", "lon", "kind")},
                                     "kind": "access", "ap_kind": a["kind"]}})
    for c in issues["cuts"]:
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [c["lon"], c["lat"]]},
                      "properties": {"kind": "cut", "node_id": c["node"], "reviewed": bool(c.get("review")),
                                     "elevated": [w["name"] or w["highway"] for w in c["elevated_ways"]],
                                     "ground": [w["name"] or w["highway"] for w in c["ground_ways"]]}})
    return {"type": "FeatureCollection", "features": feats}
