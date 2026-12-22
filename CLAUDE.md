# CLAUDE.md

An elevation-aware pedestrian routing prototype for the High Line and the Brooklyn Bridge in New York.

Read `problem.md` first. It is the full problem statement: what is needed, the four parts and the deliverables.

## Target date

**22 Dec 2026.** Every decision should favour a working, explained prototype on time over a broad one that isn't finished.

## Working agreement

- Agree the solution design before any build work starts: propose options and trade-offs, get a decision, then build. Don't start a large implementation on your own.
- Work in small, runnable steps; after each, show what changed and how to run it.
- Every decision in the write-up needs a clear reason; flag every assumption.
- Never invent sources, OSM IDs, elevations or test results. Cite real OSM ways/relations and real datasets, and record where each fact came from.
- Commit, push or change repository access only when asked.

## What must be delivered (from problem.md)

1. Research notes: OSM tagging of elevated structures, routing engine support and limits, elevation sources, real data for both sites.
2. Architecture with the reasoning and rejected alternatives.
3. Prototype:
   - `docker compose up` starts everything, with no manual steps;
   - HTTP API: origin, destination, mode (`2d` or `elevation-aware`) → route geometry, elevation profile, segment classes, navigation cues;
   - a simple visual comparison (map or GeoJSON plus profile);
   - real walking-network data; cached data is fine if the logic is reusable.
4. Validation: at least 4–5 scenarios, failure analysis, one meaningful fix explained.
5. Deliverables: repo, README with `curl` examples, short demo video, 1–2 page write-up.

## Layout (update as it is built)

- `problem.md`: the problem statement.
- `docs/research-osm-ors.md`: findings on real OSM data, OSRM and stock ORS (with OSM IDs and test results).
- `docs/architecture.md`: decision log and failure analysis.
- `docs/write-up.md`: 1–2 page write-up; `docs/demo-script.md`: what to record.
- `docs/open-questions.md`: the questions asked before building, now closed.
- `docs/*.html`: local working aids (open with `open docs/<file>.html`); not deliverables:
  - `explainer.html`: primer on routing graphs, layers, snapping and elevation;
  - `spike-compare.html`: 2D vs elevation-aware maps for the six tests;
  - `dataflow.html`: real data at each step for test T2;
  - `solution-plan.html`: one-page plan of what to build (pipeline, build order, weak points, decisions needed).
- `research/scripts/`: reproducible research scripts (Overpass fetch, analysis, OSRM/ORS test runs, `run_ors_local.sh`).
- `research/snapshots/`: data snapshots the findings rely on; source and licence in its `README.md`.
- `research/spike/`: **throwaway** prototype of option A (preprocess + level-aware snapping); rebuild properly once the design is agreed.
- `README.md`: how to run and call the API.
- `docker-compose.yml`, `Dockerfile`, `requirements.txt`: `prep` → `ors-raw` + `ors-aware` (stock ORS v10.2.0) → `api` on :8000.
- `app/`: the service. `osm.py` (load + level rules), `prep.py` (fix the extract: cut joins, link elevators, overrides), `network.py` (nearest way per level), `level.py` (D2a level detection), `access.py` (access points, route matching to OSM ways, level changes + labels), `ors.py` (ORS client), `main.py` (FastAPI).
- `app/` also: `heights.py` (stored heights, cleaning), `structures.py` (which ways form one structure), `profile.py` (profile, segments), `cues.py` (cue templates).
- `data/`: `heights.json.gz` (terrain and LiDAR heights per way, built by `research/scripts/build_heights.py`), `area.osm.pbf` (raw extract, copy of the research snapshot) and `overrides.yaml` (reviewed join decisions).
- `tests/test_offline.py`, `tests/test_scenarios.py` (needs the service), `tests/random_trips.py`.
- `tests/tracks.py`: synthetic GPS tracks for level-detection tests (labelled synthetic).
- `app/static/index.html`: map UI served at `/` (Leaflet 1.9.4 stored in `app/static/vendor/leaflet`, BSD-2; OSM map images). `/#T2` opens a scenario; `?view=satellite` opens the satellite view (Esri World Imagery: viewing only, not for tracing into OSM). API option `preference`: recommended (default) | shortest. The page never asks for a level: it sends `when_unsure: "nearest"` (exact point, nearest way; a button in the result offers the other level when it is also close). Side panel: heading → From/To boxes (names from `GET /place`) → route card with Elevation-aware / 2D tabs and a note on why they match or differ → test scenarios (one row of eight buttons); the map key is a foldable box at the map's bottom right. Both routes always drawn (2D dashed on top); each can be switched off in the map's top-right layer box; scenario presets send their stated levels. API default stays `ask`. `app/scenarios.py`: T1–T8, shared by UI and tests.

## Status (keep current)

As of 2026-12-22:
- **Built:** all four parts. `POST /route` returns the elevation profile, segments and cues in both modes; scenarios T1–T8 on the page. Decisions D1–D6 and the failure analysis are in `docs/architecture.md`.
- **Tests:** `pytest` (47) and `python -m tests.random_trips [seed]`, both with the service up.
- **Left:** finalise `docs/write-up.md`; record the demo (`docs/demo-script.md`).
- **Known limits:** heights are from 2014 (Hudson Yards is wrong, with a warning); 10 of 16 cuts are unconfirmed.
- After changing `data/` or `app/`, restart with `docker compose up -d --build --force-recreate`, or ORS keeps its old graph.
- **Run locally:** Docker is Colima (`colima start`). `docker compose up -d --build`, then see README. Local Python: `.venv` (`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`).

## Tech preferences

Python for the service, Docker for running it.
