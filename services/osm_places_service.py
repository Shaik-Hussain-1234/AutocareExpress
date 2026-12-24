"""Small, rate-conscious free OpenStreetMap fallback for workshop / parts searches."""
from threading import Lock
from time import monotonic
from urllib.parse import urlencode

import requests
from services.geo_service import haversine_km

# Cache only OSM data, never Google Places responses. The single process lock
# prevents parallel heavy upstream requests and repeated queries during a demo.
_cache = {}
_lock = Lock()
_last_call = -60.0

def nearby_osm_places(lat, lng, radius_km, kind="repair"):
    global _last_call
    radius = int(min(radius_km, 50) * 1000)
    tags = ("car_parts", "tyres") if kind == "parts" else ("car_repair",)
    search = "".join(f'nwr["shop"="{tag}"](around:{radius},{lat},{lng});' for tag in tags)
    query = f"[out:json][timeout:7];({search});out center 120;"
    cache_key = (lat, lng, radius, kind)
    with _lock:
        now = monotonic()
        cached = _cache.get(cache_key)
        if cached and now - cached[0] < 180:
            return cached[1]
        if now - _last_call < 2:
            raise RuntimeError("OpenStreetMap search temporarily busy.")
        _last_call = now
        response = requests.post("https://overpass-api.de/api/interpreter", data={"data": query},
                                 headers={"User-Agent": "AutoCareExpress/2.0"}, timeout=10)
        response.raise_for_status()
        rows = []
        seen = set()
        for item in response.json().get("elements", []):
            t = item.get("tags") or {}
            if not t.get("name") or t.get("disused") == "yes":
                continue
            pos = item.get("center") or item
            x, y = pos.get("lat"), pos.get("lon")
            if x is None or y is None:
                continue
            distance = haversine_km(lat, lng, x, y)
            if distance > radius_km:
                continue
            identifier = f"osm_{item.get('type')}_{item.get('id')}"
            if identifier in seen:
                continue
            seen.add(identifier)
            address = ", ".join(t.get(k, "") for k in ("addr:housenumber", "addr:street", "addr:suburb", "addr:city", "addr:postcode") if t.get(k))
            rows.append({"id": identifier, "name": t["name"], "address": address or "Address not listed",
                         "lat": x, "lng": y, "distance_km": distance,
                         "phone": t.get("contact:phone") or t.get("phone", ""),
                         "website": t.get("contact:website") or t.get("website", ""),
                         "google_maps_url": "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": f"{t['name']} {x},{y}"}),
                         "rating_avg": None, "rating_count": None, "open_now": None,
                         "attributions": [{"provider":"© OpenStreetMap contributors","providerUri":"https://www.openstreetmap.org/copyright"}],
                         "source": "osm", "is_registered": False, "is_verified": False,
                         "category_label": "Spare parts store" if kind == "parts" else "External workshop"})
        rows.sort(key=lambda row: row["distance_km"])
        rows = rows[:20]
        if len(_cache) >= 128:
            _cache.clear()
        _cache[cache_key] = (monotonic(), rows)
        return rows
