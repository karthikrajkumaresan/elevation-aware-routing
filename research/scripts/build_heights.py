"""Build data/heights.json.gz: heights along every walkable OSM way (decision D3).

Run once per area, offline from the service; the service only reads the result.

  terrain  USGS 3DEP bare-earth DEM (elevation.nationalmap.gov, 3DEPElevation). Bridges are removed from it,
           so it gives the street, or the water, below a deck.
  deck     USGS LiDAR point cloud NY_NewYorkCity (s3://usgs-lidar-public, EPT). The points' GPS times are
           March-April 2014. Its classification codes don't mark bridges: in this survey class 17
           is "overlap default" and 18 "overlap ground", not the usual bridge deck and high noise
           (https://www.fisheries.noaa.gov/inport/item/49891), so only the measured height is used.

Terrain is sampled on every walkable way. LiDAR is sampled only where a deck may be: elevated ways, ways of the
same named structure, and ways that share a node with an elevated way (to catch decks missing their tags).
Heights are metres, NAVD88 as delivered by both sources.

Usage: python research/scripts/build_heights.py data/area.osm.pbf data/heights.json.gz <cache_dir>
Needs: pip install numpy laspy lazrs tifffile (not needed by the service)
"""
import gzip
import io
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import laspy
import numpy as np
import tifffile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from app.osm import is_connector, is_walkable, level_class, load, metres  # noqa: E402
from app.structures import structure_ways  # noqa: E402

EPT = "https://s3-us-west-2.amazonaws.com/usgs-lidar-public/NY_NewYorkCity/"
DEM = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage?"
STEP_M = 5.0        # spacing of samples along a way
RADIUS_M = 1.5      # LiDAR points this close to a sample are used
MIN_POINTS = 4
DEM_PX = 2.0        # DEM request pixel, in Web Mercator metres (about 1.5 m on the ground here)
R = 6378137.0


def merc(lat, lon):
    return R * math.radians(lon), R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def fetch(url, cache, name):
    path = os.path.join(cache, name)
    if not os.path.exists(path):
        for attempt in range(4):
            try:
                data = urllib.request.urlopen(url, timeout=60).read()
                break
            except OSError:
                if attempt == 3:
                    raise
                time.sleep(1 + attempt)
        with open(path + ".part", "wb") as f:
            f.write(data)
        os.replace(path + ".part", path)
    with open(path, "rb") as f:
        return f.read()


def samples_of(way, nodes):
    """[(along_m, lat, lon)] every STEP_M or less, always including the way's own nodes."""
    out, along = [], 0.0
    refs = way["refs"]
    for a, b in zip(refs, refs[1:]):
        A, B = nodes[a], nodes[b]
        d = metres(A["lat"], A["lon"], B["lat"], B["lon"])
        n = max(1, math.ceil(d / STEP_M))
        for k in range(n):
            f = k / n
            out.append((along + f * d, A["lat"] + f * (B["lat"] - A["lat"]), A["lon"] + f * (B["lon"] - A["lon"])))
        along += d
    last = nodes[refs[-1]]
    out.append((along, last["lat"], last["lon"]))
    return out


class Dem:
    def __init__(self, x0, y0, x1, y1, cache):
        self.tiles, y, i = [], y0, 0
        while y < y1:
            top = min(y1, y + 6000)
            w, h = round((x1 - x0) / DEM_PX), round((top - y) / DEM_PX)
            q = urllib.parse.urlencode({"bbox": f"{x0},{y},{x1},{top}", "bboxSR": 3857, "imageSR": 3857,
                                        "size": f"{w},{h}", "format": "tiff", "pixelType": "F32",
                                        "interpolation": "RSP_BilinearInterpolation", "f": "image"})
            arr = tifffile.imread(io.BytesIO(fetch(DEM + q, cache, f"dem{i}.tif")))
            assert arr.shape == (h, w), arr.shape
            self.tiles.append((x0, y, x1, top, arr))
            y, i = top, i + 1

    def at(self, x, y):
        for x0, y0, x1, y1, a in self.tiles:
            if x0 <= x <= x1 and y0 <= y <= y1:
                h, w = a.shape
                c = min(max((x - x0) / (x1 - x0) * w - .5, 0), w - 1.001)
                r = min(max((y1 - y) / (y1 - y0) * h - .5, 0), h - 1.001)
                c0, r0 = int(c), int(r)
                q = a[r0:r0 + 2, c0:c0 + 2]
                if q.min() < -1000:
                    return None
                fc, fr = c - c0, r - r0
                return float((q[0, 0] * (1 - fc) + q[0, 1] * fc) * (1 - fr) + (q[1, 0] * (1 - fc) + q[1, 1] * fc) * fr)
        return None


