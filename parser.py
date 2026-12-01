import csv
import json
import os
import re
from pathlib import Path
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


RegionType = Literal["India", "International"]
CurrencyType = Literal["INR", "USD", "EUR", "GBP", "AED"]
EngagementType = Literal[
    "Fixed-Scope Package",
    "Time-Based / Hourly",
    "Retainer",
    "Dedicated Offshore Resource / FTE",
]
DesignCodeType = Literal[
    "IS Codes (India)",
    "ACI / ASCE (USA)",
    "Eurocodes (Europe/UK)",
    "BS Standards (UK)",
    "CSA (Canada)",
    "AS (Australia)",
    "Unspecified",
]
UrgencyType = Literal["Standard", "Fast-Track"]
BillingUnitType = Literal[
    "Per Sq. Ft.",
    "Per Sq. Meter",
    "Per Metric Ton (MT)",
    "Per Drawing Sheet",
    "Lump Sum (LS)",
    "Per Hour",
    "Per Man-Month (FTE)",
]


class ExtractedLineItem(BaseModel):
    service_id: str = Field(..., description="Exact service_id from rate_card.csv.")
    quantity: Optional[float] = Field(default=None)
    unit: BillingUnitType = Field(...)
    lod_level: Literal["LOD 200", "LOD 300", "LOD 350", "LOD 400", "LOD 500", "N/A"] = Field(
        default="N/A"
    )
    scope_notes: str = Field(default="")

    @field_validator("quantity")
    @classmethod
    def validate_positive_quantity(cls, v: Optional[float]) -> Optional[float]:
        if v is not None and v <= 0:
            return None
        return v


class ParsedInquiry(BaseModel):
    client_name: str = Field(default="Valued Client")
    client_company: str = Field(default="Unspecified Organization")
    project_name: str = Field(default="Structural Engineering / BIM Project")
    project_location: str = Field(default="Unspecified")
    inferred_region: RegionType = Field(default="India")
    inferred_currency: CurrencyType = Field(default="INR")
    engagement_type: EngagementType = Field(default="Fixed-Scope Package")
    design_code: DesignCodeType = Field(default="Unspecified")
    structure_type: str = Field(default="General Structure")
    urgency: UrgencyType = Field(default="Standard")
    timeline_notes: str = Field(default="")
    line_items: List[ExtractedLineItem] = Field(default_factory=list)
    missing_inputs: List[str] = Field(default_factory=list)
    risk_and_boundary_flags: List[str] = Field(default_factory=list)
    executive_summary: str = Field(default="")


def load_rate_card_catalog(rate_card_path: str | Path = "rate_card.csv") -> List[dict]:
    path = Path(rate_card_path)
    if not path.exists():
        raise FileNotFoundError(f"Rate card not found at: {path.resolve()}")
    with path.open(mode="r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _format_catalog_for_prompt(catalog: List[dict]) -> str:
    lines = []
    for row in catalog:
        lines.append(
            f"- service_id: {row['service_id']} | vertical: {row['vertical']} | "
            f"name: {row['service_name']} | unit: {row['billing_unit']} | "
            f"default_lod: {row['default_lod']} | required_inputs: {row['required_inputs']}"
        )
    return "\n".join(lines)


def _build_system_prompt(catalog: List[dict]) -> str:
    catalog_text = _format_catalog_for_prompt(catalog)
    return f"""You are a Senior Pre-Sales Structural Engineering Analyst at Alphabuild Consultants (OPC) Pvt. Ltd. (Pune, India).
Extract structured engineering scope facts into strict JSON. ZERO pricing math.
Use ONLY valid service_id values from this catalog:
{catalog_text}"""


def _post_validate_parsed(parsed: ParsedInquiry, catalog: List[dict]) -> ParsedInquiry:
    catalog_by_id = {row["service_id"]: row for row in catalog}
    valid_items: List[ExtractedLineItem] = []

    for item in parsed.line_items:
        if item.service_id not in catalog_by_id:
            parsed.risk_and_boundary_flags.append(
                f"Skipped unrecognized service_id '{item.service_id}' (verify rate_card.csv)."
            )
            continue

        row = catalog_by_id[item.service_id]
        item.unit = row["billing_unit"]  # type: ignore[assignment]

        if item.unit == "Lump Sum (LS)" and item.quantity is None:
            item.quantity = 1.0

        if item.quantity is None:
            parsed.risk_and_boundary_flags.append(
                f"Quantity not specified for '{row['service_name']}' ({item.unit}). Founder input required."
            )

        valid_items.append(item)

    parsed.line_items = valid_items
    parsed.missing_inputs = list(dict.fromkeys(parsed.missing_inputs))
    parsed.risk_and_boundary_flags = list(dict.fromkeys(parsed.risk_and_boundary_flags))
    return parsed


def parse_client_inquiry(
    raw_inquiry: str,
    rate_card_path: str | Path = "rate_card.csv",
    model: str = "gpt-4o-mini",
    api_key: Optional[str] = None,
) -> ParsedInquiry:
    if not raw_inquiry or not raw_inquiry.strip():
        raise ValueError("Client inquiry text cannot be empty.")

    resolved_key = api_key or os.getenv("OPENAI_API_KEY")
    if not resolved_key:
        return parse_inquiry_fallback(raw_inquiry=raw_inquiry, rate_card_path=rate_card_path)

    from openai import OpenAI

    catalog = load_rate_card_catalog(rate_card_path)
    client = OpenAI(api_key=resolved_key)
    response = client.chat.completions.create(
        model=model,
        temperature=0.0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": _build_system_prompt(catalog)},
            {"role": "user", "content": f'CLIENT INQUIRY:\n"""\n{raw_inquiry.strip()}\n"""'},
        ],
    )
    data = json.loads(response.choices[0].message.content or "{}")
    parsed = ParsedInquiry.model_validate(data)
    return _post_validate_parsed(parsed, catalog)


