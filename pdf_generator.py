from io import BytesIO
from html import escape
import re

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from calculator import ProposalGuardrails, QuoteSummary, format_currency


BRAND_ORANGE = colors.HexColor("#EA580C")
AMBER_WARN = colors.HexColor("#C2410C")
CHARCOAL = colors.HexColor("#1E293B")
SLATE = colors.HexColor("#475569")
MUTED = colors.HexColor("#64748B")
CARD_BG = colors.HexColor("#F8FAFC")
BORDER = colors.HexColor("#CBD5E1")
WHITE = colors.white


def _build_styles():
    base = getSampleStyleSheet()
    return {
        "brand_title": ParagraphStyle(
            "brand_title",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=14.5,
            leading=17.5,
            textColor=WHITE,
        ),
        "brand_right": ParagraphStyle(
            "brand_right",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=7.6,
            leading=10.8,
            alignment=2,
            textColor=WHITE,
        ),
        "prop_id": ParagraphStyle(
            "prop_id",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=10.5,
            leading=13.5,
            textColor=BRAND_ORANGE,
        ),
        "meta_right": ParagraphStyle(
            "meta_right",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.1,
            leading=11.5,
            alignment=2,
            textColor=SLATE,
        ),
        "sec_hdr": ParagraphStyle(
            "sec_hdr",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=9.0,
            leading=12,
            textColor=CHARCOAL,
            spaceBefore=4.5,
            spaceAfter=2,
        ),
        "warn_hdr": ParagraphStyle(
            "warn_hdr",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=9.0,
            leading=12,
            textColor=AMBER_WARN,
            spaceBefore=4.5,
            spaceAfter=2,
        ),
        "body": ParagraphStyle(
            "body",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.2,
            leading=11.5,
            textColor=CHARCOAL,
        ),
        "body_muted": ParagraphStyle(
            "body_muted",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.0,
            leading=11.2,
            textColor=SLATE,
        ),
        "tbl_hdr": ParagraphStyle(
            "tbl_hdr",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8.1,
            leading=10.5,
            textColor=WHITE,
        ),
        "tbl_hdr_right": ParagraphStyle(
            "tbl_hdr_right",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8.1,
            leading=10.5,
            alignment=2,
            textColor=WHITE,
        ),
        "tbl_cell": ParagraphStyle(
            "tbl_cell",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.1,
            leading=11,
            textColor=CHARCOAL,
        ),
        "tbl_cell_right": ParagraphStyle(
            "tbl_cell_right",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=8.1,
            leading=11,
            alignment=2,
            textColor=CHARCOAL,
        ),
        "total_lbl": ParagraphStyle(
            "total_lbl",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8.8,
            leading=11.5,
            textColor=WHITE,
        ),
        "total_val": ParagraphStyle(
            "total_val",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=9.0,
            leading=11.5,
            alignment=2,
            textColor=WHITE,
        ),
        "footer_txt": ParagraphStyle(
            "footer_txt",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=7.5,
            leading=10.2,
            alignment=1,
            textColor=WHITE,
        ),
    }


def _safe_html(text: str) -> str:
    return escape(text or "").replace("\n", "<br/>")


def _format_service_label(service_name: str, lod_level: str) -> str:
    if not lod_level or lod_level == "N/A":
        return service_name
    if re.search(r"\(LOD\s*[\d\-]+\)", service_name):
        return re.sub(r"\(LOD\s*[\d\-]+\)", f"({lod_level})", service_name)
    return f"{service_name} ({lod_level})"


