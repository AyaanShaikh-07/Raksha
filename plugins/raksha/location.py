"""Location intelligence: browser GPS vs demo location, real nearby facility discovery
(OpenStreetMap Overpass API), straight-line (Haversine) vs road distance (OSRM),
landmark/area/manual fallback, and simulated demo station routing.

Key safety & privacy guarantees:
- Simulated demo stations ("Demo ...") are kept strictly separate from real-world
  OpenStreetMap facilities.
- Real facility discovery never fabricates facilities, names, or addresses.
- Straight-line distance (Haversine) and road distance (OSRM) are always computed
  and labeled separately.
- Precise caller coordinates are held in active session memory only and are never
  persisted to disk, SQLite, logs, analytics, or exported reports.
"""
from __future__ import annotations

import datetime
import math
import os
import re
import time
from dataclasses import asdict, dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

EARTH_RADIUS_KM = 6371.0088
DEMO_RADIUS_KM = 30.0

DEFAULT_OVERPASS_URL = "https://overpass-api.de/api/interpreter"
DEFAULT_OSRM_URL = "https://router.project-osrm.org/route/v1/driving"
DEFAULT_SEARCH_RADIUS_KM = 10.0
EXPANDED_SEARCH_RADIUS_KM = 25.0

FACILITY_AVAILABILITY_DISCLAIMER = (
    "Directory data from OpenStreetMap. Operating hours, emergency capacity, and "
    "availability are UNVERIFIED. No facility has been contacted. This prototype is not connected to "
    "real emergency services."
)

EXTERNAL_SERVICE_PRIVACY_NOTICE = (
    "When searching for real nearby facilities, caller latitude and longitude are sent "
    "to OpenStreetMap (Overpass API) and OSRM public routing servers solely to locate "
    "nearby hospitals, police stations, and fire stations and estimate road distances and routes. "
    "The map loads OpenStreetMap tiles for the area being viewed, which reveals that approximate area "
    "to the tile server. Precise coordinates and route geometry are kept in memory for the active "
    "session only and are excluded from exported reports."
)

STATIONS: List[Dict] = [
    {"id": "p1", "name": "Demo Police Station - Devaraja", "type": "police", "lat": 12.3120, "lng": 76.6505},
    {"id": "p2", "name": "Demo Police Station - Vijayanagar", "type": "police", "lat": 12.3360, "lng": 76.6200},
    {"id": "p3", "name": "Demo Police Station - Kuvempunagar", "type": "police", "lat": 12.2880, "lng": 76.6320},
    {"id": "h1", "name": "Demo Hospital - City Centre", "type": "hospital", "lat": 12.3140, "lng": 76.6470},
    {"id": "h2", "name": "Demo Hospital - Gokulam", "type": "hospital", "lat": 12.3300, "lng": 76.6380},
    {"id": "f1", "name": "Demo Fire Station - Saraswathipuram", "type": "fire", "lat": 12.3010, "lng": 76.6280},
    {"id": "f2", "name": "Demo Fire Station - Bannimantap", "type": "fire", "lat": 12.3330, "lng": 76.6560},
]
SIMULATED_STATIONS: List[Dict] = STATIONS

# (north_km, east_km) offsets used when generating simulated stations around a far-away tester.
_SIM_OFFSETS = {
    "police": [(0.9, 0.4), (-2.5, 1.8)],
    "hospital": [(-0.6, -1.1), (3.0, -2.0)],
    "fire": [(1.8, 2.2), (-3.2, -0.7)],
}

LANDMARKS: List[Dict] = [
    {"name": "Mysore Palace", "lat": 12.3052, "lng": 76.6552, "public_24h": False,
     "aliases": ["mysore palace", "mysuru palace", "amba vilas", "palace", "ಅರಮನೆ", "aramane", "महल"]},
    {"name": "Mysuru Railway Station", "lat": 12.3166, "lng": 76.6450, "public_24h": True,
     "aliases": ["railway station", "train station", "mysore station", "ರೈಲು ನಿಲ್ದಾಣ", "railu nildana",
                 "रेलवे स्टेशन", "railway"]},
    {"name": "Suburban Bus Stand", "lat": 12.3087, "lng": 76.6596, "public_24h": True,
     "aliases": ["bus stand", "suburban bus stand", "bus station", "ಬಸ್ ನಿಲ್ದಾಣ", "bus nildana", "बस स्टैंड",
                 "bus adda"]},
    {"name": "Devaraja Market", "lat": 12.3110, "lng": 76.6522, "public_24h": False,
     "aliases": ["devaraja market", "devaraj market", "ದೇವರಾಜ ಮಾರುಕಟ್ಟೆ", "देवराज मार्केट"]},
    {"name": "Chamundi Hill Temple", "lat": 12.2724, "lng": 76.6707, "public_24h": False,
     "aliases": ["chamundi hill", "chamundi temple", "chamundeshwari", "chamundi", "ಚಾಮುಂಡಿ", "चामुंडी"]},
    {"name": "Mysuru Zoo", "lat": 12.3020, "lng": 76.6640, "public_24h": False,
     "aliases": ["zoo", "mysore zoo", "ಮೃಗಾಲಯ", "mrugalaya", "चिड़ियाघर"]},
    {"name": "St. Philomena's Church", "lat": 12.3207, "lng": 76.6587, "public_24h": False,
     "aliases": ["philomena", "st philomena", "philomena church", "ಫಿಲೋಮಿನಾ"]},
    {"name": "Chikka Gadiyara (Clock Tower)", "lat": 12.3103, "lng": 76.6534, "public_24h": False,
     "aliases": ["clock tower", "chikka gadiyara", "ಚಿಕ್ಕ ಗಡಿಯಾರ", "घंटाघर"]},
]

AREAS: List[Dict] = [
    {"name": "Vijayanagar", "lat": 12.3360, "lng": 76.6180, "aliases": ["vijayanagar", "vijaynagar", "ವಿಜಯನಗರ", "विजयनगर"]},
    {"name": "Kuvempunagar", "lat": 12.2860, "lng": 76.6290, "aliases": ["kuvempunagar", "kuvempu nagar", "ಕುವೆಂಪುನಗರ"]},
    {"name": "Gokulam", "lat": 12.3305, "lng": 76.6355, "aliases": ["gokulam", "ಗೋಕುಲಂ", "गोकुलम"]},
    {"name": "Jayalakshmipuram", "lat": 12.3317, "lng": 76.6309, "aliases": ["jayalakshmipuram", "jp puram", "ಜಯಲಕ್ಷ್ಮೀಪುರಂ"]},
    {"name": "Hebbal", "lat": 12.3556, "lng": 76.6126, "aliases": ["hebbal", "ಹೆಬ್ಬಾಳ"]},
    {"name": "Nazarbad", "lat": 12.3070, "lng": 76.6650, "aliases": ["nazarbad", "ನಜರ್‌ಬಾದ್", "nazarabad"]},
    {"name": "Saraswathipuram", "lat": 12.3008, "lng": 76.6309, "aliases": ["saraswathipuram", "saraswatipuram", "ಸರಸ್ವತಿಪುರಂ"]},
    {"name": "Sayyaji Rao Road", "lat": 12.3105, "lng": 76.6535, "aliases": ["sayyaji rao road", "sayyaji rao", "ಸಯ್ಯಾಜಿ ರಾವ್"]},
    {"name": "Hunsur Road", "lat": 12.3200, "lng": 76.6150, "aliases": ["hunsur road", "ಹುಣಸೂರು ರಸ್ತೆ"]},
]


def validate_coordinates(
    lat: Any, lng: Any, accuracy: Any = None
) -> Tuple[float, float, Optional[float]]:
    """Validates geographic coordinates and optional GPS accuracy in metres."""
    if isinstance(lat, bool) or isinstance(lng, bool) or lat is None or lng is None:
        raise ValueError("Latitude and longitude must be valid numbers.")
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError) as exc:
        raise ValueError("Latitude and longitude must be numeric.") from exc

    if math.isnan(lat_f) or math.isinf(lat_f) or math.isnan(lng_f) or math.isinf(lng_f):
        raise ValueError("Latitude and longitude must be finite numbers.")
    if not (-90.0 <= lat_f <= 90.0):
        raise ValueError(f"Latitude {lat_f} out of valid range [-90, 90].")
    if not (-180.0 <= lng_f <= 180.0):
        raise ValueError(f"Longitude {lng_f} out of valid range [-180, 180].")

    acc_f: Optional[float] = None
    if accuracy is not None:
        if isinstance(accuracy, bool):
            raise ValueError("GPS accuracy must be a non-negative number.")
        try:
            acc_f = float(accuracy)
        except (TypeError, ValueError) as exc:
            raise ValueError("GPS accuracy must be numeric.") from exc
        if math.isnan(acc_f) or math.isinf(acc_f) or acc_f < 0.0:
            raise ValueError(f"GPS accuracy {acc_f} must be a non-negative finite number.")

    return lat_f, lng_f, acc_f


@dataclass
class Location:
    source: str = "unknown"          # gps | landmark | area | manual | unknown
    lat: Optional[float] = None
    lng: Optional[float] = None
    confidence: str = "low"          # high | medium | low
    accuracy_m: Optional[float] = None
    label: str = ""
    confirmed: bool = False
    is_demo: bool = False

    @property
    def known(self) -> bool:
        return self.lat is not None and self.lng is not None

    def to_dict(self) -> Dict:
        return asdict(self)


def gps_confidence(accuracy_m: float) -> str:
    if accuracy_m < 50:
        return "high"
    if accuracy_m <= 300:
        return "medium"
    return "low"


def from_gps(lat: float, lng: float, accuracy: float, is_demo: bool = False) -> Location:
    lat_f, lng_f, acc_f = validate_coordinates(lat, lng, accuracy)
    acc_val = acc_f if acc_f is not None else 9999.0
    if is_demo:
        lbl = f"Demo GPS - Mysuru (±{int(round(acc_val))} m)"
    else:
        lbl = f"Phone GPS (±{int(round(acc_val))} m)"
    return Location(
        source="gps",
        lat=lat_f,
        lng=lng_f,
        confidence=gps_confidence(acc_val),
        accuracy_m=acc_val,
        label=lbl,
        confirmed=True,
        is_demo=bool(is_demo),
    )


def from_manual(label: str, lat: Optional[float] = None, lng: Optional[float] = None) -> Location:
    """Creates a Location from manual user entry when GPS is denied or unavailable."""
    clean_label = (label or "").strip()
    if not clean_label:
        raise ValueError("Manual location description cannot be empty.")
    # Check if the manual text matches a known landmark or area for approximate coordinates
    matched = match_landmark(clean_label) or match_area(clean_label)
    if lat is not None and lng is not None:
        lat_f, lng_f, _ = validate_coordinates(lat, lng)
        return Location(
            source="manual",
            lat=lat_f,
            lng=lng_f,
            confidence="medium",
            accuracy_m=None,
            label=clean_label,
            confirmed=True,
            is_demo=False,
        )
    if matched:
        return Location(
            source="manual",
            lat=matched.lat,
            lng=matched.lng,
            confidence=matched.confidence,
            accuracy_m=None,
            label=f"{clean_label} ({matched.label})",
            confirmed=True,
            is_demo=False,
        )
    return Location(
        source="manual",
        lat=None,
        lng=None,
        confidence="low",
        accuracy_m=None,
        label=clean_label,
        confirmed=True,
        is_demo=False,
    )


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    lat1_f, lng1_f, _ = validate_coordinates(lat1, lng1)
    lat2_f, lng2_f, _ = validate_coordinates(lat2, lng2)
    p1, p2 = math.radians(lat1_f), math.radians(lat2_f)
    dp, dl = p2 - p1, math.radians(lng2_f - lng1_f)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(h)))


