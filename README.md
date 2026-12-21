# Elevation-aware pedestrian routing (prototype)

Routes people on foot around the High Line and the Brooklyn Bridge in New York, either with stock
OpenRouteService (`2d`) or with ORS plus a layer that keeps elevated walkways and streets apart
(`elevation-aware`). Design and reasons: [docs/architecture.md](docs/architecture.md).

**Status (21 Dec 2026): checkpoint 1.** Routing, data fixes and level detection work. Segment labels,
elevation profile and spoken cues come next.

## Run

```bash
docker compose up --build
```

This starts four containers: `prep` fixes the OSM extract and exits; `ors-raw` and `ors-aware` run stock
ORS v10.2.0 on the raw and fixed extracts; `api` serves the map and the API on http://localhost:8000 (API docs at
`/docs`). It is ready when `curl localhost:8000/health` returns `{"ors_raw":true,"ors_aware":true}`.

## Use the map

Open **http://localhost:8000**. The side panel, top to bottom:

- **From / To.** Click the map to set A, then B, or type `lat, lon` in a box and press Enter. Click a box to
  choose which point the next map click moves; ⇅ swaps them. Once both are set, clicking the map does
  nothing, so panning can't move them by accident: drag a pin, or click its box first. Each box shows the nearest corner from OSM
  (`GET /place`). The route starts and ends at the exact point, joined to the nearest path (a short dotted line).
- **Paths**, under the boxes: Recommended (ORS's default, prefers footpaths) or Shortest.
- **Route card** with two tabs, **Elevation-aware** (blue) and **2D (stock ORS)** (dashed red), each with its
  distance and time. A ✕ on the 2D tab means it changes level with no stairs. A line at the top says whether the
  routes match and why not. Each tab lists where its route changes level (click one to zoom there) and the turn-by-turn.
  Where the deck runs right above the street, the Elevation-aware tab says when the other level is also close
  and offers a button to start or end there.
- **Map key**, in two groups: routes, and structures (decks, stairs, elevators, cuts).
- **Test scenarios:** one row of buttons, T1–T6 (hover for the name; the description shows below). Each sends the level its description states. A link like
  http://localhost:8000/#T2 opens one directly.

Both routes are on the map (the dashed 2D line over the blue one, so both show where they share streets); switch
either off in the box at the top right of the map. Stair and elevator icons mark every way on and off a
deck (labels show when zoomed in). The map background needs internet access (OpenStreetMap map images); routes
and structures draw without it.

Top right of the map: switch between **Map** and **Satellite** (Esri World Imagery, for viewing only),
and turn the structures layer on or off. `?view=satellite` in the link opens the satellite view.

**Why the blue route can be longer than the red one.** Both use ORS's default `recommended` weighting,
which prefers footpaths and quiet ways over the strictly shortest path. The 2D route often climbs onto the
High Line because of that, then saves distance by stepping off the deck where there are no stairs. Tick
*Strictly shortest* (API: `"preference": "shortest"`) to compare shortest routes.

## Call the API

Coordinates in requests are `[lat, lon]`; GeoJSON in replies is `[lon, lat]`.

**2d baseline.** A street corner under the High Line (test T2). Stock ORS starts the route on the deck
and then drops onto 10th Avenue:

```bash
curl -s localhost:8000/route -H 'content-type: application/json' \
  -d '{"origin":[40.74370,-74.00680],"destination":[40.74590,-74.00500],"mode":"2d"}'
```

**Elevation-aware, level unknown.** The point is 7.7 m from the deck and 9.7 m from a sidewalk, so the
API asks instead of guessing (`level_ambiguous: true`, with a question for the app to show):

```bash
curl -s localhost:8000/route -H 'content-type: application/json' \
  -d '{"origin":[40.74370,-74.00680],"destination":[40.74590,-74.00500]}'
```

**Elevation-aware, level known.** The answer goes back as `origin_level` (`ground` or `elevated`). The route
stays on the sidewalk. (To skip the question and take the way nearest the exact point, as the map page
does, send `"when_unsure":"nearest"`; the reply's `also_near` names the other level and its distance.)

```bash
curl -s localhost:8000/route -H 'content-type: application/json' \
  -d '{"origin":[40.74370,-74.00680],"destination":[40.74590,-74.00500],"origin_level":"ground"}'
```

Instead of `origin_level`, an app can send `track`: its recent positions, `[[lat, lon], ...]`, oldest
first. The API uses it to work out the level where it can (see D2a in the architecture).

**Stairs and elevators.** Every reply carries `level_changes`: each place the route goes up or down, with
the stairs or elevator used, a plain-English line (e.g. "Take the stairs up to the High Line near West 14th
Street & 10th Avenue.") and the OSM IDs. A change of level with no stairs or elevator is reported as
`no-access`: that is the 2D failure. `curl -s localhost:8000/access-points` lists every stairway and
elevator between a deck and the street (24).

**Data fixes.** `curl -s localhost:8000/issues` lists every join cut, join kept and elevator linked, with
OSM IDs and whether a person has reviewed it. Reviewed decisions live in
[data/overrides.yaml](data/overrides.yaml).

## Data

`data/area.osm.pbf`: OSM walking network for both sites, from the Overpass API (`overpass-api.de`,
`osm_base` 2026-12-21T03:34:16Z). © OpenStreetMap contributors, ODbL 1.0. See
[research/snapshots/README.md](research/snapshots/README.md).
