from models import Product, Vehicle, VehiclePartCompatibility


ICE_ONLY_KEYWORDS = ("engine oil", "oil filter", "fuel filter", "spark plug", "clutch", "5w-30", "5w-40", "0w-40")


def check_product_compatibility(product: Product, vehicle: Vehicle) -> str:
    if not vehicle or not product:
        return "Compatibility requires confirmation"

    # Electric Vehicle rule: never recommend ICE oil, fuel filters, spark plugs, or clutches to EVs
    if (vehicle.fuel_type or "").lower() == "electric":
        pname = (product.name or "").lower()
        cname = (product.category.name if product.category else "").lower()
        if any(k in pname or k in cname for k in ICE_ONLY_KEYWORDS):
            return "Not compatible"

    rules = product.compatibilities or []
    if not rules:
        return "Compatibility requires confirmation"
    for r in rules:
        b = (r.brand or "").lower()
        if b == "universal":
            return "Verified compatible" if r.compatibility_status=="verified_compatible" else "Compatibility requires confirmation"
        if b in (vehicle.brand or "").lower() or (vehicle.brand or "").lower() in b:
            if r.model and r.model.lower() not in (vehicle.model or "").lower():
                continue
            if r.year_from and vehicle.mfg_year < r.year_from:
                continue
            if r.year_to and vehicle.mfg_year > r.year_to:
                continue
            if r.variant and vehicle.variant and r.variant.lower() != vehicle.variant.lower():
                return "Compatibility requires confirmation"
            return "Verified compatible" if r.compatibility_status == "verified_compatible" else "Compatibility requires confirmation"
    return "Not compatible"


def recommend_parts_for_components(vehicle: Vehicle, components: list, limit: int = 6) -> list:
    products = Product.query.filter_by(is_active=True).limit(30).all()
    out = []
    for p in products:
        status = check_product_compatibility(p, vehicle)
        if status != "Not compatible":
            out.append({
                "id": p.id,
                "name": p.name,
                "brand": p.brand,
                "selling_price": float(p.selling_price),
                "compatibility_status": status,
            })
        if len(out) >= limit:
            break
    return out
