def fetch_shiprocket_tracking(tracking_number: str) -> dict:
    return {
        "available": False,
        "source": "seller_managed",
        "message": "Shiprocket API credentials not configured; using seller-managed tracking.",
    }
