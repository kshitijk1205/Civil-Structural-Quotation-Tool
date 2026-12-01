import base64
import importlib
import os
from pathlib import Path
import pandas as pd
import streamlit as st

import parser as _parser_mod
importlib.reload(_parser_mod)
import calculator as _calc_mod
importlib.reload(_calc_mod)
import pdf_generator as _pdf_mod
importlib.reload(_pdf_mod)

from calculator import (
    CODE_MULTIPLIERS,
    QuoteLineItem,
    URGENCY_MULTIPLIERS,
    build_default_guardrails,
    build_initial_quote,
    build_payment_milestones_text,
    format_currency,
    get_base_unit_rate,
    load_rate_card_map,
    recalculate_quote,
)
from parser import parse_client_inquiry, parse_inquiry_fallback
from pdf_generator import generate_proposal_pdf


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _safe_float(val, default: float = 0.0) -> float:
    if val is None or pd.isna(val):
        return default
    return float(val)


def _safe_str(val, default: str = "") -> str:
    if val is None or pd.isna(val):
        return default
    return str(val)


def _get_logo_data_uri() -> str:
    """Uses local logo.png if present, otherwise renders AlphaBuild's geometric A SVG logo."""
    logo_path = Path("logo.png")
    if logo_path.exists():
        b64 = base64.b64encode(logo_path.read_bytes()).decode("ascii")
        return f"data:image/png;base64,{b64}"

    svg = """
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 115" width="46" height="44">
      <polygon points="60,6 10,92 27,92 60,34 93,92 110,92" fill="#F04E23"/>
      <polygon points="60,26 36,68 49,68 60,48 71,68 84,68" fill="#F04E23" opacity="0.92"/>
      <rect x="24" y="72" width="72" height="12" rx="1.5" fill="#0F233A"/>
      <text x="60" y="106" text-anchor="middle" font-family="Arial, Helvetica, sans-serif"
            font-weight="800" font-size="14" letter-spacing="1.2" fill="#0F233A">ALPHABUILD</text>
    </svg>
    """.strip()
    b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{b64}"


