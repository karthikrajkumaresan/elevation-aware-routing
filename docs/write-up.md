# Elevation-aware pedestrian routing: write-up

*Draft of 2026-12-22. Every number comes from the repo's tests and data.*

## The problem

Walking routes in New York go wrong where paths are stacked. The High Line runs about 8 m above 10th Avenue; on a flat map the two overlap. Stock OpenRouteService (ORS) starts a street walker on the High Line, then sends them off its edge onto 10th Avenue, where there are no stairs.

This is mostly **not** an elevation problem. ORS joins paths wherever OpenStreetMap (OSM) says they share a point, and OSM says the deck and the avenue share two. The router does as it is told, so the network has to be right first. Heights then do two jobs: describe the walk, and check the network.

**Assumptions:** the walker can use stairs; a phone's GPS cannot tell which level they are on; the OSM extract is from 21 Dec 2026 and the heights from 2014.

## What the research showed

- **OSM** separates levels well almost everywhere: 138 crossings on the High Line and 71 on the bridge are correctly unjoined. The failures are a few specific errors: a deck area joined to 10th Avenue, two elevators attached to nothing, a deck area with no level tag. `layer` is only an order, not a height.
- **ORS** has no notion of levels. It snaps to the nearest path, even one overhead, and its instructions never mention stairs or climbs. OSRM fails the same way.
- **Heights:** SRTM's 16 m error is twice the height of the High Line. Terrain models remove bridges, so they put the Brooklyn Bridge walk at river level. LiDAR measures the deck itself, so that is what I used for decks, with the USGS terrain model for streets.

Sources, links and what each is trusted for: [research-osm-ors.md](research-osm-ors.md).

## The design

1. **Fix the map before routing.** Split points where a deck and a street touch with no stairs, elevator or level join. Connect the loose elevators. Log every change with OSM IDs.
2. **Route with stock ORS**, twice: on the raw map (2D) and on the fixed one. The baseline is a real engine on real data, not something built to fail.
3. **Place the walker on a level:** stated, worked out from their recent track, or asked. Never guessed silently.
4. **Describe the result:** match the route back to OSM, then add the profile, segment classes and cues from fixed templates.

**Rejected:** changing ORS itself (slow to build, hard to maintain); my own router (the baseline would be a straw man); correcting routes afterwards (can't add a missing elevator); hand-editing OSM (doesn't carry over to other places). Details: [architecture.md](architecture.md).

## Results

| Trip | 2D | Elevation-aware |
|---|---|---|
| Street under the High Line (T2) | 314 m, steps off the deck | 288 m, stays on the street |
| Street past the High Line (T3) | 478 m, climbs onto the deck from the road | 471 m, stays on the street |
| High Line entrance at W 34th St (T8) | 332 m by road, ends on the street below the deck | 257 m, ends on the deck as asked |
| Same two points near W 18th–25th St (T7) | can't tell them apart | deck 498 m, street 545 m, 8 m apart in height |
| High Line, Brooklyn Bridge, under the bridge, up at 14th St (T1, T4, T5, T6) | same route | same route, now with heights and cues |

On 280 random trips, elevation-aware mode had no impossible steps. 2D had one on 15 of the 140 High Line trips.

## The failure worth explaining

My first fix followed the tags: a deck touching a street with no stairs must be an error, so cut it. That repaired 10th Avenue and **closed a real entrance**. At West 34th Street the High Line comes down to the pavement, but its tags still say it is raised.

The tags could not settle it, so I measured. At 10th Avenue the deck is 8 m above the street; at 34th Street the gap is zero. Using heights as evidence cut the number of splits from 25 to 16, reopened 34th Street, and found an error nobody had listed: a deck area with no level tag, touching a street path that runs beneath it.

## What is still wrong

- The heights are from 2014. Around Hudson Yards they show a building site. The service detects the jumps and warns, on 66 of the 280 random trips.
- 10 of the 16 cuts are not confirmed by a measurement and have not been checked by a person.
- Where the two loose elevators come out is a guess.
- It covers two small areas. The method carries over to other places; the heights would have to be fetched for each.

**Next:** use the city's 2017 LiDAR, report the errors to OSM, and use the phone's barometer to tell the level without asking.
