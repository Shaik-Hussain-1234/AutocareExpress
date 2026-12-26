"""Read-only map-grounded assistant. Never sends saved location to the external LLM."""
import re
from services.location_discovery import resolve_location, discover, valid_coords, maps_search
from services.geo_service import haversine_km
from models import Garage
from urllib.parse import urlencode

TERMS={
 "towing":("towing","tow truck","roadside","టోయింగ్","టో ట్రక్","బ్రేక్‌డౌన్","टोइंग","खींचने"),
 "parts":("spare part","parts shop","parts store","spares","స్పేర్ పార్ట్","విడిభాగ","पार्ट्स"),
 "showroom":("showroom","dealership","షోరూమ్","डीलरशिप"),
 "repair":("garage","mechanic","service center","service centre","service center","workshop","car repair","సర్వీస్ సెంటర్","సర్వీస్ సెంటర్లు","షాపులు","shops","మెకానిక్","గ్యారేజ్","గ్యారేజీ","గ్యారేజీలు","మరమ్మతు","वर्कशॉप","गैरेज","मैकेनिक","सर्विस सेंटर","सर्विस सेंटरों")}
NEAR=("nearby","nearest","near ","around ","near me","near my"," in "," find "," locate ","దగ్గర","సమీప","లో ","లోని","ఎక్కడ","పక్కన","daggara","lo ","లో","నాకు దగ్గర","पास","नज़दीक","नजदीक","में","कहाँ","कहां")
def kind_for(text):
    for k,words in TERMS.items():
        if any(w in text for w in words):return k
    return "repair"
def infer_language(text,default="en"):
    if re.search(r"[\u0c00-\u0c7f]",text):return "te"
    if re.search(r"[\u0900-\u097f]",text):return "hi"
    if re.search(r"\b(daggara|daggara lo|ekkada|cheppu|kavali|unnaya|unnayi|cheppandi)\b",text.casefold()):return "te"
    return default if default in ("en","hi","te") else "en"
def explicit_area(message):
    # Prefer a user-entered geographic phrase to a saved location. Do not infer from unrelated text.
    text=message.strip().strip("?!.")
    patterns=[
      r"\b(?:near|around|in|at)\s+(.+?)(?:\s+(?:please|show me|tell me|nearby (?:garages|mechanics|service cent(?:er|re)s)|(?:car )?service cent(?:er|re)s|garages|mechanics|tow trucks|towing services|spare parts stores|showrooms))?$",
      r"^(.+?)\s*(?:nearby|daggara|\blo\b|లోని|లో|దగ్గర|సమీపంలో|पास|में)\s+.*$",
      r"^(.+?)\s+(?:service cent(?:er|re)s|garages|mechanics|towing services|tow trucks|showrooms|spare parts shops)\b",
    ]
    for pat in patterns:
        m=re.search(pat,text,re.I)
        if not m:continue
        area=m.group(1).strip(" ,:;-")
        if len(area)>100 or len(area)<2 or area.casefold() in ("nearby","find","show","shops","me","my location","here","my area","నా దగ్గర","నా","मेरे","my","me now"):continue
        if any(w in area.casefold() for w in ("find nearby","show nearby","my nearest","tell me","open nearby","నాకు","near me")):continue
        return area
    return None

