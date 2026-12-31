import io
import os
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_FONT_NAME = "Helvetica"
_FONT_BOLD = "Helvetica-Bold"
_RUPEE = "Rs. "

for candidate, bold_candidate in [
    (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]:
    if os.path.exists(candidate):
        try:
            pdfmetrics.registerFont(TTFont("ACUnicode", candidate))
            _FONT_NAME = "ACUnicode"
            if os.path.exists(bold_candidate):
                pdfmetrics.registerFont(TTFont("ACUnicodeBold", bold_candidate))
                _FONT_BOLD = "ACUnicodeBold"
            else:
                _FONT_BOLD = "ACUnicode"
            _RUPEE = "₹"
            break
        except Exception:
            pass


def _fmt_inr(val) -> str:
    return f"{_RUPEE}{float(val or 0):,.2f}"


def build_invoice_pdf(invoice, customer, items=None, status_label="PAID", merchant_name="AutoCare Express Partner", vehicle_info="") -> io.BytesIO:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    st_title = ParagraphStyle("ACTitle", parent=styles["Normal"], fontName=_FONT_BOLD, fontSize=16, textColor=colors.HexColor("#101214"))
    st_sub = ParagraphStyle("ACSub", parent=styles["Normal"], fontName=_FONT_NAME, fontSize=9, textColor=colors.HexColor("#555D68"), leading=13)
    st_cell = ParagraphStyle("ACCell", parent=styles["Normal"], fontName=_FONT_NAME, fontSize=8.5, leading=11)
    st_hdr = ParagraphStyle("ACHdr", parent=styles["Normal"], fontName=_FONT_BOLD, fontSize=8.5, textColor=colors.white)

    story = [
        Paragraph(f"AutoCare Express — {'Pro Forma Summary' if status_label != 'PAID' else 'Tax Invoice'}", st_title),
        Spacer(1, 6),
        Paragraph(
            f"<b>Invoice #:</b> {invoice.invoice_number} &nbsp;|&nbsp; "
            f"<b>Payment Ref:</b> {invoice.payment_ref or 'Pending'} &nbsp;|&nbsp; "
            f"<b>Status:</b> {status_label}"
            f"{' (Test Mode)' if getattr(invoice, 'is_test_mode', False) else ''}",
            st_sub,
        ),
        Paragraph(f"<b>Merchant / Workshop:</b> {merchant_name}", st_sub),
        Paragraph(f"<b>Customer:</b> {customer.name if customer else 'Customer'} ({customer.email if customer else ''}) {vehicle_info}", st_sub),
        Spacer(1, 14),
    ]

    rows = [[
        Paragraph("#", st_hdr),
        Paragraph("Description", st_hdr),
        Paragraph("Qty", st_hdr),
        Paragraph("Unit Price", st_hdr),
        Paragraph("GST %", st_hdr),
        Paragraph("Total", st_hdr),
    ]]
    for idx, it in enumerate(items or invoice.items or [], start=1):
        rows.append([
            Paragraph(str(idx), st_cell),
            Paragraph(str(it.description), st_cell),
            Paragraph(str(it.quantity), st_cell),
            Paragraph(_fmt_inr(it.unit_price), st_cell),
            Paragraph(f"{float(it.gst_rate or 0):.0f}%", st_cell),
            Paragraph(_fmt_inr(it.line_total), st_cell),
        ])

    tbl = Table(rows, colWidths=[24, 230, 36, 78, 48, 86], repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#101214")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F6F6F3")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D0D5DD")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 14))

    half_tax = float(invoice.tax_amount or 0) / 2.0
    story.append(Paragraph(
        f"<b>Subtotal:</b> {_fmt_inr(invoice.subtotal)} &nbsp;|&nbsp; "
        f"<b>CGST:</b> {_fmt_inr(half_tax)} &nbsp;|&nbsp; "
        f"<b>SGST:</b> {_fmt_inr(half_tax)} &nbsp;|&nbsp; "
        f"<b>Discount:</b> {_fmt_inr(invoice.discount_amount)} &nbsp;|&nbsp; "
        f"<b>Grand Total:</b> {_fmt_inr(invoice.total_amount)}",
        st_sub,
    ))
    story.append(Spacer(1, 10))
    story.append(Paragraph(f"Verification Token: {invoice.verify_token} | Thank you for choosing AutoCare Express.", st_sub))

    doc.build(story)
    buf.seek(0)
    return buf


def build_vehicle_maintenance_pdf(vehicle, health: dict, predictions: list, records: list) -> io.BytesIO:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    st_title = ParagraphStyle("ACVTitle", parent=styles["Normal"], fontName=_FONT_BOLD, fontSize=15)
    st_sub = ParagraphStyle("ACVSub", parent=styles["Normal"], fontName=_FONT_NAME, fontSize=9, leading=13)
    story = [
        Paragraph(f"AutoCare Express — Vehicle Health Report ({vehicle.reg_number})", st_title),
        Spacer(1, 6),
        Paragraph(f"Vehicle: {vehicle.brand} {vehicle.model} {vehicle.variant or ''} ({vehicle.mfg_year}) | Odometer: {vehicle.current_odometer} km", st_sub),
        Paragraph(f"Owner: {vehicle.owner_name} ({vehicle.owner_phone or ''}) | Health Score: {health.get('overall_score', 'Not Assessed')}", st_sub),
        Spacer(1, 12),
    ]
    for comp in health.get("breakdown", []):
        story.append(Paragraph(f"<b>{comp.get('component_label')}:</b> [{comp.get('status', '').upper()}] {comp.get('recommended_action', '')}", st_sub))
    doc.build(story)
    buf.seek(0)
    return buf


def build_damage_assessment_pdf(report, vehicle_label: str = "Vehicle") -> io.BytesIO:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    st_title = ParagraphStyle("ACDTitle", parent=styles["Normal"], fontName=_FONT_BOLD, fontSize=15)
    st_sub = ParagraphStyle("ACDSub", parent=styles["Normal"], fontName=_FONT_NAME, fontSize=9.5, leading=14)
    est_txt = f"{_fmt_inr(report.estimated_cost_min)} – {_fmt_inr(report.estimated_cost_max)}" if float(report.estimated_cost_max or 0) > 0 else "Inspection required for an accurate repair estimate."
    story = [
        Paragraph(f"AutoCare Express — Vehicle Damage Assessment (#{report.id})", st_title),
        Spacer(1, 8),
        Paragraph(f"<b>Vehicle:</b> {vehicle_label} | <b>Severity:</b> {report.overall_severity}", st_sub),
        Paragraph(f"<b>Estimated Repair Range:</b> {est_txt}", st_sub),
        Spacer(1, 8),
        Paragraph(f"<b>Assessment Notes & Limitations:</b> {report.disclaimer or ''}", st_sub),
    ]
    from xml.sax.saxutils import escape
    for i,row in enumerate(report.to_dict()["detections"],1):
        story.append(Paragraph(str(i)+". "+escape(str(row.get("label",""))),st_sub))
    doc.build(story)
    buf.seek(0)
    return buf
