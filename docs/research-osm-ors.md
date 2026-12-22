# Research: real OSM data and routing-engine behaviour

Status: **OSM, OSRM and stock ORS checks done 2026-12-21; heights, relations and source review added 2026-12-22.**
Everything below comes from the snapshots and scripts in `research/`; no IDs or results are typed in by hand.

## Sources

| What | Source | Snapshot |
|---|---|---|
| OSM walking network, High Line area (bbox 40.7385,-74.0110 → 40.7590,-73.9995) | Overpass API, `overpass-api.de`, `osm_base` 2026-12-21T03:12:47Z | `research/snapshots/hl_net.json.gz` |
| OSM walking network, Brooklyn Bridge area (bbox 40.6990,-74.0010 → 40.7150,-73.9860) | Overpass API, `overpass-api.de`, `osm_base` 2026-12-21T03:11:46Z | `research/snapshots/bb_net.json.gz` |
| Live routing engine | Public OSRM foot router run by FOSSGIS, `routing.openstreetmap.de/routed-foot` (queried 2026-12-21; its OSM import date is not published on the endpoint) | `research/snapshots/osrm_results.json` |

OSM data © OpenStreetMap contributors, ODbL. The `overpass.kumi.systems` mirror served data from 2026-05-31 on the first try. It was discarded and only `overpass-api.de` data is used.

Reproduce:
```bash
research/scripts/fetch_overpass.sh                       # refresh snapshots (optional; OSM changes over time)
python research/scripts/analyse.py research/snapshots/hl_net.json.gz '^High Line$' out.json
python research/scripts/analyse.py research/snapshots/bb_net.json.gz 'Brooklyn Bridge' out.json
python research/scripts/route_osrm.py research/snapshots/osrm_results.json
python research/scripts/trace.py 40.74730,-74.00500 40.74370,-74.00680   # edge-by-edge trace of one route
```
`analyse.py` defines the **deck** as the connected set of elevated pedestrian ways (`bridge`≠no or `layer`≥1; footway, path, pedestrian, cycleway…; steps excluded), grown from the named seed ways. It lists every place where a non-deck way shares a node with the deck, and every geometric crossing *without* a shared node.

## High Line: what OSM says

- **Deck:** 87 connected elevated ways (48 named "High Line", the rest unnamed plus "Spur", "Moynihan Connector" and "Coach Passage").
- **Tagging is mostly good:** `highway=footway` + `bridge=yes|viaduct` + `layer=2` on most deck ways.
- **But inconsistent:**
  - Some deck ways use `layer=1`, a few `layer=3`.
  - Two named deck ways have `layer` but no `bridge` (277885764 `layer=2`; 277945778 `layer=1`).
  - Two use `bridge=covered` (277885765, 277951750).
  - Elevators tag the deck as `level=1;3` / `level=1;4`, which doesn't line up with `layer=2`. `layer` and `level` are independent scales.
- **Correct separation in most places:** the deck crosses **138** ways without sharing a node, including 5 `primary`, 12 `secondary` and 13 `residential` streets. A graph built from shared nodes keeps these apart. A graph that joins every geometric crossing would create 138 false junctions.
- **Real access points on the deck:** 36 attachments. Most are legitimate:
  - **steps:** 15 attachments (14 ways), e.g. 277885759 near Gansevoort St; 277885769; 350565058; 261569309; 277945800; 469001908; 277945811…;
  - **elevators:** way 1275409962 (`level=1;4`, Gansevoort end); node 2823300832 (`level=1;3`); node 2823833584 ("30th Street Southwest", `wheelchair=yes`).