def reply_for_location(message,lang,location=None,followup=None):
    from services.assistant_service import tr,answer,action
    q=message.casefold()
    is_help=any(x in q for x in ("helpline","help line","emergency number","టోయింగ్ నంబర్","హెల్ప్‌లైన్","హెల్ప్ లైన్","హెల్ప్లైన్","हेल्पलाइन"))
    kind=followup if followup in TERMS else kind_for(q)
    actual_intent=any(w in q for w in NEAR) or any(x in q for x in ("find","show","list","search","చూపించ","చెప్ప","बताओ","दिखाओ"))
    has_business=any(w in q for words in TERMS.values() for w in words)
    if followup in TERMS and any(w in q for w in ("how ","what ","why ","price of","engine problem","payment status","invoice")) and not has_business:followup=None
    if not (is_help or (has_business and (actual_intent or explicit_area(message))) or followup in TERMS):
        return None
    if any(w in q for w in ("my booking","my towing","track","status","నా బుకింగ్","నా టోయింగ్","मेरा ऑर्डर")):return None
    state=""
    if "telangana" in q or "తెలంగాణ" in q or "तेलंगाना" in q:state="Telangana"
    elif "andhra pradesh" in q or "ఆంధ్రప్రదేశ్" in q or "आंध्र प्रदेश" in q:state="Andhra Pradesh"
    if not state and isinstance(location,dict):state=str(location.get("state") or "")[:100]
    if is_help:
        lines=[tr(lang,"Roadside assistance numbers (India):","सड़क सहायता नंबर (भारत):","రోడ్డు సహాయ నంబర్లు (భారతదేశం):")]
        lines.append(tr(lang,"1033 — NHAI national-highway breakdown/incident assistance. 112 — immediate danger, police, fire or medical emergency.","1033 — राष्ट्रीय राजमार्ग सहायता। 112 — तत्काल खतरे या आपातकाल के लिए।","1033 — NHAI జాతీయ రహదారిపై బ్రేక్‌డౌన్ సహాయం. 112 — ప్రాణాపాయం, పోలీస్, అగ్నిమాపక లేదా వైద్య అత్యవసరం."))
        if state=="Telangana":lines.append(tr(lang,"1073 — Telangana traffic help; 108 — ambulance.","1073 — तेलंगाना यातायात सहायता; 108 — एम्बुलेंस।","1073 — తెలంగాణ ట్రాఫిక్ సహాయం; 108 — అంబులెన్స్."))
        if state=="Andhra Pradesh":lines.append(tr(lang,"108 — emergency ambulance.","108 — आपातकालीन एम्बुलेंस।","108 — అత్యవసర అంబులెన్స్."))
        lines.append(tr(lang,"For ordinary non-highway breakdowns call a local towing business or insurer. Hotline numbers do not guarantee private towing.","सामान्य खराबी के लिए स्थानीय टोइंग व्यवसाय या बीमाकर्ता से संपर्क करें।","సాధారణ బ్రేక్‌డౌన్‌కు స్థానిక టోయింగ్ సేవ లేదా బీమా సంస్థను సంప్రదించండి."))
        return answer("\n".join(lines),"safety",(action("Roadside assistance","/roadside"),))
    area=explicit_area(message)
    if not area and followup in TERMS and not has_business and len(message.strip())<=100:
        area=message.strip()
    label=(location or {}).get("label","") if isinstance(location,dict) else ""
    loc=resolve_location(area) if area else location if isinstance(location,dict) else None
    if area:label=area
    target="/roadside" if kind=="towing" else "/nearby-mechanics"
    if not loc or not valid_coords(loc.get("lat"),loc.get("lng")):
        acts=[action(tr(lang,"Nearby businesses","नज़दीकी व्यवसाय","సమీప వ్యాపారాలు"),target)]
        if label:acts.append(action("Google Maps",maps_search(label,kind)))
        res=answer(tr(lang,"Tell me your city, locality or PIN code so I can search for actual nearby businesses (for example Ghatkesar, Telangana). If the address cannot be resolved, use the Maps link or GPS.","अपना शहर, इलाका या पिन कोड बताएं, मैं वास्तविक नज़दीकी व्यवसाय खोजूंगा।","మీ ఊరు, ప్రాంతం లేదా పిన్‌కోడ్ చెప్పండి (ఉదా: ఘట్‌కేసర్, తెలంగాణ). సమీపంలోని నిజమైన సేవలను వెతుకుతాను. చిరునామా దొరకకపోతే Maps లేదా GPS వాడండి."),"platform_navigation",acts)
        res["search_kind"]=kind
        return res
    lat,lng=float(loc["lat"]),float(loc["lng"]);label=loc.get("label") or label or f"{lat:.4f},{lng:.4f}"
    rows=[];provider="";notice=""
    try:rows,provider,notice=discover(lat,lng,25,kind)
    except RuntimeError:notice=tr(lang,"Live map service unavailable.","लाइव मानचित्र सेवा अनुपलब्ध है।","ప్రస్తుతం మ్యాప్ సేవ అందుబాటులో లేదు.")
    lines=[tr(lang,f"Nearby results for {label} (within 25 km):",f"{label} के आस-पास (25 किमी में):",f"{label} సమీపంలో (25 కి.మీ పరిధిలో):")]
    acts=[action(tr(lang,"See all in Google Maps","Google Maps पर देखें","Google Maps లో అన్నీ చూడండి"),maps_search(label,kind)),
          action(tr(lang,"Open AutoCare nearby search","AutoCare खोज खोलें","AutoCare శోధన తెరవండి"),target+"?"+urlencode({"area":label,"kind":kind}))]
    for idx,g in enumerate(rows[:6],1):
        rating=f"{g['rating_avg']} ★" if g.get("rating_avg") is not None else tr(lang,"rating unavailable","रेटिंग उपलब्ध नहीं","రేటింగ్ లేదు")
        phone=g.get("phone") or tr(lang,"phone not listed","फोन उपलब्ध नहीं","ఫోన్ నంబర్ లేదు")
        lines.append(f"{idx}. {g['name']} — {g['distance_km']:.1f} km · {rating} · {phone}\n{g.get('address','')}")
    if rows:lines.append(tr(lang,f"{provider}: {len(rows)} external listings returned. Confirm availability and cost with the business.",f"{provider}: {len(rows)} बाहरी परिणाम। उपलब्धता और लागत की पुष्टि करें।",f"{provider}: {len(rows)} బాహ్య ఫలితాలు. లభ్యత, ధరను షాపుతో నిర్ధారించండి."))
    else:lines.append(tr(lang,"No external listings returned. Use the map link or try a wider radius. This does not mean no businesses exist.", "बाहरी परिणाम नहीं मिले। Maps लिंक या बड़ा क्षेत्र आज़माएं।","బాహ్య ఫలితాలు రాలేదు. Maps లింక్ వాడండి లేదా పరిధిని పెంచండి. అక్కడ సేవలు లేవని దీని అర్థం కాదు."))
    if kind in ("repair","towing"):
        partners=[]
        for g in Garage.query.filter_by(is_active=True,is_available=True).all():
            if not valid_coords(g.lat,g.lng) or (kind=="towing" and not g.offers_towing): continue
            d=haversine_km(lat,lng,g.lat,g.lng)
            limit=min(25,g.coverage_radius_km or 25) if kind=="towing" else 25
            if d<=limit:partners.append((d,g))
        partners.sort(key=lambda row:row[0])
        if partners:
            lines.append(tr(lang,"Registered AutoCare partners:","पंजीकृत AutoCare पार्टनर:","నమోదైన AutoCare భాగస్వాములు:"))
            for d,g in partners[:3]:lines.append(f"• {g.name} ({d:.1f} km)"+(" [Demo]" if g.is_demo else f" · {g.phone or ''}"))
        if kind=="towing" and not partners:lines.append(tr(lang,"No registered partner covers this location. On NHAI national highways call 1033; for immediate danger call 112.","इस क्षेत्र में कोई पंजीकृत पार्टनर उपलब्ध नहीं। राष्ट्रीय राजमार्ग पर 1033, आपात स्थिति में 112।","ఈ ప్రాంతంలో నమోదైన టోయింగ్ భాగస్వామి లేరు. NHAI జాతీయ రహదారిపై 1033, అత్యవసర పరిస్థితిలో 112 కు కాల్ చేయండి."))
    if notice and not rows:lines.append(notice)
    res=answer("\n".join(lines),"live_locations",acts);res["search_kind"]=kind;return res
