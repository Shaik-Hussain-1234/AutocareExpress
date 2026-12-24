"""Server-side Google Places and Geocoding adapter; no scraped or fabricated prices."""
import requests
from flask import current_app
from services.geo_service import haversine_km

PLACES_ENDPOINT = "https://places.googleapis.com/v1/places:"
FIELDS = ",".join("places." + field for field in (
    "id", "displayName", "formattedAddress", "location", "rating",
    "userRatingCount", "nationalPhoneNumber", "websiteUri",
    "googleMapsUri", "currentOpeningHours", "businessStatus", "attributions",
))


def geocode_address(address):
    key = current_app.config.get("GOOGLE_MAPS_API_KEY")
    if not key:
        return None
    response = requests.get("https://maps.googleapis.com/maps/api/geocode/json",
                            params={"address": address, "region": "in", "key": key}, timeout=6)
    response.raise_for_status()
    payload = response.json()
    if payload.get("status") == "ZERO_RESULTS":
        return None
    if payload.get("status") != "OK":
        raise RuntimeError("Google Geocoding unavailable")
    result = payload["results"][0]
    coords = result["geometry"]["location"]
    components = result.get("address_components", [])
    def component(kind):
        return next((item["long_name"] for item in components if kind in item["types"]), "")
    return {"label": address, "lat": coords["lat"], "lng": coords["lng"],
            "city": component("locality") or component("administrative_area_level_2"),
            "pincode": component("postal_code"), "source": "google_geocode",
            "partial_match": bool(result.get("partial_match"))}


def nearby_places(lat, lng, radius_km, kind="repair", query=""):
    key = current_app.config.get("GOOGLE_MAPS_API_KEY")
    if not key:
        raise RuntimeError("Google Maps integration not configured")
    circle = {"center": {"latitude": lat, "longitude": lng},
              "radius": max(100, min(50000, radius_km * 1000))}
    if kind == "parts" or query:
        term = ("automotive spare parts store" if kind == "parts" else "car repair workshop")
        body = {"textQuery": f"{query} {term}".strip(), "locationBias": {"circle": circle},
                "rankPreference": "DISTANCE", "pageSize": 20, "regionCode": "IN"}
        endpoint = "searchText"
    else:
        body = {"includedTypes": ["car_repair"], "locationRestriction": {"circle": circle},
                "maxResultCount": 20, "rankPreference": "DISTANCE", "regionCode": "IN"}
        endpoint = "searchNearby"
    response = requests.post(PLACES_ENDPOINT + endpoint, json=body,
                             headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELDS},
                             timeout=8)
    response.raise_for_status()
    rows = []
    for p in response.json().get("places", []):
        if p.get("businessStatus") in ("CLOSED_PERMANENTLY", "CLOSED_TEMPORARILY"):
            continue
        pos = p.get("location") or {}
        if pos.get("latitude") is None or pos.get("longitude") is None or not p.get("id"):
            continue
        dist = haversine_km(lat, lng, pos["latitude"], pos["longitude"])
        if dist > radius_km:
            continue
        rows.append({"id": "google_" + p["id"], "name": (p.get("displayName") or {}).get("text", ""),
                     "address": p.get("formattedAddress", ""), "distance_km": dist,
                     "lat": pos["latitude"], "lng": pos["longitude"],
                     "phone": p.get("nationalPhoneNumber", ""), "website": p.get("websiteUri", ""),
                     "google_maps_url": p.get("googleMapsUri", ""), "rating_avg": p.get("rating"),
                     "rating_count": p.get("userRatingCount"), "open_now": (p.get("currentOpeningHours") or {}).get("openNow"),
                     "attributions": p.get("attributions", []), "source": "google",
                     "is_registered": False, "is_verified": False,
                     "category_label": "Spare parts store" if kind == "parts" else "External workshop"})
    return sorted({row["id"]: row for row in rows if row["name"]}.values(), key=lambda row: row["distance_km"])
