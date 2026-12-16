from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from sqlmodel import Session, select

from app.core.tenant import set_tenant_context
from app.models.entities import Account, AccountingPeriod, FiscalYear, OrgTaxRegistration
from app.services.accounting import (
    create_account,
    create_fiscal_year_with_periods,
    seed_starter_coa,
)
from app.services.approvals import seed_default_approval_workflow
from app.services.tax import seed_default_indian_tax_rules

CATEGORIES = [
    ("Office Consumables", "5210", "4010", "4820", 1800),
    ("Industrial Safety Equipment", "5110", "4020", "3926", 1800),
    ("Electrical Accessories", "5120", "4030", "8536", 1800),
    ("Packaging Materials", "5130", "4040", "4819", 1800),
    ("IT Accessories", "5220", "4050", "8471", 1800),
    ("Warehouse Supplies", "5140", "4060", "7326", 1800),
    ("Logistics Services", "5310", "4070", "9965", 1800),
    ("Facility Maintenance", "5320", "4080", "9987", 1800),
    ("Professional Services", "5330", "4090", "9982", 1800),
]

SKU_ADJECTIVES = [
    "Heavy-Duty",
    "Industrial",
    "Standard",
    "Eco-Pack",
    "Reinforced",
    "Anti-Static",
    "Weatherproof",
    "High-Grip",
    "Commercial",
    "Precision",
]
SKU_ITEMS = [
    ("A4 Copier Paper Ream (500 Sheets)", "Ream", 260_00),
    ("Thermal Barcode Label Roll (1000 Labels)", "Roll", 420_00),
    ("Corrugated 5-Ply Master Carton (18x14x12)", "Box", 85_00),
    ("BOPP Packing Tape 48mm Clear (65m)", "Roll", 55_00),
    ("Stretch Wrap Film 500mm (23 Micron)", "Roll", 680_00),
    ("ISI Safety Helmet Ratchet Type", "Unit", 340_00),
    ("Nitrile Coated Cut-Resistant Gloves", "Pair", 145_00),
    ("High-Visibility Reflective Safety Vest", "Unit", 210_00),
    ("Steel-Toe Industrial Safety Shoes", "Pair", 1450_00),
    ("MCB 32A Double Pole Isolator", "Unit", 480_00),
    ("FR-LSH 2.5 sqmm Copper Cable (90m Coil)", "Coil", 2850_00),
    ("Industrial 6-Way Surge Protector Strip", "Unit", 920_00),
    ("LED High-Bay Warehouse Luminaire 100W", "Unit", 3400_00),
    ("USB-C Docking Hub Gigabit Ethernet", "Unit", 2450_00),
    ("Wireless Barcode Scanner 2D Handheld", "Unit", 3800_00),
    ("Heavy-Duty Pallet Strapping PP 12mm", "Roll", 1150_00),
    ("HDPE Euro Crate 600x400x220mm", "Unit", 740_00),
    ("Bubble Wrap Cushion Roll 1m x 50m", "Roll", 1250_00),
    ("Kraft Paper Honeycomb Void Fill Roll", "Roll", 1600_00),
    ("Hydraulic Hand Pallet Truck Service Kit", "Kit", 4200_00),
    ("Fire Extinguisher ABC 6kg Refill", "Unit", 1850_00),
    ("First Aid Industrial Wall Cabinet (50P)", "Kit", 1650_00),
    ("Floor Marking Vinyl Tape Yellow 50mm", "Roll", 310_00),
    ("Desiccant Silica Gel Pouches (100 Pack)", "Pack", 390_00),
    ("Thermal Receipt Printer Paper 80mm", "Box", 1400_00),
    ("Whiteboard Dry-Erase Marker Set (12)", "Box", 280_00),
    ("Arch Lever Box File Foolscap", "Unit", 165_00),
    ("SS304 Cable Ties 300mm (100 Pack)", "Pack", 540_00),
    ("Warehouse Bin Divider Label Holder", "Pack", 450_00),
    ("Inter-City Linehaul Freight (Per Trip)", "Trip", 18500_00),
    ("Last-Mile Van Delivery Slot", "Trip", 3200_00),
    ("Cold-Chain Insulated Liner Box", "Unit", 620_00),
    ("Forklift Preventive Maintenance Visit", "Visit", 6500_00),
    ("HVAC & Chiller Quarterly Servicing", "Visit", 8500_00),
    ("Statutory Audit & GST Advisory Retainer", "Month", 25000_00),
]


