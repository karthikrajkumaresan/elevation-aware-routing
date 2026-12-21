#!/usr/bin/env bash
# Run stock ORS v10.2.0 (foot-walking only, no elevation) on a PBF.
# Usage: run_ors_local.sh [name] [port] [pbf]   defaults: ors-test 8082 research/snapshots/area.osm.pbf
set -euo pipefail
name=${1:-ors-test}; port=${2:-8082}; pbf=${3:-"$(dirname "$0")/../snapshots/area.osm.pbf"}
work=$(mktemp -d)   # ORS writes sample files into its files dir, so mount a scratch copy
cp "$pbf" "$work/area.osm.pbf"
docker rm -f "$name" >/dev/null 2>&1 || true
docker run -d --name "$name" -p "127.0.0.1:$port:8082" -v "$work:/home/ors/files" -e XMS=256m -e XMX=1g \
  -e ors.engine.profile_default.build.source_file=/home/ors/files/area.osm.pbf \
  -e ors.engine.profile_default.build.elevation=false \
  -e ors.engine.profiles.driving-car.enabled=false \
  -e ors.engine.profiles.foot-walking.enabled=true \
  openrouteservice/openrouteservice:v10.2.0 >/dev/null
until [ "$(curl -s "127.0.0.1:$port/ors/v2/health" | jq -r .status 2>/dev/null)" = ready ]; do sleep 5; done
echo "$name ready on http://127.0.0.1:$port/ors"
