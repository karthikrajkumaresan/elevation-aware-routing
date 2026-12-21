"""Which level is the user on, or wants to end on? (decision D2a)

Order:
1. Only a question when it matters: ways of more than one level near the point. "Near" depends on how
   precise the point is: an origin is a GPS position (AMBIGUITY_RADIUS_M); a destination is picked on a map
   or from search, so it is checked within DEST_PRECISE_M first, then AMBIGUITY_RADIUS_M.
2. A level given in the request wins.
3. The recent walking track (origin only):
   a. go back to the newest track point where only one level was nearby; if no stairs, elevator or ramp
      was passed since, that is the level;
   b. otherwise, if the ambiguous stretch of the track clearly follows one level's ways, use that level.
4. Otherwise don't guess: report it as ambiguous so the app can ask the user.

The thresholds are first guesses, to be tuned against the scenario tests; they are not measured values.
"""
from dataclasses import dataclass, field

AMBIGUITY_RADIUS_M = 20.0   # typical phone GPS error in Manhattan is of this order (assumption, not measured)
DEST_PRECISE_M = 5.0        # a destination picked on a map is this precise (assumption)
ORIGIN_RADII = (AMBIGUITY_RADIUS_M,)
DESTINATION_RADII = (DEST_PRECISE_M, AMBIGUITY_RADIUS_M)
NAME_RADIUS_M = 50.0       # how far to look for a place name to use in a question
SNAP_MAX_M = 100.0          # furthest we look for a way of a requested level
CONNECTOR_RADIUS_M = 15.0   # a track point this close to stairs/elevator may have used it
SHAPE_MIN_POINTS = 3
SHAPE_SHARE = 0.75          # share of ambiguous track points that must favour one level
SHAPE_MARGIN_M = 4.0        # by at least this many metres

LEVEL_WORDS = {"elevated": "the elevated walkway", "ground": "the street", "below": "the lower level"}


class LevelError(ValueError):
    pass


@dataclass
class Resolved:
    level: str
    source: str            # request | only level nearby | track | nearest way
    snap: dict             # nearest point on a way of that level: lat, lon, dist_m, way_id, name
    detail: str = ""
    warnings: list = field(default_factory=list)
    also_near: dict = field(default_factory=dict)  # other levels near the point, when the nearest was taken


@dataclass
class Ambiguous:
    options: dict          # level -> nearest point on a way of that level

    def question(self, end):
        names = {lvl: (o.get("nearby_name") or LEVEL_WORDS.get(lvl, lvl)) for lvl, o in self.options.items()}
        up, down = names.get("elevated", "the elevated walkway"), names.get("ground", "the street")
        if end == "origin":
            return f"Are you on {up} or on the street below ({down})?"
        return f"Do you want to end on {up} or at street level ({down})?"


def resolve(net, lat, lon, requested=None, track=None, radii=ORIGIN_RADII):
    near, radius = {}, radii[-1]
    for radius in radii:
        near = net.nearest_by_level(lat, lon, radius)
        if near:
            break

    if requested:
        cand = near.get(requested) or net.nearest_by_level(lat, lon, SNAP_MAX_M).get(requested)
        if not cand:
            raise LevelError(f"no walkable {requested} way within {SNAP_MAX_M:.0f} m of {lat}, {lon}")
        warnings = [] if cand["dist_m"] <= AMBIGUITY_RADIUS_M else [
            f"the nearest {requested} way is {cand['dist_m']} m from the given point"]
        return Resolved(requested, "request", cand, f"level given in the request: {requested}", warnings)

    if not near:
        wide = net.nearest_by_level(lat, lon, SNAP_MAX_M)
        if not wide:
            raise LevelError(f"no walkable way within {SNAP_MAX_M:.0f} m of {lat}, {lon}")
        lvl = min(wide, key=lambda k: wide[k]["dist_m"])
        return Resolved(lvl, "nearest way", wide[lvl], f"no way within {radius:.0f} m; nearest is {lvl}",
                        [f"the point is {wide[lvl]['dist_m']} m from the nearest walkable way"])

    if len(near) == 1:
        lvl = next(iter(near))
        return Resolved(lvl, "only level nearby", near[lvl], f"only {lvl} ways within {radius:.0f} m")

    if track:
        found = from_track(net, list(track) + [(lat, lon)])
        if found and found[0] in near:
            return Resolved(found[0], "track", near[found[0]], found[1])

    wide = None
    for lvl, o in near.items():
        if not o.get("nearby_name"):  # for the question only: look further out for a name
            wide = wide or net.nearest_by_level(lat, lon, NAME_RADIUS_M)
            o["nearby_name"] = wide.get(lvl, {}).get("nearby_name")
    return Ambiguous(near)


def from_track(net, points):
    """points: oldest first, the current position last. Returns (level, explanation) or None."""
    anchor = None
    for i in range(len(points) - 1, -1, -1):
        near = net.nearest_by_level(*points[i], AMBIGUITY_RADIUS_M)
        if len(near) == 1:
            anchor = (i, next(iter(near)))
            break

    if anchor:
        i, lvl = anchor
        passed = [net.near_connector(*p, CONNECTOR_RADIUS_M) for p in points[i:]]
        passed = [c for c in passed if c]
        back = len(points) - 1 - i
        if not passed:
            return lvl, (f"track: {back} point(s) back the user was clearly on the {lvl} level, "
                         f"and has not passed stairs, an elevator or a ramp since")
        stretch = points[i + 1:]
    else:
        stretch = points

    diffs = []
    for p in stretch:
        near = net.nearest_by_level(*p, AMBIGUITY_RADIUS_M)
        if "ground" in near and "elevated" in near:
            diffs.append(near["ground"]["dist_m"] - near["elevated"]["dist_m"])
    if len(diffs) >= SHAPE_MIN_POINTS:
        for lvl, favours in (("elevated", lambda d: d >= SHAPE_MARGIN_M), ("ground", lambda d: d <= -SHAPE_MARGIN_M)):
            share = sum(1 for d in diffs if favours(d)) / len(diffs)
            if share >= SHAPE_SHARE:
                return lvl, (f"track: {round(share * 100)} % of {len(diffs)} recent points lie clearly closer "
                             f"to {lvl} ways")
    return None