def load_uci_profile() -> dict:
    path = Path(__file__).with_name("uci_profile.json")
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {
        "monthly_row_counts": {
            "4": 30000,
            "5": 37000,
            "6": 37000,
            "7": 39500,
            "8": 35000,
            "9": 50000,
            "10": 60700,
            "11": 84700,
            "12": 68000,
        }
    }


def build_sku_catalog() -> list[dict]:
    skus: list[dict] = []
    idx = 1
    for cat_idx, (cat_name, exp_code, rev_code, hsn, gst_bps) in enumerate(CATEGORIES):
        for adj in SKU_ADJECTIVES:
            for item_name, uom, base_paise in SKU_ITEMS[cat_idx :: len(CATEGORIES)]:
                skus.append(
                    {
                        "sku": f"SKU-{idx:04d}",
                        "description": f"{adj} {item_name}",
                        "category": cat_name,
                        "uom": uom,
                        "base_price_paise": base_paise,
                        "expense_code": exp_code,
                        "revenue_code": rev_code,
                        "hsn_sac": hsn,
                        "gst_bps": gst_bps,
                    }
                )
                idx += 1
                if len(skus) >= 350:
                    return skus
    # Pad deterministically to 350 if needed
    while len(skus) < 350:
        base = skus[len(skus) % len(skus)]
        skus.append(
            {
                **base,
                "sku": f"SKU-{idx:04d}",
                "description": f"{base['description']} (Pack {idx})",
            }
        )
        idx += 1
    return skus


