"""Which ways belong to one physical structure, and what kind of structure it is (decision D4).

OSM tags only parts of a structure as elevated: on the Brooklyn Bridge Promenade only the spans over streets
have bridge=yes. So walkable ways with the same name that share nodes are taken together: if any of them is
elevated, all of them are. Names alone are not enough: the "High Line" footway 277885768 at West 14th Street is
the street-level approach, and it touches the deck only through stairs, so it stays on the street.
"""
from collections import defaultdict

from app.osm import is_connector, is_walkable, level_class, metres

# Typos in OSM names, so labels don't repeat them (docs/research-osm-ors.md: ways 39513382, 1256165016-22).
NAME_FIXES = {"Brookyln Bridge Promenade": "Brooklyn Bridge Promenade"}
SHORT_SPAN_M = 150  # an unnamed bridge=* structure shorter than this is a footbridge, not an elevated path


def fix_name(name):
    return NAME_FIXES.get(name, name) if name else name


def structure_ways(nodes, ways):
    """{way id: {"name", "kind"}} for every way that is part of an elevated structure.
    kind: bridge | elevated-path."""
    member = {k: w for k, w in ways.items() if is_walkable(w["tags"]) and not is_connector(w["tags"])}
    parent = {k: k for k in member}

    def root(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    at_node = defaultdict(list)
    for k, w in member.items():
        for r in set(w["refs"]):
            at_node[r].append(k)
    for ks in at_node.values():
        for i, a in enumerate(ks):
            for b in ks[i + 1:]:
                na, nb = (fix_name(member[x]["tags"].get("name")) for x in (a, b))
                both_up = level_class(member[a]["tags"]) == level_class(member[b]["tags"]) == "elevated"
                if (na and na == nb) or (both_up and not na and not nb):
                    parent[root(a)] = root(b)
    groups = defaultdict(list)
    for k in member:
        groups[root(k)].append(k)

    out = {}
    for ks in groups.values():
        up = [k for k in ks if level_class(member[k]["tags"]) == "elevated"]
        if not up:
            continue
        name = fix_name(member[ks[0]]["tags"].get("name"))
        length = sum(metres(nodes[a]["lat"], nodes[a]["lon"], nodes[b]["lat"], nodes[b]["lon"])
                     for k in ks for a, b in zip(member[k]["refs"], member[k]["refs"][1:]))
        is_bridge = "bridge" in name.lower() if name else (
            length < SHORT_SPAN_M and any(member[k]["tags"].get("bridge") == "yes" for k in up))
        for k in ks:
            out[k] = {"name": name, "kind": "bridge" if is_bridge else "elevated-path"}
    return out
