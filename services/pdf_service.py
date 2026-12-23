import io
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def build_invoice_pdf(invoice, customer, items=None) -> io.BytesIO:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    y = h - 50

    c.setFont("Helvetica-Bold", 16)
    c.drawString(45, y, "AutoCare Express – Tax Invoice")
    y -= 20
    c.setFont("Helvetica", 10)
    c.drawString(45, y, f"Invoice #: {invoice.invoice_number}   |   Payment Ref: {invoice.payment_ref or 'N/A'}   |   Test Mode: {'Yes' if invoice.is_test_mode else 'No'}")
    y -= 18
    c.drawString(45, y, f"Customer: {customer.name if customer else 'Customer'} ({customer.email if customer else ''})")
    y -= 24

    c.setFont("Helvetica-Bold", 10)
    c.drawString(45, y, "Description")
    c.drawString(310, y, "Qty")
    c.drawString(360, y, "GST%")
    c.drawString(430, y, "Total (INR)")
    y -= 14
    c.line(45, y, w - 45, y)
    y -= 16

    c.setFont("Helvetica", 9)
    for it in (items or invoice.items or []):
        c.drawString(45, y, str(it.description)[:48])
        c.drawString(310, y, str(it.quantity))
        c.drawString(360, y, f"{float(it.gst_rate):.0f}%")
        c.drawString(430, y, f"Rs. {float(it.line_total):,.2f}")
        y -= 16
        if y < 90:
            c.showPage()
            y = h - 50

    y -= 10
    c.line(45, y, w - 45, y)
    y -= 18
    c.setFont("Helvetica-Bold", 11)
    c.drawString(45, y, f"Subtotal: Rs. {float(invoice.subtotal):,.2f}   |   Tax: Rs. {float(invoice.tax_amount):,.2f}   |   Grand Total: Rs. {float(invoice.total_amount):,.2f}")
    y -= 18
    c.setFont("Helvetica", 8)
    c.drawString(45, y, f"Verification Token: {invoice.verify_token}")
    c.save()
    buf.seek(0)
    return buf


def build_vehicle_maintenance_pdf(vehicle, health: dict, predictions: list, records: list) -> io.BytesIO:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    y = h - 50

    c.setFont("Helvetica-Bold", 16)
    c.drawString(45, y, f"AutoCare Express – Vehicle Health Report ({vehicle.reg_number})")
    y -= 20
    c.setFont("Helvetica", 10)
    c.drawString(45, y, f"Vehicle: {vehicle.brand} {vehicle.model} {vehicle.variant or ''} ({vehicle.mfg_year}) | Odometer: {vehicle.current_odometer} km")
    y -= 16
    c.drawString(45, y, f"Owner: {vehicle.owner_name} ({vehicle.owner_phone or ''}) | Health Score: {health.get('overall_score', 'N/A')}/100")
    y -= 24

    c.setFont("Helvetica-Bold", 11)
    c.drawString(45, y, "12-Component Diagnostic Summary")
    y -= 16
    c.setFont("Helvetica", 9)
    for comp in health.get("breakdown", []):
        c.drawString(45, y, f"- {comp.get('component_label')}: [{comp.get('status', '').upper()}] {str(comp.get('recommended_action', ''))[:70]}")
        y -= 14
        if y < 70:
            c.showPage()
            y = h - 50

    c.save()
    buf.seek(0)
    return buf
