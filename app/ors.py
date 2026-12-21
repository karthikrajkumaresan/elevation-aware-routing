"""Thin client for a stock ORS v10.2.0 foot-walking service."""
import httpx


class OrsError(RuntimeError):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def route(base_url, origin, destination, snap_radius_m=None, preference="recommended"):
    """origin, destination: (lat, lon). Returns the ORS GeoJSON feature of the route.

    snap_radius_m limits how far ORS may move a point to reach the graph. None keeps ORS's default, which is
    what the 2d baseline uses.
    """
    body = {"coordinates": [[origin[1], origin[0]], [destination[1], destination[0]]], "instructions": True,
            "preference": preference}
    if snap_radius_m is not None:
        body["radiuses"] = [snap_radius_m, snap_radius_m]
    try:
        r = httpx.post(f"{base_url}/v2/directions/foot-walking/geojson", json=body, timeout=30)
    except httpx.HTTPError as e:
        raise OrsError(f"ORS at {base_url} is not reachable: {e}", 503) from e
    if r.status_code != 200:
        try:
            msg = r.json().get("error", {}).get("message", r.text)
        except ValueError:
            msg = r.text
        raise OrsError(f"ORS could not route: {msg}", 422 if r.status_code in (400, 404) else 502)
    return r.json()["features"][0]


def healthy(base_url):
    try:
        return httpx.get(f"{base_url}/v2/health", timeout=3).json().get("status") == "ready"
    except (httpx.HTTPError, ValueError):
        return False
