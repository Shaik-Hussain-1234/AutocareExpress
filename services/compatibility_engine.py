from models import Product, Vehicle, VehiclePartCompatibility


def check_product_compatibility(product: Product, vehicle: Vehicle) -> str:
    if not vehicle or not product:
        return "Compatibility requires confirmation"
    rules = product.compatibilities or []
    if not rules:
        return "Compatibility requires confirmation"
    for r in rules:
        b = (r.brand or "").lower()
        if b == "universal":
            return "Verified compatible"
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