def generate_proposal_pdf(
    summary: QuoteSummary,
    guardrails: ProposalGuardrails,
    client_name: str,
    client_company: str,
    project_name: str,
    project_location: str,
    executive_summary: str,
    region_label: str = "",
) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=8 * mm,
        bottomMargin=8 * mm,
        title=f"AlphaBuild Proposal - {summary.quote_id}",
        author="Alphabuild Consultants (OPC) Private Limited",
    )

    st = _build_styles()
    elements = []
    usable_w = A4[0] - 24 * mm  # ~186 mm (527 pt)

    # 1. Header Banner (44% / 56% split prevents "Pune 411045" wrap)
    hdr_left = Paragraph(
        "ALPHABUILD CONSULTANTS<br/>"
        "<font size='8.2' color='#FFEDD5'>Structural Engineering | BIM Modeling | Detailing</font>",
        st["brand_title"],
    )
    hdr_right = Paragraph(
        "Office 305, Platinum 9, Pashan-Sus Road, Baner, Pune 411045<br/>"
        "Info@alphabuildengineering.com | +91 8115603603<br/>"
        "alphabuildengineering.com",
        st["brand_right"],
    )
    hdr_tbl = Table([[hdr_left, hdr_right]], colWidths=[usable_w * 0.44, usable_w * 0.56])
    hdr_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), BRAND_ORANGE),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
            ]
        )
    )
    elements.append(hdr_tbl)
    elements.append(Spacer(1, 3 * mm))

    # 2. Metadata & Prepared-For Card (42% / 58% split prevents "Middle East" wrap)
    display_region = region_label or summary.region
    top_left = Paragraph(
        f"PROPOSAL &nbsp;{_safe_html(summary.quote_id)}<br/>"
        f"<font size='8.1' color='#475569'><b>Date:</b> {_safe_html(summary.issue_date)}</font>",
        st["prop_id"],
    )
    top_right = Paragraph(
        f"<b>Valid Until:</b> {_safe_html(summary.valid_until)}<br/>"
        f"<b>Design Code:</b> {_safe_html(summary.design_code)} &nbsp;|&nbsp; "
        f"<b>Region:</b> {_safe_html(display_region)}",
        st["meta_right"],
    )

    prep_block = Paragraph(
        f"<font size='7.2' color='#64748B'><b>PREPARED FOR</b></font><br/>"
        f"<font size='10.5'><b>{_safe_html(client_name)}</b></font><br/>"
        f"<font size='8.3' color='#475569'>{_safe_html(client_company)} — {_safe_html(project_location)}</font><br/>"
        f"<font size='8.1' color='#334155'><b>Project:</b> {_safe_html(project_name)} &nbsp;|&nbsp; "
        f"<b>Engagement:</b> {_safe_html(summary.engagement_type)} ({_safe_html(summary.urgency)})</font>"
        + (
            f"<br/><font size='7.9' color='#475569'>{_safe_html(executive_summary.strip())}</font>"
            if executive_summary.strip()
            else ""
        ),
        st["body"],
    )

    meta_tbl = Table(
        [[top_left, top_right], [prep_block, ""]],
        colWidths=[usable_w * 0.42, usable_w * 0.58],
    )
    meta_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), CARD_BG),
                ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
                ("LINEBELOW", (0, 0), (-1, 0), 0.6, BORDER),
                ("SPAN", (0, 1), (1, 1)),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(meta_tbl)
    elements.append(Spacer(1, 2 * mm))

    # 3. SCOPE OF WORK
    elements.append(Paragraph("SCOPE OF WORK", st["sec_hdr"]))
    for item in summary.line_items:
        qty_str = f"{item.quantity:,.2f}".rstrip("0").rstrip(".") if item.quantity else "0"
        label = _format_service_label(item.service_name, item.lod_level)
        note_str = f" — {_safe_html(item.scope_notes)}" if item.scope_notes.strip() else ""
        bullet = (
            f"• <b>{_safe_html(label)}</b> — "
            f"{qty_str} {_safe_html(item.billing_unit)} @ "
            f"{format_currency(item.base_unit_rate, summary.currency)} "
            f"× {item.multiplier:g} multiplier{note_str}"
        )
        elements.append(Paragraph(bullet, st["body"]))
    elements.append(Spacer(1, 2 * mm))

    # 4. FEE BREAKDOWN
    elements.append(Paragraph("FEE BREAKDOWN", st["sec_hdr"]))

    fee_rows = [
        [
            Paragraph("Service", st["tbl_hdr"]),
            Paragraph("Qty", st["tbl_hdr_right"]),
            Paragraph("Unit", st["tbl_hdr"]),
            Paragraph(f"Rate ({summary.currency})", st["tbl_hdr_right"]),
            Paragraph("Mult.", st["tbl_hdr_right"]),
            Paragraph(f"Amount ({summary.currency})", st["tbl_hdr_right"]),
        ]
    ]

    for item in summary.line_items:
        label = _format_service_label(item.service_name, item.lod_level)
        disc_tag = (
            f" <font size='7.1' color='#EA580C'>[-{item.line_discount_pct:.1f}% disc]</font>"
            if item.line_discount_pct > 0
            else ""
        )
        qty_str = f"{item.quantity:,.2f}".rstrip("0").rstrip(".") if item.quantity else "0"
        fee_rows.append(
            [
                Paragraph(f"{_safe_html(label)}{disc_tag}", st["tbl_cell"]),
                Paragraph(qty_str, st["tbl_cell_right"]),
                Paragraph(_safe_html(item.billing_unit), st["tbl_cell"]),
                Paragraph(format_currency(item.base_unit_rate, summary.currency), st["tbl_cell_right"]),
                Paragraph(f"{item.multiplier:g}", st["tbl_cell_right"]),
                Paragraph(format_currency(item.line_total, summary.currency), st["tbl_cell_right"]),
            ]
        )

    fee_tbl = Table(
        fee_rows,
        colWidths=[
            usable_w * 0.37,
            usable_w * 0.10,
            usable_w * 0.16,
            usable_w * 0.13,
            usable_w * 0.08,
            usable_w * 0.16,
        ],
        repeatRows=1,
    )
    fee_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), BRAND_ORANGE),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, CARD_BG]),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, BORDER),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(fee_tbl)
    elements.append(Spacer(1, 1.8 * mm))

    totals_rows = [
        [
            Paragraph("Subtotal", st["tbl_cell"]),
            Paragraph(format_currency(summary.subtotal, summary.currency), st["tbl_cell_right"]),
        ]
    ]
    if summary.discount_amount > 0:
        totals_rows.append(
            [
                Paragraph(f"Discount ({summary.global_discount_pct:.1f}%)", st["tbl_cell"]),
                Paragraph(
                    f"- {format_currency(summary.discount_amount, summary.currency)}",
                    st["tbl_cell_right"],
                ),
            ]
        )
    totals_rows.append(
        [
            Paragraph(summary.tax_label, st["tbl_cell"]),
            Paragraph(format_currency(summary.tax_amount, summary.currency), st["tbl_cell_right"]),
        ]
    )
    totals_rows.append(
        [
            Paragraph("TOTAL", st["total_lbl"]),
            Paragraph(format_currency(summary.grand_total, summary.currency), st["total_val"]),
        ]
    )

    totals_tbl = Table(
        totals_rows,
        colWidths=[usable_w * 0.28, usable_w * 0.18],
        hAlign="RIGHT",
    )
    totals_tbl.setStyle(
        TableStyle(
            [
                ("LINEBELOW", (0, 0), (-1, -2), 0.4, BORDER),
                ("BACKGROUND", (0, -1), (-1, -1), BRAND_ORANGE),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 3.8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.8),
            ]
        )
    )
    elements.append(totals_tbl)
    elements.append(Spacer(1, 2.5 * mm))
    elements.append(HRFlowable(width="100%", thickness=0.6, color=BORDER))

    # 5. Missing Inputs
    if guardrails.assumptions_and_inputs_text.strip():
        elements.append(
            Paragraph("[!] MISSING INPUTS — Required Before Work Can Commence", st["warn_hdr"])
        )
        elements.append(Paragraph(_safe_html(guardrails.assumptions_and_inputs_text), st["body_muted"]))

    # 6. Scope Boundaries & Deliverables
    elements.append(Paragraph("SCOPE BOUNDARIES & DELIVERABLES", st["sec_hdr"]))
    elements.append(Paragraph(f"<b>Included:</b> {_safe_html(guardrails.deliverables_text)}", st["body"]))
    elements.append(Spacer(1, 1 * mm))
    elements.append(Paragraph(f"<b>Excluded:</b> {_safe_html(guardrails.exclusions_text)}", st["body"]))
    if guardrails.revision_policy_text.strip():
        elements.append(Spacer(1, 1 * mm))
        elements.append(Paragraph(f"<b>Revisions:</b> {_safe_html(guardrails.revision_policy_text)}", st["body"]))

    # 7. Payment Milestones
    elements.append(Paragraph("PAYMENT MILESTONES", st["sec_hdr"]))
    elements.append(Paragraph(_safe_html(guardrails.payment_milestones_text), st["body"]))

    # 8. Confidentiality & IP
    elements.append(Spacer(1, 2 * mm))
    elements.append(HRFlowable(width="100%", thickness=0.6, color=BORDER))
    elements.append(Spacer(1, 1.8 * mm))
    elements.append(
        Paragraph(f"<b>Confidentiality &amp; IP:</b> {_safe_html(guardrails.nda_ip_clause)}", st["body_muted"])
    )
    elements.append(Spacer(1, 3 * mm))

    # 9. Footer Bar
    footer_para = Paragraph(
        f"Quote {_safe_html(summary.quote_id)} &nbsp;|&nbsp; Valid 15 days from {_safe_html(summary.issue_date)} "
        f"&nbsp;|&nbsp; alphabuildengineering.com &nbsp;|&nbsp; Info@alphabuildengineering.com<br/>"
        "This proposal is subject to formal engagement agreement and NDA execution prior to project commencement.",
        st["footer_txt"],
    )
    footer_tbl = Table([[footer_para]], colWidths=[usable_w])
    footer_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), BRAND_ORANGE),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 5.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5.5),
            ]
        )
    )
    elements.append(footer_tbl)

    doc.build(elements)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes