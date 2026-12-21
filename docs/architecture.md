# Architecture: elevation-aware pedestrian routing

Status: **in progress.** D1, D2 and D2a agreed; D3–D6 open. Decisions are recorded as they are agreed. Evidence for every claim is in [research-osm-ors.md](research-osm-ors.md).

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

### D2. Keeping levels apart and placing start/end points: option A. *Agreed 2026-12-21.*

**Option A.** Python preprocesses the OSM extract before ORS builds its graph, and snaps points with level awareness per request. ORS itself stays stock.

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

**Second case found through the UI (2026-12-21):** West 14th St (≈40.7419, -74.0075) → West 17th St (≈40.74446, -74.00773), both on the street. The 2D route (394 m, ORS `recommended`) climbs stairs 277885769 onto the High Line, walks the deck and steps off through area 277945780 at nodes 8261123509/8261123510 onto 10th Avenue. The elevation-aware route stays on sidewalks: 408 m with `recommended` and 388 m with `shortest`. Raw 2D with `shortest` is also 388 m, so the illegal drop doesn't even save distance; `recommended` prefers the High Line as a footpath. A legal route over the deck (up and down real stairs) is 431 m. Both modes always use the same preference.

**Known weakness:** the rule cut 25 joins. Two are the real 10th Avenue error (8261123509, 8261123510). Several are probably wrong, where a raised structure is level with adjacent ground (Brooklyn Heights Promenade, Hudson Yards plaza, the High Line north end, area 279829745). They need imagery review and overrides.

**Alternatives:**
- **B:** post-check the ORS route and re-query with `avoid_polygons`. It can't add missing elevators and may block legitimate paths.
- **C:** hand-edit OSM for the two sites. Accurate, but not reusable logic.

### D2a. Working out which level the user is on. *Agreed 2026-12-21.*

**Problem.** A street point at 10th Ave & 17th St is 8.4 m from the High Line deck (T2). Phone GPS in Manhattan is often off by more than that horizontally, and GPS altitude is worse than the deck's height above the street. So the location alone can't say whether the user is on the deck or under it.

**In the prototype:**
1. **Only ask when it matters.** The start point is *ambiguous* when walkable ways of more than one level (ground and elevated) are within a radius of it (proposed 20 m; to tune). Otherwise the single level found is used and nothing else happens.
2. **An explicit level wins.** If the request has `origin_level` (`ground` | `elevated`), use it.
3. **Recent walking track.** The request may carry `track`: recent positions, oldest first. Walk it back from the newest point to the last point where only one level was within the radius. That level is the user's level, unless the track has since passed a connector between levels (steps, elevator, ramp), in which case it stays ambiguous. If the track clearly follows one level's way geometry (for example the deck's curve where no street is below), that level is used.
4. **Ask the user.** If it is still ambiguous, the API doesn't guess. It returns `level_ambiguous: true`, the candidate levels with the named structure from OSM (e.g. "High Line" or "10th Avenue"), and a question for the app to show, e.g. "Are you on the High Line or on the street?". The app calls again with `origin_level`.
- The same rule applies to the destination, without a track. `destination_level` wins; otherwise, if it is ambiguous, the API asks. A destination is picked on a map, not measured by GPS, so it is checked within 5 m first.

**Test data assumption:** we have no real GPS tracks from either site. Tests use synthetic tracks laid along real OSM ways, with added noise. They are labelled as synthetic everywhere.

**Built and tested 2026-12-21** (`app/level.py`). A destination is checked within 5 m first, because it is picked on a map rather than measured by GPS; only then within 20 m. Results with synthetic tracks (real routes on the fixed network, every 10 m, up to 5 m of noise, 10 seeds):
- a street walk along 10th Avenue towards the T2 point: **ground 10 out of 10**;
- a deck walk from Gansevoort Street along the High Line to the same point: **asks 10 out of 10**, never wrong.

Why the deck walk can't be resolved: along the High Line between Gansevoort and 17th Street, ground ways lie within 1–4 m of the deck path for most points, and the walk passes stairs every couple of blocks (near 16th and 17th Streets). Horizontal position, even as a track, cannot separate a deck walker from someone walking below. This is the strongest argument for the barometer in a real app.

**In a phone app (documented, not built): barometer.** Phones have a barometric pressure sensor (iPhone: `CMAltimeter` in Core Motion; Android: `Sensor.TYPE_PRESSURE` and `SensorManager.getAltitude()`). Pressure falls by about 0.12 hPa per metre of climb, so the sensor detects *changes* in height over a few minutes well enough to notice a climb from street to deck. It is poor at *absolute* height, because the weather moves pressure during the day, so it needs a known starting level. Not every phone has one. Used with the track, it would replace most of the "ask the user" cases: a climb of about deck height near an access point means the user is on the deck. Comparing a climb with deck height needs a cited deck height, the same open item as D3.

**Map page (changed 2026-12-21):** the page doesn't ask. It sends `when_unsure: "nearest"`, so a clicked point that is near both levels starts or ends on the way nearest the exact point, and the reply's `also_near` names the other level and its distance; the user can pick Street or Deck instead. The API default stays `ask`, for a phone app. Effect on T2's start point (no level given): the deck is 8.3 m away and 10th Avenue 9.7 m, so the exact point starts on the deck. The test scenarios therefore send the level their description states.

**Why not now:** the prototype is a server with no phone, so there is no sensor to read; passing in made-up sensor values would add little over `origin_level`.

## Open decisions (not yet discussed)

Options are to be researched and presented one at a time. Nothing below is decided, and no facts are asserted yet.

### D3. Elevation source for the profile
How to get heights along the route, especially on the High Line deck and the Brooklyn Bridge promenade, where terrain models give street or water height. Candidates to research:
- SRTM (global, coarse);
- USGS 3DEP DEM;
- NYC/NYS LiDAR (bare-earth vs surface);
- OSM `ele`/`incline` (absent on both decks per research);
- a structure model: ground DEM for street segments, plus deck heights at access points interpolated along `bridge` segments, with every assumed height cited.

### Access points and level changes on a route (built 2026-12-21, `app/access.py`)

Built ahead of D4 so the map can show where people get on and off the decks. The rules below are a first version of D4.

- **Access point:** a connected group of stairs, elevators, ramps and the elevator links prep adds, that touches an elevated way and a ground way. Landings between flights (walkable ways under 30 m with stairs at both ends) belong to the group. A ground way under 40 m that leads straight onto a deck counts as the deck side: at the Brooklyn end of the bridge OSM tags the top landing and every flight as street level (ways 1256165015–1256165022, 39513382). **24 found** (`GET /access-points`), named by the nearest roads within 50 m.
- **Matching a route to OSM:** ORS returns no way IDs, so each route edge is matched to the OSM way that has both end nodes adjacent (within 1 m); the partial edges at each end take their neighbour's way.
- **Level changes on a route:** through a connector (stairs/elevator/ramp, up or down); *at-grade* (a deck way continues end to end into a ground way); *no-access* (level changes at a node with neither: physically impossible). Flights within 20 m merge into one.
- **Structure runs:** a run of consecutive same-named ways with no connector inside counts as one structure; if any way in it is elevated, all of it is. This removes the Brooklyn Bridge flipping (only spans over streets are `bridge=yes`). It does not use names alone: the "High Line" footway 277885768 at West 14th St is the street-level approach to the stairs and stays ground.
- **Results:** T2, T3 and the West 14th → 17th case show a *no-access* step off the High Line onto 10th Avenue in 2D only; elevation-aware routes have none. T4: one at-grade entry at Park Row, one stairs-down exit at Prospect St & Cadman Plaza East.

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
