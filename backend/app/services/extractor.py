import csv
import io
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

import pdfplumber
import pytesseract
from pdf2image import convert_from_bytes
from PIL import Image

INVOICE_NO_RE = re.compile(
    r"(?:Invoice\s*(?:No\.?|Number|#)\s*[:\-]?\s*)([A-Z0-9\-/]{3,32})",
    re.IGNORECASE,
)
PO_NO_RE = re.compile(
    r"(?:PO\s*(?:No\.?|Number|#)?\s*[:\-]?\s*)(PO-[A-Z0-9\-]{2,24}|[A-Z0-9\-]{4,24})",
    re.IGNORECASE,
)
DATE_RE = re.compile(
    r"(?:Invoice\s*Date|Date)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})",
    re.IGNORECASE,
)
DUE_DATE_RE = re.compile(
    r"(?:Due\s*Date)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})",
    re.IGNORECASE,
)
GSTIN_RE = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
TOTAL_RE = re.compile(
    r"(?:Grand\s*Total|Total\s*Amount|Total)\s*[:\-]?\s*(?:INR|Rs\.?|₹)?\s*([\d,]+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
TAX_RE = re.compile(
    r"(?:Tax|GST|IGST|CGST\s*\+\s*SGST)\s*[:\-]?\s*(?:INR|Rs\.?|₹)?\s*([\d,]+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)


def _to_paise(amount_str: str | None) -> int | None:
    if not amount_str:
        return None
    cleaned = amount_str.replace(",", "").strip()
    try:
        dec = Decimal(cleaned)
        if dec < 0:
            return None
        return int((dec * 100).quantize(Decimal("1")))
    except (InvalidOperation, ValueError):
        return None


@dataclass(frozen=True)
class ExtractionOutput:
    method: str  # pdfplumber | tesseract_ocr | csv | none
    confidence: float | None
    extracted: dict
    findings: list[dict]


def _ocr_image(image: Image.Image) -> tuple[str, float | None]:
    data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
    words: list[str] = []
    confs: list[float] = []
    for txt, conf in zip(data.get("text", []), data.get("conf", []), strict=False):
        t = (txt or "").strip()
        if t:
            words.append(t)
        try:
            c = float(conf)
            if c >= 0:
                confs.append(c / 100.0)
        except (TypeError, ValueError):
            pass
    text = pytesseract.image_to_string(image) or " ".join(words)
    mean_conf = round(sum(confs) / len(confs), 3) if confs else None
    return text, mean_conf


def _parse_text_fields(text: str, tables: list[list[list[str | None]]] | None = None) -> dict:
    inv_match = INVOICE_NO_RE.search(text)
    po_match = PO_NO_RE.search(text)
    date_match = DATE_RE.search(text)
    due_match = DUE_DATE_RE.search(text)
    gstin_match = GSTIN_RE.search(text)
    total_match = TOTAL_RE.search(text)
    tax_match = TAX_RE.search(text)

    total_paise = _to_paise(total_match.group(1)) if total_match else None
    tax_paise = _to_paise(tax_match.group(1)) if tax_match else 0
    subtotal_paise = (
        max(0, total_paise - (tax_paise or 0)) if total_paise is not None else None
    )

    items: list[dict] = []
    if tables:
        for tbl in tables:
            for row in tbl[1:]:
                cells = [str(c or "").strip() for c in row]
                if len(cells) >= 4 and cells[0]:
                    qty_val = int(re.sub(r"[^\d]", "", cells[2]) or "0")
                    price_paise = _to_paise(re.sub(r"[^\d.]", "", cells[3])) or 0
                    if qty_val > 0 and price_paise > 0:
                        items.append(
                            {
                                "line_ref": cells[0][:24],
                                "description": cells[1][:120] or "Line item",
                                "qty": qty_val,
                                "unit_price_paise": price_paise,
                                "extra_charge_paise": 0,
                                "tax_paise": 0,
                            }
                        )

    return {
        "invoice_number": inv_match.group(1).strip() if inv_match else None,
        "po_number": po_match.group(1).strip() if po_match else None,
        "invoice_date": date_match.group(1).strip() if date_match else None,
        "due_date": due_match.group(1).strip() if due_match else None,
        "gstin": gstin_match.group(0).strip() if gstin_match else None,
        "currency": "INR",
        "subtotal_paise": subtotal_paise,
        "tax_paise": tax_paise,
        "total_paise": total_paise,
        "items": items,
        "raw_text_preview": text[:1500],
    }


def _validate_extracted(extracted: dict) -> list[dict]:
    findings: list[dict] = []
    if not extracted.get("invoice_number"):
        findings.append(
            {
                "field": "invoice_number",
                "severity": "high",
                "message": "Invoice number could not be extracted; human entry required.",
            }
        )
    if not extracted.get("invoice_date"):
        findings.append(
            {
                "field": "invoice_date",
                "severity": "medium",
                "message": "Invoice date missing; verify against document.",
            }
        )
    total = extracted.get("total_paise")
    if total is None or total <= 0:
        findings.append(
            {
                "field": "total_paise",
                "severity": "high",
                "message": "Invoice total amount could not be reliably extracted.",
            }
        )
    if not extracted.get("items"):
        findings.append(
            {
                "field": "items",
                "severity": "medium",
                "message": "No structured line items extracted; review or add line items manually.",
            }
        )
    return findings


def extract_document_fields(data: bytes, content_type: str, filename: str) -> ExtractionOutput:
    """Extract structured invoice fields without fabricating missing values."""
    if content_type == "text/csv":
        text = data.decode("utf-8", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        rows = list(reader)
        if not rows:
            return ExtractionOutput(
                method="csv",
                confidence=None,
                extracted={"items": [], "raw_text_preview": text[:500]},
                findings=[
                    {"field": "csv", "severity": "high", "message": "CSV file has no data rows."}
                ],
            )
        first = rows[0]
        items: list[dict] = []
        subtotal = 0
        tax_total = 0
        for idx, r in enumerate(rows, start=1):
            qty = int(r.get("qty") or 0)
            unit_p = int(r.get("unit_price_paise") or 0)
            tax_p = int(r.get("tax_paise") or 0)
            extra_p = int(r.get("extra_charge_paise") or 0)
            if qty > 0 and unit_p > 0:
                items.append(
                    {
                        "line_ref": (r.get("line_ref") or f"{idx * 10}").strip(),
                        "description": (r.get("description") or "Imported item").strip(),
                        "qty": qty,
                        "unit_price_paise": unit_p,
                        "extra_charge_paise": extra_p,
                        "tax_paise": tax_p,
                    }
                )
                subtotal += qty * unit_p + extra_p
                tax_total += tax_p
        extracted = {
            "invoice_number": (first.get("invoice_number") or "").strip() or None,
            "po_number": (first.get("po_number") or "").strip() or None,
            "invoice_date": (first.get("invoice_date") or "").strip() or None,
            "due_date": (first.get("due_date") or "").strip() or None,
            "vendor_code": (first.get("vendor_code") or "").strip() or None,
            "currency": (first.get("currency") or "INR").strip(),
            "subtotal_paise": subtotal if subtotal > 0 else None,
            "tax_paise": tax_total,
            "total_paise": (subtotal + tax_total) if subtotal > 0 else None,
            "items": items,
            "raw_text_preview": text[:1000],
        }
        return ExtractionOutput(
            method="csv",
            confidence=None,
            extracted=extracted,
            findings=_validate_extracted(extracted),
        )

    if content_type == "application/pdf":
        text_parts: list[str] = []
        tables: list[list[list[str | None]]] = []
        page_count = 0
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            page_count = len(pdf.pages)
            for page in pdf.pages:
                txt = (page.extract_text() or "").strip()
                if txt:
                    text_parts.append(txt)
                for tbl in page.extract_tables() or []:
                    tables.append(tbl)
        combined = "\n".join(text_parts).strip()
        if len(combined) >= 20:
            extracted = _parse_text_fields(combined, tables=tables)
            extracted["page_count"] = page_count
            return ExtractionOutput(
                method="pdfplumber",
                confidence=None,
                extracted=extracted,
                findings=_validate_extracted(extracted),
            )

        # Scanned PDF fallback via pdf2image + Tesseract OCR
        images = convert_from_bytes(data, dpi=200)
        ocr_texts: list[str] = []
        confs: list[float] = []
        for img in images:
            t, c = _ocr_image(img)
            if t:
                ocr_texts.append(t)
            if c is not None:
                confs.append(c)
        ocr_combined = "\n".join(ocr_texts).strip()
        extracted = _parse_text_fields(ocr_combined)
        extracted["page_count"] = len(images) or page_count
        mean_conf = round(sum(confs) / len(confs), 3) if confs else None
        return ExtractionOutput(
            method="tesseract_ocr",
            confidence=mean_conf,
            extracted=extracted,
            findings=_validate_extracted(extracted),
        )

    if content_type in {"image/png", "image/jpeg"}:
        img = Image.open(io.BytesIO(data))
        text, conf = _ocr_image(img)
        extracted = _parse_text_fields(text)
        extracted["page_count"] = 1
        return ExtractionOutput(
            method="tesseract_ocr",
            confidence=conf,
            extracted=extracted,
            findings=_validate_extracted(extracted),
        )

    return ExtractionOutput(
        method="none",
        confidence=None,
        extracted={"filename": filename, "items": []},
        findings=[
            {"field": "file", "severity": "high", "message": "Unsupported document format."}
        ],
    )
