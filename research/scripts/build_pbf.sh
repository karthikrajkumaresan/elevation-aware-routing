#!/usr/bin/env bash
# Build research/snapshots/area.osm.pbf: every highway way (plus its nodes) and every elevator node in the two study bboxes, from Overpass.
# Needs python with `osmium` (pip install osmium). OSM data © OpenStreetMap contributors, ODbL.
set -euo pipefail
cd "$(dirname "$0")/../snapshots"
a='40.7385,-74.0110,40.7590,-73.9995'; b='40.6990,-74.0080,40.7150,-73.9860'
# highway ways + their nodes, plus elevator nodes that are on no way (otherwise they would be dropped)
q="[out:xml][timeout:180];(way[\"highway\"]($a);way[\"highway\"]($b);)->.w;(.w;.w>;node[\"highway\"=\"elevator\"]($a);node[\"highway\"=\"elevator\"]($b););out body;"
for wait in 10 20 40 80; do
  curl -s -m 240 -A "elevation-routing-research/0.1" --data-urlencode "data=$q" https://overpass-api.de/api/interpreter -o area.osm
  grep -q '<osm' area.osm && break; sleep $wait
done
grep -o 'osm_base="[^"]*"' area.osm | head -1
python - <<'PY'
import osmium
w = osmium.SimpleWriter("area.osm.pbf", overwrite=True)
for o in osmium.FileProcessor("area.osm"):
    if o.is_node(): w.add_node(o)
    elif o.is_way(): w.add_way(o)
w.close()
PY
rm area.osm
