"""Rules on small made-up networks, and height checks on the real data. No ORS needed.

Networks here are synthetic and say so; everything under "real data" uses data/area.osm.pbf and data/heights.json.gz.
"""
import pytest

from app import prep
from app.cues import build
from app.heights import Heights, _fill_pits
from app.osm import level_class, load
from app.profile import climb, turning_points

PBF, HEIGHTS = "data/area.osm.pbf", "data/heights.json.gz"


# ---------- synthetic networks
def net(ways, elevators=()):
    nodes = {n: {"lat": 40.0 + n * 1e-4, "lon": -74.0, "tags": {"highway": "elevator"} if n in elevators else {}}
             for w in ways.values() for n in w[1]}
    return nodes, {k: {"tags": dict(t), "refs": list(r)} for k, (t, r) in ways.items()}


DECK = {"highway": "footway", "bridge": "yes", "layer": "2"}
STREET = {"highway": "residential"}


def test_deck_crossing_a_street_at_a_shared_node_is_cut():
    nodes, ways = net({1: (DECK, [1, 2, 3]), 2: (STREET, [4, 2, 5])})
    report = prep.fix(nodes, ways, {})
    assert [c["node"] for c in report["cuts"]] == [2]
    assert not set(ways[1]["refs"]) & set(ways[2]["refs"])


def test_stairs_keep_the_join():
    nodes, ways = net({1: (DECK, [1, 2, 3]), 2: (STREET, [4, 2, 5]), 3: ({"highway": "steps"}, [2, 6])})
    assert prep.fix(nodes, ways, {})["cuts"] == []


def test_end_to_end_join_is_kept():
    nodes, ways = net({1: (DECK, [1, 2]), 2: (STREET, [2, 3])})
    assert prep.fix(nodes, ways, {})["cuts"] == []


def test_override_wins_over_the_rule():
    nodes, ways = net({1: (DECK, [1, 2, 3]), 2: (STREET, [4, 2, 5])})
    keep = {2: {"node": 2, "decision": "keep"}}
    assert prep.fix(nodes, ways, keep)["cuts"] == []


# ---------- small rules
def test_turning_points_ignore_noise():
    zs = [0, 0.3, 0.1, 5, 4.8, 10, 9.7, 2, 2.2]
    assert [zs[i] for i in turning_points(zs, 1.0)][:3] == [0, 10, 2]
    up, down = climb(zs)
    assert (round(up), round(down)) == (10, 8)


def test_narrow_pit_is_filled_and_a_real_slope_is_not():
    ms = [i * 5 for i in range(9)]
    assert set(_fill_pits(ms, [3, 3, 3, 3, 0.6, 3, 3, 3, 3])) == {4}
    assert _fill_pits(ms, [8, 7, 6, 5, 4, 3, 2, 1, 0]) == {}


def test_a_gentle_climb_gives_one_cue():
    pts = [{"m": m, "z": m * 0.03, "edge": 0, "source": "measured"} for m in range(0, 1001, 5)]
    seg = [{"class": "bridge", "name": "Brooklyn Bridge Promenade", "from_m": 0, "to_m": 1000, "length_m": 1000,
            "edges": (0, 0)}]
    assert [c["text"] for c in build(pts, seg, [], [])] == [
        "Continue along the Brooklyn Bridge Promenade for 1.0 km. "
        "The path climbs gradually ahead: about 27 m over the next 900 m."]


# ---------- real data
@pytest.fixture(scope="module")
def real():
    nodes, ways = load(PBF)
    ways = {k: v for k, v in ways.items() if "highway" in v["tags"]}
    return nodes, ways, Heights(HEIGHTS, nodes, ways)


def test_high_line_deck_heights(real):
    """Rooftops of the buildings that span the High Line must not end up in its profile."""
    _, _, h = real
    assert max(z for z in h.data[277885765]["lidar"] if z) > 30          # the raw reading is a building
    assert all(9 < z < 13 for z in h.deck[277885765][0])                # the cleaned one is the deck
    zs = [z for k, s in h.structures.items() if s["name"] == "High Line" and k in h.deck for z in h.deck[k][0]]
    assert 4 < min(zs) and max(zs) < 14


def test_brooklyn_bridge_is_not_at_river_height(real):
    _, _, h = real
    middle = 375157261  # main span
    assert min(h.data[middle]["terrain"]) < 0                           # terrain model: the river
    assert all(40 < z < 46 for z in h.deck[middle][0])


def test_bad_data_untagged_deck_is_found(real):
    """Area 279829745 has no layer or bridge tag, but it is part of the High Line near West 23rd Street."""
    _, ways, h = real
    assert level_class(ways[279829745]["tags"]) == "ground"
    assert set(h.untagged_decks()) == {279829745}


@pytest.fixture(scope="module")
def reports():
    def run(with_heights):
        nodes, ways = load(PBF)
        ways = {k: v for k, v in ways.items() if "highway" in v["tags"]}
        h = Heights(HEIGHTS, nodes, ways) if with_heights else None
        return prep.fix(nodes, ways, prep.load_overrides("data/overrides.yaml"), h)
    return run(False), run(True)


def test_bad_data_real_entrance_is_no_longer_cut(reports):
    """High Line at West 34th Street: tags alone say "deck meets street with no stairs", so it was cut."""
    tags_only, measured = ({c["node"] for c in r["cuts"]} for r in reports)
    assert 5851983199 in tags_only
    assert 5851983199 not in measured
    assert {8261123509, 8261123510} <= measured                         # the false 10th Avenue joins stay cut


def test_bad_data_hidden_false_join_is_cut(reports):
    """A street path from West 23rd Street touches the untagged deck. Only the heights show it."""
    tags_only, measured = ({c["node"] for c in r["cuts"]} for r in reports)
    assert 2845975410 not in tags_only
    assert 2845975410 in measured


def test_foot_tag_overrides_access():
    """Cardinal Hayes Place (way 5673526) is access=private, foot=yes: ORS walks it, so it needs heights too."""
    from app.osm import is_walkable
    assert is_walkable({"highway": "residential", "access": "private", "foot": "yes"})
    assert not is_walkable({"highway": "residential", "access": "private"})
    assert not is_walkable({"highway": "footway", "access": "private", "foot": "no"})