- **Data problems found:**
  1. **Deck joined directly to 10th Avenue.** Way **277945780** (`highway=pedestrian`, `area=yes`, `layer=2`, no `bridge`) is a deck area whose outline shares nodes **8261123509** and **8261123510** with **10th Avenue** (way 194923800, `highway=primary`, no layer). Its other neighbours are deck ways 1501251547 (`viaduct`, L2) and 277945794 (`viaduct`, L1). This is a deck-to-street connection with no stairs. *This is the problem statement's failure 1, in real data.*
  2. **Elevators not connected to anything.** Nodes **5208498559** (40.74347, -74.00684) and **5208498560** (40.74781, -74.00471) are tagged `highway=elevator`, `level=1;3`, `wheelchair=yes`, but sit on no way, so no router can use them. *The problem statement's failure 3 (ignored elevators), caused by data.*
  3. **Unlayered ways glued to the deck.** Area 279829745 (`pedestrian`, `area=yes`, no layer/bridge) joins High Line way 350563861. Its other neighbours are a footway and steps 277945798. It is probably a deck-level area missing its `layer` tag; to be checked against imagery.
  4. **Hudson Yards end is ambiguous.** Around 40.755, -74.003, bridge/layer-1 areas (1239156637, 1203138824) share nodes with untagged sidewalks and crossings (888552357, 888552502, 888552424…). The plaza there is itself a raised platform, so these may be correct at-grade joins. Not decided without imagery.

## Brooklyn Bridge: what OSM says

- **Promenade deck:** 13 ways named "Brooklyn Bridge Promenade" (`footway`, `bridge=yes`). The layer rises along the span: `layer=1` (808611023/24/29/39) → `layer=3` (808611022, 808611044) → `layer=4` (375157261, 439842769/76/80/83/87/90, `foot=yes`). `layer` is relative, not a height.
- **Bike path** is separate (6 ways, `cycleway`, `bridge=yes`, `layer=3`, `foot=no`).
- **Clean topology:** the deck's only attachments are the promenade and bike path continuing at grade under the same names: Manhattan end ≈ 40.7091, -74.0007 (808611019, 1242297501), Brooklyn end ≈ 40.7004–40.7023, -73.990 (46177118, 808611028, 432550260, 40534362, 808611040, 808611045, 1256165015). There are no side links to streets below.
- **Crossings without shared node:** 71, including 8 `motorway` and 14 `motorway_link`, all correctly separated.
- **No `incline`, `ele` or ramp tags** on the promenade, so OSM alone says nothing about the climb.
- Within the bbox, one elevator (node 6562836986, `source=Mapbox`) is not on the deck.

## Live engine test: OSRM foot

| Test | Snap distances (m) | What happened | Verdict |
|---|---|---|---|
| T1 along the High Line, Gansevoort stairs top → 30th St | 0, 0.4 | Stays on deck ways the whole way (1545 m). Passes *through* area 277945780 and 279829745. Instructions are generic ("fork straight", "continue slight left"), with no level information. | Route OK, cues poor |
| T2 street origin at 10th Ave & 17th St → 10th Ave & 20th St | **7.7 (snapped to "High Line")**, 22.2 | Street-level origin snapped onto the **deck**. Route: High Line 1501251547 → area 277945780 → **10th Avenue** (2 m) → sidewalks → W 20th St. | **Wrong: snapping + deck→street drop** |
| T3 10th Ave near 22nd St (street) → 10th Ave & 17th St corner (street) | 4.6, **7.7 (snapped to "High Line")** | Street-to-street trip goes up onto the deck (1234764337), down steps, across 888552611 onto **10th Avenue**, then *up* through area 277945780 onto the deck, ending on the deck. | **Wrong: street→deck jump + destination on deck** |
| T4 City Hall Park → DUMBO (Washington & Front) | 39.0, 7.4 | Uses Brooklyn Bridge Promenade end to end (2201 m), entering at Centre St and leaving at the Brooklyn ramp. Instructions are "fork slight right Brooklyn Bridge Promenade…", with no mention of the climb or the bridge. | Route OK, cues poor |
| T5 Pearl St under the bridge → Water St | 3.3, **60.0** | Stays at street level (East River Greenway + footway). The destination snapped 60 m away, so my test point was badly placed. | OK; test point to redo |

## What this means for the design

