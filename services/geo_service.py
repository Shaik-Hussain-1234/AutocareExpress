import math


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 2)


def get_road_route(lat1: float, lng1: float, lat2: float, lng2: float) -> dict:
    straight = haversine_km(lat1, lng1, lat2, lng2)
    road_km = round(straight * 1.25, 2)
    eta_mins = max(10, int(round((road_km / 28.0) * 60)))
    return {"distance_km": road_km, "duration_mins": eta_mins, "source": "haversine_road_estimate"}
