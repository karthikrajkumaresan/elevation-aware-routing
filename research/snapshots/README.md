# Data snapshots

All OSM-derived files: © OpenStreetMap contributors, licensed under the [ODbL 1.0](https://opendatacommons.org/licenses/odbl/). Fetched from the public Overpass API (`overpass-api.de`).

| File | What | Source / date | Made by |
|---|---|---|---|
| `hl_net.json.gz` | All `highway` ways + elevator/entrance nodes, High Line bbox 40.7385,-74.0110 → 40.7590,-73.9995 (Overpass JSON with geometry) | Overpass, `osm_base` 2026-12-21T03:12:47Z | `scripts/fetch_overpass.sh` |
| `bb_net.json.gz` | Same, Brooklyn Bridge bbox 40.6990,-74.0010 → 40.7150,-73.9860 | Overpass, `osm_base` 2026-12-21T03:11:46Z | `scripts/fetch_overpass.sh` |
| `area.osm.pbf` | All `highway` ways (+ nodes) and elevator nodes for the High Line bbox and a widened Brooklyn Bridge bbox (40.6990,-74.0080 → 40.7150,-73.9860), as PBF for ORS | Overpass, `osm_base` 2026-12-21T03:34:16Z | `scripts/build_pbf.sh` |
| `hl_report.json`, `bb_report.json` | Deck ways, access points, elevators, crossings found by `analyse.py` | derived from the two `*_net` files | `scripts/analyse.py` |
| `osrm_results.json` | Test routes through the public OSRM foot router (`routing.openstreetmap.de`, FOSSGIS) | queried 2026-12-21 | `scripts/route_osrm.py` |
| `ors_results.json` | Test routes through stock ORS v10.2.0 run locally on an earlier `area.osm.pbf` (osm_base 2026-12-21T03:26:06Z, narrower Brooklyn bbox) | run 2026-12-21 | `scripts/route_ors.py` |

Heights (`data/heights.json.gz`, made 2026-12-22 by `scripts/build_heights.py`): USGS 3DEP terrain model (3DEPElevation image service) and USGS LiDAR points (`NY_NewYorkCity` on the public `usgs-lidar-public` bucket, flown March–April 2014 by its GPS times). US public domain. That this is the survey described in the [NOAA record](https://www.fisheries.noaa.gov/inport/item/49891) is inferred from the matching dates and area.

OSM changes constantly: re-running the fetch scripts gives newer data and may change IDs and results. The snapshots are kept so every claim in `docs/` can be checked against the exact data it came from.
