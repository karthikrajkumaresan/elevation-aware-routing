"""Access points (stairs and elevators between a deck and the street) and the level changes on a route.

Access point: a connected group of connector ways (steps, elevator, ramp, conveyor, the elevator links
added by prep) or a highway=elevator node, that touches an elevated way and a ground way. Stairs that only
link ground to ground (e.g. building or subway stairs) or deck to deck are not access points.

Level changes on a route: the route geometry is matched back to OSM ways (ORS returns no way IDs), then
every place where the level changes is reported:
- stairs / elevator / ramp: through a connector, with direction up or down;
- at-grade: a deck way continues end to end into a ground way (e.g. the Brooklyn Bridge approach ramps);
- no-access: the level changes at a node with no connector and no end-to-end continuation. Physically
  impossible; this is the failure the elevation-aware mode removes.
"""
import math
from collections import defaultdict

from app.heights import SAME_HEIGHT_M
from app.osm import is_connector, is_walkable, level_class, metres
from app.structures import fix_name

ROADS = {"primary", "primary_link", "secondary", "secondary_link", "tertiary", "tertiary_link",
         "residential", "unclassified", "living_street", "pedestrian"}
RANK = {"below": 0, "ground": 1, "elevated": 2}


def connector_kind(tags):
    if tags.get("highway") == "elevator" or tags.get("jaunt:connector") == "elevator":
        return "elevator"
    if tags.get("highway") == "steps":
        return "stairs"
    return "ramp"


