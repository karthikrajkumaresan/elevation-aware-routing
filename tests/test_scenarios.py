"""The validation scenarios against the running service (docker compose up). Skipped if it is not running.

BASE_URL can point elsewhere; default http://localhost:8000.
"""
import os

import httpx
import pytest

from app.scenarios import SCENARIOS

BASE = os.environ.get("BASE_URL", "http://localhost:8000")
S = {s["id"]: s for s in SCENARIOS}


def _up():
    try:
        return httpx.get(f"{BASE}/health", timeout=5).status_code == 200
    except httpx.HTTPError:
        return False


pytestmark = pytest.mark.skipif(not _up(), reason=f"service not running at {BASE}")


def post(**body):
    return httpx.post(f"{BASE}/route", json=body, timeout=60)


def route(sid, mode="elevation-aware", levels=None):
    s = S[sid]
    body = {"origin": s["origin"], "destination": s["destination"], "mode": mode}
    if mode != "2d":
        body["origin_level"], body["destination_level"] = levels or s["levels"]
    r = post(**body)
    assert r.status_code == 200, r.text
    return r.json()


def kinds(r):
    return [c["kind"] for c in r["level_changes"]]


def classes(r):
    return [s["class"] for s in r["segments"]]


def text(r):
    return " ".join(c["text"] for c in r["cues"] if c["type"] != "turn")


@pytest.mark.parametrize("mode", ["2d", "elevation-aware"])
@pytest.mark.parametrize("sid", list(S))
def test_every_reply_is_complete(sid, mode):
    r = route(sid, mode)
    total = r["features"][0]["properties"]["distance_m"]
    pts = r["elevation_profile"]["points"]
    assert all(p["elevation_m"] is not None for p in pts)
    assert abs(pts[-1]["distance_m"] - total) < 0.01 * total + 2
    segs = r["segments"]
    assert segs[0]["from_m"] == 0 and all(a["to_m"] == b["from_m"] for a, b in zip(segs, segs[1:]))
    assert r["cues"]


@pytest.mark.parametrize("sid", list(S))
def test_elevation_aware_never_changes_level_without_stairs_or_a_level_join(sid):
    assert "no-access" not in kinds(route(sid))


def test_t1_stays_on_the_high_line():
    r = route("T1")
    assert classes(r) == ["elevated-path"] and kinds(r) == []
    assert r["elevation_profile"]["lowest_m"] > 9


@pytest.mark.parametrize("sid", ["T2", "T3"])
def test_street_trips_stay_on_the_street_but_2d_uses_the_deck(sid):
    aware, flat = route(sid), route(sid, "2d")
    assert set(classes(aware)) <= {"street", "underpass"}
    assert aware["elevation_profile"]["highest_m"] < 4
    assert "no-access" in kinds(flat) and flat["elevation_profile"]["highest_m"] > 9


def test_t4_brooklyn_bridge_climbs_and_comes_down():
    r = route("T4")
    assert {"bridge", "stairs"} <= set(classes(r))
    assert 40 < r["elevation_profile"]["highest_m"] < 46
    assert "climbs gradually" in text(r) and "Take the stairs down" in text(r)


def test_t5_passes_under_the_bridge():
    r = route("T5")
    assert "underpass" in classes(r) and "bridge" not in classes(r)
    assert "under the Brooklyn Bridge" in text(r)
    assert r["elevation_profile"]["highest_m"] < 10


def test_t6_takes_the_stairs_up():
    r = route("T6")
    assert kinds(r) == ["stairs"]
    assert "Take the stairs up to the High Line near West 14th Street" in text(r)
    assert 7 < r["elevation_profile"]["points"][-1]["elevation_m"] - r["elevation_profile"]["points"][0]["elevation_m"] < 9


def test_t7_same_two_points_on_two_levels():
    deck, street = route("T7"), route("T7", levels=("ground", "ground"))
    assert classes(deck) == ["elevated-path"]
    assert set(classes(street)) <= {"street", "underpass"}
    assert deck["elevation_profile"]["lowest_m"] - street["elevation_profile"]["highest_m"] > 6


def test_t8_uses_the_34th_street_entrance():
    r = route("T8")
    assert classes(r) == ["elevated-path"]
    assert r["elevation_profile"]["points"][0]["elevation_m"] < 6 < 9 < r["elevation_profile"]["highest_m"]


def test_unknown_level_is_asked_not_guessed():
    s = S["T2"]
    r = post(origin=s["origin"], destination=s["destination"]).json()
    assert r["level_ambiguous"] and r["ask"][0]["answer_with"] == "origin_level"


def test_bad_input_is_refused():
    assert post(origin=[200, 0], destination=[40.74, -74.0]).status_code == 422
    assert post(origin=[51.5, -0.12], destination=[51.51, -0.12]).status_code == 422


def test_far_or_broken_points_are_refused_quickly():
    """A point near a pole made the nearby-way search scan for hours; NaN made it fail with a 500."""
    for body in ({"origin": [89.999, 0], "destination": [40.74, -74.0]},
                 {"origin": [40.7437, -74.0068], "destination": [40.7459, -74.005], "track": [[89.999, 0]]}):
        assert httpx.post(f"{BASE}/route", json=body, timeout=5).status_code == 422
    for q in ("lat=89.999&lon=0", "lat=nan&lon=0", "lat=inf&lon=0"):
        assert httpx.get(f"{BASE}/place?{q}", timeout=5).status_code == 422


def place(lat, lon):
    return httpx.get(f"{BASE}/place", params={"lat": lat, "lon": lon}, timeout=10).json()["name"]


def test_place_names_a_real_corner():
    """Two names only when the streets meet: T7's start is mid-block between W 18th and W 19th St."""
    assert place(*S["T7"]["origin"]) == "West 19th Street & 10th Avenue"   # was "West 19th Street & West 18th Street"
    assert place(*S["T2"]["origin"]) == "10th Avenue & West 17th Street"
    assert place(*S["T4"]["origin"]) == "Reade Street & Centre Street"     # 5 m from Reade St, at the junction


def test_trip_between_the_two_areas_is_explained():
    """The extract is two areas with no data between them; ORS's own message named only coordinates."""
    r = post(origin=S["T7"]["origin"], destination=S["T4"]["destination"], when_unsure="nearest")
    assert r.status_code == 422 and "different parts of the map data" in r.json()["detail"]


def test_same_start_and_end_is_a_valid_line():
    r = post(origin=S["T7"]["origin"], destination=S["T7"]["origin"], when_unsure="nearest").json()
    assert len(r["features"][0]["geometry"]["coordinates"]) >= 2


def test_foot_of_the_stairs_is_not_a_street_of_its_own():
    """T6: way 277885768 at the foot of the W 14th St stairs is 2 m of path named "High Line" under the deck."""
    segs = route("T6")["segments"]
    assert not [s for s in segs if s["class"] == "street" and s["length_m"] < 5]
