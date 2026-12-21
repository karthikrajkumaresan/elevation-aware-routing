#!/usr/bin/env bash
# Fetch every highway way plus elevator/entrance nodes for the two study areas from the public Overpass API.
# Output: research/snapshots/{hl,bb}_net.json.gz  (OSM data © OpenStreetMap contributors, ODbL)
set -euo pipefail
cd "$(dirname "$0")/../snapshots"
for site in hl:40.7385,-74.0110,40.7590,-73.9995 bb:40.6990,-74.0010,40.7150,-73.9860; do
  n=${site%%:*}; b=${site#*:}
  q="[out:json][timeout:120];(way[\"highway\"]($b);node[\"highway\"=\"elevator\"]($b);node[\"entrance\"]($b););out body geom;"
  for wait in 10 20 40 80; do
    curl -s -m 180 -A "elevation-routing-research/0.1" --data-urlencode "data=$q" https://overpass-api.de/api/interpreter -o "$n.tmp"
    jq -e '.elements' "$n.tmp" >/dev/null 2>&1 && break; sleep $wait
  done
  echo "$n: $(jq '.elements|length' "$n.tmp") elements, osm_base $(jq -r .osm3s.timestamp_osm_base "$n.tmp")"
  gzip -c "$n.tmp" > "${n}_net.json.gz"; rm "$n.tmp"
done
