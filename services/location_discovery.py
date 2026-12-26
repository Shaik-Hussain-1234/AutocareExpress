"""Shared location resolution and real provider discovery for booking, towing and assistant."""
import math
import re
from urllib.parse import urlencode
import requests
from flask import current_app
from services.google_places_service import geocode_address, nearby_places
from services.osm_places_service import nearby_osm_places

KINDS = {"repair": "car repair garages and service centres", "parts": "automotive spare parts shops",
         "showroom": "car dealerships and authorised service centres", "towing": "vehicle towing service and tow truck"}
def valid_coords(lat, lng):
    try:
        return math.isfinite(float(lat)) and math.isfinite(float(lng)) and -90 <= float(lat) <= 90 and -180 <= float(lng) <= 180
    except (TypeError, ValueError):
        return False

def maps_search(label, kind="repair", query=""):
    return "https://www.google.com/maps/search/?" + urlencode({"api":1,"query":f"{query} {KINDS.get(kind,KINDS['repair'])} near {label or 'me'}".strip()})

def resolve_location(address, google=geocode_address):
    address = str(address or "").strip()[:300]
    if len(address)<3: return None
    try:
        result = google(address)
        if result and not result.get("partial_match") and valid_coords(result.get("lat"),result.get("lng")):
            return result
    except Exception:
        current_app.logger.info("Google geocoding unavailable")
    # An explicit landmark/city retry is labelled approximate, never an exact highway pickup.
    variants=[address]
    highway=re.search(r"\b(?:NH\s*[- ]?\d+[A-Z]?|national highway\s*\d+)\b.*?\b(?:near|at)\s+(.+)",address,re.I)
    if highway:variants.append(highway.group(1).strip())
    for idx, candidate in enumerate(variants):
        try:
            resp=requests.get("https://nominatim.openstreetmap.org/search",
                params={"q":candidate,"format":"jsonv2","countrycodes":"in","limit":1,"addressdetails":1},
                headers={"User-Agent":"AutoCareExpress/LocationSearch"},timeout=6)
            resp.raise_for_status()
            rows=resp.json()
            if not rows:continue
            row=rows[0]; a=row.get("address",{})
            if not valid_coords(row.get("lat"),row.get("lon")):continue
            return {"label":row.get("display_name") or candidate,"requested_label":address,
                    "lat":float(row["lat"]),"lng":float(row["lon"]),
                    "city":a.get("city") or a.get("town") or a.get("village") or a.get("state_district") or "",
                    "state":a.get("state",""),"pincode":a.get("postcode",""),"source":"osm_geocode",
                    "approximate":idx>0 or row.get("type") in ("city","town","village","administrative")}
        except Exception:
            current_app.logger.info("OSM geocoding unavailable")
    return None

def discover(lat,lng,radius,kind="repair",query="",google=nearby_places,osm=nearby_osm_places):
    """Never invent results; distinguish an empty successful search from provider failure."""
    if not valid_coords(lat,lng) or not 0<float(radius)<=50 or kind not in KINDS:raise ValueError("Invalid location or search radius")
    lat,lng,radius=float(lat),float(lng),float(radius)
    google_worked=False
    try:
        rows=google(lat,lng,radius,kind,query)
        google_worked=True
        if rows:return rows,"Google Maps",""
    except Exception:
        current_app.logger.info("Google Places unavailable")
    try:
        rows=osm(lat,lng,radius,kind)
        if rows or not google_worked:
            return rows,"OpenStreetMap",("Google Maps returned no listings. " if google_worked else "Google Maps unavailable. ")+"OpenStreetMap listings may lack ratings or contact information; availability is unconfirmed."
    except Exception:
        current_app.logger.info("OSM discovery unavailable")
    if google_worked:return [],"Google Maps","No matching map listings. Try a wider radius or use the map search link."
    raise RuntimeError("Map providers currently unavailable")

def helplines(state=""):
    state=str(state or "").casefold()
    entries=[
      {"number":"1033","title":"NHAI national highway assistance","scope":"National highways under NHAI: incident assistance, including breakdown/crane support where available.","source":"https://nhai.gov.in/nhai/sites/default/files/mix_file/HO-FAQ.pdf"},
      {"number":"112","title":"Emergency services","scope":"Immediate danger, serious road incident, police, fire or medical emergency. Not routine private towing.","source":"https://112.gov.in/"},
    ]
    if "telangana" in state or state=="ts":
        entries += [{"number":"1073","title":"Telangana traffic help","scope":"Traffic assistance; private towing is not guaranteed.","source":"https://www.telangana.gov.in/contacts/emergency-contacts/"},
                    {"number":"108","title":"Telangana ambulance","scope":"Medical emergencies/accidents only.","source":"https://www.telangana.gov.in/contacts/emergency-contacts/"}]
    elif "andhra pradesh" in state or state=="ap":
        entries += [{"number":"108","title":"Andhra Pradesh emergency ambulance","scope":"Medical emergencies/accidents only.","source":"https://eluru.ap.gov.in/help/"}]
    return entries
