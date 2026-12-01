import csv
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List
import uuid

from parser import ParsedInquiry


# ---------------------------------------------------------------------------
# Deterministic Multiplier & Currency Tables
# ---------------------------------------------------------------------------
CODE_MULTIPLIERS: Dict[str, float] = {
    "IS Codes (India)": 1.00,
    "Unspecified": 1.00,
    "ACI / ASCE (USA)": 1.08,
    "BS Standards (UK)": 1.08,
    "AS (Australia)": 1.08,
    "CSA (Canada)": 1.10,
    "Eurocodes (Europe/UK)": 1.12,
}

URGENCY_MULTIPLIERS: Dict[str, float] = {
    "Standard": 1.00,
    "Fast-Track": 1.20,
}

# Deterministic FX relative to USD base rates in rate_card.csv
FX_FROM_USD: Dict[str, float] = {
    "USD": 1.00,
    "EUR": 0.92,
    "GBP": 0.79,
    "AED": 3.67,
}

INDIA_GST_RATE = 0.18
EXPORT_TAX_RATE = 0.00


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------
@dataclass
class QuoteLineItem:
    service_id: str
    vertical: str
    service_name: str
    billing_unit: str
    lod_level: str
    quantity: float
    base_unit_rate: float
    multiplier: float = 1.00
    line_discount_pct: float = 0.0
    line_total: float = 0.0
    scope_notes: str = ""
    needs_quantity_input: bool = False


@dataclass
class QuoteSummary:
    quote_id: str
    issue_date: str
    valid_until: str
    region: str
    currency: str
    engagement_type: str
    design_code: str
    urgency: str
    code_multiplier: float
    urgency_multiplier: float
    global_discount_pct: float
    subtotal: float
    discount_amount: float
    taxable_amount: float
    tax_rate: float
    tax_label: str
    tax_amount: float
    grand_total: float
    line_items: List[QuoteLineItem] = field(default_factory=list)


@dataclass
class ProposalGuardrails:
    deliverables_text: str
    assumptions_and_inputs_text: str
    exclusions_text: str
    revision_policy_text: str
    payment_milestones_text: str
    nda_ip_clause: str


# ---------------------------------------------------------------------------
# Helpers & Rate Card Lookup
# ---------------------------------------------------------------------------
def load_rate_card_map(rate_card_path: str | Path = "rate_card.csv") -> Dict[str, dict]:
    path = Path(rate_card_path)
    if not path.exists():
        raise FileNotFoundError(f"Rate card not found at: {path.resolve()}")
    with path.open(mode="r", encoding="utf-8-sig", newline="") as f:
        return {row["service_id"]: row for row in csv.DictReader(f)}


def generate_quote_id() -> str:
    today_str = date.today().strftime("%Y%m")
    short_code = uuid.uuid4().hex[:6].upper()
    return f"ABQ-{today_str}-{short_code}"


def format_currency(amount: float, currency: str) -> str:
    return f"{currency} {amount:,.2f}"


def get_base_unit_rate(rate_row: dict, region: str, currency: str) -> float:
    if region == "India" or currency == "INR":
        return float(rate_row["base_rate_inr"])
    usd_rate = float(rate_row["base_rate_usd"])
    fx = FX_FROM_USD.get(currency, 1.00)
    return round(usd_rate * fx, 2)


def get_tax_config(region: str, currency: str) -> tuple[float, str]:
    if region == "India" or currency == "INR":
        return INDIA_GST_RATE, "GST (18% - CGST/SGST or IGST)"
    return EXPORT_TAX_RATE, "Tax (0% - Zero-Rated Export)"


