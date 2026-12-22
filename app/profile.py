"""Elevation profile (D3) and segment classes (D4) of a route.

Classes: street | stairs | elevator | ramp | elevated-path | bridge | underpass.
- stairs, elevator, ramp: OSM connector ways.
- bridge, elevated-path: the way belongs to an elevated structure (app/structures.py decides which of the two).
- underpass: a tunnel or below-ground way, or a street stretch with an elevated way overhead.
- street: everything else at ground level, sidewalks, crossings and paths included.
"""
import math

from app.access import CONNECTORS, connector_kind
from app.osm import is_connector, level_class, metres
from app.structures import fix_name

STEP_M = 5.0
NOISE_M = 1.0          # rises and falls smaller than this are not counted as climbing
FOOT_HALF_WIDTH_M = 3.0
LANE_M = 3.5
MIN_UNDERPASS_M = 5.0  # shorter overlaps are map noise, e.g. a sidewalk that touches the edge of a deck
JOIN_UNDERPASS_M = 15.0
SHORT_PIECE_M = 25.0
JUMP_M = 2.0            # a step this high between two samples is not a path
UNNAMED = (None, "an elevated walkway", "an elevated road")


class RouteDetail:
    def __init__(self, net, access, heights):
        self.net, self.access, self.heights = net, access, heights
        self.over = self._overhead_index()
        self.street_names = {}

    def describe(self, coords, edges, changes):
        """coords [[lon, lat]], edges: way per edge, changes: AccessIndex.level_changes. -> (profile, segments, raw points)
        Each segment also carries "edges" (first, last route edge) for app/cues.py."""
        level = self.access.effective_levels(edges)
        along = [0.0]
        for (lo1, la1), (lo2, la2) in zip(coords, coords[1:]):
            along.append(along[-1] + metres(la1, lo1, la2, lo2))
        pts = self._points(coords, edges, level, along)
        spans = self._spans(coords, edges, level, along, changes)
        self._connectors(pts, changes)
        self._under_structures(pts, spans)
        profile = self._profile(pts)
        profile["doubtful"] = self._doubtful(pts, changes)
        return profile, self._segments(spans, pts), pts

    # ---------- heights
    def _points(self, coords, edges, level, along):
        """Samples along the route. A vertex between two ways gets one sample per way, so a sudden step from the
        deck to the street stays a step."""
        pts = []
        for k, w in enumerate(edges):
            (lo1, la1), (lo2, la2) = coords[k], coords[k + 1]
            d = along[k + 1] - along[k]
            n = max(1, math.ceil(d / STEP_M))
            for i in range(n + 1):
                f = i / n
                lat, lon = la1 + f * (la2 - la1), lo1 + f * (lo2 - lo1)
                z, src = self.heights.on_way(w, lat, lon, level[k] == "elevated") if w else (None, None)
                pts.append({"m": along[k] + f * d, "z": z, "source": src, "lat": lat, "lon": lon, "edge": k})
        return pts

    def _connectors(self, pts, changes):
        """On stairs and in elevators neither source measures the path, so go evenly from the height before to the
        height after. Landings between flights are inside the span."""
        for c in changes:
            if c["kind"] not in CONNECTORS:
                continue
            a, b = c["at_exact_m"], c["end_exact_m"]
            before = next((p for p in reversed(pts) if p["m"] <= a + 0.05 and p["z"] is not None
                           and not self._on_connector(p, c)), None)
            after = next((p for p in pts if p["m"] >= b - 0.05 and p["z"] is not None
                          and not self._on_connector(p, c)), None)
            inside = [p for p in pts if a - 0.05 <= p["m"] <= b + 0.05 and self._on_connector(p, c)]
            for p in inside:
                if before and after:
                    f = (p["m"] - a) / (b - a) if b > a else 1.0
                    p["z"] = before["z"] + min(max(f, 0), 1) * (after["z"] - before["z"])
                    p["source"] = "between levels"
            c["height_m"] = round(after["z"] - before["z"], 1) if before and after else None

    @staticmethod
    def _under_structures(pts, spans):
        """Under a bridge the terrain model is a guess: the bridge was cut out of it and the hole filled from its
        sides, abutments included. Go evenly between the terrain just before and just after instead."""
        for cls, _, a, b, e0, e1, _ in spans:
            if cls != "underpass":
                continue
            inside = [p for p in pts if a < p["m"] < b and e0 <= p["edge"] <= e1 and p["source"] == "terrain"]
            before = next((p for p in reversed(pts) if p["m"] <= a and p["z"] is not None), None)
            after = next((p for p in pts if p["m"] >= b and p["z"] is not None), None)
            if before and after and before["source"] == after["source"] == "terrain" and b > a:
                for p in inside:
                    p["z"] = before["z"] + (p["m"] - a) / (b - a) * (after["z"] - before["z"])
                    p["source"] = "filled"

    @staticmethod
    def _on_connector(p, c):
        return c["edge_from"] <= p["edge"] < c["edge_to"]

    @staticmethod
    def _doubtful(pts, changes):
        """Places where the height jumps although the path is walkable there. The survey behind the heights is from
        2014, so this is usually ground rebuilt since (Hudson Yards), or a retaining wall beside the path."""
        explained = [(c["at_exact_m"], c["end_exact_m"]) for c in changes if c["kind"] in (*CONNECTORS, "no-access")]
        out = []
        for p, q in zip(pts, pts[1:]):
            if p["z"] is None or q["z"] is None or abs(q["z"] - p["z"]) <= JUMP_M or q["m"] - p["m"] > 2 * STEP_M:
                continue
            if any(a - 1 <= q["m"] and p["m"] <= b + 1 for a, b in explained):
                continue
            out.append({"at_m": round(p["m"]), "jump_m": round(q["z"] - p["z"], 1),
                        "at": [round(p["lon"], 6), round(p["lat"], 6)]})
        return out

    @staticmethod
    def _profile(pts):
        out, last = [], None
        for p in pts:
            if last and abs(last["m"] - p["m"]) < 0.05 and (
                    p["z"] is None or last["z"] is not None and abs(last["z"] - p["z"]) < 0.3):
                continue  # the same spot at the same height, seen from the next way
            last = p
            out.append({"distance_m": round(p["m"], 1), "elevation_m": None if p["z"] is None else round(p["z"], 1),
                        "source": p["source"], "at": [round(p["lon"], 6), round(p["lat"], 6)]})
        zs = [p["z"] for p in pts if p["z"] is not None]
        up, down = climb(zs)
        return {"points": out, "ascent_m": round(up, 1), "descent_m": round(down, 1),
                "lowest_m": round(min(zs), 1) if zs else None, "highest_m": round(max(zs), 1) if zs else None}

    # ---------- segments
    def _spans(self, coords, edges, level, along, changes):
        """[class, name, from_m, to_m, first edge, last edge, way ids] in walking order, tidied."""
        flight = {}  # edge -> connector class, landings between flights included
        for c in changes:
            if c["kind"] in CONNECTORS:
                cls = None
                for k in range(c["edge_from"], c["edge_to"]):
                    w = edges[k]
                    if w and is_connector(self.net.ways[w]["tags"]):
                        cls = connector_kind(self.net.ways[w]["tags"])
                    flight[k] = cls
        runs = []
        for k, w in enumerate(edges):
            parts = [(flight[k], None, along[k], along[k + 1])] if flight.get(k) else \
                self._classify(coords, k, w, level[k], along)
            runs += [[cls, name, a, b, k, k, [w] if w else []] for cls, name, a, b in parts]
        return _tidy(runs)

    @staticmethod
    def _segments(spans, pts):
        out = []
        for cls, name, a, b, e0, e1, ws in spans:
            zs = [p["z"] for p in pts
                  if a - 0.05 <= p["m"] <= b + 0.05 and e0 <= p["edge"] <= e1 and p["z"] is not None]
            out.append({"class": cls, "name": name, "from_m": round(a, 1), "to_m": round(b, 1),
                        "length_m": round(b - a, 1), "way_ids": ws,
                        "start_elevation_m": round(zs[0], 1) if zs else None,
                        "end_elevation_m": round(zs[-1], 1) if zs else None, "edges": (e0, e1)})
        return out

    def _classify(self, coords, k, w, level, along):
        a, b = along[k], along[k + 1]
        if not w:
            return [("street", None, a, b)]
        t = self.net.ways[w]["tags"]
        name = fix_name(t.get("name"))
        if is_connector(t):
            return [(connector_kind(t), None, a, b)]
        if level == "elevated":
            s = self.heights.structures.get(w)
            (lon, lat) = coords[k]
            return [(s["kind"] if s else "elevated-path", name or self.access.structure_name(lat, lon), a, b)]
        if level == "below":
            return [("underpass", name, a, b)]
        return self._split_overhead(coords, k, w, name or self._street_of(w), a, b)

    def _street_of(self, w):
        """The street a sidewalk or crossing runs along: OSM names the road, not the sidewalk."""
        if w not in self.street_names:
            refs = self.net.ways[w]["refs"]
            nodes = [self.net.nodes[r] for r in (refs[0], refs[len(refs) // 2], refs[-1])]
            self.street_names[w] = self.access.street_along([(x["lat"], x["lon"]) for x in nodes])
        return self.street_names[w]

    def _split_overhead(self, coords, k, w, name, a, b):
        (lo1, la1), (lo2, la2) = coords[k], coords[k + 1]
        n = max(1, math.ceil((b - a) / 3.0))
        out = []
        for i in range(n):
            f = (i + 0.5) / n
            above = self._overhead(la1 + f * (la2 - la1), lo1 + f * (lo2 - lo1), w)
            cls, nm = ("underpass", above) if above else ("street", name)
            lo, hi = a + (b - a) * i / n, a + (b - a) * (i + 1) / n
            if out and out[-1][:2] == (cls, nm):
                out[-1] = (cls, nm, out[-1][2], hi)
            else:
                out.append((cls, nm, lo, hi))
        return out

    def _overhead_index(self):
        """Every way with something to walk or drive on overhead, roads included, with half its width."""
        idx = []
        for wid, w in self.net.ways.items():
            t = w["tags"]
            if level_class(t) != "elevated" or is_connector(t) or t.get("highway") in ("construction", "proposed"):
                continue
            if wid in self.heights.deck:  # measured: skip a "deck" that lies at street height
                g = sorted(self.heights._gaps(wid))
                if g and g[len(g) // 2] < 2.5:
                    continue
            try:
                lanes = float(t.get("lanes", 2))
            except ValueError:
                lanes = 2
            road = t["highway"] not in ("footway", "path", "pedestrian", "cycleway", "steps", "corridor")
            refs = w["refs"]
            line = [(self.net.nodes[r]["lat"], self.net.nodes[r]["lon"]) for r in refs]
            half = lanes * LANE_M / 2 if road else FOOT_HALF_WIDTH_M
            pad = (half + 1) / 80_000
            idx.append({"way": wid, "line": line, "half": half, "refs": set(refs),
                        "area": t.get("area") == "yes" and refs[0] == refs[-1],
                        "box": (min(p[0] for p in line) - pad, max(p[0] for p in line) + pad,
                                min(p[1] for p in line) - pad, max(p[1] for p in line) + pad),
                        "name": _whole_bridge(fix_name(t.get("name"))), "foot": wid in self.heights.structures})
        return idx

    def _overhead(self, lat, lon, w):
        """Name of what is overhead at a point ("an elevated road" if it has none), or None."""
        mine, found = set(self.net.ways[w]["refs"]), []
        for o in self.over:
            y0, y1, x0, x1 = o["box"]
            if not (y0 <= lat <= y1 and x0 <= lon <= x1) or mine & o["refs"]:
                continue
            if (o["area"] and _inside(lat, lon, o["line"])) or _dist(lat, lon, o["line"]) <= o["half"]:
                found.append(o)
        if not found:
            return None
        named = [o["name"] for o in found if o["name"]]
        if named:
            return sorted(named, key=lambda n: ("Bridge" not in n and n != "High Line", n))[0]
        o = found[0]
        return (self.access.structure_name(lat, lon, 30) if o["foot"] else None) or (
            "an elevated walkway" if o["foot"] else "an elevated road")


def _tidy(runs):
    """Merge equal neighbours and drop pieces too short to mean anything to a person walking."""
    def merge(rs):
        out = []
        for r in rs:
            if out and out[-1][:2] == r[:2]:
                last = out[-1]
                last[3], last[5] = r[3], r[5]
                last[6] = last[6] + [w for w in r[6] if w not in last[6]]
            else:
                out.append([*r[:6], list(r[6])])
        return out

    def size(r):
        return r[3] - r[2]

    runs = merge(runs)
    # a short gap of street between two pieces under one structure (two carriageways, a hole in the deck)
    for a, g, b in zip(runs, runs[1:], runs[2:]):
        if g[0] == "street" and a[0] == b[0] == "underpass" and size(g) < JOIN_UNDERPASS_M:
            g[0], g[1] = "underpass", a[1]
    runs = merge(runs)
    for i, r in enumerate(runs):
        if r[0] == "underpass" and size(r) < MIN_UNDERPASS_M:
            nb = next((runs[j] for j in (i - 1, i + 1) if 0 <= j < len(runs) and runs[j][0] == "street"), None)
            if nb:
                r[0], r[1] = "street", nb[1]
    runs = merge(runs)
    # an unnamed deck beside a named one (a bridge and its slip roads) is one thing to walk under
    for a, b in list(zip(runs, runs[1:])) + list(zip(runs[1:], runs))[::-1]:
        if a[0] == b[0] == "underpass" and b[1] in UNNAMED and a[1] not in UNNAMED:
            b[1] = a[1]
    runs = merge(runs)
    # short pieces of the same group (street corners; an unnamed bit of deck) take the longer neighbour's label
    for group in ({"street"}, {"bridge", "elevated-path"}):
        while True:
            short = [(size(r), i) for i, r in enumerate(runs) if r[0] in group and size(r) < SHORT_PIECE_M and any(
                0 <= j < len(runs) and runs[j][0] in group for j in (i - 1, i + 1))]
            if not short:
                break
            i = min(short)[1]
            nb = max((runs[j] for j in (i - 1, i + 1) if 0 <= j < len(runs) and runs[j][0] in group), key=size)
            runs[i][0], runs[i][1] = nb[0], nb[1]
            runs = merge(runs)
    # a few metres of street between an underpass and stairs (the foot of the stairs, e.g. way 277885768 at
    # W 14th St) is still under the deck: no street run of its own
    for i, r in enumerate(runs):
        nbs = [runs[j] for j in (i - 1, i + 1) if 0 <= j < len(runs)]
        under = next((n for n in nbs if n[0] == "underpass"), None)
        if r[0] == "street" and size(r) < MIN_UNDERPASS_M and under and all(n[0] != "street" for n in nbs):
            r[0], r[1] = "underpass", under[1]
    return merge(runs)


def turning_points(zs, noise):
    """Indices of the start, the significant highs and lows, and the end of a height series."""
    if not zs:
        return []
    out, lo, hi, trend = [0], 0, 0, 0
    for i, z in enumerate(zs):
        if z > zs[hi]:
            hi = i
        if z < zs[lo]:
            lo = i
        if trend >= 0 and zs[hi] - z >= noise:   # falling from a high
            if trend > 0 or hi > 0:
                out.append(hi)
            trend, lo = -1, i
        elif trend <= 0 and z - zs[lo] >= noise:  # rising from a low
            if trend < 0 or lo > 0:
                out.append(lo)
            trend, hi = 1, i
    last = hi if trend > 0 else lo if trend < 0 else len(zs) - 1
    for i in (last, len(zs) - 1):
        if i > out[-1]:
            out.append(i)
    return out


def climb(zs):
    idx = turning_points(zs, NOISE_M)
    steps = [zs[b] - zs[a] for a, b in zip(idx, idx[1:])]
    return sum(s for s in steps if s > 0), -sum(s for s in steps if s < 0)


def _whole_bridge(name):
    """From below it is all one bridge: "Brooklyn Bridge Bicycle Path" -> "Brooklyn Bridge"."""
    for part in (" Promenade", " Bicycle Path"):
        if name and name.endswith("Bridge" + part):
            return name[:-len(part)]
    return name


def _dist(lat, lon, line):
    cos, best = math.cos(math.radians(lat)), math.inf
    xy = [((lo - lon) * 111_320 * cos, (la - lat) * 111_320) for la, lo in line]
    for (ax, ay), (bx, by) in zip(xy, xy[1:]):
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        k = 0.0 if L2 == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / L2))
        best = min(best, math.hypot(ax + k * dx, ay + k * dy))
    return best


def _inside(lat, lon, ring):
    inside = False
    for (y1, x1), (y2, x2) in zip(ring, ring[1:]):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside
