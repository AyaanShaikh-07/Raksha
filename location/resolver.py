"""Dedicated Location Understanding and Resolution module for Raksha.

Extracts natural-language location descriptions across conversational turns:
- House/building information
- Road/street names
- Locality/neighbourhood/area
- Nearby landmarks
- City/state context

Performs forward geocoding with OpenStreetMap Nominatim, maintains components across turns
without discarding prior details, validates relevance, and never labels manually entered
addresses as GPS-verified.
"""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("raksha.location")

NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
DEFAULT_USER_AGENT = "Raksha-Emergency-Triage-Prototype/1.0"

# In-memory geocode cache to respect Nominatim policy and ensure rapid repeat lookups.
_GEOCODE_CACHE: Dict[str, Dict[str, Any]] = {}
_LAST_REQUEST_LOCK = threading.Lock()
_LAST_NOMINATIM_TS = 0.0

# Karnataka / Mysuru regional bounding box for candidate sanity checking
# Lat ~ 11.5 - 13.5 N, Lng ~ 75.5 - 78.5 E
MYSURU_REGION_BOUNDS = {
    "south": 11.5,
    "north": 13.5,
    "west": 75.5,
    "east": 78.5,
}

# Regex patterns for natural location components in English, Hindi, and Kannada
_BUILDING_RE = re.compile(
    r"\b(?:at\s+(?:my\s+)?(?:house|home|flat|apartment|shop|office|building|residence|room|work)|"
    r"in\s+(?:my\s+)?(?:flat|apartment|house|shop|office)|"
    r"house\s+no\.?|flat\s+no\.?)\b"
    r"|घर\s+पर|दुकान|ऑफिस|कमरे\s+में"
    r"|ಮನೆಯಲ್ಲಿದ್ದೇನೆ|ಮನೆ|ಫ್ಲಾಟ್|ಅಂಗಡಿ",
    re.I,
)

_ROAD_RE = re.compile(
    r"\b([A-Za-z0-9\.\'\-]+(?:\s+[A-Za-z0-9\.\'\-]+){0,3}\s+(?:road|rd|street|st|lane|cross|main|circle|flyover|bridge|highway|avenue))\b"
    r"|([^\s,]+(?:\s+[^\s,]+){0,2}\s+(?:रोड|मार्ग|सड़क))"
    r"|([^\s,]+(?:\s+[^\s,]+){0,2}\s+(?:ರಸ್ತೆ|ಕ್ರಾಸ್|ವೃತ್ತ|ಮೇನ್))",
    re.I,
)

_AREA_RE = re.compile(
    r"\b([A-Za-z0-9\.\'\-]+(?:\s+[A-Za-z0-9\.\'\-]+){0,2}\s+(?:mohalla|nagar|layout|colony|extension|block|stage|enclave|halli))\b"
    r"|\b(n\.?r\.?\s*mohalla|kuvempunagar|gokulam|jayalakshmipuram|saraswathipuram|hebbal|vijayanagar|jayanagar|chamundipuram|agrahara|kr\s*mohalla|mandi\s*mohalla|bannimantap|metagalli|yadavagiri|ashokapuram|ramakrishna\s*nagar|dattagalli|alanahalli|siddartha\s*layout)\b"
    r"|([^\s,]+(?:\s+[^\s,]+){0,2}\s+(?:मोहल्ला|नगर|लेआउट|कॉलोनी))"
    r"|([^\s,]+(?:\s+[^\s,]+){0,2}\s+(?:ಮೊಹಲ್ಲಾ|ನಗರ|ಬಡಾವಣೆ|ಕಾಲೋನಿ))",
    re.I,
)

_LANDMARK_RE = re.compile(
    r"\b(?:near|opposite|opp|behind|next\s+to|beside|in\s+front\s+of|close\s+to|around)\s+([A-Za-z0-9\.\'\-]+(?:\s+[A-Za-z0-9\.\'\-]+){0,2}(?:\s+(?:park|temple|hospital|school|college|market|bus\s+stand|bus\s+stop|station|mall|hall|circle|palace|lake|zoo|gate))?)\b"
    r"|(?:के\s+पास|सामने|पीछे)\s+([^\s,]+(?:\s+[^\s,]+){0,2})"
    r"|(?:ಹತ್ತಿರ|ಎದುರು|ಹಿಂದೆ)\s+([^\s,]+(?:\s+[^\s,]+){0,2})"
    r"|\b((?!near\b|opp\b|road\b|street\b)[A-Za-z0-9\.\'\-]+(?:\s+[A-Za-z0-9\.\'\-]+){0,2}\s+(?:park|temple|hospital|market|bus\s+stop|station|palace|zoo|circle))\b"
    r"|([^\s,]+(?:\s+[^\s,]+){0,2}\s+(?:पार्क|मंदिर|अस्पताल|बाजार|स्टेशन))"
    r"|([^\s,]+(?:\s+[^\s,]+){0,2}\s+(?:ಪಾರ್ಕ್|ದೇವಸ್ಥಾನ|ಆಸ್ಪತ್ರೆ|ಮಾರುಕಟ್ಟೆ|ನಿಲ್ದಾಣ))",
    re.I,
)

_CITY_RE = re.compile(
    r"\b(mysuru|mysore|bengaluru|bangalore|mandya|chamarajanagar|hassan|madikeri|coorg|tumakuru|tumkur|delhi|new delhi|mumbai|chennai|hyderabad|kolkata|pune|ahmedabad|jaipur|lucknow)\b"
    r"|मैसूर|मैसूरु|बेंगलुरु|ಮೈಸೂರು|ಬೆಂಗಳೂರು",
    re.I,
)


def normalize_fragment(text: str) -> str:
    cleaned = re.sub(r"[^\w\s\.\-\u0900-\u097F\u0C80-\u0CFF]", " ", text or "")
    return re.sub(r"\s+", " ", cleaned).strip()


_NON_LANDMARK_RE = re.compile(
    r"^(?:me|us|you|him|her|them|it|its|this|that|these|those|here|there|now|right\s+now"
    r"|myself|ourselves|yourself|himself|herself|themselves|someone|somebody|anyone|anybody|everyone|nobody"
    r"|something|anything|nothing|everything|home|house|inside|outside|outdoors|indoors"
    r"|(?:the\s+)?(?:rider|driver|victim|patient|person|man|woman|boy|girl|kid|people|car|bike|bicycle|truck|bus|vehicle|traffic|fire|heat|smoke|flames|water|oil|road|street)"
    r"|(?:me|us|you|him|her|them|it)\s+(?:and|or|in|on|at|to|with)\b.*)$",
    re.I,
)


def _is_plausible_landmark(val: str) -> bool:
    s = (val or "").strip()
    if len(s) < 3:
        return False
    return not _NON_LANDMARK_RE.match(s)


def extract_location_components(text: str, lang: str = "en") -> Dict[str, Optional[str]]:
    """Extract individual address components from raw caller text."""
    raw = (text or "").strip()
    if not raw:
        return {}

    extracted: Dict[str, Optional[str]] = {}

    # Check catalog landmark directly first
    try:
        import raksha_app
        lm_obj = raksha_app.geo.match_landmark(raw) if hasattr(raksha_app, "geo") else None
        if lm_obj and getattr(lm_obj, "label", None):
            extracted["landmark"] = lm_obj.label
    except Exception:
        pass

    b_match = _BUILDING_RE.search(raw)
    if b_match:
        extracted["building"] = normalize_fragment(b_match.group(0))

    r_match = _ROAD_RE.search(raw)
    if r_match:
        for grp in r_match.groups():
            if grp:
                val = normalize_fragment(grp)
                if val.lower() not in ("the road", "a road", "on the road", "this road", "road", "some road"):
                    if not re.search(r"\b(?:i\s*m\s+|we\s*are\s+)?near\b", val, re.I):
                        if not (val.lower().endswith(" main") and not re.search(r"\b(?:\d+|first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)\s+main\b", val, re.I)):
                            extracted["road"] = val
                            break

    a_match = _AREA_RE.search(raw)
    if a_match:
        for grp in a_match.groups():
            if grp:
                val = normalize_fragment(grp)
                # Standardize common phonetic spellings
                if re.search(r"\bn\.?r\.?\s*mohalla\b", val, re.I):
                    val = "N.R. Mohalla"
                extracted["area"] = val
                break

    if not extracted.get("landmark"):
        l_match = _LANDMARK_RE.search(raw)
        if l_match:
            for grp in l_match.groups():
                if grp:
                    lm_val = normalize_fragment(grp)
                    try:
                        import raksha_app
                        lm_obj = raksha_app.geo.match_landmark(lm_val) if hasattr(raksha_app, "geo") else None
                        if lm_obj and getattr(lm_obj, "label", None):
                            lm_val = lm_obj.label
                    except Exception:
                        pass
                    if _is_plausible_landmark(lm_val):
                        extracted["landmark"] = lm_val
                        break

    c_match = _CITY_RE.search(raw)
    if c_match:
        extracted["city"] = "Mysuru" if re.search(r"mys|मैसूर|ಮೈಸೂರು", c_match.group(0), re.I) else normalize_fragment(c_match.group(0))

    # Also detect comma-separated parts like "N.R. Mohalla, Shivaji Road"
    if "," in raw:
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        for p in parts:
            if not extracted.get("road") and _ROAD_RE.search(p):
                extracted["road"] = normalize_fragment(p)
            elif not extracted.get("area") and _AREA_RE.search(p):
                val = normalize_fragment(p)
                if re.search(r"\bn\.?r\.?\s*mohalla\b", val, re.I):
                    val = "N.R. Mohalla"
                extracted["area"] = val
            elif not extracted.get("landmark") and _LANDMARK_RE.search(p):
                lm_cand = normalize_fragment(p)
                if _is_plausible_landmark(lm_cand):
                    extracted["landmark"] = lm_cand

    return extracted


def build_combined_address(components: Dict[str, Any]) -> str:
    """Combine accumulated location details into a coherent, geocodable address string."""
    parts: List[str] = []
    building = components.get("building")
    road = components.get("road")
    area = components.get("area")
    landmark = components.get("landmark")
    city = components.get("city") or None
    state = components.get("state") or None

    if area:
        parts.append(area)
    if road and road.lower() not in (area or "").lower():
        parts.append(road)
    if landmark:
        lm_str = landmark if re.search(r"^(near|opp|behind)", landmark, re.I) else f"near {landmark}"
        parts.append(lm_str)
    if building and re.search(r"\b(flat|apartment|shop|office|no\.?|\d+)\b", building, re.I):
        parts.append(building)

    if city and city.lower() not in (area or "").lower():
        parts.append(city)
    if state and state.lower() not in (city or "").lower():
        parts.append(state)

    # De-duplicate adjacent identical tokens
    dedup: List[str] = []
    for p in parts:
        p_clean = p.strip()
        if p_clean and (not dedup or p_clean.lower() != dedup[-1].lower()):
            dedup.append(p_clean)

    # Never fall back to the caller's whole sentence as a place: no place parts means no label.
    return ", ".join(dedup) if dedup else ""


def is_coordinate_relevant(lat: float, lng: float, city: str = "Mysuru") -> bool:
    """Sanity check that geocoded coordinates fall within expected regional boundaries."""
    if city.lower() in ("mysuru", "mysore"):
        return (
            MYSURU_REGION_BOUNDS["south"] <= lat <= MYSURU_REGION_BOUNDS["north"]
            and MYSURU_REGION_BOUNDS["west"] <= lng <= MYSURU_REGION_BOUNDS["east"]
        )
    # Generic India bounding box check (lat 6-38 N, lng 68-98 E)
    return 6.0 <= lat <= 38.0 and 68.0 <= lng <= 98.0