1. **The topology failure is real and comes from the data.** One OSM area polygon (277945780) joins the High Line deck to 10th Avenue, and a mainstream engine (OSRM) routes through it. The fix belongs in **graph preprocessing**: block any edge that joins a deck (`bridge`/`layer`≥1) to a ground way unless it goes through a recognised connector (steps, elevator, ramp, `incline`). Then report the blocked joins as data issues.
2. **Snapping is a second, separate failure.** Twice a street point snapped to the deck 7.7 m away. Without a level hint, plain nearest-edge snapping cannot tell them apart. The fix belongs at **query time**: prefer ground-level edges unless the caller says otherwise, or snap to the nearest edge *per level* and pick by context.
3. **Missing connectors are a third.** Two High Line elevators are unattached nodes. Elevation-aware routing should **repair** these by linking an orphan `highway=elevator` node to the nearest deck edge and the nearest ground edge within a threshold. This is a good candidate for the "one meaningful fix" in validation.
4. **Separation by shared nodes already works almost everywhere** (138 + 71 crossings correctly unjoined). So the baseline "2D" mode needs no artificial breakage: plain OSRM-style behaviour on the real data already shows the failures.
5. **Cues are missing everywhere.** Neither route mentions stairs, levels, the High Line by role, or the bridge climb. Post-processing has to supply them.
6. **No usable elevation in OSM** for either structure (`ele`, `incline` absent on the decks). The profile must come from external data plus the structure model. That's the next research item.

## Live engine test: ORS (stock, local)

Setup:
- **Image and profile:** stock `openrouteservice/openrouteservice:v10.2.0` in Docker, `foot-walking` profile only, elevation off, all other settings default.
- **Input:** a PBF of every `highway` way in the two study bboxes, from `overpass-api.de` (`osm_base` 2026-12-21T03:26:06Z). The graph built in 1.7 s and used about 10 MB.
- **Tests:** the same five as OSRM (`research/scripts/tests.py`).
- **Way mapping:** ORS returns no OSM way ids for foot routes, so each route vertex is matched to the OSM node at the same coordinate (within 1 m); 204 of 211 vertices matched.

```bash
research/scripts/build_pbf.sh        # optional: rebuild research/snapshots/area.osm.pbf from Overpass
research/scripts/run_ors_local.sh    # ORS at http://127.0.0.1:8082/ors
python research/scripts/route_ors.py research/snapshots/ors_results.json
```

| Test | Snap distances (m) | What happened | Verdict |
|---|---|---|---|
| T1 along the High Line | 0, 0.4 | Same deck-only route as OSRM (1545 m), also through areas 277945780 and 279829745. Instructions: "Turn right onto High Line … Keep left onto High Line…", with no level information. | Route OK, cues poor |
| T2 10th Ave & 17th St (street) → 10th Ave & 20th St | **8.4 (on deck)**, 22.1 | Instructions: "Head north on **High Line** (7 m) · Keep right (32 m) · Turn right onto **10th Avenue** (2 m)…". Route: area 277945780 → 10th Avenue 194923800 → sidewalks. | **Wrong, identical to OSRM** |
| T3 10th Ave near 22nd St (street) → 10th Ave & 17th St corner (street) | 4.6, **8.4 (on deck)** | Follows sidewalks south, then crossing 888552611 → **10th Avenue** → area 277945780: "Turn right onto 10th Avenue (2 m) · … · Turn slight left onto High Line · **Arrive at High Line**". | **Wrong: street trip ends on the deck** |
| T4 City Hall Park → DUMBO | **170.9**, 7.5 | The origin lies *outside* the extract bbox (lon -74.0059 < -74.0010), so ORS snapped it 171 m away to the promenade. *Test-setup error, to redo.* The crossing itself stays on the promenade and leaves by the Brooklyn-side stairs (39513382, 1256165016, 1256165018). "Head southeast on Brooklyn Bridge Promenade (1660 m)" is the only bridge cue, with no climb and no stairs. `waytype` extra marks 8.8 m as Steps but the instructions don't. | Route OK, cues poor |
| T5 Pearl St → Water St | 6.5, **60.0** | Stays at street level (Peck Slip, South St, footways). Destination badly placed, same as OSRM. | OK; test point to redo |

Conclusions:
- **Stock ORS reproduces both High Line failures exactly as OSRM does.** It routes along the outline of the `area=yes` pedestrian polygon 277945780, which shares nodes with 10th Avenue. Its snapping ignores `layer`/`bridge`, so street points 8.4 m from the deck land on it.
- **Neither engine has level-change cues.** ORS knows a segment is steps (`waytype` 8) but doesn't say so in the instructions.
- **Practical:** stock ORS on a small extract builds in under 2 s and runs in a 4 GB Docker VM, so it fits a `docker compose up` prototype.

