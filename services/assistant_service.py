from models import Order, ServiceBooking, ServiceCatalog, Vehicle

SAFETY_NOTICE = {
    "en": "SAFETY ALERT: If your vehicle is overheating, leaking fuel, or has brake failure, pull over safely, turn off the engine, and request Emergency Roadside Towing immediately.",
    "hi": "सुरक्षा चेतावनी: यदि इंजन ज़्यादा गर्म हो रहा है, ईंधन लीक हो रहा है या ब्रेक फेल हैं, तो वाहन को सुरक्षित किनारे रोकें और तुरंत इमरजेंसी टोइंग सहायता मांगें।",
    "te": "భద్రతా హెచ్చరిక: ఇంజిన్ వేడెక్కినా, ఇంధనం లీక్ అవుతున్నా లేదా బ్రేక్ సమస్య ఉన్నా వెంటనే వాహనాన్ని సురక్షితంగా ఆపి అత్యవసర టోయింగ్ సహాయం కోరండి.",
}


def generate_assistant_reply(message: str, language: str = "en", user_id: int = None) -> dict:
    q = (message or "").lower()
    lang = language if language in ("en", "hi", "te") else "en"

    if any(k in q for k in ("overheat", "smoke", "brake fail", "accident", "fire", "leak")):
        return {"reply": SAFETY_NOTICE[lang], "source": "safety_rag"}

    parts = []
    if user_id and any(k in q for k in ("order", "booking", "vehicle", "car", "status", "track")):
        vehs = Vehicle.query.filter_by(user_id=user_id, is_active=True).all()
        bks = ServiceBooking.query.filter_by(user_id=user_id).order_by(ServiceBooking.id.desc()).limit(2).all()
        ords = Order.query.filter_by(user_id=user_id).order_by(Order.id.desc()).limit(2).all()
        if vehs:
            parts.append("Your Vehicles: " + ", ".join(f"{v.brand} {v.model} ({v.reg_number}, {v.current_odometer} km)" for v in vehs))
        if bks:
            parts.append("Recent Bookings: " + ", ".join(f"{b.booking_code} [{b.status}]" for b in bks))
        if ords:
            parts.append("Recent Orders: " + ", ".join(f"{o.order_number} [{o.order_status}]" for o in ords))

    if any(k in q for k in ("price", "cost", "service", "oil", "battery", "tyre", "ac")):
        svcs = ServiceCatalog.query.limit(5).all()
        if svcs:
            parts.append("Indicative Services: " + "; ".join(f"{s.name} (₹{float(s.base_price):,.0f})" for s in svcs))

    if not parts:
        if lang == "hi":
            parts.append("नमस्ते! मैं AutoCare Assistant हूँ। आप वाहन की समस्या, सर्विस बुकिंग, स्पेयर पार्ट्स या ऑर्डर ट्रैकिंग के बारे में पूछ सकते हैं।")
        elif lang == "te":
            parts.append("నమస్కారం! నేను AutoCare Assistant ని. మీ వాహన సమస్యలు, సర్వీస్ బుకింగ్, స్పేర్ పార్ట్స్ లేదా ఆర్డర్ స్టేటస్ గురించి అడగవచ్చు.")
        else:
            parts.append("Hello! I am AutoCare Assistant. Ask me about vehicle symptoms, maintenance schedules, compatible spare parts, service bookings, or emergency towing.")

    return {"reply": "\n".join(parts), "source": "rag_kb"}
