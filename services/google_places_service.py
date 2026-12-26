"""Server-side Google Places and Geocoding adapter; no scraped or fabricated prices."""
from urllib.parse import quote
import requests
from flask import current_app
from services.geo_service import haversine_km

PLACES_ENDPOINT = "https://places.googleapis.com/v1/places:"
FIELDS = ",".join("places." + field for field in (
    "id", "displayName", "formattedAddress", "location", "rating",
    "userRatingCount", "nationalPhoneNumber", "websiteUri",
    "googleMapsUri", "currentOpeningHours", "businessStatus", "attributions",
)) + ",nextPageToken"


def geocode_address(address):
    key = current_app.config.get("GOOGLE_MAPS_API_KEY")
    if not key:
        return None
    # V4 supports the no-billing Maps Demo Key. Keep credentials out of URLs and logs.
    response = requests.get("https://geocode.googleapis.com/v4/geocode/address/" + quote(address, safe=""),
                            params={"regionCode": "IN"},
                            headers={"X-Goog-Api-Key": key,
                                     "X-Goog-FieldMask": "results.location,results.addressComponents,results.formattedAddress"},
                            timeout=6)
    response.raise_for_status()
    results = response.json().get("results", [])
    if not results:
        return None
    result = results[0]
    coords = result.get("location", {})
    components = result.get("addressComponents", [])
    if coords.get("latitude") is None or coords.get("longitude") is None:
        return None
    def component(kind):
        return next((item.get("longText", "") for item in components if kind in item.get("types", [])), "")
    return {"label": result.get("formattedAddress") or address, "requested_label": address, "lat": coords["latitude"], "lng": coords["longitude"],
            "city": component("locality") or component("administrative_area_level_2"),
            "pincode": component("postal_code"), "state": component("administrative_area_level_1"), "source": "google_geocode",
            "partial_match": False}



def nearby_places(lat, lng, radius_km, kind="repair", query=""):
    key = current_app.config.get("GOOGLE_MAPS_API_KEY")
    if not key:
        raise RuntimeError("Google Maps integration not configured")
    circle = {"center": {"latitude": lat, "longitude": lng},
              "radius": max(100, min(50000, radius_km * 1000))}
    term={"parts":"automotive spare parts store","showroom":"car dealership and authorized service centre","repair":"car repair workshop and car service centre","towing":"vehicle towing service and tow truck"}.get(kind,"car repair workshop")
    body={"textQuery":f"{query} {term}".strip(),"locationBias":{"circle":circle},"rankPreference":"DISTANCE","pageSize":20,"regionCode":"IN"}
    places=[]; seen_tokens=set()
    # The provider controls result count. Read each available page (Maps Text Search currently returns up to three).
    while True:
        response=requests.post(PLACES_ENDPOINT+"searchText",json=dict(body),headers={"X-Goog-Api-Key":key,"X-Goog-FieldMask":FIELDS},timeout=8)
        response.raise_for_status(); payload=response.json()
        places.extend(payload.get("places",[]))
        token=payload.get("nextPageToken")
        if not token or token in seen_tokens:break
        seen_tokens.add(token);body["pageToken"]=token
        if len(seen_tokens)>=5:break
    rows = []
    for p in places:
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
                     "category_label": "Spare parts store" if kind == "parts" else "Showroom / service centre" if kind == "showroom" else "External towing business" if kind=="towing" else "External workshop"})
    return sorted({row["id"]: row for row in rows if row["name"]}.values(), key=lambda row: row["distance_km"])