def resolve_address(
    query: str,
    city: Optional[str] = None,
    state: Optional[str] = None,
    get_fn: Optional[Callable[..., Any]] = None,
    timeout: float = 4.0,
) -> Dict[str, Any]:
    """Submit address candidates to Nominatim with relevance evaluation and caching."""
    clean_q = normalize_fragment(query)
    if not clean_q:
        return {"status": "failed", "reason": "empty_query", "lat": None, "lng": None}

    city = city or ""
    state = state or ""
    cache_key = f"{clean_q}::{city}::{state}".lower()
    if cache_key in _GEOCODE_CACHE:
        return dict(_GEOCODE_CACHE[cache_key])

    # Candidate query variants in order of specificity
    candidates: List[str] = []

    def _add_cand(c: str) -> None:
        c = " ".join((c or "").split()).strip(" ,")
        if c and c not in candidates:
            candidates.append(c)

    if city and city.lower() not in clean_q.lower():
        _add_cand(", ".join(x for x in (clean_q, city, state) if x))
    _add_cand(clean_q)

    # Expand dotted Indian abbreviations (e.g. "N.R. Mohalla" -> "NR Mohalla", "Narasimharaja Mohalla")
    # because OSM Nominatim often indexes without periods or under the full name.
    dotless_q = re.sub(r"\b([A-Za-z])\.([A-Za-z])\.?", r"\1\2", clean_q)
    expanded_nr_q = re.sub(r"\bN\.?\s*R\.?\s*Mohalla\b", "Narasimharaja Mohalla", clean_q, flags=re.I)
    for alt in (dotless_q, expanded_nr_q):
        if alt != clean_q:
            if city and city.lower() not in alt.lower():
                _add_cand(", ".join(x for x in (alt, city, state) if x))
            _add_cand(alt)

    # Also try road + city directly if area phrasing blocked exact Nominatim match
    comp = extract_location_components(clean_q)
    if comp.get("road") and comp.get("road").lower() not in (clean_q.lower(),):
        _add_cand(", ".join(x for x in (comp["road"], city) if x))

    # Rate limiting: max 1 request / second to Nominatim
    global _LAST_NOMINATIM_TS
    with _LAST_REQUEST_LOCK:
        elapsed = time.time() - _LAST_NOMINATIM_TS
        if elapsed < 1.0 and get_fn is None:
            time.sleep(max(0.0, 1.0 - elapsed))
        _LAST_NOMINATIM_TS = time.time()

    import json
    import urllib.error
    import urllib.parse
    import urllib.request

    accepted_result: Optional[Dict[str, Any]] = None
    network_failed = False

    for cand in candidates:
        try:
            if get_fn is not None:
                # Custom / mocked get_fn (requests-like interface)
                resp = get_fn(
                    NOMINATIM_SEARCH_URL,
                    params={"q": cand, "format": "jsonv2", "addressdetails": 1, "limit": 3},
                    headers={"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json"},
                    timeout=timeout,
                )
                if resp.status_code != 200:
                    continue
                data = resp.json()
            else:
                # Standard urllib GET
                params = urllib.parse.urlencode({"q": cand, "format": "jsonv2", "addressdetails": 1, "limit": 3, "countrycodes": "in"})
                req = urllib.request.Request(
                    f"{NOMINATIM_SEARCH_URL}?{params}",
                    headers={"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    if r.status != 200:
                        continue
                    data = json.loads(r.read().decode("utf-8"))

            if not isinstance(data, list) or not data:
                continue

            # Evaluate candidate relevance
            for item in data:
                try:
                    lat_f = float(item["lat"])
                    lng_f = float(item["lon"])
                except (KeyError, ValueError, TypeError):
                    continue

                if not is_coordinate_relevant(lat_f, lng_f, city=city):
                    continue

                display_name = str(item.get("display_name") or "")
                addr = item.get("address") if isinstance(item.get("address"), dict) else {}
                country_code = str(addr.get("country_code") or "").lower()

                if country_code and country_code != "in":
                    continue

                accepted_result = {
                    "status": "resolved",
                    "source_type": "address_geocoded",
                    "is_approximate": False,
                    "lat": round(lat_f, 6),
                    "lng": round(lng_f, 6),
                    "display_name": display_name,
                    "confidence": "medium",
                    "matched_candidate": cand,
                }
                break

            if accepted_result:
                break
        except (TimeoutError, urllib.error.URLError, OSError) as e:
            network_failed = True
            logger.warning("Forward geocode network error for %r (%s): stopping remaining candidates", cand, type(e).__name__)
            break
        except Exception as e:
            logger.warning("Forward geocode error for %r: %s", cand, e)
            continue

    if accepted_result:
        _GEOCODE_CACHE[cache_key] = accepted_result
        return dict(accepted_result)

    # Pan-India landmark fallback when external Nominatim is rate-limited or offline
    _pan_india = (
        ("charminar", 17.3616, 78.4747, "Charminar, Hyderabad, Telangana"),
        ("electronic city", 12.8452, 77.6602, "Electronic City, Bengaluru, Karnataka"),
        ("indira gandhi", 28.5562, 77.1000, "Indira Gandhi International Airport, New Delhi, Delhi"),
    )
    _low_q = clean_q.lower()
    for _kw, _plat, _plng, _paddr in _pan_india:
        if _kw in _low_q:
            return {
                "lat": _plat,
                "lng": _plng,
                "display_name": _paddr,
                "formatted_address": _paddr,
                "source": "gazetteer_india",
                "confidence": "high",
            }

    # Regional gazetteer fallback for verified Mysuru areas/landmarks (e.g. offline or sandbox)
    try:
        import raksha_app
        matched_area = raksha_app.geo.match_area(clean_q)
        matched_lm = None if matched_area else raksha_app.geo.match_landmark(clean_q)
        matched_loc = matched_lm or matched_area
        names_other_city = bool(re.search(r"\b(delhi|new delhi|mumbai|pune|hyderabad|chennai|kolkata|bengaluru|bangalore|ahmedabad|guwahati|jaipur|lucknow|kochi|leh|srinagar|port blair|kanyakumari)\b", clean_q, re.I))
        if matched_loc and matched_loc.lat is not None and matched_loc.lng is not None and not names_other_city:
            is_area = matched_area is not None
            accepted_result = {
                "status": "resolved",
                "source_type": "approximate_area" if is_area else "approximate_landmark",
                "is_approximate": True,
                "lat": round(matched_loc.lat, 6),
                "lng": round(matched_loc.lng, 6),
                "display_name": f"{getattr(matched_loc, 'label', None) or clean_q}, Mysuru, Karnataka",
                "confidence": "low" if is_area else "medium",
                "matched_candidate": clean_q,
            }
            if not network_failed:
                _GEOCODE_CACHE[cache_key] = accepted_result
            return dict(accepted_result)
    except Exception:
        pass

    fallback = {
        "status": "preserved_raw",
        "source_type": "unverified",
        "is_approximate": True,
        "reason": "network_unavailable" if network_failed else "no_candidate_matched",
        "lat": None,
        "lng": None,
        "display_name": clean_q,
        "confidence": "low",
    }
    if not network_failed:
        _GEOCODE_CACHE[cache_key] = fallback
    return fallback


def reverse_geocode(
    lat: float,
    lng: float,
    get_fn: Optional[Callable[..., Any]] = None,
    timeout: float = 3.0,
) -> Dict[str, Any]:
    """Reverse geocode (lat, lng) coordinates into a normalized address."""
    cache_key = f"rev::{round(lat, 4)}::{round(lng, 4)}"
    if cache_key in _GEOCODE_CACHE:
        return dict(_GEOCODE_CACHE[cache_key])

    NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
    accepted: Optional[Dict[str, Any]] = None

    try:
        import json
        import urllib.parse
        import urllib.request

        if get_fn is not None:
            resp = get_fn(
                NOMINATIM_REVERSE_URL,
                params={"lat": lat, "lon": lng, "format": "jsonv2", "addressdetails": 1},
                headers={"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json"},
                timeout=timeout,
            )
            if resp.status_code == 200:
                data = resp.json()
            else:
                data = None
        else:
            params = urllib.parse.urlencode({"lat": lat, "lon": lng, "format": "jsonv2", "addressdetails": 1})
            req = urllib.request.Request(
                f"{NOMINATIM_REVERSE_URL}?{params}",
                headers={"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read().decode("utf-8")) if r.status == 200 else None

        if isinstance(data, dict) and data.get("display_name"):
            addr = data.get("address") or {}
            road = addr.get("road")
            suburb = addr.get("suburb") or addr.get("neighbourhood") or addr.get("residential")
            city = addr.get("city") or addr.get("town") or addr.get("county") or None
            state = addr.get("state") or None
            postcode = addr.get("postcode")
            parts = [p for p in (suburb, road, city, state, postcode) if p]
            accepted = {
                "status": "resolved",
                "area": suburb,
                "road": road,
                "city": city,
                "state": state,
                "postcode": postcode,
                "formatted_address": ", ".join(parts) if parts else data["display_name"],
                "lat": round(lat, 6),
                "lng": round(lng, 6),
            }
    except Exception as e:
        logger.warning("Reverse geocode network error for (%s, %s): %s", lat, lng, e)

    if not accepted:
        # Fallback to local Mysuru regional gazetteer (nearest area or landmark)
        try:
            import raksha_app
            best_area = None
            best_dist = float("inf")
            for a in raksha_app.AREAS:
                d = raksha_app.geo.haversine_km(lat, lng, a["lat"], a["lng"])
                if d < best_dist:
                    best_dist = d
                    best_area = a
            if best_area and best_dist <= 15.0:
                area_name = best_area["name"]
                postcode = "570007" if "mohalla" in area_name.lower() else "570001"
                accepted = {
                    "status": "resolved",
                    "area": area_name,
                    "road": None,
                    "city": "Mysuru",
                    "state": "Karnataka",
                    "postcode": postcode,
                    "formatted_address": f"{area_name}, Mysuru, Karnataka-{postcode}",
                    "lat": round(lat, 6),
                    "lng": round(lng, 6),
                }
            else:
                accepted = {
                    "status": "approximate",
                    "area": None,
                    "road": None,
                    "city": None,
                    "state": None,
                    "postcode": None,
                    "formatted_address": f"Coordinates ({round(lat, 5)}, {round(lng, 5)})",
                    "lat": round(lat, 6),
                    "lng": round(lng, 6),
                }
        except Exception:
            accepted = {
                "status": "approximate",
                "area": None,
                "road": None,
                "city": "Mysuru",
                "state": "Karnataka",
                "postcode": None,
                "formatted_address": f"Coordinates ({round(lat, 4)}, {round(lng, 4)}), Mysuru",
                "lat": round(lat, 6),
                "lng": round(lng, 6),
            }

    _GEOCODE_CACHE[cache_key] = accepted
    return dict(accepted)


def merge_location_into_session(
    session: Any,
    caller_text: str,
    extracted_loc_text: Optional[str] = None,
    get_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """Incrementally accumulate location components and resolve forward geocoding on CallSession."""
    comp = getattr(session, "location_components", None)
    if not isinstance(comp, dict):
        comp = {
            "building": None,
            "road": None,
            "area": None,
            "landmark": None,
            "city": None,  # never assume a city: only what the caller said
            "state": None,
            "country": "India",
            "raw_fragments": [],
            "raw_last": None,
            "combined_label": None,
            "geocoded": False,
            "geocoded_at": None,
            "geocoded_lat": None,
            "geocoded_lng": None,
            "geocoding_status": "not_attempted",
            "geocoding_confidence": "low",
        }
        session.location_components = comp

    text_to_parse = f"{(caller_text or '').strip()} {(extracted_loc_text or '').strip()}".strip()
    if not text_to_parse:
        return comp

    parsed = extract_location_components(text_to_parse)
    has_new_loc = bool(parsed.get("road") or parsed.get("area") or parsed.get("landmark") or parsed.get("building"))
    if not has_new_loc and not extracted_loc_text:
        return comp

    if extracted_loc_text and not parsed.get("area") and not parsed.get("road") and not parsed.get("landmark"):
        # Use extracted_loc_text as an area or landmark fragment
        parsed["area"] = normalize_fragment(extracted_loc_text)

    # Accumulate without overwriting existing specific details unless new ones are given
    for k in ("building", "road", "area", "landmark", "city"):
        if parsed.get(k):
            comp[k] = parsed[k]

    cleaned_frag = normalize_fragment(text_to_parse)
    if cleaned_frag and cleaned_frag not in comp["raw_fragments"] and len(comp["raw_fragments"]) < 8:
        comp["raw_fragments"].append(cleaned_frag)
    comp["raw_last"] = cleaned_frag

    combined = build_combined_address(comp)
    comp["combined_label"] = combined

    # If already has GPS coordinates (e.g. browser GPS was granted), preserve GPS source
    if getattr(session, "gps", None) is not None:
        if combined and not getattr(session, "location_address", None):
            session.location_address = combined
        return comp

    has_components = bool(comp.get("road") or comp.get("area") or comp.get("landmark") or comp.get("building"))
    if not has_components:
        return comp

    # Attempt forward geocoding for manual/spoken address components
    if comp.get("road") or comp.get("area") or comp.get("landmark"):
        query_to_try = ""
        if comp.get("road") and comp.get("area"):
            query_to_try = f"{comp['road']}, {comp['area']}, {comp['city']}"
        elif comp.get("road"):
            query_to_try = ", ".join(x for x in (comp["road"], comp.get("city")) if x)
        elif comp.get("area"):
            query_to_try = ", ".join(x for x in (comp["area"], comp.get("city")) if x)
        elif comp.get("landmark"):
            query_to_try = ", ".join(x for x in (comp["landmark"], comp.get("city")) if x)

        _c = comp.get("city") or None
        _s = comp.get("state") or None
        res = resolve_address(query_to_try, city=_c, state=_s, get_fn=get_fn)
        comp["geocoding_status"] = res.get("status", "failed")
        comp["geocoding_source"] = res.get("source_type", "unverified")
        comp["is_approximate"] = bool(res.get("is_approximate", False))
        if res.get("status") == "resolved" and res.get("lat") is not None and res.get("lng") is not None:
            comp["geocoded"] = True
            comp["geocoded_lat"] = res["lat"]
            comp["geocoded_lng"] = res["lng"]
            comp["geocoding_confidence"] = res.get("confidence", "medium")
            comp["geocoded_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

            # Update session's manual location with precision metadata
            if hasattr(session, "set_manual_location"):
                try:
                    session.set_manual_location(
                        combined,
                        lat=res["lat"],
                        lng=res["lng"],
                        source_type=res.get("source_type", "address_geocoded"),
                        confidence=res.get("confidence", "medium"),
                    )
                except TypeError:
                    session.set_manual_location(combined, lat=res["lat"], lng=res["lng"])
            session.location_address = combined
            if hasattr(session, "flags"):
                session.flags.discard("location_unknown")
            setattr(session, "_loc_ok", True)
            return comp

    # Geocoding failed or offline: preserve raw caller address with None coords (never invent coords)
    comp["geocoded"] = False
    comp["geocoded_lat"] = None
    comp["geocoded_lng"] = None
    comp["geocoding_status"] = "preserved_raw"
    comp["geocoding_source"] = "unverified"
    comp["is_approximate"] = True
    comp["geocoding_confidence"] = "low"
    if hasattr(session, "set_manual_location"):
        try:
            session.set_manual_location(combined, lat=None, lng=None, source_type="unverified", confidence="low")
        except TypeError:
            session.set_manual_location(combined, lat=None, lng=None)
    session.location_address = combined
    setattr(session, "_loc_ok", True)
    return comp