# ---------------------------------------------------------------------------
# Core Deterministic Calculation Engine
# ---------------------------------------------------------------------------
def build_initial_quote(
    parsed: ParsedInquiry,
    region: str,
    currency: str,
    engagement_type: str,
    rate_card_path: str | Path = "rate_card.csv",
    apply_code_multiplier: bool = True,
    apply_urgency_multiplier: bool = True,
    global_discount_pct: float = 0.0,
) -> QuoteSummary:
    rate_map = load_rate_card_map(rate_card_path)

    code_mult = CODE_MULTIPLIERS.get(parsed.design_code, 1.00) if apply_code_multiplier else 1.00
    if region == "India" and parsed.design_code == "IS Codes (India)":
        code_mult = 1.00

    urgency_mult = URGENCY_MULTIPLIERS.get(parsed.urgency, 1.00) if apply_urgency_multiplier else 1.00
    combined_mult = round(code_mult * urgency_mult, 3)

    quote_items: List[QuoteLineItem] = []
    for item in parsed.line_items:
        row = rate_map.get(item.service_id)
        if not row:
            continue

        base_rate = get_base_unit_rate(row, region=region, currency=currency)
        qty = float(item.quantity) if item.quantity is not None else 0.0
        needs_qty = item.quantity is None or item.quantity <= 0
        lod = item.lod_level if item.lod_level != "N/A" else row.get("default_lod", "N/A")

        quote_items.append(
            QuoteLineItem(
                service_id=item.service_id,
                vertical=row["vertical"],
                service_name=row["service_name"],
                billing_unit=row["billing_unit"],
                lod_level=lod,
                quantity=qty,
                base_unit_rate=base_rate,
                multiplier=combined_mult,
                line_discount_pct=0.0,
                line_total=0.0,
                scope_notes=item.scope_notes,
                needs_quantity_input=needs_qty,
            )
        )

    issue = date.today()
    valid = issue + timedelta(days=15)

    summary = QuoteSummary(
        quote_id=generate_quote_id(),
        issue_date=issue.strftime("%d %B %Y"),
        valid_until=valid.strftime("%d %B %Y"),
        region=region,
        currency=currency,
        engagement_type=engagement_type,
        design_code=parsed.design_code,
        urgency=parsed.urgency,
        code_multiplier=code_mult,
        urgency_multiplier=urgency_mult,
        global_discount_pct=global_discount_pct,
        subtotal=0.0,
        discount_amount=0.0,
        taxable_amount=0.0,
        tax_rate=0.0,
        tax_label="",
        tax_amount=0.0,
        grand_total=0.0,
        line_items=quote_items,
    )
    return recalculate_quote(summary)


def recalculate_quote(summary: QuoteSummary) -> QuoteSummary:
    subtotal = 0.0
    for item in summary.line_items:
        qty = max(0.0, float(item.quantity))
        rate = max(0.0, float(item.base_unit_rate))
        mult = max(0.0, float(item.multiplier))
        line_disc = min(max(0.0, float(item.line_discount_pct)), 100.0)

        net_line = round(qty * rate * mult * (1.0 - line_disc / 100.0), 2)

        item.quantity = qty
        item.base_unit_rate = rate
        item.multiplier = round(mult, 3)
        item.line_discount_pct = line_disc
        item.line_total = net_line
        item.needs_quantity_input = qty <= 0
        subtotal += net_line

    subtotal = round(subtotal, 2)
    global_disc = min(max(0.0, float(summary.global_discount_pct)), 100.0)
    discount_amount = round(subtotal * (global_disc / 100.0), 2)
    taxable_amount = round(subtotal - discount_amount, 2)

    tax_rate, tax_label = get_tax_config(summary.region, summary.currency)
    tax_amount = round(taxable_amount * tax_rate, 2)
    grand_total = round(taxable_amount + tax_amount, 2)

    summary.global_discount_pct = global_disc
    summary.subtotal = subtotal
    summary.discount_amount = discount_amount
    summary.taxable_amount = taxable_amount
    summary.tax_rate = tax_rate
    summary.tax_label = tax_label
    summary.tax_amount = tax_amount
    summary.grand_total = grand_total
    return summary