# ---------------------------------------------------------------------------
# Page Config & Webpage-Grade Brand Styling (alphabuildengineering.com)
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="AlphaBuild | Engineering Quotation Platform",
    page_icon="🏗️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

    html, body, [class*="css"] {
        font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    .stApp {
        background: linear-gradient(180deg, #F8FAFC 0%, #F1F5F9 100%);
    }
    /* Hide default Streamlit chrome for clean SaaS webpage feel */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header[data-testid="stHeader"] {background: transparent; height: 0.5rem;}
    .block-container {
        padding-top: 1.1rem;
        padding-bottom: 2.5rem;
        max-width: 1260px;
    }

    /* Top Webpage Navbar */
    .ab-navbar {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 12px 24px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        box-shadow: 0 4px 20px rgba(15, 35, 58, 0.05);
        margin-bottom: 18px;
    }
    .ab-brand-left {
        display: flex;
        align-items: center;
        gap: 14px;
    }
    .ab-brand-title {
        font-size: 18px;
        font-weight: 800;
        color: #0F233A;
        line-height: 1.2;
        margin: 0;
    }
    .ab-brand-sub {
        font-size: 12px;
        color: #64748B;
        font-weight: 500;
        margin: 2px 0 0 0;
    }
    .ab-nav-right {
        display: flex;
        align-items: center;
        gap: 10px;
        flex-wrap: wrap;
    }
    .ab-pill {
        background: #F1F5F9;
        color: #334155;
        border: 1px solid #E2E8F0;
        padding: 6px 12px;
        border-radius: 999px;
        font-size: 12px;
        font-weight: 600;
    }
    .ab-pill-orange {
        background: #FFF7ED;
        color: #EA580C;
        border: 1px solid #FED7AA;
        padding: 6px 14px;
        border-radius: 999px;
        font-size: 12px;
        font-weight: 700;
    }

    /* Cards & Containers */
    .ab-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 20px 22px;
        box-shadow: 0 2px 12px rgba(15, 35, 58, 0.04);
        margin-bottom: 16px;
    }
    .ab-section-title {
        font-size: 18px;
        font-weight: 700;
        color: #0F233A;
        margin-bottom: 4px;
    }
    .ab-section-sub {
        font-size: 13px;
        color: #64748B;
        margin-bottom: 14px;
    }
    .ab-warn-card {
        background: #FFFBEB;
        border: 1px solid #FDE68A;
        border-left: 4px solid #F04E23;
        border-radius: 10px;
        padding: 14px 18px;
        color: #7C2D12;
        font-size: 13px;
        line-height: 1.55;
        margin-bottom: 16px;
    }

    /* KPI Tiles */
    .ab-kpi {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 14px 18px;
        box-shadow: 0 2px 8px rgba(15, 35, 58, 0.03);
    }
    .ab-kpi-lbl {
        font-size: 11.5px;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.5px;
        color: #64748B;
        margin-bottom: 4px;
    }
    .ab-kpi-val {
        font-size: 20px;
        font-weight: 800;
        color: #0F233A;
    }
    .ab-kpi-total {
        background: linear-gradient(135deg, #F04E23 0%, #EA580C 100%);
        border: none;
        border-radius: 12px;
        padding: 14px 18px;
        color: #FFFFFF;
        box-shadow: 0 6px 18px rgba(240, 78, 35, 0.25);
    }
    .ab-kpi-total .ab-kpi-lbl {
        color: #FFEDD5;
    }
    .ab-kpi-total .ab-kpi-val {
        color: #FFFFFF;
        font-size: 22px;
    }

    /* Buttons (Website Pill Style) */
    div.stButton > button[kind="primary"],
    div.stDownloadButton > button[kind="primary"] {
        background: linear-gradient(135deg, #F04E23 0%, #EA580C 100%);
        border: none;
        color: #FFFFFF;
        border-radius: 999px;
        font-weight: 700;
        padding: 0.55rem 1.4rem;
        box-shadow: 0 4px 14px rgba(240, 78, 35, 0.28);
        transition: all 0.15s ease;
    }
    div.stButton > button[kind="primary"]:hover,
    div.stDownloadButton > button[kind="primary"]:hover {
        background: linear-gradient(135deg, #D83F17 0%, #C2410C 100%);
        transform: translateY(-1px);
    }
    div.stButton > button[kind="secondary"] {
        background: #FFFFFF;
        border: 1px solid #CBD5E1;
        color: #0F233A;
        border-radius: 999px;
        font-weight: 600;
    }
    div.stButton > button[kind="secondary"]:hover {
        border-color: #F04E23;
        color: #F04E23;
        background: #FFF7ED;
    }

    /* Live Proposal Preview Card */
    .ab-preview {
        background: #FFFFFF;
        border: 1px solid #CBD5E1;
        border-radius: 12px;
        overflow: hidden;
        box-shadow: 0 8px 28px rgba(15, 35, 58, 0.08);
    }
    .ab-preview-hdr {
        background: #EA580C;
        color: #FFFFFF;
        padding: 14px 18px;
        display: flex;
        justify-content: space-between;
        align-items: center;
    }
    .ab-preview-body {
        padding: 16px 18px;
        font-size: 12.5px;
        color: #1E293B;
        line-height: 1.5;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Session State Initialization
# ---------------------------------------------------------------------------
for key, default in [
    ("active_step", 1),
    ("parsed", None),
    ("summary", None),
    ("guardrails", None),
    ("client_meta", {}),
    ("region_label", "India"),
    ("sync_milestones", True),
]:
    if key not in st.session_state:
        st.session_state[key] = default


# ---------------------------------------------------------------------------
# Top Branded Webpage Navbar
# ---------------------------------------------------------------------------
logo_uri = _get_logo_data_uri()
active_quote_badge = (
    f'<span class="ab-pill-orange">{st.session_state["summary"].quote_id} • {format_currency(st.session_state["summary"].grand_total, st.session_state["summary"].currency)}</span>'
    if st.session_state["summary"] is not None
    else '<span class="ab-pill-orange">Ready for New Quote</span>'
)

st.markdown(
    f"""
    <div class="ab-navbar">
        <div class="ab-brand-left">
            <img src="{logo_uri}" alt="AlphaBuild Logo" style="height:44px;width:auto;" />
            <div>
                <div class="ab-brand-title">Engineering Quotation Portal</div>
                <div class="ab-brand-sub">Global Structural Design • BIM Modeling • Steel &amp; Rebar Detailing</div>
            </div>
        </div>
        <div class="ab-nav-right">
            <span class="ab-pill">24 Rate Card Services</span>
            <span class="ab-pill">18% GST (IN) / 0% Export</span>
            {active_quote_badge}
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Sidebar (Optional LLM Settings)
# ---------------------------------------------------------------------------
with st.sidebar:
    st.subheader("Parser & Rate Card Settings")
    api_key_input = st.text_input(
        "OpenAI API Key (optional)",
        value=os.getenv("OPENAI_API_KEY", ""),
        type="password",
        help="Leave blank to run 100% locally with the offline deterministic parser.",
    )
    model_choice = st.selectbox("LLM Model", ["gpt-4o-mini", "gpt-4o"], index=0)
    st.divider()
    st.caption("Company Details: Office 305, Platinum 9, Baner, Pune 411045 | alphabuildengineering.com")


# ---------------------------------------------------------------------------
# Interactive 3-Step Horizontal Stepper
# ---------------------------------------------------------------------------
has_quote = st.session_state["summary"] is not None
nav_cols = st.columns([1, 1, 1, 2])

if nav_cols[0].button(
    "1. Inquiry Intake",
    type="primary" if st.session_state["active_step"] == 1 else "secondary",
    use_container_width=True,
):
    st.session_state["active_step"] = 1
    st.rerun()

if nav_cols[1].button(
    "2. Fee & Scope Builder",
    type="primary" if st.session_state["active_step"] == 2 else "secondary",
    disabled=not has_quote,
    use_container_width=True,
):
    st.session_state["active_step"] = 2
    st.rerun()

if nav_cols[2].button(
    "3. Guardrails & PDF Export",
    type="primary" if st.session_state["active_step"] == 3 else "secondary",
    disabled=not has_quote,
    use_container_width=True,
):
    st.session_state["active_step"] = 3
    st.rerun()

st.markdown("<div style='height: 10px;'></div>", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Sample Inquiries
# ---------------------------------------------------------------------------
SAMPLES = {
    "Dubai JAFZA BIM (USD)": (
        "Dear AlphaBuild Team, We are bidding on a 6,500 sq. m. warehouse and office complex in JAFZA, Dubai. "
        "Structural design is already completed per Eurocode. We require Revit structural modeling at LOD 350, "
        "Navisworks clash detection with MEP models, and coordinated GA drawings within 4 weeks. "
        "Please submit your commercial proposal in USD"
    ),
    "Pune Commercial RCC + BBS (INR)": (
        "Dear Ajinkya,\n"
        "We are Rajesh Kulkarni from Sahyadri Infra Developers. We are developing a 1,25,000 sq. ft. G+8 commercial building "
        "in Baner, Pune under IS 456 and IS 1893 codes.\n"
        "Our required scope includes:\n"
        "1. Complete RCC structural design & analysis from concept to IFC\n"
        "2. Revit BIM modeling at LOD 300\n"
        "3. Rebar detailing and Bar Bending Schedules (BBS) for 850 MT\n"
        "4. Equipment / machine foundation design for rooftop chillers and DG sets\n"
        "We have a tight fast-track schedule and need the proposal urgently in INR."
    ),
    "USA Steel Detailing 250 MT (USD)": (
        "Hello AlphaBuild Team,\n"
        "This is Mark Vance from Apex Steel Fabricators in Texas, USA. We have an approved IFC structural steel package "
        "for a logistics warehouse and need Tekla steel shop drawings & detailing for approx 250 MT "
        "plus connection design calculations under AISC/ACI codes. Please share unit rates and milestones."
    ),
}


# ===========================================================================
# STEP 1: CLIENT INQUIRY INTAKE
# ===========================================================================
if st.session_state["active_step"] == 1:
    left_col, right_col = st.columns([1.65, 1.0], gap="large")

    with left_col:
        st.markdown(
            """
            <div class="ab-card">
                <div class="ab-section-title">Client Brief &amp; RFP Intake</div>
                <div class="ab-section-sub">Paste a client email, RFP excerpt, or WhatsApp message—or load a sample preset below.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        s_cols = st.columns(len(SAMPLES))
        for idx, (label, text) in enumerate(SAMPLES.items()):
            if s_cols[idx].button(label, use_container_width=True):
                st.session_state["raw_inquiry_box"] = text
                st.rerun()

        raw_inquiry = st.text_area(
            "Client Inquiry Text",
            key="raw_inquiry_box",
            height=220,
            label_visibility="collapsed",
            placeholder="Paste project location, design code (IS / ACI / Eurocode), built-up area or steel MT, LOD level, and delivery timeline...",
        )

    with right_col:
        st.markdown(
            """
            <div class="ab-card">
                <div class="ab-section-title">Commercial Parameters</div>
                <div class="ab-section-sub">Leave on Auto-Detect or override region, currency &amp; engagement model.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        region_choice = st.selectbox(
            "Client Region",
            ["Auto-Detect", "India", "Middle East", "USA / North America", "UK / Europe", "Australia / Other"],
        )
        currency_choice = st.selectbox(
            "Billing Currency",
            ["Auto-Detect", "INR", "USD", "AED", "EUR", "GBP"],
        )
        engagement_override = st.selectbox(
            "Engagement Model",
            [
                "Auto-Detect",
                "Fixed-Scope Package",
                "Time-Based / Hourly",
                "Retainer",
                "Dedicated Offshore Resource / FTE",
            ],
        )
        global_disc_init = st.number_input("Commercial Discount (%)", min_value=0.0, max_value=50.0, value=0.0, step=1.0)

        st.info("**Zero-Hallucination Guarantee:** All unit rates, code/fast-track multipliers, GST (18% IN) & 0% Export Tax are computed deterministically from `rate_card.csv`.")

        if st.button("Analyze Inquiry & Build Quote →", type="primary", use_container_width=True):
            if not raw_inquiry or not raw_inquiry.strip():
                st.error("Please paste a client inquiry or select one of the sample presets.")
            else:
                with st.spinner("Mapping consulting verticals & calculating fees..."):
                    if api_key_input.strip():
                        parsed = parse_client_inquiry(
                            raw_inquiry=raw_inquiry,
                            rate_card_path="rate_card.csv",
                            model=model_choice,
                            api_key=api_key_input.strip(),
                        )
                    else:
                        parsed = parse_inquiry_fallback(raw_inquiry=raw_inquiry, rate_card_path="rate_card.csv")

                if region_choice == "Auto-Detect":
                    resolved_region = parsed.inferred_region
                    if resolved_region == "India":
                        region_label = "India"
                    elif (
                        "dubai" in parsed.project_location.lower()
                        or "middle east" in parsed.project_location.lower()
                        or parsed.inferred_currency == "AED"
                    ):
                        region_label = "Middle East"
                    else:
                        region_label = parsed.project_location if parsed.project_location != "Unspecified" else "International"
                elif region_choice == "India":
                    resolved_region = "India"
                    region_label = "India"
                else:
                    resolved_region = "International"
                    region_label = region_choice

                if currency_choice == "Auto-Detect":
                    resolved_currency = "INR" if resolved_region == "India" else parsed.inferred_currency
                    if resolved_region == "International" and resolved_currency == "INR":
                        resolved_currency = "USD"
                else:
                    resolved_currency = currency_choice
                    if resolved_currency == "INR":
                        resolved_region = "India"

                resolved_engagement = (
                    parsed.engagement_type if engagement_override == "Auto-Detect" else engagement_override
                )

                summary = build_initial_quote(
                    parsed=parsed,
                    region=resolved_region,
                    currency=resolved_currency,
                    engagement_type=resolved_engagement,
                    rate_card_path="rate_card.csv",
                    global_discount_pct=global_disc_init,
                )
                guardrails = build_default_guardrails(parsed, summary, rate_card_path="rate_card.csv")

                st.session_state["parsed"] = parsed
                st.session_state["summary"] = summary
                st.session_state["guardrails"] = guardrails
                st.session_state["region_label"] = region_label
                st.session_state["client_meta"] = {
                    "client_name": parsed.client_name,
                    "client_company": parsed.client_company,
                    "project_name": parsed.project_name,
                    "project_location": parsed.project_location,
                    "executive_summary": parsed.executive_summary or raw_inquiry.strip()[:600],
                }
                st.session_state["active_step"] = 2
                st.rerun()


# ===========================================================================
# STEP 2: FEE & SCOPE BUILDER (Human-in-the-Loop Editor)
# ===========================================================================
elif st.session_state["active_step"] == 2 and has_quote:
    summary = st.session_state["summary"]
    parsed = st.session_state["parsed"]
    guardrails = st.session_state["guardrails"]
    meta = st.session_state["client_meta"]

    # Top KPI Strip
    k1, k2, k3, k4 = st.columns(4)
    k1.markdown(
        f'<div class="ab-kpi"><div class="ab-kpi-lbl">Subtotal</div><div class="ab-kpi-val">{format_currency(summary.subtotal, summary.currency)}</div></div>',
        unsafe_allow_html=True,
    )
    k2.markdown(
        f'<div class="ab-kpi"><div class="ab-kpi-lbl">Discount ({summary.global_discount_pct:.1f}%)</div><div class="ab-kpi-val">- {format_currency(summary.discount_amount, summary.currency)}</div></div>',
        unsafe_allow_html=True,
    )
    k3.markdown(
        f'<div class="ab-kpi"><div class="ab-kpi-lbl">{summary.tax_label}</div><div class="ab-kpi-val">{format_currency(summary.tax_amount, summary.currency)}</div></div>',
        unsafe_allow_html=True,
    )
    k4.markdown(
        f'<div class="ab-kpi-total"><div class="ab-kpi-lbl">Grand Total ({summary.currency})</div><div class="ab-kpi-val">{format_currency(summary.grand_total, summary.currency)}</div></div>',
        unsafe_allow_html=True,
    )

    st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)

    # Missing Inputs & Risk Guardrail Alerts
    if parsed.missing_inputs or parsed.risk_and_boundary_flags:
        alerts_html = ""
        if parsed.missing_inputs:
            alerts_html += "<b>[!] MISSING KICKOFF INPUTS DETECTED:</b> " + " &nbsp;|&nbsp; ".join(parsed.missing_inputs)
        if parsed.risk_and_boundary_flags:
            if alerts_html:
                alerts_html += "<br/>"
            alerts_html += "<b>SCOPE / BOUNDARY FLAGS:</b> " + " &nbsp;|&nbsp; ".join(parsed.risk_and_boundary_flags)
        st.markdown(f'<div class="ab-warn-card">{alerts_html}</div>', unsafe_allow_html=True)

    # Client & Project Details Card
    with st.expander("Client, Project & Commercial Settings", expanded=True):
        m1, m2, m3, m4 = st.columns(4)
        meta["client_name"] = m1.text_input("Client Name", value=meta["client_name"])
        meta["client_company"] = m2.text_input("Organization", value=meta["client_company"])
        meta["project_name"] = m3.text_input("Project Name", value=meta["project_name"])
        meta["project_location"] = m4.text_input("Location", value=meta["project_location"])

        m5, m6, m7, m8 = st.columns(4)
        design_codes = list(CODE_MULTIPLIERS.keys())
        code_idx = design_codes.index(summary.design_code) if summary.design_code in design_codes else 0
        summary.design_code = m5.selectbox("Design Code", design_codes, index=code_idx)

        urgencies = list(URGENCY_MULTIPLIERS.keys())
        urg_idx = urgencies.index(summary.urgency) if summary.urgency in urgencies else 0
        summary.urgency = m6.selectbox("Schedule / Urgency", urgencies, index=urg_idx)

        summary.global_discount_pct = m7.number_input(
            "Global Discount (%)", min_value=0.0, max_value=50.0, value=float(summary.global_discount_pct), step=0.5
        )
        st.session_state["region_label"] = m8.text_input("Region Label (PDF)", value=st.session_state["region_label"])

    # Editable Fee Breakdown Table
    st.markdown(
        f"""
        <div class="ab-card" style="padding:14px 18px; margin-bottom:10px;">
            <div class="ab-section-title">Commercial Fee Breakdown ({summary.currency})</div>
            <div class="ab-section-sub" style="margin-bottom:0;">Adjust Qty, Rate, Multiplier, or Discount %. Add/remove rows directly below.</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    rate_map = load_rate_card_map("rate_card.csv")
    add_c1, add_c2 = st.columns([3.5, 1])
    service_options = {f"{v['service_id']} — {v['service_name']} ({v['billing_unit']})": k for k, v in rate_map.items()}
    selected_add_label = add_c1.selectbox("Quick-Add Service from Rate Card:", list(service_options.keys()), label_visibility="collapsed")
    if add_c2.button("+ Add Service", type="secondary", use_container_width=True):
        sid = service_options[selected_add_label]
        row = rate_map[sid]
        base_r = get_base_unit_rate(row, summary.region, summary.currency)
        summary.line_items.append(
            QuoteLineItem(
                service_id=sid,
                vertical=row["vertical"],
                service_name=row["service_name"],
                billing_unit=row["billing_unit"],
                lod_level=row.get("default_lod", "N/A"),
                quantity=1.0 if row["billing_unit"] == "Lump Sum (LS)" else 1000.0,
                base_unit_rate=base_r,
                multiplier=1.0,
            )
        )
        summary = recalculate_quote(summary)
        st.rerun()

    rate_col = f"Rate ({summary.currency})"
    df_cols = ["service_id", "Service", "LOD", "Qty", "Unit", rate_col, "Mult.", "Disc (%)", "Notes"]
    df_rows = [
        {
            "service_id": item.service_id,
            "Service": item.service_name,
            "LOD": item.lod_level,
            "Qty": float(item.quantity),
            "Unit": item.billing_unit,
            rate_col: float(item.base_unit_rate),
            "Mult.": float(item.multiplier),
            "Disc (%)": float(item.line_discount_pct),
            "Notes": item.scope_notes,
        }
        for item in summary.line_items
    ]

    df_input = pd.DataFrame(df_rows, columns=df_cols)
    edited_df = st.data_editor(
        df_input,
        use_container_width=True,
        num_rows="dynamic",
        hide_index=True,
        column_config={
            "service_id": st.column_config.TextColumn("ID", disabled=True, width="small"),
            "Service": st.column_config.TextColumn("Service", width="large"),
            "LOD": st.column_config.SelectboxColumn(
                "LOD", options=["N/A", "LOD 200", "LOD 300", "LOD 350", "LOD 400", "LOD 500"], width="small"
            ),
            "Qty": st.column_config.NumberColumn("Qty", min_value=0.0, step=100.0, format="%.2f"),
            "Unit": st.column_config.TextColumn("Unit", width="medium"),
            rate_col: st.column_config.NumberColumn(rate_col, min_value=0.0, step=1.0, format="%.2f"),
            "Mult.": st.column_config.NumberColumn("Mult.", min_value=0.1, max_value=5.0, step=0.05, format="%.3f"),
            "Disc (%)": st.column_config.NumberColumn("Disc (%)", min_value=0.0, max_value=100.0, step=1.0, format="%.1f"),
            "Notes": st.column_config.TextColumn("Scope Notes", width="medium"),
        },
        key="fee_editor",
    )

    updated_items = []
    for _, row in edited_df.iterrows():
        sid = _safe_str(row.get("service_id"), "CUSTOM")
        orig_row = rate_map.get(sid, {})
        updated_items.append(
            QuoteLineItem(
                service_id=sid,
                vertical=orig_row.get("vertical", "Engineering Services"),
                service_name=_safe_str(row.get("Service"), orig_row.get("service_name", "Custom Engineering Service")),
                billing_unit=_safe_str(row.get("Unit"), orig_row.get("billing_unit", "Lump Sum (LS)")),
                lod_level=_safe_str(row.get("LOD"), "N/A"),
                quantity=_safe_float(row.get("Qty"), 0.0),
                base_unit_rate=_safe_float(row.get(rate_col), 0.0),
                multiplier=_safe_float(row.get("Mult."), 1.0),
                line_discount_pct=_safe_float(row.get("Disc (%)"), 0.0),
                scope_notes=_safe_str(row.get("Notes"), ""),
            )
        )

    summary.line_items = updated_items
    summary = recalculate_quote(summary)
    st.session_state["summary"] = summary

    b1, b2, b3 = st.columns([1, 2, 1.3])
    if b1.button("← Back to Intake", type="secondary", use_container_width=True):
        st.session_state["active_step"] = 1
        st.rerun()
    if b3.button("Continue to Guardrails & Export →", type="primary", use_container_width=True):
        st.session_state["active_step"] = 3
        st.rerun()


# ===========================================================================
# STEP 3: GUARDRAILS, LIVE PREVIEW & PDF EXPORT
# ===========================================================================
elif st.session_state["active_step"] == 3 and has_quote:
    summary = st.session_state["summary"]
    guardrails = st.session_state["guardrails"]
    meta = st.session_state["client_meta"]

    auto_sync = st.checkbox(
        "Auto-sync Payment Milestone amounts with Grand Total",
        value=st.session_state["sync_milestones"],
    )
    st.session_state["sync_milestones"] = auto_sync
    if auto_sync:
        guardrails.payment_milestones_text = build_payment_milestones_text(
            summary.engagement_type, summary.grand_total, summary.currency
        )

    edit_col, prev_col = st.columns([1.15, 1.0], gap="large")

    with edit_col:
        st.markdown(
            """
            <div class="ab-card" style="padding:14px 18px; margin-bottom:10px;">
                <div class="ab-section-title">Scope Boundaries &amp; Terms</div>
                <div class="ab-section-sub" style="margin-bottom:0;">Fine-tune deliverables, exclusions, missing inputs &amp; payment milestones before exporting.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        meta["executive_summary"] = st.text_area("Project Brief / Executive Summary", value=meta["executive_summary"], height=85)
        guardrails.assumptions_and_inputs_text = st.text_area("Missing Inputs (Required Before Kickoff)", value=guardrails.assumptions_and_inputs_text, height=100)
        guardrails.deliverables_text = st.text_area("Included Deliverables & Formats", value=guardrails.deliverables_text, height=85)
        guardrails.exclusions_text = st.text_area("Explicit Exclusions", value=guardrails.exclusions_text, height=80)
        guardrails.revision_policy_text = st.text_area("Revision Control Policy", value=guardrails.revision_policy_text, height=70)
        guardrails.payment_milestones_text = st.text_area("Payment Milestones", value=guardrails.payment_milestones_text, height=95)
        guardrails.nda_ip_clause = st.text_area("Confidentiality & IP Clause", value=guardrails.nda_ip_clause, height=70)

    with prev_col:
        # Live Branded Proposal Card Preview
        items_preview_html = "".join(
            f"<tr><td style='padding:6px 4px;border-bottom:1px solid #E2E8F0;'>{i.service_name}</td>"
            f"<td style='padding:6px 4px;border-bottom:1px solid #E2E8F0;text-align:right;'>{i.quantity:,.0f}</td>"
            f"<td style='padding:6px 4px;border-bottom:1px solid #E2E8F0;text-align:right;font-weight:600;'>{format_currency(i.line_total, summary.currency)}</td></tr>"
            for i in summary.line_items
        )
        milestones_html = guardrails.payment_milestones_text.replace("\n", "<br/>")

        st.markdown(
            f"""
            <div class="ab-preview">
                <div class="ab-preview-hdr">
                    <div>
                        <div style="font-weight:800;font-size:15px;">ALPHABUILD CONSULTANTS</div>
                        <div style="font-size:11px;color:#FFEDD5;">Structural Engineering | BIM Modeling | Detailing</div>
                    </div>
                    <div style="text-align:right;font-size:11px;">
                        <b>{summary.quote_id}</b><br/>Valid Until: {summary.valid_until}
                    </div>
                </div>
                <div class="ab-preview-body">
                    <div style="background:#F8FAFC;border:1px solid #E2E8F0;border-radius:8px;padding:10px 12px;margin-bottom:12px;">
                        <div style="font-size:10px;font-weight:700;color:#64748B;text-transform:uppercase;">Prepared For</div>
                        <div style="font-size:14px;font-weight:700;color:#0F233A;">{meta['client_name']}</div>
                        <div style="font-size:12px;color:#475569;">{meta['client_company']} — {meta['project_location']}</div>
                        <div style="font-size:11.5px;color:#334155;margin-top:4px;"><b>Project:</b> {meta['project_name']} | <b>Code:</b> {summary.design_code}</div>
                    </div>
                    <table style="width:100%;border-collapse:collapse;font-size:12px;margin-bottom:10px;">
                        <thead>
                            <tr style="background:#EA580C;color:#FFFFFF;">
                                <th style="padding:6px;text-align:left;">Service</th>
                                <th style="padding:6px;text-align:right;">Qty</th>
                                <th style="padding:6px;text-align:right;">Amount</th>
                            </tr>
                        </thead>
                        <tbody>{items_preview_html}</tbody>
                    </table>
                    <div style="text-align:right;font-size:12.5px;margin-bottom:12px;">
                        <div>Subtotal: <b>{format_currency(summary.subtotal, summary.currency)}</b></div>
                        <div>{summary.tax_label}: <b>{format_currency(summary.tax_amount, summary.currency)}</b></div>
                        <div style="margin-top:4px;background:#EA580C;color:#FFFFFF;display:inline-block;padding:6px 12px;border-radius:6px;font-weight:800;font-size:14px;">
                            TOTAL: {format_currency(summary.grand_total, summary.currency)}
                        </div>
                    </div>
                    <div style="font-size:11.5px;color:#334155;border-top:1px solid #E2E8F0;padding-top:8px;">
                        <b>Payment Milestones:</b><br/>{milestones_html}
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("<div style='height: 14px;'></div>", unsafe_allow_html=True)

        pdf_bytes = generate_proposal_pdf(
            summary=summary,
            guardrails=guardrails,
            client_name=meta["client_name"],
            client_company=meta["client_company"],
            project_name=meta["project_name"],
            project_location=meta["project_location"],
            executive_summary=meta["executive_summary"],
            region_label=st.session_state["region_label"],
        )

        st.download_button(
            label=f"Download Branded Proposal PDF ({summary.quote_id}.pdf)",
            data=pdf_bytes,
            file_name=f"{summary.quote_id}_{meta['client_company'].replace(' ', '_')}.pdf",
            mime="application/pdf",
            type="primary",
            use_container_width=True,
        )

        if st.button("← Back to Fee Editor", type="secondary", use_container_width=True):
            st.session_state["active_step"] = 2
            st.rerun()