def parse_inquiry_fallback(
    raw_inquiry: str,
    rate_card_path: str | Path = "rate_card.csv",
) -> ParsedInquiry:
    if not raw_inquiry or not raw_inquiry.strip():
        raise ValueError("Client inquiry text cannot be empty.")

    catalog = load_rate_card_catalog(rate_card_path)
    catalog_by_id = {row["service_id"]: row for row in catalog}
    original = raw_inquiry.strip()
    text = original.lower()

    def has_word(patterns: List[str]) -> bool:
        return any(re.search(r"\b" + p + r"\b", text) for p in patterns)

    # 1. Client Name & Company
    client_name = "Valued Client"
    client_company = "Unspecified Organization"
    name_co_match = re.search(
        r"(?:I am|I'm|This is|We are|i am|i'm|this is|we are)\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+){0,2})\s+(?:from|at|with)\s+([A-Z][A-Za-z0-9&\.\-\s]{2,45}?)(?:,|\.|;|\n|\s+in\s|\s+for\s)",
        original,
    )
    if name_co_match:
        client_name = name_co_match.group(1).strip()
        client_company = name_co_match.group(2).strip(" ,.")

    # 2. Region & Location (word-boundary safe)
    region: RegionType = "India"
    default_curr: CurrencyType = "INR"
    project_location = "India"

    if has_word(["dubai", "uae", "jafza", "abu dhabi", "sharjah", "saudi", "riyadh", "qatar", "middle east"]):
        region = "International"
        default_curr = "AED" if has_word(["dubai", "uae", "jafza", "abu dhabi", "sharjah"]) else "USD"
        project_location = "JAFZA, Dubai" if has_word(["jafza"]) else ("Dubai, UAE" if has_word(["dubai"]) else "Middle East")
    elif has_word(["houston", "texas", "usa", r"u\.s\.a", "united states", "california", "new york", "aisc", "aci", "asce"]):
        region = "International"
        default_curr = "USD"
        project_location = "USA"
    elif has_word(["uk", r"u\.k", "manchester", "london", "gbp", "british"]):
        region = "International"
        default_curr = "GBP"
        project_location = "United Kingdom"
    elif has_word(["europe", "germany", "france", "eur", "eurocode", "eurocodes"]):
        region = "International"
        default_curr = "EUR"
        project_location = "Europe"
    elif has_word(["canada", "toronto", "csa"]):
        region = "International"
        default_curr = "USD"
        project_location = "Canada"
    elif has_word(["australia", "sydney", "melbourne"]):
        region = "International"
        default_curr = "USD"
        project_location = "Australia"
    elif has_word(["pune", "mumbai", "sanand", "gujarat", "india", "wakad", "chakan", "midc", "bengaluru", "delhi", "hyderabad", "chennai", "is 875", "is code"]):
        region = "India"
        default_curr = "INR"
        loc_m = re.search(
            r"\b(Baner,\s*Pune|Wakad|Chakan|Pune|Mumbai|Sanand|Gujarat|Bengaluru|Delhi|Hyderabad|Chennai)\b",
            original,
            flags=re.IGNORECASE,
        )
        project_location = loc_m.group(1) if loc_m else "India"

    # Explicit currency in text ALWAYS overrides location default
    currency: CurrencyType = default_curr
    if has_word(["usd", "us dollars?", "dollar"]):
        currency = "USD"
    elif has_word(["aed", "dirhams?"]):
        currency = "AED"
    elif has_word(["gbp", "pounds?"]):
        currency = "GBP"
    elif has_word(["eur", "euros?"]):
        currency = "EUR"
    elif has_word(["inr", "rupees?"]):
        currency = "INR"

    # 3. Design Code
    if has_word(["eurocode", "eurocodes"]):
        design_code: DesignCodeType = "Eurocodes (Europe/UK)"
    elif has_word(["aci", "asce", "aisc"]):
        design_code = "ACI / ASCE (USA)"
    elif has_word(["bs", "british standards?"]):
        design_code = "BS Standards (UK)"
    elif has_word(["csa"]):
        design_code = "CSA (Canada)"
    elif has_word(["australian standards?", r"as\s*4100", r"as\s*3600"]):
        design_code = "AS (Australia)"
    elif region == "India" or has_word([r"is\s*456", r"is\s*800", r"is\s*875", r"is\s*1893", "is codes?"]):
        design_code = "IS Codes (India)"
    else:
        design_code = "Unspecified"

    # 4. Project Name / Structure Type
    struct_match = re.search(
        r"((?:G\+\d+|B\+G\+\d+|\d+-story|\d+-storey)?\s*(?:residential|commercial|IT\s*commercial|industrial|logistics|peb|factory|warehouse(?:\s+and\s+office)?|hospital|hotel|mixed-use)\s*(?:building|tower|warehouse|facility|shed|complex|structure))",
        original,
        flags=re.IGNORECASE,
    )
    project_name = struct_match.group(1).strip().title() if struct_match else "Structural Engineering / BIM Project"

    # 5. Urgency & Schedule
    is_fast_track = any(
        k in text
        for k in [
            "urgent", "urgently", "fast-track", "fast track", "reply fast",
            "next month", "within 4 weeks", "within 3 weeks", "within 2 weeks", "asap",
        ]
    )
    urgency: UrgencyType = "Fast-Track" if is_fast_track else "Standard"

    # 6. Quantities
    sqft_m = re.search(r"([\d,]+(?:\.\d+)?)\s*(?:sq\.?\s*ft\.?|sqft|sft)\b", text)
    sqm_m = re.search(r"([\d,]+(?:\.\d+)?)\s*(?:sq\.?\s*m\.?|sqm|m2)\b", text)
    mt_m = re.search(r"([\d,]+(?:\.\d+)?)\s*(?:mt|metric\s*tons?|tons?|tonnes?)\b", text)
    sheet_m = re.search(r"([\d,]+)\s*(?:drawing\s*)?sheets?\b", text)
    hr_m = re.search(r"([\d,]+)\s*(?:hours?|hrs?)\b", text)
    fte_count_m = re.search(
        r"\b(\d+)\s+(?:dedicated\s+)?(?:[\w&/-]+\s+){0,6}(?:technicians?|engineers?|modelers?|detailers?|ftes?|resources?)\b",
        text,
    )
    months_m = re.search(r"\b(\d+)\s*-?\s*months?\b", text)

    qty_sqft = float(sqft_m.group(1).replace(",", "")) if sqft_m else None
    qty_sqm = float(sqm_m.group(1).replace(",", "")) if sqm_m else None
    qty_mt = float(mt_m.group(1).replace(",", "")) if mt_m else None
    qty_sheets = float(sheet_m.group(1).replace(",", "")) if sheet_m else None
    qty_hrs = float(hr_m.group(1).replace(",", "")) if hr_m else None

    fte_count = int(fte_count_m.group(1)) if fte_count_m else 1
    months_count = int(months_m.group(1)) if months_m else 1
    is_fte_request = has_word(["fte", "dedicated", "full-time", "man-month", "technicians"])
    qty_fte_months = float(fte_count * months_count) if is_fte_request else None

    # 7. Negative-Context & Trap Guards
    design_already_done = any(
        k in text
        for k in [
            "design is already completed", "design is completed", "design is already done",
            "design is done", "designed by our vendor", "approved ifc", "third-party design review", "proof check",
        ]
    )
    is_material_cost_trap = any(
        k in text for k in ["how much steel will cost", "steel cost", "material cost", "cost of steel"]
    )

    items: List[ExtractedLineItem] = []
    flags: List[str] = []
    engagement_type: EngagementType = "Fixed-Scope Package"

    if is_material_cost_trap:
        flags.append(
            "Material Cost Disclaimer: AlphaBuild quotes engineering & detailing consulting fees only—not raw steel or construction material procurement costs."
        )

    # 8. Additive Multi-Vertical Service Routing
    if is_fte_request:
        engagement_type = "Dedicated Offshore Resource / FTE"
        sid = "RES-BIM-FTE" if has_word(["revit", "tekla", "bim", "detailer", "technician", "technicians"]) else "RES-STR-FTE"
        items.append(
            ExtractedLineItem(
                service_id=sid,
                quantity=qty_fte_months or 1.0,
                unit="Per Man-Month (FTE)",
                lod_level="LOD 400" if sid == "RES-BIM-FTE" else "N/A",
            )
        )

    if any(k in text for k in ["structural audit", "condition assessment", "load-capacity", "load capacity", "existing roof", "existing building"]):
        items.append(ExtractedLineItem(service_id="AUD-VIS-LS", quantity=1.0, unit="Lump Sum (LS)"))
        if qty_sqft:
            items.append(ExtractedLineItem(service_id="AUD-LOAD-SQFT", quantity=qty_sqft, unit="Per Sq. Ft."))
        flags.append("Non-intrusive visual inspection & desktop load check only; retrofit/strengthening design excluded.")

    if any(k in text for k in ["proof check", "design review", "peer review", "verify their staad", "verify their etabs"]):
        if qty_sqft:
            items.append(ExtractedLineItem(service_id="REV-PROOF-SQFT", quantity=qty_sqft, unit="Per Sq. Ft."))
        else:
            items.append(ExtractedLineItem(service_id="REV-PROOF-LS", quantity=1.0, unit="Lump Sum (LS)"))
        flags.append("Third-party review does not transfer original Engineer-of-Record (EoR) liability.")

    wants_design = any(
        k in text for k in ["structural design", "structural analysis", "design & analysis", "design and analysis", "rcc design", "rcc building design", "peb design", "steel design", "gfc drawings", "concept to ifc"]
    )
    if wants_design and not design_already_done and not is_fte_request:
        is_steel_peb = any(
            k in text for k in ["peb", "steel warehouse", "factory shed", "industrial shed", "portal frame"]
        ) and "rcc" not in text
        if qty_sqm:
            sid = "STR-STL-SQM" if is_steel_peb else "STR-RCC-SQM"
            items.append(ExtractedLineItem(service_id=sid, quantity=qty_sqm, unit="Per Sq. Meter"))
        else:
            sid = "STR-STL-SQFT" if is_steel_peb else "STR-RCC-SQFT"
            items.append(ExtractedLineItem(service_id=sid, quantity=qty_sqft, unit="Per Sq. Ft."))

    if any(k in text for k in ["machine foundation", "cnc press", "dynamic analysis", "equipment foundation"]):
        items.append(ExtractedLineItem(service_id="STR-FND-LS", quantity=1.0, unit="Lump Sum (LS)"))
    if any(k in text for k in ["connection design", "connection calculation"]):
        items.append(ExtractedLineItem(service_id="STR-CONN-LS", quantity=1.0, unit="Lump Sum (LS)"))

    # BIM Modeling (strict word-boundary LOD + Tekla-MT guard)
    wants_bim = any(k in text for k in ["bim", "revit", "clash detection"]) or bool(
        re.search(r"\blod\s*(?:200|300|350|400|500)\b", text)
    )
    is_pure_tekla_mt = bool(qty_mt) and not qty_sqft and not qty_sqm and "revit" not in text
    if wants_bim and not is_fte_request and not is_pure_tekla_mt:
        if re.search(r"\blod\s*500\b|\bas[- ]built\b", text):
            items.append(ExtractedLineItem(service_id="BIM-TEK-500-LS", quantity=1.0, unit="Lump Sum (LS)", lod_level="LOD 500"))
        elif re.search(r"\blod\s*(?:350|400)\b", text) or "clash" in text:
            lod_picked = "LOD 350" if re.search(r"\blod\s*350\b", text) else "LOD 400"
            if qty_sqm:
                items.append(ExtractedLineItem(service_id="BIM-REV-400-SQM", quantity=qty_sqm, unit="Per Sq. Meter", lod_level=lod_picked))
            else:
                items.append(ExtractedLineItem(service_id="BIM-REV-400-SQFT", quantity=qty_sqft, unit="Per Sq. Ft.", lod_level=lod_picked))
        else:
            if qty_sqm:
                items.append(ExtractedLineItem(service_id="BIM-REV-300-SQM", quantity=qty_sqm, unit="Per Sq. Meter", lod_level="LOD 300"))
            else:
                items.append(ExtractedLineItem(service_id="BIM-REV-300-SQFT", quantity=qty_sqft, unit="Per Sq. Ft.", lod_level="LOD 300"))
        if design_already_done:
            flags.append("Structural analysis & design calculations excluded (confirmed completed by client).")

    if any(k in text for k in ["tekla", "shop drawings", "steel detailing", "assembly & single-part", "steel weight", "pipe rack", "cnc/kiss"]) and not is_fte_request:
        items.append(ExtractedLineItem(service_id="DET-STL-MT", quantity=qty_mt, unit="Per Metric Ton (MT)", lod_level="LOD 400"))

    if any(k in text for k in ["rebar", "bbs", "bar bending"]):
        if qty_mt:
            items.append(ExtractedLineItem(service_id="DET-RBR-MT", quantity=qty_mt, unit="Per Metric Ton (MT)", lod_level="LOD 400"))
        else:
            items.append(ExtractedLineItem(service_id="DET-RBR-SQFT", quantity=qty_sqft, unit="Per Sq. Ft.", lod_level="LOD 400"))

    if "precast" in text:
        items.append(ExtractedLineItem(service_id="DET-PRE-SHT", quantity=qty_sheets, unit="Per Drawing Sheet", lod_level="LOD 400"))
    elif qty_sheets and not items:
        items.append(ExtractedLineItem(service_id="DET-SHT-GEN", quantity=qty_sheets, unit="Per Drawing Sheet"))

    if "retainer" in text:
        engagement_type = "Retainer"
        items.append(ExtractedLineItem(service_id="ENG-RET-LS", quantity=1.0, unit="Lump Sum (LS)"))
    elif qty_hrs and (any(k in text for k in ["rfi", "hourly", "support"]) or not items):
        engagement_type = "Time-Based / Hourly"
        items.append(ExtractedLineItem(service_id="ENG-RFI-HR", quantity=qty_hrs, unit="Per Hour"))

    if not items:
        items.append(ExtractedLineItem(service_id="STR-RCC-SQFT", quantity=qty_sqft, unit="Per Sq. Ft."))

    # 9. Missing Inputs populated directly from matched rate_card rows (deduplicated)
    missing_inputs: List[str] = []
    seen_norm = set()
    for item in items:
        row = catalog_by_id.get(item.service_id, {})
        for req in row.get("required_inputs", "").split(";"):
            req_clean = req.strip()
            norm = re.sub(r"\s*/\s*", "/", req_clean.lower())
            if req_clean and norm not in seen_norm:
                seen_norm.add(norm)
                missing_inputs.append(req_clean)

    if any(k in text for k in ["stamp", "pe seal", "authority approval", "municipal"]):
        flags.append("Client mentioned stamping/authority approval—verify exclusion or separate local EOR fee.")

    parsed = ParsedInquiry(
        client_name=client_name,
        client_company=client_company,
        project_name=project_name,
        project_location=project_location,
        inferred_region=region,
        inferred_currency=currency,
        engagement_type=engagement_type,
        design_code=design_code,
        structure_type=project_name,
        urgency=urgency,
        line_items=items,
        missing_inputs=missing_inputs,
        risk_and_boundary_flags=flags,
        executive_summary=original[:600],
    )
    return _post_validate_parsed(parsed, catalog)