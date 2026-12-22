# Architecture: elevation-aware pedestrian routing

Status: **built.** D1, D2 and D2a agreed 2026-12-21; D3–D6 agreed in outline and built 2026-12-22 (what changed from the outline is said in each). Evidence for every claim is in [research-osm-ors.md](research-osm-ors.md).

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

### D2b. Cut or keep: measured heights decide. *Built 2026-12-22, `app/heights.py`, `app/prep.py`.*

Tags alone made wrong cuts (the known weakness above). Now the measured height of the deck at each join is used too:

1. **Keep** a join where the deck is within 1.5 m of the terrain for 15 m around it. The height survey is from 2014 and a deck built later would also show no gap, so this counts only if the same structure was measured raised elsewhere, or the way has no `bridge` tag at all.
2. **Mark as deck** a street-level way that was measured more than 5 m above the terrain all along and shares two or more nodes with a deck.
3. Everything else follows the tag rule. Overrides still win.

| | Tags only | With heights |
|---|---|---|
| Joins cut | 25 | 16 |
| High Line entrance at West 34th St (node 5851983199) | cut: **wrong** | kept, gap −0.2 m |
| 10th Avenue joins (8261123509, 8261123510) | cut | cut, gap 8.6 m and 8.5 m |
| Deck area 279829745 near West 23rd St (no level tag) | treated as street, cut off from the deck: **wrong** | treated as deck, gap 8.3 m |
| Street path 277945797 touching that area (node 2845975410) | joined to the deck: **missed** | cut, gap 8.1 m |

Of the 16 cuts, 6 are confirmed by a measured gap of 2.5 m or more, including both at 10th Avenue. The other 10 are not confirmed and no person has reviewed them: 5 have no measurement, and 5 have one that settles nothing (no gap, or a "deck" below street level, which suggests it was built after the 2014 survey).

### D3. Heights: terrain model on the street, LiDAR on the decks. *Built 2026-12-22.*

- **Street:** USGS 3DEP bare-earth terrain model.
- **Decks:** the surface measured by the 2014 USGS LiDAR survey, within 1.5 m of the path, every 5 m.
- **Stairs and elevators:** a straight line between the measured heights at both ends.
- Heights are prepared once (`research/scripts/build_heights.py`) and stored per OSM way in `data/heights.json.gz` (0.3 MB), so the service needs no network and the script works for any area with the same sources.
- **Changed from the outline:** the plan was published deck heights with citations. The LiDAR measures the decks directly, so no height is assumed.

Raw readings need cleaning, and each rule comes from an error seen in the data:

| Error | Example | Rule |
|---|---|---|
| LiDAR sees the roof of a building over the deck | High Line through the buildings near W 15th–16th St reads 31 m, near W 13th St 75 m | No deck point may be higher than a 12 % slope allows from its neighbours; the gap is filled from both sides |
| LiDAR sees the bridge towers | 82 m on a 41 m deck | same |
| The point falls beside the deck and hits the street | 3 m on an 11 m deck | Dropped if the deck around it is well above the terrain |
| Narrow pits in the terrain model | 10th Avenue sidewalk, 2 m down and up in 15 m | Dips under 30 m wide and over 0.7 m deep are filled |
| Terrain under a bridge is interpolated from the abutments | Prospect St under the Brooklyn Bridge | Even slope between the terrain before and after the underpass |

- Every profile point says where it came from: `measured`, `terrain`, `filled` or `between levels`. Remaining jumps of more than 2 m are listed as `doubtful` and raised as a warning.
- **Rejected:** SRTM (specified to 16 m vertical error, more than the High Line is high); terrain only (puts the bridge walk at river level: −1.6 m under a 42 m deck); a level-only profile (cannot show the bridge's climb).

### Access points and level changes on a route (built 2026-12-21, `app/access.py`)

Built ahead of D4 so the map can show where people get on and off the decks. The rules below are a first version of D4.

- **Access point:** a connected group of stairs, elevators, ramps and the elevator links prep adds, that touches an elevated way and a ground way. Landings between flights (walkable ways under 30 m with stairs at both ends) belong to the group. A ground way under 40 m that leads straight onto a deck counts as the deck side: at the Brooklyn end of the bridge OSM tags the top landing and every flight as street level (ways 1256165015–1256165022, 39513382). **24 found** (`GET /access-points`), named by the nearest roads within 50 m.
- **Matching a route to OSM:** ORS returns no way IDs, so each route edge is matched to the OSM way that has both end nodes adjacent (within 1 m); the partial edges at each end take their neighbour's way.
- **Level changes on a route:** through a connector (stairs/elevator/ramp, up or down); *at-grade* (a deck way continues end to end into a ground way); *no-access* (level changes at a node with neither: physically impossible). Flights within 20 m merge into one.
- **Structure runs:** a run of consecutive same-named ways with no connector inside counts as one structure; if any way in it is elevated, all of it is. This removes the Brooklyn Bridge flipping (only spans over streets are `bridge=yes`). It does not use names alone: the "High Line" footway 277885768 at West 14th St is the street-level approach to the stairs and stays ground.
- **Results:** T2, T3 and the West 14th → 17th case show a *no-access* step off the High Line onto 10th Avenue in 2D only; elevation-aware routes have none. T4: one at-grade entry at Park Row, one stairs-down exit at Prospect St & Cadman Plaza East.


### D4. Segment classes. *Built 2026-12-22, `app/structures.py`, `app/profile.py`.*

`street`, `stairs`, `elevator`, `ramp`, `elevated-path`, `bridge`, `underpass`.

- **By structure, not by way.** Ways with the same name that share nodes are one structure; if one is elevated, all are. The Brooklyn Bridge Promenade is one `bridge` segment of 1.8 km instead of flipping between bridge and street.
- **Bridge or elevated path:** `bridge` if the name says so, or for an unnamed `bridge=yes` structure under 150 m; otherwise `elevated-path`. Tags can't tell them apart: the High Line is also tagged `bridge=yes` or `viaduct`.
- **Underpass:** below-ground ways, and street stretches with an elevated way overhead (roads included, half-width from `lanes`).
- **Ramp:** only where OSM says so (`ramp=yes`, `conveying`). Neither site's main route has one, so no scenario shows this class. *Rejected:* calling any slope over 5 % a ramp, which would label uneven measurements.
- Pieces under 25 m take the label of the longer neighbour in the same group, so a street corner isn't its own segment.

### D5. Cues. *Built 2026-12-22, `app/cues.py`.*

- **Fixed templates filled from the route's own data.** *Rejected:* rephrasing by a language model, because every spoken fact must be traceable.
- **Four kinds, merged with the ORS turns:** level change ("Take the stairs up to the High Line near West 14th Street & 10th Avenue. You go up about 8 m."), structure ("Continue along the Brooklyn Bridge Promenade for 1.8 km."), slope ("The path climbs gradually ahead: about 30 m over the next 830 m.") and underpass ("You pass under the High Line. Stay on the street.").
- **A slope is announced** from 4 m of height, 80 m of length and 1.5 % grade. Smaller ones are not worth saying.
- Place names are the nearest road names in OSM; the "Brookyln" typo is corrected.

### D6. Docker, API and page. *Built 2026-12-22.*

- `prep` runs at start-up, then two stock ORS services (raw and fixed data) and the API.
- `POST /route` returns GeoJSON plus `elevation_profile`, `segments`, `cues`, `level_changes`, `instructions` and `warnings`.
- The page draws both routes on one height axis and one map. T7 compares the High Line with the street at the same place.

## Failure analysis

Found by testing, with what was done about each. "Random trips" is `tests/random_trips.py`: trips between random real nodes, in both modes. Two runs of 140 (seeds 7 and 8), half near each site.

| # | What went wrong | Cause | Status |
|---|---|---|---|
| 1 | Routes step off the High Line onto 10th Avenue with no stairs (T2, T3; 15 of 140 random High Line trips in 2D) | OSM area 277945780 shares two nodes with the avenue; ORS joins ways at shared nodes | Fixed: joins cut before ORS builds its graph. 0 of 280 random trips in elevation-aware mode |
| 2 | **Our own fix closed a real entrance** at West 34th St (T8) | The High Line comes down to the street there, but its tags still say `layer=1` | Fixed: measured heights decide (D2b) |
| 3 | Impossible steps could go unreported | ORS drops nearly straight points from its lines, so long stretches matched no OSM way | Fixed: match by length along the way |
| 4 | Elevators drawn as a single point were announced as level entrances "with no steps" | The deck and street ways both end at the elevator node | Fixed: elevator nodes are recognised |
| 5 | T5 "under the bridge" never went under it | Both test points were on the same side | Fixed: new points on either side |
| 6 | Heights are wrong where the ground was rebuilt after 2014 (Hudson Yards) or beside retaining walls | Age and resolution of the survey | **Open:** detected and warned about, on 66 of 280 random trips |
| 7 | 10 of the 16 cuts are unconfirmed | Missing or inconclusive measurement, no review | **Open:** listed in `GET /issues` |
| 8 | Where the elevators at 5208498559 and 5208498560 come out is a guess (nearest path within 25 m) | OSM attaches them to nothing | **Open:** marked as added by us |
| 9 | A random trip had a stretch with no heights (Cardinal Hayes Place, way 5673526) | Our code skipped streets tagged `access=private`, even with `foot=yes`; ORS walks them | Fixed: the `foot` tag wins, 24 more ways covered |