def bearing_index(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    """0..7 -> N, NE, E, SE, S, SW, W, NW."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    deg = (math.degrees(math.atan2(x, y)) + 360) % 360
    return int((deg + 22.5) // 45) % 8


def _offset(lat: float, lng: float, north_km: float, east_km: float):
    dlat = north_km / 111.32
    dlng = east_km / (111.32 * max(0.01, math.cos(math.radians(lat))))
    return lat + dlat, lng + dlng


def stations_for(lat: float, lng: float) -> List[Dict]:
    """Demo stations near the point; generates simulated ones if the tester is far from Mysuru."""
    if min(haversine_km(lat, lng, s["lat"], s["lng"]) for s in STATIONS) <= DEMO_RADIUS_KM:
        return [dict(s, simulated=True, generated=False) for s in STATIONS]
    out = []
    labels = {"police": "Police Station", "hospital": "Hospital", "fire": "Fire Station"}
    for stype, offsets in _SIM_OFFSETS.items():
        for i, (n, e) in enumerate(offsets):
            slat, slng = _offset(lat, lng, n, e)
            out.append({"id": f"sim-{stype}-{i}", "name": f"Sim {labels[stype]} {'AB'[i]}", "type": stype,
                        "lat": round(slat, 6), "lng": round(slng, 6), "simulated": True, "generated": True})
    return out


def nearest_station(lat: float, lng: float, stype: str) -> Optional[Dict]:
    cands = [s for s in stations_for(lat, lng) if s["type"] == stype]
    if not cands:
        return None
    best = min(cands, key=lambda s: haversine_km(lat, lng, s["lat"], s["lng"]))
    return dict(best, distance_km=round(haversine_km(lat, lng, best["lat"], best["lng"]), 2))


def nearby_stations(lat: float, lng: float) -> List[Dict]:
    out = []
    for s in stations_for(lat, lng):
        out.append(dict(s, distance_km=round(haversine_km(lat, lng, s["lat"], s["lng"]), 2)))
    return sorted(out, key=lambda s: s["distance_km"])


def nearest_safe_place(lat: float, lng: float, max_km: float = 2.0) -> Optional[Dict]:
    """Nearest always-staffed public place: police station, hospital, or a 24h landmark."""
    cands = [{"name": s["name"], "lat": s["lat"], "lng": s["lng"]}
             for s in stations_for(lat, lng) if s["type"] in ("police", "hospital")]
    cands += [{"name": l["name"], "lat": l["lat"], "lng": l["lng"]} for l in LANDMARKS if l["public_24h"]]
    best, best_d = None, None
    for c in cands:
        d = haversine_km(lat, lng, c["lat"], c["lng"])
        if best_d is None or d < best_d:
            best, best_d = c, d
    if best is None or best_d > max_km:
        return None
    return dict(best, distance_km=round(best_d, 2), bearing=bearing_index(lat, lng, best["lat"], best["lng"]))


def _alias_found(alias: str, text: str) -> bool:
    if alias.isascii():
        return re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", text) is not None
    return alias in text


def _match(text: str, places: List[Dict]) -> Optional[Dict]:
    t = (text or "").lower()
    best, best_len = None, 0
    for p in places:
        for alias in p["aliases"] + [p["name"].lower()]:
            if len(alias) > best_len and _alias_found(alias.lower(), t):
                best, best_len = p, len(alias)
    return best


def match_landmark(text: str) -> Optional[Location]:
    p = _match(text, LANDMARKS)
    return Location("landmark", p["lat"], p["lng"], "medium", None, p["name"]) if p else None


def match_area(text: str) -> Optional[Location]:
    p = _match(text, AREAS)
    return Location("area", p["lat"], p["lng"], "low", None, p["name"]) if p else None


# ---------------------------------------------------------------------------
# FEATURE 2 & 3: Real Nearby Facility Discovery (OpenStreetMap Overpass)
#                & Real Road Distance Calculation (OSRM + Haversine)
# ---------------------------------------------------------------------------

def build_overpass_query(lat: float, lng: float, radius_m: int) -> str:
    """Builds an Overpass QL query for nearby hospitals, clinics, police stations, and fire stations.
    Uses exact tag equality filters so Overpass can use its primary key-value index without full-table regex scans.
    """
    lat_f, lng_f, _ = validate_coordinates(lat, lng)
    r_m = max(100, min(50000, int(round(radius_m))))
    return (
        f"[out:json][timeout:10];\n"
        f"(\n"
        f'  nwr["amenity"="police"](around:{r_m},{lat_f},{lng_f});\n'
        f'  nwr["building"="police"](around:{r_m},{lat_f},{lng_f});\n'
        f'  nwr["government"="police"](around:{r_m},{lat_f},{lng_f});\n'
        f'  nwr["amenity"="hospital"](around:{r_m},{lat_f},{lng_f});\n'
        f'  nwr["amenity"="clinic"](around:{r_m},{lat_f},{lng_f});\n'
        f'  nwr["healthcare"="hospital"](around:{r_m},{lat_f},{lng_f});\n'
        f'  nwr["healthcare"="clinic"](around:{r_m},{lat_f},{lng_f});\n'
        f'  nwr["amenity"="fire_station"](around:{r_m},{lat_f},{lng_f});\n'
        f");\n"
        f"out center tags qt;"
    )


def _is_non_station_police_housing(name: str) -> bool:
    """Excludes residential police quarters so housing complexes are not surfaced as active police stations."""
    low = (name or "").strip().lower()
    return any(term in low for term in ("police quarters", "psi quarters", "police housing", "police colony"))


def _is_simulated_station_name(name: str, tags: Optional[Dict[str, Any]] = None) -> bool:
    """Ensures simulated demo stations ('Demo ...', 'Sim ...') never enter real-world facility results."""
    if isinstance(tags, dict) and tags.get("simulated"):
        return True
    low = (name or "").strip().lower()
    return low.startswith("demo ") or low.startswith("sim ") or "demo police" in low or "demo hospital" in low or "demo fire" in low


def _classify_osm_facility(tags: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """Maps OSM element tags to (category, subcategory).
    Categories: 'hospital' (includes hospitals & clinics), 'police', 'fire'.
    """
    amenity = str(tags.get("amenity") or "").strip().lower()
    healthcare = str(tags.get("healthcare") or "").strip().lower()
    building = str(tags.get("building") or "").strip().lower()
    government = str(tags.get("government") or "").strip().lower()
    if amenity == "police" or building == "police" or government == "police":
        return "police", "police_station"
    if amenity == "fire_station":
        return "fire", "fire_station"
    if amenity == "hospital" or healthcare == "hospital":
        return "hospital", "hospital"
    if amenity == "clinic" or healthcare == "clinic":
        return "hospital", "clinic"
    return None


def _check_nr_police_station(police_facilities: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Checks whether N.R. Police Station (Narasimharaja Police Station) is present in the
    verified OpenStreetMap police facilities, and clearly reports if it could not be verified
    without ever substituting a simulated station like Devaraja.
    """
    matched = None
    for fac in police_facilities:
        nm = str(fac.get("name") or "").lower()
        addr = str(fac.get("address") or "").lower()
        if any(
            pat in nm
            for pat in (
                "n.r. police",
                "nr police",
                "n r police",
                "narasimharaja police",
                "n.r. mohalla police",
                "narasimharaja",
            )
        ) or ("narasimharaja" in addr and "police" in nm):
            matched = fac
            break

    nearest_real = police_facilities[0] if police_facilities else None
    if matched:
        return {
            "searched": True,
            "target_name": "N.R. Police Station (Narasimharaja Police Station)",
            "found_in_osm": True,
            "status": "verified_in_osm",
            "facility": matched,
            "nearest_verified_police": nearest_real,
            "substituted_simulated_station": False,
            "message": (
                f"Verified in OpenStreetMap: {matched['name']} "
                f"({matched['straight_line_km']} km straight-line)."
            ),
        }
    return {
        "searched": True,
        "target_name": "N.R. Police Station (Narasimharaja Police Station)",
        "found_in_osm": False,
        "status": "unverified_absent_from_osm",
        "facility": None,
        "nearest_verified_police": nearest_real,
        "substituted_simulated_station": False,
        "message": (
            "N.R. Police Station (Narasimharaja Police Station) could not be verified through the "
            "current OpenStreetMap data source (absent from OpenStreetMap). "
            "Simulated stations (such as Demo Police Station - Devaraja) are never substituted."
        ),
    }


def _extract_osm_address(tags: Dict[str, Any]) -> Optional[str]:
    """Extracts available address details from OSM tags without fabricating missing parts."""
    if not isinstance(tags, dict):
        return None
    full = str(tags.get("addr:full") or "").strip()
    if full:
        return full
    parts: List[str] = []
    for k in (
        "addr:housename",
        "addr:housenumber",
        "addr:street",
        "addr:Landmark",
        "addr:landmark",
        "addr:suburb",
        "addr:neighbourhood",
        "addr:district",
        "addr:city",
        "addr:postcode",
    ):
        val = str(tags.get(k) or "").strip()
        if val and val not in parts:
            parts.append(val)
    if parts:
        return ", ".join(parts)
    return None


def fetch_osrm_route(
    lat1: float,
    lng1: float,
    lat2: float,
    lng2: float,
    osrm_url: Optional[str] = None,
    osrm_get: Optional[Callable[..., Any]] = None,
    timeout: float = 5.0,
    include_geometry: bool = False,
) -> Dict[str, Any]:
    """Queries OSRM for road distance and estimated driving travel time.

    Never labels straight-line distance as road distance. Marks routes as approximate.
    With include_geometry=True, also returns the road polyline as [[lat, lng], ...] exactly as
    returned by OSRM (validated, optionally thinned); it is never synthesised.
    """
    lat1_f, lng1_f, _ = validate_coordinates(lat1, lng1)
    lat2_f, lng2_f, _ = validate_coordinates(lat2, lng2)
    base_url = (osrm_url or os.getenv("RAKSHA_OSRM_URL") or DEFAULT_OSRM_URL).rstrip("/")
    query = "overview=full&geometries=geojson" if include_geometry else "overview=false"
    url = f"{base_url}/{lng1_f},{lat1_f};{lng2_f},{lat2_f}?{query}"
    get_fn = osrm_get or requests.get

    try:
        resp = get_fn(
            url,
            headers={"User-Agent": "Raksha-Emergency-Triage-Prototype/1.0"},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return {
                "available": False,
                "road_distance_km": None,
                "estimated_travel_time_min": None,
                "route_source": "OSRM unavailable (straight-line distance only)",
                "route_is_approximate": True,
                "error": f"OSRM returned HTTP {resp.status_code}",
                "error_code": "ROUTING_HTTP_ERROR",
            }
        data = resp.json()
        routes_list = data.get("routes") if isinstance(data, dict) else None
        if not routes_list or not isinstance(routes_list, list):
            return {
                "available": False,
                "road_distance_km": None,
                "estimated_travel_time_min": None,
                "route_source": "OSRM no route found (straight-line distance only)",
                "route_is_approximate": True,
                "error": "No driving route returned by OSRM",
                "error_code": "ROUTING_NO_ROUTE",
            }
        first_route = routes_list[0]
        dist_m = float(first_route["distance"])
        dur_s = float(first_route["duration"])
        if not (math.isfinite(dist_m) and math.isfinite(dur_s)) or dist_m < 0 or dur_s < 0:
            raise ValueError("OSRM returned invalid distance/duration")
        result = {
            "available": True,
            "road_distance_km": round(dist_m / 1000.0, 2),
            "estimated_travel_time_min": round(dur_s / 60.0, 1),
            "route_source": "OSRM (Open Source Routing Machine)",
            "route_is_approximate": True,
            "error": None,
            "error_code": None,
        }
        if include_geometry:
            geometry = _parse_osrm_geometry(first_route.get("geometry"))
            result["geometry"] = geometry
            result["geometry_available"] = geometry is not None
        return result
    except requests.exceptions.Timeout:
        return {
            "available": False,
            "road_distance_km": None,
            "estimated_travel_time_min": None,
            "route_source": "OSRM timed out (straight-line distance only)",
            "route_is_approximate": True,
            "error": "OSRM routing service timed out",
            "error_code": "ROUTING_TIMEOUT",
        }
    except Exception as exc:
        return {
            "available": False,
            "road_distance_km": None,
            "estimated_travel_time_min": None,
            "route_source": "OSRM error (straight-line distance only)",
            "route_is_approximate": True,
            "error": f"OSRM routing error: {type(exc).__name__}",
            "error_code": "ROUTING_ERROR",
        }


MAX_ROUTE_POINTS = 800

ROUTE_DISCLAIMER = (
    "Informational road route only (OSRM, approximate; traffic not considered). No facility has been "
    "contacted. This prototype is not connected to real emergency services."
)

FACILITY_CATEGORY_LABELS = {"hospital": "Hospital / Clinic", "police": "Police Station", "fire": "Fire Station"}


def _parse_osrm_geometry(geom: Any) -> Optional[List[List[float]]]:
    """Validates an OSRM GeoJSON LineString and returns [[lat, lng], ...]; None if anything is invalid."""
    if not isinstance(geom, dict) or geom.get("type") != "LineString":
        return None
    coords = geom.get("coordinates")
    if not isinstance(coords, list) or len(coords) < 2:
        return None
    points: List[List[float]] = []
    for pt in coords:
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            return None
        try:
            lng_v, lat_v = float(pt[0]), float(pt[1])
        except (TypeError, ValueError):
            return None
        if not (math.isfinite(lat_v) and math.isfinite(lng_v)) or not (-90 <= lat_v <= 90 and -180 <= lng_v <= 180):
            return None
        points.append([round(lat_v, 6), round(lng_v, 6)])
    if len(points) > MAX_ROUTE_POINTS:
        # Thin evenly for transport/rendering, always keeping both endpoints. Only OSRM points are kept.
        step = (len(points) - 1) / (MAX_ROUTE_POINTS - 1)
        points = [points[int(round(i * step))] for i in range(MAX_ROUTE_POINTS - 1)] + [points[-1]]
    return points


def build_facility_route(
    origin_lat: float,
    origin_lng: float,
    facility: Dict[str, Any],
    osrm_url: Optional[str] = None,
    osrm_get: Optional[Callable[..., Any]] = None,
    timeout: float = 5.0,
) -> Dict[str, Any]:
    """Road route from the caller to ONE verified real-world facility (OSM).

    status:
      - 'road_route'          OSRM returned distance, time and road geometry
      - 'straight_line_only'  OSRM failed (or returned no geometry): only the Haversine straight-line
                              distance is reported, clearly labelled; no travel time, no route line
    Simulated demo stations are rejected (ValueError). Nothing is fabricated.
    """
    if not isinstance(facility, dict) or facility.get("simulated") or not facility.get("verified_in_osm"):
        raise ValueError("Routing is only available to verified real-world facilities (simulated stations are excluded).")
    if facility.get("category") not in FACILITY_CATEGORY_LABELS:
        raise ValueError("Unsupported facility category for routing.")
    o_lat, o_lng, _ = validate_coordinates(origin_lat, origin_lng)
    d_lat, d_lng, _ = validate_coordinates(facility.get("lat"), facility.get("lng"))

    straight_km = round(haversine_km(o_lat, o_lng, d_lat, d_lng), 2)
    destination = {
        "osm_id": facility.get("osm_id"),
        "name": facility.get("name"),
        "category": facility["category"],
        "category_label": FACILITY_CATEGORY_LABELS[facility["category"]],
        "subcategory": facility.get("subcategory"),
        "address": facility.get("address"),
        "lat": d_lat,
        "lng": d_lng,
        "verified_in_osm": True,
        "simulated": False,
        "data_source": facility.get("data_source") or "OpenStreetMap",
    }
    base = {
        "destination": destination,
        "straight_line_km": straight_km,
        "straight_line_label": f"Straight-line distance: {straight_km:.2f} km",
        "route_is_approximate": True,
        "disclaimer": ROUTE_DISCLAIMER,
        "computed_at": round(time.time(), 3),
    }
    rt = fetch_osrm_route(o_lat, o_lng, d_lat, d_lng, osrm_url=osrm_url, osrm_get=osrm_get,
                          timeout=timeout, include_geometry=True)
    if rt["available"] and rt.get("geometry"):
        return {
            **base,
            "status": "road_route",
            "geometry": rt["geometry"],
            "road_distance_km": rt["road_distance_km"],
            "estimated_travel_time_min": rt["estimated_travel_time_min"],
            "road_distance_label": f"{rt['road_distance_km']:.2f} km by road (OSRM, approximate)",
            "travel_time_label": f"~{rt['estimated_travel_time_min']:.0f} min estimated drive (OSRM, approximate)"
            if rt["estimated_travel_time_min"] >= 1 else "<1 min estimated drive (OSRM, approximate)",
            "route_source": rt["route_source"],
            "error": None,
            "error_code": None,
        }
    if rt["available"]:
        error, code = "OSRM returned no usable road geometry", "ROUTING_NO_GEOMETRY"
    else:
        error, code = rt.get("error") or "OSRM routing unavailable", rt.get("error_code") or "ROUTING_ERROR"
    return {
        **base,
        "status": "straight_line_only",
        "geometry": None,
        "road_distance_km": None,
        "estimated_travel_time_min": None,
        "road_distance_label": None,
        "travel_time_label": None,
        "route_source": "Haversine straight-line only (OSRM road route unavailable)",
        "error": error,
        "error_code": code,
    }


DEFAULT_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"


def _query_overpass_elements(
    lat: float,
    lng: float,
    radius_km: float,
    overpass_url: str,
    post_fn: Callable[..., Any],
    timeout: float,
    max_retries: int = 1,
    retry_delay_s: float = 0.25,
) -> Tuple[List[Dict[str, Any]], int, bool]:
    """Queries Overpass API with a reasonable timeout and at most 1 retry after a short delay.
    Returns (elements, attempts_made, recovered_on_retry).
    """
    radius_m = int(round(radius_km * 1000.0))
    query = build_overpass_query(lat, lng, radius_m)
    total_allowed = 1 + max(0, min(1, int(max_retries)))
    last_exc: Optional[Exception] = None

    for attempt in range(1, total_allowed + 1):
        try:
            resp = post_fn(
                overpass_url,
                data={"data": query},
                headers={
                    "User-Agent": "Raksha-Emergency-Triage-Prototype/1.0",
                    "Accept": "application/json",
                },
                timeout=timeout,
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Overpass API returned HTTP {resp.status_code}")
            payload = resp.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
                raise ValueError("Overpass API returned an invalid JSON payload")
            return payload["elements"], attempt, (attempt > 1)
        except Exception as exc:
            last_exc = exc
            if attempt < total_allowed:
                if retry_delay_s > 0:
                    time.sleep(retry_delay_s)
                continue
            raise last_exc


def _query_osm_nominatim_elements(
    lat: float,
    lng: float,
    radius_km: float,
    get_fn: Optional[Callable[..., Any]] = None,
    timeout: float = 6.0,
) -> List[Dict[str, Any]]:
    """Queries OpenStreetMap's official Nominatim bounded tag-search endpoint for real OSM
    police stations, hospitals, clinics, and fire stations when Overpass is at capacity.
    """
    req_get = get_fn or requests.get
    dlat = radius_km / 111.32
    dlng = radius_km / (111.32 * max(0.01, math.cos(math.radians(lat))))
    south, west, north, east = (
        round(lat - dlat, 5),
        round(lng - dlng, 5),
        round(lat + dlat, 5),
        round(lng + dlng, 5),
    )
    elements: List[Dict[str, Any]] = []
    tag_queries = [
        ("[amenity=police]", "police"),
        ("[amenity=hospital]", "hospital"),
        ("[amenity=clinic]", "clinic"),
        ("[amenity=fire_station]", "fire_station"),
    ]
    for tag_q, amenity_val in tag_queries:
        resp = req_get(
            DEFAULT_NOMINATIM_URL,
            params={
                "q": tag_q,
                "format": "jsonv2",
                "addressdetails": 1,
                "extratags": 1,
                "namedetails": 1,
                "viewbox": f"{west},{north},{east},{south}",
                "bounded": 1,
                "limit": 40,
            },
            headers={
                "User-Agent": "Raksha-Emergency-Triage-Prototype/1.0",
                "Accept": "application/json",
            },
            timeout=timeout,
        )
        if resp.status_code != 200:
            continue
        items = resp.json()
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            name = str(it.get("name") or "").strip()
            if not name:
                namedetails = it.get("namedetails") or {}
                if isinstance(namedetails, dict):
                    name = str(namedetails.get("name") or namedetails.get("name:en") or "").strip()
            if not name:
                continue
            addr = it.get("address") if isinstance(it.get("address"), dict) else {}
            tags: Dict[str, Any] = {
                "name": name,
                "amenity": amenity_val,
            }
            if addr.get("road"):
                tags["addr:street"] = addr.get("road")
            if addr.get("suburb") or addr.get("neighbourhood"):
                tags["addr:suburb"] = addr.get("suburb") or addr.get("neighbourhood")
            if addr.get("city") or addr.get("town") or addr.get("county"):
                tags["addr:city"] = addr.get("city") or addr.get("town") or addr.get("county")
            if addr.get("postcode"):
                tags["addr:postcode"] = addr.get("postcode")
            elements.append({
                "type": it.get("osm_type", "node"),
                "id": it.get("osm_id", ""),
                "lat": it.get("lat"),
                "lon": it.get("lon"),
                "tags": tags,
            })
    return elements


def _parse_overpass_elements(
    elements: List[Dict[str, Any]],
    caller_lat: float,
    caller_lng: float,
    max_distance_km: Optional[float] = None,
    data_source: str = "OpenStreetMap (Overpass API)",
) -> List[Dict[str, Any]]:
    """Parses raw OpenStreetMap elements into deduplicated facility dicts without fabricating names,
    strictly rejecting simulated stations and sorting by ascending straight-line Haversine distance.
    """
    seen_keys = set()
    facilities: List[Dict[str, Any]] = []

    for el in elements:
        if not isinstance(el, dict):
            continue
        if el.get("simulated") is True:
            continue
        tags = el.get("tags")
        if not isinstance(tags, dict):
            continue
        cat_pair = _classify_osm_facility(tags)
        if not cat_pair:
            continue
        category, subcategory = cat_pair

        # Do NOT fabricate facility names; require an actual name tag from OpenStreetMap
        raw_name = (
            tags.get("name")
            or tags.get("name:en")
            or tags.get("official_name")
            or tags.get("short_name")
            or tags.get("alt_name")
            or tags.get("loc_name")
            or tags.get("name:kn")
            or tags.get("name:hi")
        )
        if not raw_name or not str(raw_name).strip():
            continue
        name = str(raw_name).strip()

        # Never allow simulated stations or non-station residential police housing in real results
        if _is_simulated_station_name(name, tags):
            continue
        if category == "police" and _is_non_station_police_housing(name):
            continue

        el_lat = el.get("lat")
        el_lng = el.get("lon") if el.get("lon") is not None else el.get("lng")
        if (el_lat is None or el_lng is None) and isinstance(el.get("center"), dict):
            el_lat = el["center"].get("lat")
            el_lng = el["center"].get("lon") if el["center"].get("lon") is not None else el["center"].get("lng")
        if el_lat is None or el_lng is None:
            continue

        try:
            flat, flng, _ = validate_coordinates(el_lat, el_lng)
        except ValueError:
            continue

        raw_dist_km = haversine_km(caller_lat, caller_lng, flat, flng)
        if max_distance_km is not None and raw_dist_km > float(max_distance_km) + 0.05:
            continue

        # Deduplicate facilities with the same category, name, and ~100m proximity
        dedup_key = (category, name.lower(), round(flat, 3), round(flng, 3))
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        straight_m = int(round(raw_dist_km * 1000.0))
        straight_km = round(raw_dist_km, 2)
        address = _extract_osm_address(tags)

        facilities.append({
            "osm_id": f"{el.get('type', 'node')}/{el.get('id', '')}",
            "name": name,
            "category": category,          # 'hospital' | 'police' | 'fire'
            "subcategory": subcategory,    # 'hospital' | 'clinic' | 'police_station' | 'fire_station'
            "lat": round(flat, 6),
            "lng": round(flng, 6),
            "address": address,
            "address_display": address or "Address details not listed in OpenStreetMap",
            "distance_km": straight_km,
            "straight_line_km": straight_km,
            "straight_line_m": straight_m,
            "straight_line_label": f"{straight_km:.2f} km ({straight_m} m) straight-line (Haversine)",
            "road_distance_km": None,
            "road_distance_label": "Not fetched (straight-line distance only)",
            "road_route_label": "Not fetched (straight-line distance only)",
            "estimated_travel_time_min": None,
            "travel_time_label": None,
            "route_available": False,
            "route_source": "Haversine straight-line only",
            "routing_source": "OSRM (Open Source Routing Machine)",
            "routing_error": None,
            "route_is_approximate": True,
            "data_source": data_source,
            "lookup_status": "verified_osm",
            "verified_in_osm": True,
            "simulated": False,
            "availability_verified": False,
            "availability_disclaimer": FACILITY_AVAILABILITY_DISCLAIMER,
        })

    facilities.sort(key=lambda f: (f["straight_line_m"], f["straight_line_km"], f["name"].lower()))
    return facilities


def _build_stale_fallback_result(
    previous_result: Dict[str, Any],
    error_msg: str,
    error_code: str,
    failed_at_iso: str,
    failed_at_epoch: float,
    attempts_made: int,
) -> Dict[str, Any]:
    """Preserves the last successful real-world facility results when a subsequent refresh fails,
    explicitly marking them as potentially outdated and never substituting simulated stations.
    """
    import copy

    preserved = copy.deepcopy(previous_result)
    prev_time = preserved.get("last_successful_retrieved_at") or preserved.get("retrieved_at")
    for fac in preserved.get("facilities", []):
        fac["lookup_status"] = "potentially_outdated_cached"
        fac["potentially_outdated"] = True
    for cat_list in (preserved.get("by_category") or {}).values():
        for fac in cat_list:
            fac["lookup_status"] = "potentially_outdated_cached"
            fac["potentially_outdated"] = True
    for cat_key, fac in (preserved.get("nearest_by_category") or {}).items():
        if isinstance(fac, dict):
            fac["lookup_status"] = "potentially_outdated_cached"
            fac["potentially_outdated"] = True

    preserved.update({
        "status": "stale",
        "lookup_status": "potentially_outdated",
        "stale": True,
        "potentially_outdated": True,
        "error": error_msg,
        "error_code": error_code,
        "last_successful_retrieved_at": prev_time,
        "last_failed_refresh_at": failed_at_iso,
        "last_failed_refresh_epoch": failed_at_epoch,
        "attempts_made": attempts_made,
        "recovered_on_retry": False,
        "stale_notice": (
            f"Refresh failed ({error_code}). Preserving last successful OpenStreetMap facility "
            f"results from {prev_time or 'earlier in this session'} — data may be potentially outdated."
        ),
    })
    return preserved


def discover_nearby_facilities(
    lat: float,
    lng: float,
    radius_km: float = DEFAULT_SEARCH_RADIUS_KM,
    max_radius_km: float = EXPANDED_SEARCH_RADIUS_KM,
    expanded_radius_km: Optional[float] = None,
    expand_if_empty: bool = True,
    include_routes: bool = True,
    max_routes_per_category: int = 2,
    overpass_url: Optional[str] = None,
    osrm_url: Optional[str] = None,
    overpass_post: Optional[Callable[..., Any]] = None,
    osrm_get: Optional[Callable[..., Any]] = None,
    nominatim_get: Optional[Callable[..., Any]] = None,
    previous_result: Optional[Dict[str, Any]] = None,
    max_retries: int = 1,
    retry_delay_s: float = 0.25,
    timeout: float = 8.0,
) -> Dict[str, Any]:
    """Finds real nearby hospitals/clinics, police stations, and fire stations via OpenStreetMap Overpass API.

    - Calculates Haversine straight-line distance for all facilities and sorts ascending by distance.
    - Retries Overpass at most once after a short delay on temporary failures/timeouts.
    - When `previous_result` is available and a refresh fails, preserves the last successful
      facility results and marks them as potentially outdated (`stale=True`).
    - Never fabricates facilities or substitutes simulated demo stations (`Demo ...`).
    """
    if expanded_radius_km is not None:
        max_radius_km = float(expanded_radius_km)
    lat_f, lng_f, _ = validate_coordinates(lat, lng)
    if radius_km <= 0 or max_radius_km <= 0:
        raise ValueError("Search radius must be positive.")

    resolved_overpass_url = (
        overpass_url or os.getenv("RAKSHA_OVERPASS_URL") or DEFAULT_OVERPASS_URL
    )
    post_fn = overpass_post or requests.post
    retrieved_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    retrieved_epoch = round(time.time(), 3)

    radius_expanded = False
    effective_radius_km = float(radius_km)
    expansion_notice: Optional[str] = None
    attempts_made = 0
    recovered_on_retry = False
    active_data_source = "OpenStreetMap (Overpass API)"

    has_valid_previous = (
        isinstance(previous_result, dict)
        and previous_result.get("status") in ("ok", "stale")
        and isinstance(previous_result.get("facilities"), list)
        and len(previous_result.get("facilities", [])) > 0
    )

    try:
        raw_elements, attempts_made, recovered_on_retry = _query_overpass_elements(
            lat_f,
            lng_f,
            effective_radius_km,
            resolved_overpass_url,
            post_fn,
            timeout=timeout,
            max_retries=max_retries,
            retry_delay_s=retry_delay_s,
        )
        facilities = _parse_overpass_elements(
            raw_elements, lat_f, lng_f, max_distance_km=effective_radius_km, data_source=active_data_source
        )

        if not facilities and expand_if_empty and max_radius_km > radius_km:
            radius_expanded = True
            effective_radius_km = float(max_radius_km)
            raw_elements_exp, att2, rec2 = _query_overpass_elements(
                lat_f,
                lng_f,
                effective_radius_km,
                resolved_overpass_url,
                post_fn,
                timeout=timeout,
                max_retries=max_retries,
                retry_delay_s=retry_delay_s,
            )
            attempts_made += att2
            recovered_on_retry = recovered_on_retry or rec2
            facilities = _parse_overpass_elements(
                raw_elements_exp, lat_f, lng_f, max_distance_km=effective_radius_km, data_source=active_data_source
            )
            if facilities:
                expansion_notice = (
                    f"No facilities were found within {radius_km:g} km; "
                    f"automatically expanded search radius from {radius_km:g} km to {effective_radius_km:g} km."
                )
            else:
                expansion_notice = (
                    f"No facilities were found within {radius_km:g} km; "
                    f"automatically expanded search radius from {radius_km:g} km to {effective_radius_km:g} km (0 facilities found)."
                )
    except Exception as overpass_exc:
        attempts_made = 1 + max(0, min(1, int(max_retries)))
        is_timeout = isinstance(overpass_exc, requests.exceptions.Timeout)
        # In live non-mocked mode (or when nominatim_get is provided), attempt OpenStreetMap Nominatim recovery
        nominatim_recovered = False
        if overpass_post is None or nominatim_get is not None:
            try:
                nom_elements = _query_osm_nominatim_elements(
                    lat_f, lng_f, effective_radius_km, get_fn=nominatim_get, timeout=min(6.0, timeout)
                )
                active_data_source = "OpenStreetMap (Overpass API / Nominatim OSM recovery)"
                facilities = _parse_overpass_elements(
                    nom_elements, lat_f, lng_f, max_distance_km=effective_radius_km, data_source=active_data_source
                )
                if not facilities and expand_if_empty and max_radius_km > radius_km:
                    radius_expanded = True
                    effective_radius_km = float(max_radius_km)
                    nom_elements_exp = _query_osm_nominatim_elements(
                        lat_f, lng_f, effective_radius_km, get_fn=nominatim_get, timeout=min(6.0, timeout)
                    )
                    facilities = _parse_overpass_elements(
                        nom_elements_exp, lat_f, lng_f, max_distance_km=effective_radius_km, data_source=active_data_source
                    )
                    if facilities:
                        expansion_notice = (
                            f"No facilities were found within {radius_km:g} km; "
                            f"automatically expanded search radius from {radius_km:g} km to {effective_radius_km:g} km."
                        )
                if facilities:
                    nominatim_recovered = True
                    recovered_on_retry = True
            except Exception:
                nominatim_recovered = False

        if not nominatim_recovered:
            err_code = "OVERPASS_TIMEOUT" if is_timeout else "OVERPASS_UNAVAILABLE"
            err_msg = (
                "OpenStreetMap Overpass API request timed out after retry. "
                "Real-world facility discovery is temporarily unavailable; simulated demo stations are never substituted."
                if is_timeout
                else f"OpenStreetMap Overpass service unavailable ({type(overpass_exc).__name__}). "
                "Real-world facility discovery failed; simulated demo stations are never substituted."
            )
            if has_valid_previous and previous_result is not None:
                return _build_stale_fallback_result(
                    previous_result, err_msg, err_code, retrieved_iso, retrieved_epoch, attempts_made
                )
            return {
                "status": "error",
                "lookup_status": "error_timeout" if is_timeout else "error_unavailable",
                "stale": False,
                "potentially_outdated": False,
                "stale_notice": None,
                "error": err_msg,
                "error_code": err_code,
                "attempts_made": attempts_made,
                "recovered_on_retry": False,
                "source": "OpenStreetMap (Overpass API)",
                "data_source": "OpenStreetMap (Overpass API)",
                "routing_source": "OSRM (Open Source Routing Machine)",
                "retrieved_at": retrieved_iso,
                "retrieved_at_epoch": retrieved_epoch,
                "initial_radius_km": float(radius_km),
                "effective_radius_km": effective_radius_km,
                "search_radius_km": effective_radius_km,
                "radius_expanded": radius_expanded,
                "expansion_notice": expansion_notice,
                "route_is_approximate": True,
                "routing_error": None,
                "availability_disclaimer": FACILITY_AVAILABILITY_DISCLAIMER,
                "privacy_disclosure": EXTERNAL_SERVICE_PRIVACY_NOTICE,
                "nr_police_station_status": _check_nr_police_station([]),
                "facilities": [],
                "by_category": {"hospital": [], "police": [], "fire": []},
                "nearest_by_category": {"hospital": None, "police": None, "fire": None},
            }

    by_category: Dict[str, List[Dict[str, Any]]] = {
        "hospital": [],
        "police": [],
        "fire": [],
    }
    for fac in facilities:
        cat = fac["category"]
        if cat in by_category:
            by_category[cat].append(fac)

    # Ensure each category is strictly sorted by ascending straight-line Haversine distance
    for cat in ("hospital", "police", "fire"):
        by_category[cat].sort(key=lambda f: (f["straight_line_m"], f["straight_line_km"], f["name"].lower()))

    routing_errors: List[str] = []
    if include_routes and facilities:
        for cat in ("hospital", "police", "fire"):
            for fac in by_category[cat][: max(1, int(max_routes_per_category))]:
                rt = fetch_osrm_route(
                    lat_f,
                    lng_f,
                    fac["lat"],
                    fac["lng"],
                    osrm_url=osrm_url,
                    osrm_get=osrm_get,
                    timeout=min(5.0, timeout),
                )
                fac["route_source"] = rt["route_source"]
                fac["route_is_approximate"] = True
                if rt["available"] and rt["road_distance_km"] is not None:
                    fac["route_available"] = True
                    fac["road_distance_km"] = rt["road_distance_km"]
                    fac["estimated_travel_time_min"] = rt["estimated_travel_time_min"]
                    fac["road_distance_label"] = (
                        f"{rt['road_distance_km']:.2f} km road distance (OSRM, approximate)"
                    )
                    fac["road_route_label"] = fac["road_distance_label"]
                    fac["travel_time_label"] = (
                        f"~{rt['estimated_travel_time_min']:.1f} min estimated drive (OSRM, approximate)"
                    )
                    fac["routing_error"] = None
                else:
                    fac["route_available"] = False
                    fac["road_distance_km"] = None
                    fac["estimated_travel_time_min"] = None
                    fac["road_distance_label"] = (
                        "Road distance unavailable (showing Haversine straight-line distance only)"
                    )
                    fac["road_route_label"] = fac["road_distance_label"]
                    fac["travel_time_label"] = None
                    fac["routing_error"] = rt.get("error_code") or rt.get("error")
                    if rt.get("error") and rt["error"] not in routing_errors:
                        routing_errors.append(rt["error"])

    nearest_by_category: Dict[str, Optional[Dict[str, Any]]] = {
        "hospital": by_category["hospital"][0] if by_category["hospital"] else None,
        "police": by_category["police"][0] if by_category["police"] else None,
        "fire": by_category["fire"][0] if by_category["fire"] else None,
    }

    nr_status = _check_nr_police_station(by_category["police"])
    lookup_status = "verified_live" if facilities else "empty_in_osm"
    if recovered_on_retry and facilities:
        lookup_status = "verified_recovered_on_retry"

    return {
        "status": "ok",
        "lookup_status": lookup_status,
        "stale": False,
        "potentially_outdated": False,
        "stale_notice": None,
        "error": None,
        "error_code": None,
        "attempts_made": attempts_made,
        "recovered_on_retry": recovered_on_retry,
        "source": active_data_source,
        "data_source": active_data_source,
        "routing_source": "OSRM (Open Source Routing Machine)",
        "retrieved_at": retrieved_iso,
        "retrieved_at_epoch": retrieved_epoch,
        "last_successful_retrieved_at": retrieved_iso,
        "initial_radius_km": float(radius_km),
        "effective_radius_km": effective_radius_km,
        "search_radius_km": effective_radius_km,
        "radius_expanded": radius_expanded,
        "expansion_notice": expansion_notice,
        "route_is_approximate": True,
        "routing_error": "; ".join(routing_errors) if routing_errors else None,
        "availability_disclaimer": FACILITY_AVAILABILITY_DISCLAIMER,
        "privacy_disclosure": EXTERNAL_SERVICE_PRIVACY_NOTICE,
        "nr_police_station_status": nr_status,
        "total_found": len(facilities),
        "facilities": facilities[:30],
        "by_category": {
            "hospital": by_category["hospital"][:10],
            "police": by_category["police"][:10],
            "fire": by_category["fire"][:10],
        },
        "nearest_by_category": nearest_by_category,
    }