class AccessIndex:
    def __init__(self, net, points=None, heights=None):
        """points: reuse the access points of another index (the 2d network uses the fixed network's ids)."""
        self.net = net
        self.heights = heights  # optional: tells a level join from an impossible step where the tags can't
        self.points = points if points is not None else self._find(net)

    # ---------- naming
    def near_streets(self, lat, lon, radius_m=50, corner_m=120):
        """The street nearest a point and, if one crosses it, the cross street at the nearest corner,
        e.g. ["West 16th Street", "10th Avenue"]. A corner is an OSM node the two streets share, so two
        parallel streets (West 18th and West 19th, both near a mid-block point) are never named together."""
        names = {}
        for wid, d in self._ways_near(lat, lon, radius_m):
            n = self._road_name(wid)
            if n:
                names[n] = min(d, names.get(n, d))
        if not names:
            return []
        first = min(names, key=lambda n: (names[n], n))
        best = None
        for node in self.net.nodes_near(lat, lon, corner_m):
            here = {self._road_name(w) for w in self.net.ways_by_node.get(node, ())} - {None}
            if first not in here or len(here) < 2:
                continue
            x = self.net.nodes[node]
            d = metres(lat, lon, x["lat"], x["lon"])
            for other in here - {first}:
                if best is None or (d, other) < best:
                    best = (d, other)
        return [first, best[1]] if best else [first]

    def _road_name(self, wid):
        t = self.net.ways[wid]["tags"]
        if t.get("highway") in ROADS and t.get("name") and level_class(t) == "ground":
            return fix_name(t["name"])
        return None

    def street_along(self, points, radius_m=40):
        """The road that runs closest to all of the points: what a sidewalk belongs to. points: [(lat, lon)]"""
        near = []
        for lat, lon in points:
            d = {}
            for wid, m in self._ways_near(lat, lon, radius_m):
                t = self.net.ways[wid]["tags"]
                if t.get("highway") in ROADS and t.get("name") and level_class(t) == "ground":
                    d[fix_name(t["name"])] = min(m, d.get(fix_name(t["name"]), m))
            near.append(d)
        common = set.intersection(*map(set, near)) if near else set()
        return min(common, key=lambda n: (max(d[n] for d in near), n)) if common else None

    def structure_name(self, lat, lon, radius_m=60):
        best = None
        for wid, d in self._ways_near(lat, lon, radius_m):
            t = self.net.ways[wid]["tags"]
            if t.get("name") and level_class(t) == "elevated" and not is_connector(t) and is_walkable(t):
                if best is None or d < best[0]:
                    best = (d, fix_name(t["name"]))
        return best[1] if best else None

    def _ways_near(self, lat, lon, radius_m):
        found = {}
        cos = math.cos(math.radians(lat))
        for wid, w in self._candidates(lat, lon, radius_m):
            refs = w["refs"]
            d = min(_seg_dist(lat, lon, self.net.nodes[a], self.net.nodes[b], cos) for a, b in zip(refs, refs[1:])) \
                if len(refs) > 1 else metres(lat, lon, self.net.nodes[refs[0]]["lat"], self.net.nodes[refs[0]]["lon"])
            if d <= radius_m:
                found[wid] = d
        return found.items()

    def _candidates(self, lat, lon, radius_m):
        seen = set()
        for n in self.net.nodes_near(lat, lon, radius_m + 150):  # ways whose nodes are within reach
            for wid in self.net.ways_by_node.get(n, ()):
                if wid not in seen:
                    seen.add(wid)
                    yield wid, self.net.ways[wid]

    # ---------- access points
    def _structure_names(self, net, min_m=200):
        """Names of elevated walkways at least min_m long in total (High Line, Brooklyn Bridge Promenade...)."""
        total = defaultdict(float)
        for w in net.ways.values():
            t = w["tags"]
            if t.get("name") and level_class(t) == "elevated" and not is_connector(t) and is_walkable(t):
                r = w["refs"]
                total[fix_name(t["name"])] += sum(metres(net.nodes[a]["lat"], net.nodes[a]["lon"],
                                                         net.nodes[b]["lat"], net.nodes[b]["lon"]) for a, b in zip(r, r[1:]))
        return {n for n, m in total.items() if m >= min_m}

    def _find(self, net):
        self.structures = self._structure_names(net)
        conn = [w for w, x in net.ways.items() if is_connector(x["tags"]) and is_walkable(x["tags"])]
        parent = {w: w for w in conn}

        def root(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        conn_nodes = {r for w in conn for r in net.ways[w]["refs"]}
        # landings: short walkable ways between two flights (both ends on connectors)
        landings = set()
        for w, x in net.ways.items():
            r, t = x["refs"], x["tags"]
            if (not is_connector(t) and is_walkable(t) and r[0] != r[-1] and r[0] in conn_nodes and r[-1] in conn_nodes
                    and sum(metres(net.nodes[a]["lat"], net.nodes[a]["lon"], net.nodes[b]["lat"], net.nodes[b]["lon"])
                            for a, b in zip(r, r[1:])) < LANDING_M):
                landings.add(w)
        conn = conn + sorted(landings)
        parent.update({w: w for w in landings})
        by_node = defaultdict(list)
        for w in conn:
            for r in net.ways[w]["refs"]:
                by_node[r].append(w)
        for ws in by_node.values():
            for w in ws[1:]:
                parent[root(w)] = root(ws[0])
        groups = defaultdict(list)
        for w in conn:
            groups[root(w)].append(w)

        points = []
        for ws in groups.values():
            nodes = {r for w in ws for r in net.ways[w]["refs"]}
            touch = self._touching(nodes, landings)
            if "elevated" in touch and ("ground" in touch or "below" in touch):
                ws = [w for w in ws if w not in landings]
                kind = _kind({connector_kind(net.ways[w]["tags"]) for w in ws})
                tags = {}
                for w in ws:
                    tags.update({k: v for k, v in net.ways[w]["tags"].items() if k in ("wheelchair", "level", "name")})
                elev_nodes = [n for n in nodes if n in touch["elevated"]]
                elevators = [n for n in nodes if net.nodes[n]["tags"].get("highway") == "elevator"]
                for n in elevators:
                    tags.update({k: v for k, v in net.nodes[n]["tags"].items() if k in ("wheelchair", "level", "name")})
                points.append(self._point(kind, ws, elevators, touch, elev_nodes, tags))

        # elevators mapped as a node where a deck way and a ground way meet
        in_groups = {r for p in points for r in p["node_ids"]}
        for n, x in net.nodes.items():
            if x["tags"].get("highway") != "elevator" or n in in_groups:
                continue
            touch = self._touching({n})
            if "elevated" in touch and ("ground" in touch or "below" in touch):
                tags = {k: v for k, v in x["tags"].items() if k in ("wheelchair", "level", "name")}
                points.append(self._point("elevator", [], [n], touch, [n], tags))
        for i, p in enumerate(sorted(points, key=lambda p: (-p["lat"], p["lon"]))):
            p["id"] = f"AP{i + 1}"
        return points

    def _name_at(self, nodes):
        for n in nodes:
            for w in self.net.ways_by_node.get(n, ()):
                name = fix_name(self.net.ways[w]["tags"].get("name"))
                if name in self.structures:
                    return name
        return None

    def _touching(self, nodes, landings=frozenset()):
        """Level -> nodes in `nodes` where a walkable non-connector way of that level is attached.

        A short ground way (< DECK_APPROACH_M) that leads straight onto an elevated way counts as the deck
        side: at the Brooklyn end of the bridge OSM tags the top landing of the stairs as street level."""
        net = self.net
        touch = defaultdict(set)
        for n in nodes:
            for w in net.ways_by_node.get(n, ()):
                t = net.ways[w]["tags"]
                if w in landings or is_connector(t) or not is_walkable(t):
                    continue
                lvl = level_class(t)
                if lvl == "ground" and self._leads_onto_deck(w, n):
                    lvl = "elevated"
                touch[lvl].add(n)
        return touch

    def _leads_onto_deck(self, w, from_node):
        net = self.net
        r = net.ways[w]["refs"]
        if r[0] == r[-1] or from_node not in (r[0], r[-1]):
            return False
        length = sum(metres(net.nodes[a]["lat"], net.nodes[a]["lon"], net.nodes[b]["lat"], net.nodes[b]["lon"])
                     for a, b in zip(r, r[1:]))
        if length >= DECK_APPROACH_M:
            return False
        other = r[-1] if from_node == r[0] else r[0]
        return any(level_class(net.ways[x]["tags"]) == "elevated" and not is_connector(net.ways[x]["tags"])
                   and is_walkable(net.ways[x]["tags"]) for x in net.ways_by_node.get(other, ()) if x != w)

    def _point(self, kind, ways, elevators, touch, elev_nodes, tags):
        net = self.net
        lower = touch.get("ground") or touch.get("below")
        bottom = net.nodes[sorted(lower)[0]]
        top = net.nodes[sorted(elev_nodes)[0]]
        where = net.nodes[elevators[0]] if elevators else bottom
        return {"kind": kind, "lat": where["lat"], "lon": where["lon"],
                "structure": self.structure_name(top["lat"], top["lon"]) or self._name_at(elev_nodes),
                "near": self.near_streets(where["lat"], where["lon"]),
                "way_ids": sorted(w for w in ways), "node_ids": sorted(elevators) if not ways else
                sorted({r for w in ways for r in net.ways[w]["refs"]}),
                "elevator_nodes": sorted(elevators),
                "added_by_prep": any("jaunt:connector" in net.ways[w]["tags"] for w in ways),
                "wheelchair": tags.get("wheelchair"), "osm_name": tags.get("name"), "osm_level": tags.get("level")}

    # ---------- level changes on a route
    def level_changes(self, coords, edges=None):
        """coords: route geometry [[lon, lat], ...]. Returns the list of level changes along it."""
        net = self.net
        edges = edges if edges is not None else self.match(coords)
        along = [0.0]
        for (lo1, la1), (lo2, la2) in zip(coords, coords[1:]):
            along.append(along[-1] + metres(la1, lo1, la2, lo2))
        level = self.effective_levels(edges)

        changes, i, n = [], 0, len(edges)
        prev = None  # (level, way) of the last non-connector edge
        while i < n:
            w = edges[i]
            if not w:
                i += 1
                continue
            if is_connector(net.ways[w]["tags"]):
                j, ws = i, []
                while j < n and edges[j] and is_connector(net.ways[edges[j]]["tags"]):
                    ws.append(edges[j])
                    j += 1
                k = next((x for x in range(j, n) if edges[x] and not is_connector(net.ways[edges[x]]["tags"])), None)
                after = (level[k], edges[k]) if k is not None else None
                frm, to = (prev[0] if prev else None), (after[0] if after else None)
                direction = ("up" if RANK[to] > RANK[frm] else "down") if frm and to and frm != to else None
                changes.append(self._change(_kind({connector_kind(net.ways[x]["tags"]) for x in ws}), direction,
                                            frm, to, list(dict.fromkeys(ws)), coords, along, i, j,
                                            prev[1] if prev else None, after[1] if after else None))
                prev = after or prev  # the connector already explains the change
                i = j
                continue
            if prev and prev[0] != level[i]:
                node = self._shared_node(prev[1], w)
                level_join = (node is not None and self._abutment(node, prev[1], w)) or self._same_height(
                    coords[i], prev[1], prev[0], w, level[i])
                if level_join and "elevated" not in (prev[0], level[i]):
                    prev = (level[i], w)  # e.g. onto a crossing tagged layer=-1: nothing a walker would notice
                    i += 1
                    continue
                kind = "elevator" if self._is_elevator(node) else "at-grade" if level_join else "no-access"
                direction = "up" if RANK[level[i]] > RANK[prev[0]] else "down"
                changes.append(self._change(kind, direction, prev[0], level[i], [], coords, along, i, i,
                                            prev[1], w, node))
            prev = (level[i], w)
            i += 1
        changes = _merge_flights(changes)
        for k, c in enumerate(changes):
            c["n"] = k + 1
            c["text"] = describe(c)
        return changes

    def effective_levels(self, edges):
        """Level per edge. A run of consecutive same-named ways with no connector inside counts as one
        structure: if any way in it is elevated, all of it is. On the Brooklyn Bridge only the spans over
        streets are tagged bridge=yes, so without this the promenade flips between bridge and street."""
        net = self.net
        level = [level_class(net.ways[w]["tags"]) if w else None for w in edges]
        i, n = 0, len(edges)
        while i < n:
            w = edges[i]
            name = fix_name(net.ways[w]["tags"].get("name")) if w else None
            if not w or not name or is_connector(net.ways[w]["tags"]):
                i += 1
                continue
            j = i
            while j < n and edges[j] and not is_connector(net.ways[edges[j]]["tags"]) \
                    and fix_name(net.ways[edges[j]]["tags"].get("name")) == name:
                j += 1
            if "elevated" in level[i:j]:
                level[i:j] = ["elevated"] * (j - i)
            i = j
        return level

    def _change(self, kind, direction, frm, to, ways, coords, along, i, j, way_before, way_after, node=None):
        net = self.net
        lon, lat = coords[i]
        upper_way = way_after if to == "elevated" else way_before if frm == "elevated" else None
        structure = None
        if upper_way:
            structure = fix_name(net.ways[upper_way]["tags"].get("name")) or self.structure_name(lat, lon)
        ground_way = way_after if to == "ground" else way_before if frm == "ground" else None
        ground_name = fix_name(net.ways[ground_way]["tags"].get("name")) if ground_way else None
        ap = self._access_point_at(ways, node)
        return {"kind": kind, "direction": direction, "from": frm, "to": to,
                "at": [lon, lat], "end": list(coords[min(j, len(coords) - 1)]),
                "at_m": round(along[i]), "end_m": round(along[min(j, len(along) - 1)]),
                "at_exact_m": along[i], "end_exact_m": along[min(j, len(along) - 1)], "edge_from": i, "edge_to": j,
                "structure": structure, "street": ground_name,
                "near": self.near_streets(lat, lon), "way_ids": ways,
                "way_before": way_before, "way_after": way_after, "node": node,
                "access_point": ap["id"] if ap else None,
                "wheelchair": ap["wheelchair"] if ap else None}

    def _access_point_at(self, ways, node=None):
        s = set(ways)
        return next((p for p in self.points if s & set(p["way_ids"]) or node in p["elevator_nodes"]), None)

    def _shared_node(self, a, b):
        common = set(self.net.ways[a]["refs"]) & set(self.net.ways[b]["refs"])
        return min(common) if common else None

    def _is_elevator(self, node):
        """An elevator mapped as one node, with a deck way and a street way ending at it."""
        return node is not None and self.net.nodes[node]["tags"].get("highway") == "elevator"

    def _same_height(self, at, way_a, level_a, way_b, level_b):
        """Measured: the two ways are at one height where they meet, e.g. where a ramp has come down to the street."""
        if not self.heights:
            return False
        za, zb = (self.heights.on_way(w, at[1], at[0], lvl == "elevated")[0]
                  for w, lvl in ((way_a, level_a), (way_b, level_b)))
        return za is not None and zb is not None and abs(za - zb) < SAME_HEIGHT_M

    def _abutment(self, node, a, b):
        def end_of(w):
            r = self.net.ways[w]["refs"]
            return r[0] != r[-1] and node in (r[0], r[-1])
        return end_of(a) and end_of(b)

    def _length_between(self, w, a, b):
        """Shortest length along a way between two of its nodes (both ways round, if it is closed)."""
        net, refs = self.net, self.net.ways[w]["refs"]
        if a == b:
            return math.inf
        steps = [metres(net.nodes[p]["lat"], net.nodes[p]["lon"], net.nodes[q]["lat"], net.nodes[q]["lon"])
                 for p, q in zip(refs, refs[1:])]
        ia, ib = [i for i, r in enumerate(refs) if r == a], [i for i, r in enumerate(refs) if r == b]
        best = min(sum(steps[min(i, j):max(i, j)]) for i in ia for j in ib)
        return min(best, sum(steps) - best) if refs[0] == refs[-1] else best

    def match(self, coords):
        """Way id for each edge of the route (None where it can't be matched)."""
        net = self.net
        cands = [net.nodes_at(lat, lon) for lon, lat in coords]
        edges, last = [], None
        for k in range(len(coords) - 1):
            common = {w for a in cands[k] for b in cands[k + 1]
                      for w in net.ways_by_node.get(a, ()) & net.ways_by_node.get(b, ())
                      if _adjacent(net.ways[w]["refs"], a, b)}
            if not common:
                # ORS leaves out vertices on nearly straight stretches, so the two nodes can be further apart on
                # the way. Accept it if the way between them is no longer than the straight line, give or take.
                (lo1, la1), (lo2, la2) = coords[k], coords[k + 1]
                d = metres(la1, lo1, la2, lo2)
                common = {w for a in cands[k] for b in cands[k + 1]
                          for w in net.ways_by_node.get(a, ()) & net.ways_by_node.get(b, ())
                          if self._length_between(w, a, b) <= 1.05 * d + 1.5}
            w = last if last in common else (min(common) if common else None)
            edges.append(w)
            last = w or last
        # the partial edges at each end (ORS cuts into a way at the snapped point) take their neighbour's way
        for k in range(len(edges)):
            if edges[k] is None:
                nb = next((e for e in edges[k + 1:] if e), None) if k == 0 else edges[k - 1]
                (lo1, la1), (lo2, la2) = coords[k], coords[k + 1]
                if k == 0 or k == len(edges) - 1 or metres(la1, lo1, la2, lo2) < 1:  # or a repeated vertex
                    edges[k] = nb
        return edges


LANDING_M = 30        # a walkable way this short between two flights is a landing
DECK_APPROACH_M = 40  # a ground way this short that leads straight onto a deck counts as the deck side
CONNECTORS = ("stairs", "elevator", "ramp", "stairs and elevator")
MERGE_M = 20  # flights of stairs with landings between them count as one


def _merge_flights(changes):
    out = []
    for c in changes:
        p = out[-1] if out else None
        if p and p["kind"] in CONNECTORS and c["kind"] in CONNECTORS and c["at_m"] - p["end_m"] <= MERGE_M:
            p["way_ids"] += [w for w in c["way_ids"] if w not in p["way_ids"]]
            for key in ("end", "end_m", "end_exact_m", "edge_to", "way_after"):
                p[key] = c[key]
            p["flights"] = p.get("flights", 1) + 1
            if p["kind"] != c["kind"]:
                p["kind"] = "stairs and elevator" if {p["kind"], c["kind"]} <= {"stairs", "elevator", "stairs and elevator"} else p["kind"]
            p["direction"] = p["direction"] or c["direction"]
            p["to"] = c["to"] if c["direction"] else p["to"]
            p["access_point"] = p["access_point"] or c["access_point"]
        else:
            out.append(c)
    return out


def describe(c):
    """One plain-English line for a level change. Facts only: the kind, direction and names from OSM."""
    street = c["street"] if c["street"] and c["street"] != c["structure"] else None
    near_names = [n for n in c["near"] if n != street]
    near = f" near {' & '.join(near_names)}" if near_names else ""
    up_name = c["structure"] or "the elevated walkway"
    up_name = f"the {up_name}" if c["structure"] in ("High Line", "Brooklyn Bridge Promenade") else up_name
    down_name = f"street level ({street})" if street else "street level"
    if c["kind"] == "no-access":
        if c["direction"] == "down":
            return f"Not possible: steps off {up_name} onto {street or 'the street'}{near}, with no stairs or elevator."
        return f"Not possible: steps from {street or 'the street'} straight onto {up_name}{near}, with no stairs or elevator."
    if c["kind"] == "at-grade":
        return (f"Onto {up_name}{near}, at street level with no steps." if c["direction"] == "up"
                else f"Off {up_name}{near}, at street level with no steps.")
    what = {"stairs": "the stairs", "elevator": "the elevator", "ramp": "the ramp",
            "stairs and elevator": "the stairs or elevator"}[c["kind"]]
    if c["direction"] == "up":
        return f"Take {what} up to {up_name}{near}."
    if c["direction"] == "down":
        return f"Take {what} down to {down_name}{near}."
    return f"Take {what}{near} (same level at both ends)."


def _kind(kinds):
    if {"stairs", "elevator"} <= kinds:
        return "stairs and elevator"
    return "elevator" if "elevator" in kinds else "stairs" if "stairs" in kinds else "ramp"


def _adjacent(refs, a, b):
    return any((x == a and y == b) or (x == b and y == a) for x, y in zip(refs, refs[1:]))


def _seg_dist(lat, lon, A, B, cos):
    ax, ay = (A["lon"] - lon) * 111_320 * cos, (A["lat"] - lat) * 111_320
    bx, by = (B["lon"] - lon) * 111_320 * cos, (B["lat"] - lat) * 111_320
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    k = 0.0 if L2 == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / L2))
    return math.hypot(ax + k * dx, ay + k * dy)
