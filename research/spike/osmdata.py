"""Load an OSM PBF into plain dicts (small extracts only)."""
import osmium

def load(path):
    nodes, ways = {}, {}
    for o in osmium.FileProcessor(path):
        if o.is_node():
            nodes[o.id] = {"lat": o.location.lat, "lon": o.location.lon, "tags": dict(o.tags)}
        elif o.is_way():
            ways[o.id] = {"tags": dict(o.tags), "refs": [n.ref for n in o.nodes]}
    return nodes, ways
