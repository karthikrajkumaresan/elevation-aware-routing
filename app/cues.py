"""Navigation cues (decision D5): fixed templates filled only with facts from the route.

Four kinds, merged with the ORS turns in walking order:
- level:     take the stairs / elevator / ramp, step onto or off a deck, or an impossible step (2d only);
- structure: which deck or bridge you are on, and for how far;
- slope:     a climb or descent of at least SLOPE_MIN_M that keeps going for at least SLOPE_MIN_LENGTH_M;
- underpass: you pass below a structure and stay on the street.
"""
from app.profile import turning_points

SLOPE_MIN_M = 4.0
SLOPE_MIN_LENGTH_M = 80.0
SLOPE_MIN_GRADE = 0.015
MIN_STRUCTURE_M = 30.0
THE = ("High Line", "Bridge", "Promenade", "Path", "Drive", "Expressway")  # names said with "the"
ORDER = {"level": 0, "structure": 1, "slope": 2, "underpass": 3, "turn": 4}


def the(name):
    return f"the {name}" if name.endswith(THE) else name


def build(pts, segments, changes, steps):
    """pts, segments: from app/profile.py. steps: the ORS instructions."""
    cues = []

    def add(at, kind, text, **extra):
        cues.append({"at_m": round(at), "type": kind, "text": text, **extra})

    for c in changes:
        h = c.get("height_m")
        text = c["text"]
        if c["direction"] and h is not None and abs(h) >= 1.5 and c["kind"] != "no-access":
            text += f" You go {'up' if h > 0 else 'down'} about {abs(h):.0f} m."
        add(c["at_m"], "level", text, level_change=c["n"])

    for s in segments:
        if s["class"] in ("bridge", "elevated-path") and s["length_m"] >= MIN_STRUCTURE_M:
            where = the(s["name"]) if s["name"] else ("the footbridge" if s["class"] == "bridge" else "the elevated walkway")
            slope = next(iter(_slopes(pts, s, s)), None)
            text = f"Continue along {where} for {dist(s['length_m'])}."
            if slope and slope["from_m"] - s["from_m"] <= 60:
                text += " " + slope_text(slope)
            add(s["from_m"], "structure", text)
        elif s["class"] == "underpass":
            what = the(s["name"]) if s["name"] else None
            add(s["from_m"], "underpass", f"You pass under {what}. Stay on the street." if what
                else "The path goes through an underpass.")

    # slopes: per stretch on one level, so stairs are not announced twice
    for a, b, on_structure in _stretches(segments):
        for sl in _slopes(pts, a, b):
            if not (on_structure and sl["from_m"] - a["from_m"] <= 60):  # else it is part of the structure cue
                add(sl["from_m"], "slope", slope_text(sl))

    spans = [(c["at_m"], c["end_m"]) for c in changes if c["way_ids"]]
    at = 0.0
    for s in steps:
        if not any(a < at < b for a, b in spans):  # turns between flights of stairs only add noise
            add(at, "turn", s["text"] if s["text"].endswith(".") else s["text"] + ".")
        at += s["distance_m"]
    return sorted(cues, key=lambda c: (c["at_m"], ORDER[c["type"]]))


def _stretches(segments):
    """[(first segment, last segment, on a structure)] between stairs, elevators, ramps and changes of level."""
    out = []
    for s in segments:
        if s["class"] in ("stairs", "elevator", "ramp"):
            out.append(None)
            continue
        up = s["class"] in ("bridge", "elevated-path")
        if out and out[-1] and out[-1][2] == up:
            out[-1] = (out[-1][0], s, up)
        else:
            out.append((s, s, up))
    return [x for x in out if x]


def _slopes(pts, first, last):
    seg = [p for p in pts if first["from_m"] - 0.05 <= p["m"] <= last["to_m"] + 0.05 and p["z"] is not None
           and first["edges"][0] <= p["edge"] <= last["edges"][1] and p["source"] != "between levels"]
    idx = turning_points([p["z"] for p in seg], SLOPE_MIN_M)
    out = []
    for i, j in zip(idx, idx[1:]):
        dz = seg[j]["z"] - seg[i]["z"]
        if abs(dz) < SLOPE_MIN_M:
            continue
        # leave out the flat part before and after: from the first to the last 5 % of the climb
        run = seg[i:j + 1]
        start = next(k for k, p in enumerate(run) if abs(p["z"] - run[0]["z"]) >= 0.05 * abs(dz))
        end = next(k for k, p in enumerate(run) if abs(p["z"] - run[0]["z"]) >= 0.95 * abs(dz))
        first_p, last_p = run[max(0, start - 1)], run[end]
        a, b, dz = first_p["m"], last_p["m"], last_p["z"] - first_p["z"]
        if b - a >= SLOPE_MIN_LENGTH_M and abs(dz) / (b - a) >= SLOPE_MIN_GRADE:
            out.append({"from_m": a, "to_m": b, "dz": dz, "grade": abs(dz) / (b - a)})
    return out


def slope_text(s):
    verb = "climbs" if s["dz"] > 0 else "goes down"
    how = "gradually" if s["grade"] < 0.05 else "steadily" if s["grade"] < 0.08 else "steeply"
    return f"The path {verb} {how} ahead: about {abs(s['dz']):.0f} m over the next {dist(s['to_m'] - s['from_m'])}."


def dist(m):
    return f"{m / 1000:.1f} km" if m >= 950 else f"{max(10, round(m / 10) * 10)} m"
