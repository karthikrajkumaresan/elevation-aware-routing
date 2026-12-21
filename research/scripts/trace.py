import gzip, json, sys, urllib.request
from collections import defaultdict
S="research/snapshots/"; node_ways=defaultdict(set); ways={}
for f in ("hl_net.json","bb_net.json"):
    for e in json.load(gzip.open(S+f+".gz"))["elements"]:
        if e["type"]=="way":
            ways[e["id"]]=e
            for n in e["nodes"]: node_ways[n].add(e["id"])
o,d=sys.argv[1],sys.argv[2]   # "lat,lon"
ol,oo=o.split(","); dl,do=d.split(",")
url=f"https://routing.openstreetmap.de/routed-foot/route/v1/foot/{oo},{ol};{do},{dl}?overview=false&annotations=nodes"
r=json.load(urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"elevation-routing-research/0.1"}),timeout=60))
nodes=r["routes"][0]["legs"][0]["annotation"]["nodes"]
prev=None
for a,b in zip(nodes,nodes[1:]):
    c=node_ways[a]&node_ways[b]
    lab=" / ".join(f'{w}:{ways[w]["tags"].get("highway")}'+(f',br={ways[w]["tags"]["bridge"]}' if "bridge" in ways[w]["tags"] else "")+(f',L={ways[w]["tags"]["layer"]}' if "layer" in ways[w]["tags"] else "")+(f',{ways[w]["tags"]["footway"]}' if "footway" in ways[w]["tags"] else "")+(f',area' if ways[w]["tags"].get("area")=="yes" else "")+(f' "{ways[w]["tags"]["name"]}"' if "name" in ways[w]["tags"] else "") for w in sorted(c)) or "(segment not in extract)"
    if lab!=prev: print("  ",lab); prev=lab
print("snap distances:",[round(w["distance"],1) for w in r["waypoints"]], "total m:", round(r["routes"][0]["distance"]))
