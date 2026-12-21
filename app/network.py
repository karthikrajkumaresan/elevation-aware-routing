"""The walking network in memory: finding the nearest walkable way on each level (decision D2a).

Built from the *fixed* extract, so it agrees with the graph the elevation-aware ORS uses.
"""
import math
from collections import defaultdict

from app.osm import is_connector, is_walkable, level_class, load

CELL = 0.001  # grid cell in degrees: about 111 m north-south, 84 m east-west at New York's latitude
M_PER_DEG = 111_320


class Network:
    def __init__(self, pbf_path):
        self.nodes, ways = load(pbf_path)
        self.ways = {k: v for k, v in ways.items() if "highway" in v["tags"]}
        self.ways_by_node = defaultdict(set)
        for wid, w in self.ways.items():
            for r in w["refs"]:
                self.ways_by_node[r].add(wid)
        # Connector nodes: every node of a steps/elevator/ramp way, plus highway=elevator nodes.
        self.connector_nodes = {r for w in self.ways.values() if is_connector(w["tags"]) for r in w["refs"]}
        self.connector_nodes |= {n for n, x in self.nodes.items() if x["tags"].get("highway") == "elevator"}
        # Grid of all nodes, for matching route vertices back to OSM nodes.
        self.node_grid = defaultdict(list)
        for n, x in self.nodes.items():
            self.node_grid[(_cell(x["lat"]), _cell(x["lon"]))].append(n)
        # Grid of the segments of walkable, non-connector ways, for snapping.
        self.grid = defaultdict(list)
        for wid, w in self.ways.items():
            t = w["tags"]
            if not is_walkable(t) or is_connector(t):
                continue
            lvl = level_class(t)
            for a, b in zip(w["refs"], w["refs"][1:]):
                A, B = self.nodes[a], self.nodes[b]
                for cy in range(_cell(min(A["lat"], B["lat"])), _cell(max(A["lat"], B["lat"])) + 1):
                    for cx in range(_cell(min(A["lon"], B["lon"])), _cell(max(A["lon"], B["lon"])) + 1):
                        self.grid[(cy, cx)].append((wid, lvl, a, b))

    def nearest_by_level(self, lat, lon, radius_m):
        """For each level with a walkable way within radius_m: the nearest point on such a way.

        Returns {level: {"lat", "lon", "dist_m", "way_id", "name"}}.
        """
        cos = math.cos(math.radians(lat))
        span = math.ceil(radius_m / (CELL * M_PER_DEG * cos))
        cy0, cx0 = _cell(lat), _cell(lon)
        best, seen = {}, set()
        for cy in range(cy0 - span, cy0 + span + 1):
            for cx in range(cx0 - span, cx0 + span + 1):
                for seg in self.grid.get((cy, cx), ()):
                    if seg in seen:
                        continue
                    seen.add(seg)
                    wid, lvl, a, b = seg
                    d, plat, plon = _point_to_segment(lat, lon, self.nodes[a], self.nodes[b], cos)
                    if d > radius_m:
                        continue
                    name = self.ways[wid]["tags"].get("name")
                    if lvl not in best or d < best[lvl]["dist_m"]:
                        best[lvl] = {"lat": plat, "lon": plon, "dist_m": d, "way_id": wid, "name": name,
                                     **{k: best.get(lvl, {}).get(k) for k in ("nearby_name", "_named_d")}}
                    if name and (best[lvl].get("_named_d") is None or d < best[lvl]["_named_d"]):
                        best[lvl]["nearby_name"], best[lvl]["_named_d"] = name, d
        for v in best.values():
            v["dist_m"] = round(v["dist_m"], 1)
            v.pop("_named_d", None)
        return best

    def nodes_near(self, lat, lon, radius_m):
        """Ids of nodes within radius_m."""
        cos = math.cos(math.radians(lat))
        span = math.ceil(radius_m / (CELL * M_PER_DEG * cos))
        cy0, cx0 = _cell(lat), _cell(lon)
        out = []
        for cy in range(cy0 - span, cy0 + span + 1):
            for cx in range(cx0 - span, cx0 + span + 1):
                for n in self.node_grid.get((cy, cx), ()):
                    x = self.nodes[n]
                    if math.hypot((x["lat"] - lat) * M_PER_DEG, (x["lon"] - lon) * M_PER_DEG * cos) <= radius_m:
                        out.append(n)
        return out

    def nodes_at(self, lat, lon):
        """Nodes at this position (within 1 m). A node split by prep has a copy at the same place."""
        return self.nodes_near(lat, lon, 1.0)

    def near_connector(self, lat, lon, radius_m):
        """Nearest connector node (stairs, elevator, ramp) within radius_m, or None."""
        cos = math.cos(math.radians(lat))
        best = None
        for n in self.connector_nodes:
            x = self.nodes[n]
            if abs(x["lat"] - lat) * M_PER_DEG > radius_m:
                continue
            d = math.hypot((x["lat"] - lat) * M_PER_DEG, (x["lon"] - lon) * M_PER_DEG * cos)
            if d <= radius_m and (best is None or d < best[0]):
                best = (d, n)
        return best


def _cell(deg):
    return math.floor(deg / CELL)


def _point_to_segment(lat, lon, A, B, cos):
    """Distance in metres from (lat, lon) to segment AB, and the nearest point on it."""
    ax, ay = (A["lon"] - lon) * M_PER_DEG * cos, (A["lat"] - lat) * M_PER_DEG
    bx, by = (B["lon"] - lon) * M_PER_DEG * cos, (B["lat"] - lat) * M_PER_DEG
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    k = 0.0 if L2 == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / L2))
    qx, qy = ax + k * dx, ay + k * dy
    return (math.hypot(qx, qy),
            A["lat"] + k * (B["lat"] - A["lat"]),
            A["lon"] + k * (B["lon"] - A["lon"]))
