"""OSM loading and the level rules shared by preprocessing and the API (decision D2, option A).

Level classes of a way:
- connector: steps, elevators, ramps, conveyors, and the elevator links we add (tag jaunt:connector);
- elevated:  bridge != no, or layer >= 1;
- below:     tunnel != no, or layer < 0;
- ground:    everything else.
"""
import math

import osmium

# Walkable for a pedestrian: everything with a highway tag except these.
NOT_WALKABLE = {"motorway", "motorway_link", "trunk", "trunk_link", "construction", "proposed",
                "raceway", "bus_guideway"}


def load(path):
    """Load a small OSM extract into plain dicts: nodes {id: {lat, lon, tags}}, ways {id: {tags, refs}}."""
    nodes, ways = {}, {}
    for o in osmium.FileProcessor(path):
        if o.is_node():
            nodes[o.id] = {"lat": o.location.lat, "lon": o.location.lon, "tags": dict(o.tags)}
        elif o.is_way():
            ways[o.id] = {"tags": dict(o.tags), "refs": [n.ref for n in o.nodes]}
    return nodes, ways


def layer_of(tags):
    try:
        return int(str(tags.get("layer", "0")).split(";")[0])
    except ValueError:
        return 0


def is_connector(tags):
    return (tags.get("highway") in ("steps", "elevator") or tags.get("ramp") == "yes"
            or "conveying" in tags or "jaunt:connector" in tags)


def level_class(tags):
    if "jaunt:level" in tags:  # set by prep where measured heights show OSM is missing the tag
        return tags["jaunt:level"]
    if tags.get("bridge", "no") != "no" or layer_of(tags) >= 1:
        return "elevated"
    if tags.get("tunnel", "no") != "no" or layer_of(tags) < 0:
        return "below"
    return "ground"


def is_walkable(tags):
    """The specific tag wins, as in ORS: foot=yes on an access=private street means people may walk there."""
    if tags.get("highway") is None or tags["highway"] in NOT_WALKABLE or tags.get("foot") == "no":
        return False
    return tags.get("foot") in ("yes", "designated", "permissive") or tags.get("access") not in ("no", "private")


def metres(lat1, lon1, lat2, lon2):
    """Equirectangular distance: accurate to well under 1 % at the scale of a few km."""
    dy = (lat2 - lat1) * 111_320
    dx = (lon2 - lon1) * 111_320 * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(dx, dy)
