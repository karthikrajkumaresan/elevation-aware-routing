# Problem: Elevation-Aware Pedestrian Routing and Navigation Cues

Problem statement for an elevation-aware pedestrian routing prototype in New York City.

- **Target date:** 22 Dec 2026
- **AI tools:** allowed
- **What matters:** researching the problem, weighing technical approaches, making clear architectural decisions, and turning them into a working solution.

Jaunt builds an experience-driven pedestrian navigation platform: context-aware walking experiences, beyond point-to-point navigation.

## 1. The problem

A person walks through New York City with turn-by-turn audio navigation. One walks onto the **High Line**, an elevated park above Manhattan's streets. Another crosses the **Brooklyn Bridge** pedestrian promenade.

Pedestrian routing built on OpenStreetMap (OSM) and engines such as OpenRouteService (ORS) can get vertical structures wrong. It may:

- route someone from an elevated walkway onto the street directly below it;
- treat two overlapping paths as physically connected;
- ignore the real stairs, ramps or elevators used to get on or off an elevated structure;
- fail to explain changes in level in the navigation instructions.

These are not only elevation-data problems. They involve pedestrian network connectivity, geographic topology, routing correctness and navigation intelligence.

**Challenge:** design and build a working prototype that understands these vertical relationships and produces accurate pedestrian routes with suitable navigation cues. Focus on the High Line and the Brooklyn Bridge.

## 2. Expected outcome

A self-contained application that shows the difference between standard 2D routing and elevation-aware pedestrian routing. It should:

- keep routes on elevated structures where appropriate, entering or leaving only through valid access points;
- give an elevation profile showing ascents, descents and changes in height;
- classify route segments, for example: street, stairs, ramp, elevated-path, bridge, underpass;
- generate natural-language cues that explain meaningful level changes.

Example cues (illustrative, not required wording):

- "Take the stairs up to the High Line at Gansevoort Street."
- "Continue along the Brooklyn Bridge pedestrian promenade. The path climbs gradually ahead."

The most important comparison to show: a route on the High Line against a route on the street at the same place.

## 3. Part one: research and investigation

Investigate and document, before building:

**OpenStreetMap data**
- How OSM represents elevated structures and pedestrian access.
- Tags and concepts: `layer`, `level`, `bridge`, `ele`, `incline`; `highway=steps`, ramps, elevators and access points.
- Connectivity between pedestrian paths at different levels.

**Routing engines**
- What ORS (or a comparable engine) already supports, and where extra engineering is needed.
- Be clear about the limits of the chosen engine.

**Elevation data**
- Sources such as SRTM, digital elevation models (DEMs) and NYC LiDAR.
- Accuracy, resolution, availability, and the limits of using terrain elevation for elevated structures.

**Real-world validation**
- Look at the High Line and Brooklyn Bridge in OSM.
- Identify the relevant ways, relations and access points, and any missing or questionable data.
- Document which sources you trust and why.

## 4. Part two: architecture and technical decisions

Design the approach before building. Explain:

- how pedestrian paths at several elevations are represented;
- how invalid connections between vertically separated paths are prevented;
- how legitimate entry and exit points are identified;
- how elevation profiles are calculated or approximated;
- how individual route segments are classified;
- how route information becomes useful audio cues;
- how the solution integrates with an existing routing engine.

Consider preprocessing the routing graph, modifying the engine, post-processing route output, or a hybrid. No specific architecture is expected; explain why you chose yours and which alternatives you rejected.

Address data quality: missing OSM tags, inaccurate elevations and other limits.

## 5. Part three: working prototype

A locally runnable solution:

**A. Dockerized application**
- Starts with `docker compose up`.
- Includes the needed services and a small OSM extract or prebuilt routing graph.
- No extra manual configuration.

**B. Working HTTP API**
Given an origin, a destination and a routing mode (standard 2D or elevation-aware), return:
- walking route geometry;
- elevation profile;
- segment classifications;
- navigation cues.

**C. Visual comparison**
A clear way to compare the standard route with the elevation-aware one: a lightweight map, a side-by-side view, or well-structured GeoJSON with an elevation profile. Visual polish doesn't matter; the engineering difference should be obvious at a glance.

**D. Real geographic data**
Use real walking-network data, not artificial straight-line connections. Precomputed data or cached routes are fine, as long as the routing and elevation logic is reusable and not hard-coded per example.

## 6. Part four: validation and failure analysis

Test at least 4–5 scenarios, including:

1. Walking along the High Line.
2. Entering or leaving the High Line mid-route.
3. Crossing the Brooklyn Bridge from Manhattan toward Brooklyn.
4. A route where an elevated structure should **not** be used.
5. Incomplete or incorrect geographic data.

Identify cases where the system gives wrong results. Fix at least one meaningful issue and explain the cause, the fix and what limits remain.

## 7. Deliverables

1. **Code repository** (GitHub or similar): full source, Docker configuration, required data, setup instructions.
2. **README:** how to start the app, call the API (with example `curl` requests) and view the comparison.
3. **Short demo recording:** the API, and how elevation-aware routing differs from the baseline.
4. **Engineering write-up (1–2 pages)**, including:
   - understanding of the problem and assumptions;
   - research findings and sources.

The write-up should also cover the architecture, the decisions and the failure analysis above.
