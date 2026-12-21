# Architecture: elevation-aware pedestrian routing

Status: **in progress.** D1 agreed; D2 proposed (waiting for a decision); D3–D6 open. Decisions are recorded as they are agreed. Evidence for every claim is in [research-osm-ors.md](research-osm-ors.md).

## Problem in one paragraph

Pedestrian routing on OSM data gets vertical structures wrong. Testing stock ORS v10.2.0 and OSRM on current OSM data reproduced this on the High Line:
- a street-level origin at 10th Ave & 17th St snaps onto the deck 8.4 m away;
- the route then drops from the deck onto 10th Avenue through a `highway=pedestrian` `area=yes` polygon (way 277945780) that shares two nodes with the avenue.

Two High Line elevators (nodes 5208498559, 5208498560) are not attached to any way. Neither engine says anything about stairs, levels or the Brooklyn Bridge climb in its instructions. Elsewhere, separation by shared nodes already works: 138 crossings on the High Line and 71 on the Brooklyn Bridge are correctly not joined.

## Decision log

### D1. Routing engine: hybrid, stock ORS + Python layer. *Agreed 2026-12-21.*

- **`2d` mode:** stock ORS (`openrouteservice/openrouteservice:v10.2.0`, `foot-walking`) on the raw OSM extract. This is an honest baseline: real engine, real data, no artificial breakage, and it shows the failures above.
- **`elevation-aware` mode:** the same ORS engine, plus a Python layer that
  1. fixes the extract before ORS builds its graph;
  2. picks start and end points with level awareness before calling ORS;
  3. adds the elevation profile, segment classes and cues to the ORS route.
- **Why:** it uses the engine the problem statement names and shows exactly where extra engineering is needed around it. Stock ORS on the small extract builds in under 2 s, using about 10 MB of graph in a 4 GB Docker VM, so `docker compose up` stays fast.
- **Rejected:**
  - *Custom Python graph only.* Full control, but the baseline would be our own straw man, and it doesn't answer "how does this integrate with an existing engine".
  - *Modifying ORS internals (Java).* Too slow to build and explain in two days; the same effect is reachable through its input data.
  - *GraphHopper / Valhalla.* Same shape as ORS, with no advantage that justifies leaving the engine the problem statement names.

### D2. Keeping levels apart and placing start/end points: *proposed, waiting for a decision*

**Proposal: option A.** Python preprocesses the OSM extract before ORS builds its graph, and snaps points with level awareness per request. ORS itself stays stock.

1. **Classify each way:**
   - *connector:* `highway=steps|elevator`, `ramp=yes` or `conveying`;
   - *elevated:* `bridge`≠no or `layer`≥1;
   - *below:* `tunnel` or `layer`<0;
   - *ground:* everything else.
2. **Cut illegal joins.** A node shared by an elevated and a non-elevated non-connector way gets split, and the elevated side receives a copy of the node. It is not split if a connector or `highway=elevator` node is there, or if it's an abutment (end-to-end continuation, neither way closed). Every cut is logged.
3. **Link orphan elevators.** A `highway=elevator` node on no way gets a footway link to the nearest deck node and the nearest ground pedestrian node, each within 25 m (tagged `jaunt:connector=elevator`).
4. **Overrides file** of reviewed exceptions (way/node IDs, decision, reason) for places where the rule is wrong.
5. **Level-aware snapping.** Nearest point on a walkable way of the requested level (ground by default; `origin_level` / `destination_level` = `elevated` to override). That exact point is passed to ORS.

**Evidence (spike, `research/spike/`, `docs/spike-compare.html`):**
- T2 and T3 no longer drop onto, or climb from, 10th Avenue.
- Both orphan High Line elevators (5208498559, 5208498560) get linked.
- T5 (stay under the bridge) is unchanged.
- Cutting alone stops the impossible drop. Snapping alone is needed so a street user isn't started on the deck: tested on stock ORS with the fixed data but raw points, the route still starts "Head north on High Line".

**Known weakness:** the rule cut 25 joins. Two are the real 10th Avenue error (8261123509, 8261123510). Several are probably wrong, where a raised structure is level with adjacent ground (Brooklyn Heights Promenade, Hudson Yards plaza, the High Line north end, area 279829745). They need imagery review and overrides.

**Alternatives:**
- **B:** post-check the ORS route and re-query with `avoid_polygons`. It can't add missing elevators and may block legitimate paths.
- **C:** hand-edit OSM for the two sites. Accurate, but not reusable logic.

## Open decisions (not yet discussed)

Options are to be researched and presented one at a time. Nothing below is decided, and no facts are asserted yet.

### D3. Elevation source for the profile
How to get heights along the route, especially on the High Line deck and the Brooklyn Bridge promenade, where terrain models give street or water height. Candidates to research:
- SRTM (global, coarse);
- USGS 3DEP DEM;
- NYC/NYS LiDAR (bare-earth vs surface);
- OSM `ele`/`incline` (absent on both decks per research);
- a structure model: ground DEM for street segments, plus deck heights at access points interpolated along `bridge` segments, with every assumed height cited.

### D4. Segment classification
How to label stretches as street, stairs, ramp, elevated-path, bridge, underpass, elevator. The spike showed per-way tags flip bridge ↔ street on the Brooklyn Bridge approaches (only spans over streets are `bridge=yes`), and that one untagged deck area (279829745) reads as street. Options include per-way tags, structure-level grouping (connected named structure, e.g. the whole promenade between its ends), or both, with a smoothing rule.

### D5. Navigation cues
How to turn segment transitions and the elevation profile into spoken cues. For example: "Take the stairs up to the High Line at Gansevoort Street"; "The path climbs gradually ahead". Open questions:
- rules vs template vs LLM rephrasing (facts must come from data);
- what counts as a meaningful level change or grade;
- how to name places;
- not repeating OSM name typos ("Brookyln").

### D6. Docker, API and viewer shape
- `docker compose up` with two stock ORS services (raw and fixed data), a Python API (FastAPI likely) and a preprocessing step at build or start time.
- API: origin, destination, `mode` = `2d` | `elevation-aware`, optional level hints → geometry, profile, segments, cues, instructions, warnings. `docs/dataflow.html` shows a proposed response.
- Viewer: a static page with map and profile side by side; map tiles or plain OSM geometry.

## Build plan

To write once D2–D6 are agreed. It must fit the 22 Dec 2026 target date.
