"""Shared test scenarios: (name, origin (lat, lon), destination (lat, lon)).

Every coordinate was picked from a node of a real way in research/snapshots/area.osm.pbf
(osm_base 2026-12-21T03:32:19Z); the way is noted in the comment.
LEVELS gives the intended level of each end ("ground" or "elevated"), used by level-aware snapping.
"""
TESTS = [
    # Gansevoort stairs top (High Line 277885764) -> deck near 30th St (558490192)
    ("T1 along High Line: Gansevoort stairs top -> 30th St", (40.73982, -74.00818), (40.75232, -74.00194)),
    # 10th Ave & W 17th St street corner -> 10th Ave & W 20th St
    ("T2 street origin under High Line (10th Ave/17th) -> 10th Ave/20th", (40.74370, -74.00680), (40.74590, -74.00500)),
    # 10th Ave near W 22nd St sidewalk -> 10th Ave & W 17th St corner
    ("T3 10th Ave near 22nd St (street) -> 10th Ave & 17th St corner (street)", (40.74730, -74.00500), (40.74370, -74.00680)),
    # Centre St sidewalk at Chambers St (496162979) -> DUMBO, Water St (1256165051)
    ("T4 Centre St at Chambers St -> DUMBO Water St (cross the Brooklyn Bridge)", (40.71366, -74.00376), (40.70335, -73.99365)),
    # Pearl St sidewalk north of the bridge (1015725208) -> Water St south of it (46154300)
    ("T5 Pearl St -> Water St under the bridge (must stay at street level)", (40.70967, -74.00171), (40.70816, -74.00213)),
    # W 14th St street (196117075) -> High Line deck near W 22nd St (350563861): enter mid-route
    ("T6 W 14th St (street) -> High Line deck near 22nd St (enter mid-route)", (40.74159, -74.00687), (40.74718, -74.00527)),
]

LEVELS = {
    "T1": ("elevated", "elevated"),
    "T2": ("ground", "ground"),
    "T3": ("ground", "ground"),
    "T4": ("ground", "ground"),
    "T5": ("ground", "ground"),
    "T6": ("ground", "elevated"),
}