def ensure_reference_data(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str,
) -> dict[str, object]:
    """Seed >=100 GL accounts, FY 2026-27 periods, workflows, and tax fixtures."""
    set_tenant_context(session, org_id)
    seed_starter_coa(session, org_id, actor_user_id=actor_user_id)
    seed_default_indian_tax_rules(session, org_id, actor_user_id=actor_user_id)
    seed_default_approval_workflow(session, org_id, actor_user_id=actor_user_id)

    # Add 4 OrgTaxRegistrations (HYD, BLR, VJA, PNQ)
    regs = [
        ("36AABCA9999K1Z5", "36", "Telangana", "Hyderabad HQ"),
        ("29AABCA9999K1Z2", "29", "Karnataka", "Bengaluru Branch"),
        ("37AABCA9999K1Z4", "37", "Andhra Pradesh", "Vijayawada Branch"),
        ("27AABCA9999K1Z6", "27", "Maharashtra", "Pune Branch"),
    ]
    for idx, (gstin, st_code, st_name, loc) in enumerate(regs, start=1):
        if (
            session.exec(
                select(OrgTaxRegistration).where(
                    OrgTaxRegistration.org_id == org_id, OrgTaxRegistration.gstin == gstin
                )
            ).first()
            is None
        ):
            session.add(
                OrgTaxRegistration(
                    id=f"OTR-{org_id[-6:].upper()}-{idx:02d}",
                    org_id=org_id,
                    gstin=gstin,
                    state_code=st_code,
                    state_name=st_name,
                    location_name=loc,
                    is_primary=(idx == 1),
                    active=True,
                )
            )

    # Expand COA to >=105 accounts (sub-accounts across branches & expense/revenue categories)
    existing_codes = {
        a.code: a for a in session.exec(select(Account).where(Account.org_id == org_id)).all()
    }
    extra_accounts = [
        ("1101", "HDFC Bank — Hyderabad Operations (DEMO)", "asset", "debit"),
        ("1102", "ICICI Bank — Bengaluru Collections (DEMO)", "asset", "debit"),
        ("1103", "Axis Bank — Vendor Payouts (DEMO)", "asset", "debit"),
        ("1104", "SBI — Statutory & Tax Escrow (DEMO)", "asset", "debit"),
        ("1110", "Petty Cash — Hyderabad & Branches", "asset", "debit"),
        ("1350", "Inventory & Stock-in-Transit", "asset", "debit"),
        ("1400", "Prepaid Insurance & Warehouse Rent", "asset", "debit"),
        ("1450", "Security Deposits — Warehouses", "asset", "debit"),
        ("1500", "Warehouse Racking & Material Handling Equipment", "asset", "debit"),
        ("1510", "IT Hardware & Barcode Scanners", "asset", "debit"),
        ("1520", "Accumulated Depreciation", "asset", "credit"),
        ("2150", "Accrued Freight & Logistics Liabilities", "liability", "credit"),
        ("2210", "Output CGST Payable", "liability", "credit"),
        ("2220", "Output SGST Payable", "liability", "credit"),
        ("2230", "Output IGST Payable", "liability", "credit"),
        ("2310", "TDS Payable — Contractors & Freight", "liability", "credit"),
        ("2320", "TDS Payable — Professional Fees", "liability", "credit"),
        ("2400", "Customer Advances & Unapplied Cash", "liability", "credit"),
        ("2500", "Working Capital Term Loan", "liability", "credit"),
        ("3300", "Share Capital — Paid Up", "equity", "credit"),
        ("3310", "General Reserves & Surplus", "equity", "credit"),
        ("4010", "Sales — Office Consumables", "income", "credit"),
        ("4020", "Sales — Industrial Safety Equipment", "income", "credit"),
        ("4030", "Sales — Electrical Accessories", "income", "credit"),
        ("4040", "Sales — Packaging Materials", "income", "credit"),
        ("4050", "Sales — IT Accessories", "income", "credit"),
        ("4060", "Sales — Warehouse Supplies", "income", "credit"),
        ("4070", "Service Income — Logistics & Handling", "income", "credit"),
        ("4080", "Service Income — Facility Maintenance", "income", "credit"),
        ("4090", "Service Income — Advisory & AMC", "income", "credit"),
        ("4110", "Sales Returns & Credit Allowances", "income", "debit"),
        ("5110", "COGS — Safety Equipment", "expense", "debit"),
        ("5120", "COGS — Electrical Accessories", "expense", "debit"),
        ("5130", "COGS — Packaging Materials", "expense", "debit"),
        ("5140", "COGS — Warehouse Supplies", "expense", "debit"),
        ("5210", "Operating Expense — Office Consumables", "expense", "debit"),
        ("5220", "Operating Expense — IT & Software", "expense", "debit"),
        ("5230", "Rent — Warehouses & Offices", "expense", "debit"),
        ("5240", "Salaries & Employee Benefits", "expense", "debit"),
        ("5250", "Electricity & Utilities", "expense", "debit"),
        ("5260", "Internet & Telecom", "expense", "debit"),
        ("5270", "Insurance — Warehouse & Transit", "expense", "debit"),
        ("5280", "Repairs & Maintenance", "expense", "debit"),
        ("5310", "Freight & Linehaul Expense", "expense", "debit"),
        ("5320", "Warehouse Rent & Facility Maintenance", "expense", "debit"),
        ("5330", "Professional & Legal Retainers", "expense", "debit"),
        ("5400", "Bank Charges & Payment Gateway Fees", "expense", "debit"),
        ("5500", "Bad Debt Write-Offs", "expense", "debit"),
    ]
    # Add 45 branch/cost-center sub-accounts to exceed 100 GL accounts
    branches = [("HYD", "Hyderabad"), ("BLR", "Bengaluru"), ("VJA", "Vijayawada"), ("PNQ", "Pune")]
    for b_idx, (_b_code, b_name) in enumerate(branches, start=1):
        for s_idx in range(1, 13):
            code = f"5{b_idx}{s_idx:02d}"
            extra_accounts.append(
                (code, f"{b_name} Branch OpEx Sub-Account #{s_idx}", "expense", "debit")
            )

    for code, name, atype, nbal in extra_accounts:
        if code not in existing_codes:
            acct = create_account(
                session,
                org_id=org_id,
                actor_user_id=actor_user_id,
                code=code,
                name=name,
                account_type=atype,
                normal_balance=nbal,
                is_postable=True,
            )
            existing_codes[code] = acct

    # FY 2026-27 (2026-04-01 .. 2027-03-31)
    fy = session.exec(
        select(FiscalYear).where(FiscalYear.org_id == org_id, FiscalYear.name == "FY 2026-27")
    ).first()
    if fy is None:
        fy, _ = create_fiscal_year_with_periods(
            session,
            org_id=org_id,
            actor_user_id=actor_user_id,
            name="FY 2026-27",
            start_date=date(2026, 4, 1),
            end_date=date(2027, 3, 31),
        )

    periods = session.exec(
        select(AccountingPeriod)
        .where(AccountingPeriod.org_id == org_id, AccountingPeriod.fiscal_year_id == fy.id)
        .order_by(AccountingPeriod.period_number)
    ).all()
    session.commit()
    set_tenant_context(session, org_id)
    return {
        "accounts": existing_codes,
        "fiscal_year": fy,
        "periods": periods,
        "skus": build_sku_catalog(),
        "uci_profile": load_uci_profile(),
    }
