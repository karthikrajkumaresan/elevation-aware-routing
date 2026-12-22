"""Heights along OSM ways, from data/heights.json.gz (decision D3; built by research/scripts/build_heights.py).

- On the street: the terrain model (USGS 3DEP).
  Narrow deep dips in it are filled.
- On a structure: the LiDAR surface. A terrain model has bridges removed, so it gives the height of the street
  or the river below.

LiDAR comes from above, so where something covers the deck it measures that instead: buildings that span the
High Line, the bridge towers. Such readings are rejected, because nobody can walk up to them: no deck point may
be higher than what MAX_GRADE allows from its neighbours. The gaps are filled from both sides.
"""
import gzip
import heapq
import json
import math
from collections import defaultdict
from statistics import median

from app.osm import is_connector, is_walkable, level_class, metres
from app.structures import structure_ways

MAX_GRADE = 0.12    # steepest walkable deck we accept (steps on a deck are short enough to pass, see TOLERANCE_M)
TOLERANCE_M = 1.0
RAISED_M = 2.5      # a deck this far above the terrain is clear of the street
SAME_HEIGHT_M = 1.5
PIT_WIDTH_M = 30.0  # a dip in the terrain narrower than this ...
PIT_DEPTH_M = 0.7   # ... and deeper than this is an error in the terrain model, not a street
NEAR_M = 15.0       # how far along a way counts as "at" a join


class Heights:
    def __init__(self, path, nodes, ways):
        """nodes, ways: the raw or the fixed network. Way ids are the same in both, except the links we add."""
        with gzip.open(path) as f:
            data = json.load(f)
        self.meta, self.ways, self.nodes = data["meta"], ways, nodes
        self.data = {int(k): v for k, v in data["ways"].items() if int(k) in ways}
        self.pits = {}  # way id -> sample indices where a dip in the terrain was filled
        for wid, h in self.data.items():
            if level_class(ways[wid]["tags"]) == "ground" and (fixed := _fill_pits(h["m"], h["terrain"])):
                self.pits[wid] = set(fixed)
                h["terrain"] = [fixed.get(i, z) for i, z in enumerate(h["terrain"])]
        self.refresh()

    def refresh(self):
        """Work out structures and deck heights again, after a change to the ways' tags."""
        self.structures = structure_ways(self.nodes, self.ways)
        self.deck = self._clean()

    # ---------- cleaning
    def _node_index(self, wid):
        """{sample index: node id} for the samples that are the way's own nodes."""
        ms, out, along, i = self.data[wid]["m"], {}, 0.0, 0
        refs = self.ways[wid]["refs"]
        for k, r in enumerate(refs):
            if k:
                a, b = self.nodes[refs[k - 1]], self.nodes[r]
                along += metres(a["lat"], a["lon"], b["lat"], b["lon"])
            while i < len(ms) - 1 and ms[i] < along - 0.06:
                i += 1
            out[i] = r
        return out

    def _clean(self):
        """{way id: ([height], [source])} for structure ways. source: measured | filled."""
        z, links, keys = {}, defaultdict(list), {}
        for wid in self.structures:
            h = self.data.get(wid)
            if not h or "lidar" not in h:
                continue
            at = self._node_index(wid)
            ks = [("n", at[i]) if i in at else (wid, i) for i in range(len(h["m"]))]
            keys[wid] = ks
            for i, k in enumerate(ks):
                v = h["lidar"][i]
                if v is not None:
                    z[k] = min(v, z.get(k, v))
                if i:
                    d = max(0.1, h["m"][i] - h["m"][i - 1])
                    links[k].append((ks[i - 1], d))
                    links[ks[i - 1]].append((k, d))
        terrain = {k: h for wid, ks in keys.items() for k, h in zip(ks, self.data[wid]["terrain"])}

        # Too low: the point fell beside the deck and hit the street, while the deck around it is well above.
        def is_low(k):
            if terrain[k] is None or z[k] - terrain[k] >= RAISED_M:
                return False
            around = [z[n] - terrain[n] for n in _within(links, k, 25.0) if n in z and terrain[n] is not None and n != k]
            return len(around) >= 3 and median(around) > 2 * RAISED_M

        low = {k for k in z if is_low(k)}
        ok = {k: v for k, v in z.items() if k not in low}
        # Too high: above what can be walked up to from any neighbour.
        reach, heap = dict(ok), [(v, k) for k, v in ok.items()]
        heap = [(v, i, k) for i, (v, k) in enumerate(heap)]
        heapq.heapify(heap)
        tick = len(heap)
        while heap:
            v, _, k = heapq.heappop(heap)
            if v > reach.get(k, math.inf):
                continue
            for n, d in links[k]:
                c = v + MAX_GRADE * d
                if c < reach.get(n, math.inf):
                    reach[n] = c
                    tick += 1
                    heapq.heappush(heap, (c, tick, n))
        good = {k: v for k, v in ok.items() if v <= reach[k] + TOLERANCE_M}
        self.rejected = {"below_deck": len(low), "above_deck": len(ok) - len(good), "kept": len(good)}

        # Fill the gaps smoothly from their good neighbours.
        gaps = [k for k in links if k not in good and k in reach]
        fill = {k: reach[k] for k in gaps}
        for _ in range(400):
            worst = 0.0
            for k in gaps:
                num = den = 0.0
                for n, d in links[k]:
                    v = good.get(n, fill.get(n))
                    if v is not None:
                        num += v / d
                        den += 1 / d
                worst = max(worst, abs(num / den - fill[k]))
                fill[k] = num / den
            if worst < 0.005:
                break
        return {wid: ([good.get(k, fill.get(k)) for k in ks], ["measured" if k in good else "filled" for k in ks])
                for wid, ks in keys.items()}

    # ---------- evidence for prep
    def _gaps(self, wid, node=None):
        """Deck minus terrain along a way; with node, only within NEAR_M of it."""
        if wid not in self.deck or (node is not None and node not in self.ways[wid]["refs"]):
            return []
        h = self.data[wid]
        spots = [h["m"][i] for i, r in self._node_index(wid).items() if r == node]
        return [z - t for m, z, t in zip(h["m"], self.deck[wid][0], h["terrain"])
                if z is not None and t is not None and (node is None or any(abs(m - s) <= NEAR_M for s in spots))]

    def gap_at(self, node, elevated_ways):
        """How far the deck is above the terrain near a join, or None if it was not measured."""
        g = [x for w in elevated_ways for x in self._gaps(w, node)]
        return {"gap_m": round(median(g), 1)} if g else None

    def at_street_height(self, node, elevated_ways):
        """Evidence that a deck really meets the street at this node, or None.

        The LiDAR is from 2014. A deck built later also shows no gap, so "no gap" counts only if the same way was
        measured raised somewhere else (it existed), or has no bridge tag at all (only a layer number)."""
        for w in elevated_ways:
            near = self._gaps(w, node)
            if not near or max(map(abs, near)) >= SAME_HEIGHT_M:
                continue
            group = [k for k, s in self.structures.items() if s["name"] and s["name"] == self.structures[w]["name"]] or [w]
            existed = any(x >= RAISED_M for k in group for x in self._gaps(k))
            if existed or self.ways[w]["tags"].get("bridge", "no") == "no":
                return {"way": w, "gap_m": round(median(near), 1)}
        return None

    def untagged_decks(self):
        """{way id: evidence} for street-level ways that were measured at deck height all along and share at least
        two nodes with an elevated way. A path under a deck is not caught: it meets the deck at no node, or at one."""
        up = {r for k, s in self.ways.items() if level_class(s["tags"]) == "elevated" and not is_connector(s["tags"])
              and is_walkable(s["tags"]) for r in s["refs"]}
        out = {}
        for wid, h in self.data.items():
            t = self.ways[wid]["tags"]
            if "lidar" not in h or level_class(t) != "ground" or is_connector(t) or wid in self.structures:
                continue
            g = [z - x for z, x in zip(h["lidar"], h["terrain"]) if z is not None and x is not None]
            if len(up & set(self.ways[wid]["refs"])) >= 2 and g and min(g) > 2 * RAISED_M:
                out[wid] = {"gap_m": round(median(g), 1), "samples": len(g)}
        return out

    # ---------- heights for a route
    def on_way(self, wid, lat, lon, elevated):
        """(height, source) at the point of a way nearest to lat, lon. source: measured | filled | terrain."""
        h = self.data.get(wid)
        if not h:
            return None, None
        m = self._along(wid, lat, lon)
        if elevated and wid in self.deck:
            zs, src = self.deck[wid]
            z = _interp(h["m"], zs, m)
            if z is not None:
                i = min(range(len(h["m"])), key=lambda k: abs(h["m"][k] - m))
                return z, src[i]
        i = min(range(len(h["m"])), key=lambda k: abs(h["m"][k] - m))
        return _interp(h["m"], h["terrain"], m), "filled" if i in self.pits.get(wid, ()) else "terrain"

    def _along(self, wid, lat, lon):
        cos, best, along = math.cos(math.radians(lat)), None, 0.0
        refs = self.ways[wid]["refs"]
        for a, b in zip(refs, refs[1:]):
            A, B = self.nodes[a], self.nodes[b]
            ax, ay = (A["lon"] - lon) * 111_320 * cos, (A["lat"] - lat) * 111_320
            dx, dy = (B["lon"] - A["lon"]) * 111_320 * cos, (B["lat"] - A["lat"]) * 111_320
            L = math.hypot(dx, dy)
            k = 0.0 if L == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / (L * L)))
            d = math.hypot(ax + k * dx, ay + k * dy)
            if best is None or d < best[0]:
                best = (d, along + k * L)
            along += L
        return best[1]


def _fill_pits(ms, zs):
    """{sample: height} for narrow, deep dips: seen on 10th Avenue sidewalks, 2 m down and up again in 15 m.
    A dip is filled up to the lower of its two rims (a morphological closing along the way)."""
    if any(z is None for z in zs):
        return {}
    half, out = PIT_WIDTH_M / 2, {}
    for i, m in enumerate(ms):
        left = max(z for x, z in zip(ms, zs) if m - half <= x <= m)
        right = max(z for x, z in zip(ms, zs) if m <= x <= m + half)
        rim = min(left, right)
        if rim - zs[i] > PIT_DEPTH_M:
            out[i] = rim
    return out


def _interp(ms, zs, m):
    i = next((k for k in range(1, len(ms)) if ms[k] >= m), len(ms) - 1)
    a, b = zs[i - 1], zs[i]
    if a is None or b is None:
        return b if a is None else a
    span = ms[i] - ms[i - 1]
    return a + (b - a) * (min(max((m - ms[i - 1]) / span, 0), 1) if span > 0 else 0)


def _within(links, start, radius):
    seen, stack = {start: 0.0}, [(0.0, start)]
    while stack:
        d, k = stack.pop()
        for n, x in links[k]:
            if d + x <= radius and d + x < seen.get(n, math.inf):
                seen[n] = d + x
                stack.append((d + x, n))
    return seen