class Lidar:
    """Reads only the octree tiles that touch the wanted points."""

    def __init__(self, cache):
        self.cache = cache
        self.b = json.loads(fetch(EPT + "ept.json", cache, "ept.json"))["bounds"]
        self.h = {}
        self._hier("0-0-0-0")

    def _hier(self, k):
        self.h.update(json.loads(fetch(f"{EPT}ept-hierarchy/{k}.json", self.cache, f"h{k}.json")))

    def tiles(self, pts, r):
        """{tile key: indices of pts within r of the tile}"""
        out, stack = {}, [("0-0-0-0", np.arange(len(pts)))]
        while stack:
            k, idx = stack.pop()
            if k not in self.h:
                continue
            d, i, j, z = map(int, k.split("-"))
            s = (self.b[3] - self.b[0]) / 2 ** d
            x0, y0 = self.b[0] + i * s, self.b[1] + j * s
            p = pts[idx]
            idx = idx[(p[:, 0] >= x0 - r) & (p[:, 0] <= x0 + s + r) & (p[:, 1] >= y0 - r) & (p[:, 1] <= y0 + s + r)]
            if not len(idx):
                continue
            if self.h[k] == -1:
                self._hier(k)
            if self.h.get(k, 0) > 0:
                out[k] = idx
            stack += [(f"{d+1}-{2*i+a}-{2*j+c}-{2*z+e}", idx) for a in (0, 1) for c in (0, 1) for e in (0, 1)]
        return out

    def heights(self, pts, r):
        """For each point: (z values, classes) of the LiDAR returns within r."""
        tiles = self.tiles(pts, r)
        print(f"lidar: {len(pts)} samples, {len(tiles)} tiles", flush=True)

        def one(item):
            k, idx = item
            las = laspy.read(io.BytesIO(fetch(f"{EPT}ept-data/{k}.laz", self.cache, f"{k}.laz")))
            x, y, z, c = map(np.asarray, (las.x, las.y, las.z, las.classification))
            order = np.argsort(x)
            xs, res = x[order], []
            for i in idx:
                lo, hi = np.searchsorted(xs, [pts[i, 0] - r, pts[i, 0] + r])
                m = order[lo:hi]
                m = m[(x[m] - pts[i, 0]) ** 2 + (y[m] - pts[i, 1]) ** 2 <= r * r]
                if len(m):
                    res.append((i, z[m], c[m]))
            return res

        zs, cs = [[] for _ in pts], [[] for _ in pts]
        with ThreadPoolExecutor(16) as ex:
            for res in ex.map(one, tiles.items()):
                for i, z, c in res:
                    zs[i].append(z)
                    cs[i].append(c)
        return [(np.concatenate(z), np.concatenate(c)) if z else (np.array([]), np.array([])) for z, c in zip(zs, cs)]


def surface(z, c):
    """Height of the main flat surface among the returns at one sample: the densest 0.6 m band.
    Noise (class 7) is dropped."""
    z = np.sort(z[c != 7])
    if len(z) < MIN_POINTS:
        return None
    n = np.searchsorted(z, z + 0.6, side="right") - np.arange(len(z))
    i = int(np.argmax(n))
    return float(np.median(z[i:i + n[i]]))


def main(src, dst, cache):
    os.makedirs(cache, exist_ok=True)
    nodes, ways = load(src)
    ways = {k: v for k, v in ways.items() if is_walkable(v["tags"]) and len(v["refs"]) > 1}
    structures = structure_ways(nodes, ways)
    elev_nodes = {r for w in ways.values() if level_class(w["tags"]) == "elevated" and not is_connector(w["tags"])
                  for r in w["refs"]}
    lidar_ways = [k for k, w in ways.items() if not is_connector(w["tags"]) and w["tags"].get("indoor") != "yes" and
                  (level_class(w["tags"]) == "elevated" or k in structures or elev_nodes & set(w["refs"]))]
    samples = {k: samples_of(w, nodes) for k, w in ways.items()}

    xy = [merc(la, lo) for s in samples.values() for _, la, lo in s]
    xs, ys = zip(*xy)
    dem = Dem(min(xs) - 20, min(ys) - 20, max(xs) + 20, max(ys) + 20, cache)
    out = {k: {"m": [round(a, 1) for a, _, _ in s],
               "terrain": [None if (z := dem.at(*merc(la, lo))) is None else round(z, 2) for _, la, lo in s]}
           for k, s in samples.items()}

    flat = [(k, i, merc(la, lo)) for k in lidar_ways for i, (_, la, lo) in enumerate(samples[k])]
    pts = np.array([p for _, _, p in flat])
    scale = 1 / math.cos(math.radians(sum(nodes[ways[k]["refs"][0]]["lat"] for k in lidar_ways) / len(lidar_ways)))
    for (k, i, _), (z, c) in zip(flat, Lidar(cache).heights(pts, RADIUS_M * scale)):
        o = out[k]
        o.setdefault("lidar", [None] * len(o["m"]))
        h = surface(z, c)
        if h is not None:
            o["lidar"][i] = round(h, 2)

    meta = {"units": "metres", "vertical_datum": "NAVD88", "built": time.strftime("%Y-%m-%d"),
            "terrain": "USGS 3DEP bare-earth DEM, 3DEPElevation ImageServer",
            "lidar": "USGS LiDAR NY_NewYorkCity (EPT, usgs-lidar-public), collected March-April 2014"}
    with gzip.GzipFile(dst, "wb", mtime=0) as f:
        f.write(json.dumps({"meta": meta, "ways": out}, separators=(",", ":")).encode())
    print(f"{len(out)} ways, {sum(len(s) for s in samples.values())} samples, "
          f"{len(lidar_ways)} ways with LiDAR -> {dst} ({os.path.getsize(dst)/1e6:.1f} MB)")


if __name__ == "__main__":
    main(*sys.argv[1:4])
