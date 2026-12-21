"""Test scenarios, shared by the UI presets and the tests.

Coordinates come from research/scripts/tests.py: each was picked from a node of a real way in
data/area.osm.pbf (osm_base 2026-12-21T03:32:19Z). `levels` is where the person really is / wants to be;
the UI does not send it, so the API's own level detection is what gets shown.
"""
SCENARIOS = [
    {"id": "T1", "title": "Along the High Line",
     "text": "From the top of the Gansevoort Street stairs to the deck near 30th Street.",
     "origin": [40.73982, -74.00818], "destination": [40.75232, -74.00194], "levels": ["elevated", "elevated"]},
    {"id": "T2", "title": "Street under the High Line",
     "text": "You are on the street at 10th Ave & W 17th St, walking to 10th Ave & W 20th St.",
     "origin": [40.74370, -74.00680], "destination": [40.74590, -74.00500], "levels": ["ground", "ground"]},
    {"id": "T3", "title": "Street to street, past the High Line",
     "text": "10th Ave near W 22nd St to the corner of 10th Ave & W 17th St, both on the street.",
     "origin": [40.74730, -74.00500], "destination": [40.74370, -74.00680], "levels": ["ground", "ground"]},
    {"id": "T4", "title": "Across the Brooklyn Bridge",
     "text": "Centre St at Chambers St in Manhattan to Water St in DUMBO, Brooklyn.",
     "origin": [40.71366, -74.00376], "destination": [40.70335, -73.99365], "levels": ["ground", "ground"]},
    {"id": "T5", "title": "Under the Brooklyn Bridge",
     "text": "Pearl St to Water St, passing under the bridge. Must stay at street level.",
     "origin": [40.70967, -74.00171], "destination": [40.70816, -74.00213], "levels": ["ground", "ground"]},
    {"id": "T6", "title": "Enter the High Line mid-route",
     "text": "From W 14th St on the street up onto the deck near W 22nd St.",
     "origin": [40.74159, -74.00687], "destination": [40.74718, -74.00527], "levels": ["ground", "elevated"]},
]