# ---------------------------------------------------------------------------
# Dynamic Milestones & AlphaBuild Guardrails
# ---------------------------------------------------------------------------
def build_payment_milestones_text(engagement_type: str, grand_total: float, currency: str) -> str:
    if engagement_type == "Time-Based / Hourly":
        m1 = round(grand_total * 0.50, 2)
        m2 = round(grand_total - m1, 2)
        return (
            f"• 50% — {format_currency(m1, currency)} — Retainer Advance upon NDA & Kickoff\n"
            f"• 50% — {format_currency(m2, currency)} — Bi-Weekly / Monthly Timesheet Reconciliation (Net 15 Days)"
        )
    if engagement_type in ("Retainer", "Dedicated Offshore Resource / FTE"):
        return (
            f"• 100% — {format_currency(grand_total, currency)} — Monthly Advance Billing prior to Resource Allocation\n"
            "• 15-day prior written notice required for scaling or ramp-down."
        )

    m1 = round(grand_total * 0.30, 2)
    m2 = round(grand_total * 0.40, 2)
    m3 = round(grand_total - m1 - m2, 2)
    return (
        f"• 30% — {format_currency(m1, currency)} — Advance on NDA & Project Kickoff\n"
        f"• 40% — {format_currency(m2, currency)} — Draft Model / Calculations Submission\n"
        f"• 30% — {format_currency(m3, currency)} — Final IFC / Shop Drawing Release"
    )


def build_default_guardrails(
    parsed: ParsedInquiry,
    summary: QuoteSummary,
    rate_card_path: str | Path = "rate_card.csv",
) -> ProposalGuardrails:
    rate_map = load_rate_card_map(rate_card_path)

    required_inputs_set = list(parsed.missing_inputs)
    for item in summary.line_items:
        row = rate_map.get(item.service_id, {})
        req_raw = row.get("required_inputs", "")
        for req in [r.strip() for r in req_raw.split(";") if r.strip()]:
            if req not in required_inputs_set:
                required_inputs_set.append(req)

    deliverables_text = (
        "Deliverable formats: .rvt (Revit), .ifc, .dwg/.dxf, .pdf (drawings & calculation reports), "
        "Excel (BBS / MTO). Two (2) review & revision cycles included within agreed scope. "
        "Version tracking and change log maintained throughout."
    )

    inputs_lines = (
        [f"• {inp}" for inp in required_inputs_set]
        if required_inputs_set
        else ["• Geotechnical / Soil Report", "• Architectural CAD / DWG backgrounds"]
    )
    assumptions_and_inputs_text = "\n".join(inputs_lines)

    exclusions_text = (
        "Excludes: physical site supervision or attendance; authority/PE approval stamping unless separately "
        "agreed in writing; major design-basis changes post-IFC release (billed hourly); procurement of "
        "raw materials, steel, plant, or construction labor."
    )

    revision_policy_text = (
        "Up to two (2) consolidated comment/review cycles are included per milestone. "
        "Post-IFC changes or client-driven architectural revisions are logged via Change Request and billed hourly."
    )

    payment_milestones_text = build_payment_milestones_text(
        summary.engagement_type, summary.grand_total, summary.currency
    )

    nda_ip_clause = (
        "All project data, drawings, and deliverables shared by both parties are treated as strictly confidential. "
        "AlphaBuild Consultants will execute an NDA prior to project kickoff upon request. "
        "All intellectual property rights in the deliverables vest in the client upon receipt of full payment."
    )

    return ProposalGuardrails(
        deliverables_text=deliverables_text,
        assumptions_and_inputs_text=assumptions_and_inputs_text,
        exclusions_text=exclusions_text,
        revision_policy_text=revision_policy_text,
        payment_milestones_text=payment_milestones_text,
        nda_ip_clause=nda_ip_clause,
    )


def line_items_to_dicts(items: List[QuoteLineItem]) -> List[dict]:
    return [asdict(i) for i in items]