New data issue found: the Brooklyn-end steps and footways **39513382, 1256165016–1256165020, 1256165022** are named "**Brookyln** Bridge Promenade" (misspelt). Cue text built from OSM `name` would repeat the typo, and a name-based way match ("Brooklyn Bridge") misses them.

Test fixes still to do: move T4's origin inside the extract (or widen the extract), and re-pick T5's destination onto a mapped way.

*Later: T4 and T5 were re-picked in `app/scenarios.py`. The T5 points above never crossed under the bridge at all; the current ones do.*

## Relations

Asked Overpass (`osm_base` 2026-12-22T03:39:10Z) for relations with either site's name, and relations containing five sample deck ways:

- **14075750** "Brooklyn Bridge", `type=bridge`: 10 ways with role `across`, among them promenade ways 439842790, 439842783 and 439842776. It groups the spans, not the approaches, and has no entry points or heights.
- **3007378** "Brooklyn Bridge", `type=route`, `route=bicycle`.
- **High Line:** no relation. The structure has to be worked out from names and shared nodes, which is what `app/structures.py` does.

ORS does not use bridge relations for walking routes, so nothing in the prototype depends on them.

## Elevation sources

| Source | Resolution | Vertical accuracy | On a deck it gives | Verdict |
|---|---|---|---|---|
| OSM `ele`, `incline` | – | – | absent on both decks | Not usable |
| SRTM | 1 arc-second, about 30 m | 16 m (90 %) by its [specification](https://topex.ucsd.edu/sandwell/publications/097_GRL_srtm_2003.pdf) | a blur of roofs and streets | Rejected: the High Line is about 8 m above the street |
| [USGS 3DEP 1 m terrain model](https://pubs.usgs.gov/tm/11/b07/tm11-b7.pdf) | 1 m | 0.12 m (95 %) for the [New York survey](https://www.fisheries.noaa.gov/inport/item/49891) | the ground or river below; man-made structures are removed | Used for streets |
| [USGS LiDAR points, New York 2013–14](https://www.fisheries.noaa.gov/inport/item/49891) | 0.7 m between points | 0.11 m (95 %) | the deck itself, or whatever covers it | Used for decks |
| [NYC 2017 LiDAR](https://gisdata.ny.gov/elevation/LIDAR/NYC_TopoBathymetric2017/NewYorkCity_2017_Topobathymetric_LiDAR.XML) | not checked | 0.07 m (95 %), per [NOAA](https://www.fisheries.noaa.gov/inport/item/64728) | not checked | Newer and slightly better; not in the point-cloud store we read from. Best next step |

Heights are metres above NAVD88, close to sea level. Accuracy figures are for open ground; none is published for bridge decks.

**What we measured** (`data/heights.json.gz`):

| Place | Terrain model | LiDAR |
|---|---|---|
| High Line near W 18th St | 2.7 m | 11.3 m |
| Brooklyn Bridge Promenade, mid-river (way 375157261) | −1.6 m | 41–45 m |
| Brooklyn Bridge Promenade, Manhattan start (way 111768308) | 12.2–12.4 m | 12.1–12.4 m |
| Area 279829745, no level tag in OSM | 2.2–2.6 m | 10.9 m |
| High Line at W 34th St (way 277945778) | 5.2 m | 5.2 m |

**Traps found:**
- Point class 17 usually means "bridge deck". In this survey it means "overlap default" and is also on roofs and sidewalks, so class codes are not used.
- The survey is from March–April 2014, with some 2013 flights. Hudson Yards and anything else built later is missing or shows a building site.

## Which sources we trust, and for what

| Source | Trusted for | Not trusted for |
|---|---|---|
| OSM geometry and names | Where paths, stairs and streets are; it is detailed and current | – (one name typo found and corrected) |
| OSM `layer`, `bridge` | Which way passes over which | Real height, or whether two ways meet: 10th Avenue, W 34th St and area 279829745 are all wrong |
| OSM elevators | That one exists | How it is connected: two are attached to nothing |
| LiDAR 2014 | Deck heights and checking OSM's joins | Anything built since, and decks under a roof |
| 3DEP terrain | Street heights | Under bridges, at excavations, on decks |
| ORS | Finding the route on the network it is given | Levels: it has no notion of them |

Where OSM and the measurements disagree about a join, the measurement wins if the structure existed in 2014. Otherwise the cautious choice is to cut.
