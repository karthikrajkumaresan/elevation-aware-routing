"""Test scenarios, shared by the UI presets and the tests.

Coordinates come from research/scripts/tests.py: each was picked from a node of a real way in
data/area.osm.pbf (osm_base 2026-12-21T03:32:19Z). Changed since: T2's destination is now sidewalk node 10168486392
at the 10th Ave & W 20th St corner (2026-12-22; the old point was mid-block, 22 m from any path). `levels` is where the person really is / wants to be;
the UI presets send it. `compare: "levels"` (T7) means: compare the deck with the street, both elevation-aware,
instead of comparing with 2d.
"""
SCENARIOS = [
    {"id": "T1", "title": "Along the High Line",
     "text": "From the top of the Gansevoort Street stairs to the deck near 30th Street.",
     "origin": [40.73982, -74.00818], "destination": [40.75232, -74.00194], "levels": ["elevated", "elevated"]},
    {"id": "T2", "title": "Street under the High Line",
     "text": "You are on the street at 10th Ave & W 17th St, walking to 10th Ave & W 20th St.",
     "origin": [40.74370, -74.00680], "destination": [40.7458244, -74.0053633], "levels": ["ground", "ground"]},
    {"id": "T3", "title": "Street to street, past the High Line",
     "text": "10th Ave near W 22nd St to the corner of 10th Ave & W 17th St, both on the street.",
     "origin": [40.74730, -74.00500], "destination": [40.74370, -74.00680], "levels": ["ground", "ground"]},
    {"id": "T4", "title": "Across the Brooklyn Bridge",
     "text": "Centre St at Reade St in Manhattan to Water St in DUMBO, Brooklyn.",
     "origin": [40.71366, -74.00376], "destination": [40.70335, -73.99365], "levels": ["ground", "ground"]},
    {"id": "T5", "title": "Under the Brooklyn Bridge",
     "text": "Pearl St on one side of the bridge to Water St on the other. Must pass below it, not climb onto it.",
     "origin": [40.71100, -74.00049], "destination": [40.70816, -74.00213], "levels": ["ground", "ground"]},
    {"id": "T6", "title": "Enter the High Line mid-route",
     "text": "From W 14th St on the street up onto the deck near W 22nd St.",
     "origin": [40.74159, -74.00687], "destination": [40.74718, -74.00527], "levels": ["ground", "elevated"]},
    {"id": "T7", "title": "Same place, two levels",
     "text": "The same two points near W 18th and W 25th St, walked on the High Line and on the street below it.",
     "origin": [40.74518, -74.00663], "destination": [40.74907, -74.00384], "levels": ["elevated", "elevated"],
     "compare": "levels"},
    {"id": "T8", "title": "Wrong data: the 34th St entrance",
     "text": "Onto the High Line where it comes down to the street. OSM's tags make this look like an impossible join.",
     "origin": [40.756173, -74.003464], "destination": [40.75546, -74.00586], "levels": ["ground", "elevated"]},
]
