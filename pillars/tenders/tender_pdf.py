"""Tender Reader: pull eligibility fields out of a GeM / CPPP bid PDF.

Deterministic regex + heuristics only (no AI), so every value can be traced
to a page and a short quote. A field that is not found is ``None``; nothing is
guessed. Each found field is a :class:`FieldHit` with ``value``, ``raw`` text,
``page`` (1-based), ``snippet`` (≤ 120 chars) and ``confidence``:

* 0.95-0.98 label and value on the same line (or a unique pattern such as a
  GeM bid number);
* 0.85 value on a following line;
* 0.6-0.8 inferred from a mention (e.g. "OEM Authorization Certificate" in the
  documents list).

Text extraction uses ``pypdf`` when installed (``pip install pypdf``). Without
it, :func:`extract_pdf_text` returns ``status="pdf_text_unavailable"``.
Scanned PDFs (no text layer) return ``status="no_text"`` (OCR needed).

Assumptions to verify on real bids (Sprint 10 done check: ≥ 90% field accuracy
on 25 checked bids): GeM labels are English with Hindi next to them, e.g.
"Bid End Date/Time 21-01-2026 15:00:00", "Minimum Average Annual Turnover of
the bidder (For 3 Years) 50 Lakh (s)", "Years of Past Experience Required for
same/similar service 3 Year (s)", "Past Performance 30 %", "EMD Amount 50000",
"MSE Exemption for Years of Experience and Turnover Yes". CPPP labels:
"Bid Submission End Date", "Tender Value in ₹", "EMD Amount in ₹",
"Organisation Chain". Dates are local Indian time (IST) as printed; values are
returned without a timezone. Amounts are converted to rupees (lakh = 1e5,
crore = 1e7).

:func:`match_against_vault` compares the fields with our company facts and
returns pass / fail / unknown per rule (unknown whenever either side is
missing).
"""

from __future__ import annotations

import io
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

SNIPPET_MAX = 120

RuleStatus = Literal["pass", "fail", "unknown"]


class FieldHit(BaseModel):
    value: Any
    raw: str = ""
    page: int | None = None
    snippet: str = ""
    confidence: float = 0.0


class PdfTextResult(BaseModel):
    status: Literal["ok", "pdf_text_unavailable", "no_text", "error"]
    pages: list[str] = Field(default_factory=list)
    detail: str = ""


FIELD_NAMES = (
    "bid_number",
    "bid_end_datetime",
    "bid_opening_datetime",
    "pre_bid_datetime",
    "emd_amount_inr",
    "emd_required",
    "estimated_value_inr",
    "min_avg_turnover_inr",
    "past_experience_years",
    "past_performance_pct",
    "mse_exemption",
    "startup_exemption",
    "oem_authorization_required",
    "item_category",
    "ministry",
    "department",
    "organisation",
    "documents_required",
)


class TenderFields(BaseModel):
    bid_number: FieldHit | None = None
    bid_end_datetime: FieldHit | None = None
    bid_opening_datetime: FieldHit | None = None
    pre_bid_datetime: FieldHit | None = None
    emd_amount_inr: FieldHit | None = None
    emd_required: FieldHit | None = None
    estimated_value_inr: FieldHit | None = None
    min_avg_turnover_inr: FieldHit | None = None
    past_experience_years: FieldHit | None = None
    past_performance_pct: FieldHit | None = None
    mse_exemption: FieldHit | None = None
    startup_exemption: FieldHit | None = None
    oem_authorization_required: FieldHit | None = None
    item_category: FieldHit | None = None
    ministry: FieldHit | None = None
    department: FieldHit | None = None
    organisation: FieldHit | None = None
    documents_required: FieldHit | None = None

    source_status: str = "ok"
    pages_scanned: int = 0
    warnings: list[str] = Field(default_factory=list)

    def value(self, name: str) -> Any:
        hit = getattr(self, name)
        return hit.value if hit is not None else None

    def found_fields(self) -> list[str]:
        return [name for name in FIELD_NAMES if getattr(self, name) is not None]

    def missing_fields(self) -> list[str]:
        return [name for name in FIELD_NAMES if getattr(self, name) is None]

    def eligibility_summary(self) -> str:
        """One plain line for ``GeMTenderAlert.eligibility_summary``."""
        parts = []
        if self.min_avg_turnover_inr:
            parts.append(f"Turnover ≥ {format_inr(self.min_avg_turnover_inr.value)}")
        if self.past_experience_years:
            parts.append(f"{self.past_experience_years.value} yr experience")
        if self.past_performance_pct:
            parts.append(f"past performance {self.past_performance_pct.value:g}%")
        if self.emd_amount_inr:
            parts.append(f"EMD {format_inr(self.emd_amount_inr.value)}")
        if self.mse_exemption and self.mse_exemption.value:
            parts.append("MSE exemption")
        if self.startup_exemption and self.startup_exemption.value:
            parts.append("Startup exemption")
        if self.oem_authorization_required and self.oem_authorization_required.value:
            parts.append("OEM authorisation needed")
        return "; ".join(parts) if parts else "Eligibility not found in the bid document."


# ---------------------------------------------------------------------------
# PDF text
# ---------------------------------------------------------------------------


def extract_pdf_text(source: str | Path | bytes) -> PdfTextResult:
    """Extract per-page text with pypdf. Never raises."""
    try:
        from pypdf import PdfReader  # type: ignore[import-not-found]
    except ImportError:
        return PdfTextResult(
            status="pdf_text_unavailable",
            detail="Reading bid PDFs needs the 'pypdf' package (pip install pypdf).",
        )
    try:
        stream = io.BytesIO(source) if isinstance(source, bytes | bytearray) else open(Path(source), "rb")  # noqa: SIM115
        with stream:
            reader = PdfReader(stream)
            if reader.is_encrypted:
                try:
                    reader.decrypt("")
                except Exception:  # noqa: BLE001
                    return PdfTextResult(status="error", detail="The PDF is password-protected.")
            pages = [(page.extract_text() or "") for page in reader.pages]
    except FileNotFoundError:
        return PdfTextResult(status="error", detail="PDF file not found.")
    except Exception as exc:  # noqa: BLE001 - corrupt PDFs raise many types
        return PdfTextResult(status="error", detail=f"Could not read the PDF ({type(exc).__name__}).")
    if not any(p.strip() for p in pages):
        return PdfTextResult(status="no_text", pages=pages, detail="The PDF has no text layer (scanned?). OCR is needed.")
    return PdfTextResult(status="ok", pages=pages)


_PAGE_MARKER_RE = re.compile(r"^\s*-{2,}\s*page\s+(\d+)\s*-{2,}\s*$", re.I | re.M)


def split_pages(text: str) -> list[str]:
    """Split text into pages on form feeds or ``--- Page N ---`` marker lines."""
    if _PAGE_MARKER_RE.search(text):
        parts = _PAGE_MARKER_RE.split(text)
        # parts = [before, n1, page1, n2, page2, ...]; list index i is page i+1.
        numbered = {int(parts[i]): parts[i + 1] for i in range(1, len(parts) - 1, 2)}
        last = max(numbered)
        pages = [numbered.get(n, "") for n in range(1, last + 1)]
        if parts[0].strip():
            pages[0] = parts[0] + "\n" + pages[0]
        return pages
    if "\f" in text:
        return text.split("\f")
    return [text]


# ---------------------------------------------------------------------------
# Value parsers
# ---------------------------------------------------------------------------

_UNIT_MULTIPLIERS = {"lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "crore": 1e7, "crores": 1e7, "cr": 1e7}
_AMOUNT_VALUE = r"(?:₹|Rs\.?|INR)?[ \t]*(\d[\d,]*(?:\.\d+)?)[ \t]*(lakhs?|lacs?|crores?|cr\b)?(?:[ \t]*\(s\))?"
_DATE_VALUE = (
    r"(\d{1,2}[-/.](?:\d{1,2}|[A-Za-z]{3})[-/.]\d{4})"
    r"(?:[ \t]*,?[ \t]*(\d{1,2}:\d{2}(?::\d{2})?(?:[ \t]*[AaPp][Mm])?))?"
)
# Gap between a label and its value: no digits and no commas, up to 2 line breaks.
_GAP = r"[^\d\n,]{0,80}(?:\n[^\d\n,]{0,80}){0,2}?"
_LINE_GAP = r"[^\n]{0,80}?(?:\n[^\n]{0,80}?){0,1}?"


def parse_inr(number: str, unit: str | None = None) -> float | None:
    try:
        value = float(number.replace(",", ""))
    except ValueError:
        return None
    if unit:
        value *= _UNIT_MULTIPLIERS.get(unit.lower().rstrip("."), 1.0)
    return value


def format_inr(value: float | None) -> str:
    if value is None:
        return "unknown"
    if value >= 1e7:
        return f"₹{value / 1e7:g} crore"
    if value >= 1e5:
        return f"₹{value / 1e5:g} lakh"
    return f"₹{value:,.0f}"


def parse_tender_datetime(date_text: str, time_text: str | None = None) -> str | None:
    """Return ISO 8601 (no timezone) or ``None`` if the date can't be read."""
    date_clean = re.sub(r"[/.]", "-", date_text.strip())
    time_clean = re.sub(r"\s+", " ", (time_text or "").strip()).upper()
    date_formats = ("%d-%m-%Y", "%d-%b-%Y")
    time_formats = ("%H:%M:%S", "%H:%M", "%I:%M %p", "%I:%M%p", "%I:%M:%S %p")
    for dfmt in date_formats:
        try:
            day = datetime.strptime(date_clean, dfmt)
        except ValueError:
            continue
        if not time_clean:
            return day.date().isoformat()
        for tfmt in time_formats:
            try:
                t = datetime.strptime(time_clean, tfmt)
            except ValueError:
                continue
            return day.replace(hour=t.hour, minute=t.minute, second=t.second).isoformat()
        return day.date().isoformat()
    return None


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------


def _snippet(page_text: str, start: int, end: int) -> str:
    """Quote the line(s) holding the match, at most 120 chars, ending near the value."""
    line_start = page_text.rfind("\n", 0, start) + 1
    line_end = page_text.find("\n", end)
    line_end = len(page_text) if line_end == -1 else line_end
    text = re.sub(r"\s+", " ", page_text[line_start:line_end]).strip()
    if len(text) <= SNIPPET_MAX:
        return text
    window_start = max(line_start, min(start, end - (SNIPPET_MAX - 10)))
    return re.sub(r"\s+", " ", page_text[window_start:line_end]).strip()[:SNIPPET_MAX]


def _search(pages: list[str], pattern: str, flags: int = re.I) -> tuple[re.Match[str], int, str] | None:
    compiled = re.compile(pattern, flags)
    for number, text in enumerate(pages, start=1):
        match = compiled.search(text)
        if match:
            return match, number, text
    return None


def _labelled(
    pages: list[str], label: str, value: str, *, gap: str = _GAP
) -> tuple[re.Match[str], int, str, float] | None:
    found = _search(pages, rf"(?:{label})(?P<gap>{gap})(?P<val>{value})")
    if not found:
        return None
    match, page, text = found
    confidence = 0.85 if "\n" in match.group("gap") else 0.95
    return match, page, text, confidence


def _hit(value: Any, match: re.Match[str], page: int, text: str, confidence: float, raw: str | None = None) -> FieldHit:
    return FieldHit(
        value=value,
        raw=(raw if raw is not None else match.group("val") if "val" in match.groupdict() else match.group(0)).strip(),
        page=page,
        snippet=_snippet(text, match.start(), match.end()),
        confidence=confidence,
    )


def _date_field(pages: list[str], label: str) -> FieldHit | None:
    found = _labelled(pages, label, _DATE_VALUE)
    if not found:
        return None
    match, page, text, conf = found
    inner = re.match(_DATE_VALUE, match.group("val"))
    iso = parse_tender_datetime(inner.group(1), inner.group(2)) if inner else None
    if iso is None:
        return None
    return _hit(iso, match, page, text, conf)


def _amount_field(pages: list[str], label: str) -> FieldHit | None:
    found = _labelled(pages, label, _AMOUNT_VALUE)
    if not found:
        return None
    match, page, text, conf = found
    inner = re.match(_AMOUNT_VALUE, match.group("val"), re.I)
    value = parse_inr(inner.group(1), inner.group(2)) if inner else None
    if value is None:
        return None
    return _hit(value, match, page, text, conf)


def _yes_no_field(pages: list[str], label: str) -> FieldHit | None:
    found = _labelled(pages, label, r"\b(?:Yes|No)\b", gap=_LINE_GAP)
    if not found:
        return None
    match, page, text, conf = found
    return _hit(match.group("val").lower() == "yes", match, page, text, conf)


_LABEL_LIKE = re.compile(
    r"(?:Name|Date|Time|Category|Quantity|Value|Amount|Required|Detail|Turnover|Experience|Performance|Exemption|Number)\b"
)


def _text_field(pages: list[str], label: str, max_len: int = 200, *, allow_label_words: bool = False) -> FieldHit | None:
    found = _search(pages, rf"(?:{label})[ \t]*[:\-/]?[ \t]*(?P<val>[^\n]*)")
    if not found:
        return None
    match, page, text = found
    value = _clean_text_value(match.group("val"))
    confidence = 0.9
    if not value:
        # Value on the next non-empty line (common when the PDF splits table cells).
        rest = text[match.end() :].lstrip("\n")
        next_line = rest.split("\n", 1)[0] if rest else ""
        value = _clean_text_value(next_line)
        confidence = 0.8
        if not value or (not allow_label_words and _LABEL_LIKE.search(value)):
            return None
    return FieldHit(
        value=value[:max_len],
        raw=value[:max_len],
        page=page,
        snippet=_snippet(text, match.start(), match.end()),
        confidence=confidence,
    )


_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]+")


def _clean_text_value(value: str) -> str:
    cleaned = _DEVANAGARI_RE.sub(" ", value)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" :/-|")
    return cleaned


# ---------------------------------------------------------------------------
# Field extraction
# ---------------------------------------------------------------------------

_LBL_BID_END = (
    r"Bid\s+End\s+Date\s*/?\s*Time|Bid\s+Submission\s+End\s+Date|Bid\s+Due\s+Date|"
    r"Last\s+Date\s+(?:and\s+Time\s+)?(?:of|for)\s+(?:Bid\s+)?Submission"
)
_LBL_BID_OPEN = r"(?:Technical\s+)?Bid\s+Opening\s+Date\s*(?:/?\s*Time)?"
_LBL_PRE_BID = r"Pre[- ]?Bid\s+(?:Date\s+and\s+Time|Meeting\s+Date(?:\s+and\s+Time)?|Date)"
_LBL_EMD = r"EMD\s+Amount(?:\s+in\s+(?:₹|Rs\.?|INR))?|Amount\s+of\s+EMD"
_LBL_EST_VALUE = r"Estimated\s+Bid\s+Value|Tender\s+Value(?:\s+in\s+(?:₹|Rs\.?|INR))?|Estimated\s+Value"
_LBL_TURNOVER = (
    r"Minimum\s+Average\s+Annual\s+Turnover\s+of\s+the\s+bidder(?:\s*\(\s*For\s+\d+\s+Years?\s*\))?|"
    r"Average\s+Annual\s+Turnover(?:\s*\(\s*For\s+\d+\s+Years?\s*\))?"
)
_LBL_EXPERIENCE = (
    r"Years?\s+of\s+Past\s+Experience\s+Required(?:\s+for\s+same\s*/\s*similar\s+service)?"
)
_LBL_PAST_PERF = r"Past\s+Performance(?!\s*,)"
_LBL_MSE = r"MSE\s+Exemption\s+for\s+Years?\s+of\s+Experience\s+(?:and|&|/)\s*Turnover"
_LBL_STARTUP = r"Startup\s+Exemption\s+for\s+Years?\s+of\s+Experience\s+(?:and|&|/)\s*Turnover"


def parse_tender_text(pages: list[str] | str) -> TenderFields:
    """Extract eligibility fields from page texts (list) or marked-up text (str)."""
    page_list = split_pages(pages) if isinstance(pages, str) else list(pages)
    # Normalise odd spacing from PDF extraction, keep line breaks.
    page_list = [re.sub(r"[ \t\u00a0]+", " ", p) for p in page_list]
    fields = TenderFields(pages_scanned=len(page_list))

    # Bid number: GeM style first (labelled beats unlabelled), then CPPP Tender ID.
    found = _labelled(page_list, r"Bid\s+(?:Number|No\.?)", r"GEM/\d{4}/[BR]/\d{4,9}")
    if found:
        match, page, text, _ = found
        fields.bid_number = _hit(match.group("val").upper(), match, page, text, 0.98)
    else:
        any_gem = _search(page_list, r"\b(?P<val>GEM/\d{4}/[BR]/\d{4,9})\b")
        if any_gem:
            match, page, text = any_gem
            fields.bid_number = _hit(match.group("val").upper(), match, page, text, 0.9)
        else:
            cppp = _labelled(page_list, r"Tender\s+ID", r"\d{4}_[A-Za-z0-9]+_\d+_\d+")
            if cppp:
                match, page, text, conf = cppp
                fields.bid_number = _hit(match.group("val"), match, page, text, min(conf, 0.9))

    fields.bid_end_datetime = _date_field(page_list, _LBL_BID_END)
    fields.bid_opening_datetime = _date_field(page_list, _LBL_BID_OPEN)
    fields.pre_bid_datetime = _date_field(page_list, _LBL_PRE_BID)

    fields.emd_amount_inr = _amount_field(page_list, _LBL_EMD)
    fields.estimated_value_inr = _amount_field(page_list, _LBL_EST_VALUE)
    fields.min_avg_turnover_inr = _amount_field(page_list, _LBL_TURNOVER)

    exp = _labelled(page_list, _LBL_EXPERIENCE, r"\d{1,2}(?=\s*Years?\b|\s*Yrs?\b|\s*\(|\s*$)", gap=_GAP)
    if exp:
        match, page, text, conf = exp
        fields.past_experience_years = _hit(int(match.group("val")), match, page, text, conf)

    perf = _labelled(page_list, _LBL_PAST_PERF, r"\d{1,3}(?:\.\d+)?(?=\s*%)")
    if perf:
        match, page, text, conf = perf
        pct = float(match.group("val"))
        if 0 <= pct <= 100:
            fields.past_performance_pct = _hit(pct, match, page, text, conf)

    fields.mse_exemption = _yes_no_field(page_list, _LBL_MSE)
    fields.startup_exemption = _yes_no_field(page_list, _LBL_STARTUP)

    # EMD required: explicit "EMD Required Yes/No" or inferred from amount.
    emd_req = _labelled(page_list, r"EMD\s+(?:Detail\s+)?Required|Required\s+EMD", r"\b(?:Yes|No)\b", gap=_LINE_GAP)
    if emd_req:
        match, page, text, conf = emd_req
        fields.emd_required = _hit(match.group("val").lower() == "yes", match, page, text, conf)
    elif fields.emd_amount_inr is not None:
        amount = fields.emd_amount_inr
        fields.emd_required = FieldHit(
            value=amount.value > 0, raw=amount.raw, page=amount.page, snippet=amount.snippet, confidence=0.8
        )

    # Documents required from seller (GeM lists them comma-separated).
    docs = _text_field(page_list, r"Document\s+required\s+from\s+seller", max_len=600, allow_label_words=True)
    if docs:
        items = [d.strip(" .*") for d in re.split(r",|;", str(docs.value)) if d.strip(" .*")]
        items = [i for i in items if not i.lower().startswith("in case any bidder")]
        fields.documents_required = docs.model_copy(update={"value": items})

    # OEM authorisation: explicit yes/no beats a mention.
    oem_explicit = _labelled(
        page_list, r"OEM\s+Authori[sz]ation(?:\s+Certificate)?(?:\s+Required)?", r"\b(?:Yes|No|Not\s+Required|Required)\b",
        gap=r"[ \t:/\-]{0,10}",
    )
    if oem_explicit:
        match, page, text, conf = oem_explicit
        answer = match.group("val").lower()
        fields.oem_authorization_required = _hit(answer in {"yes", "required"}, match, page, text, conf)
    elif fields.documents_required and any("oem" in d.lower() for d in fields.documents_required.value):
        hit = fields.documents_required
        fields.oem_authorization_required = FieldHit(
            value=True, raw="OEM document in required documents", page=hit.page, snippet=hit.snippet, confidence=0.8
        )
    else:
        mention = _search(page_list, r"OEM\s+Authori[sz]ation")
        if mention:
            match, page, text = mention
            fields.oem_authorization_required = FieldHit(
                value=True, raw=match.group(0), page=page, snippet=_snippet(text, match.start(), match.end()), confidence=0.6
            )

    fields.item_category = _text_field(page_list, r"Item\s+Category")
    fields.ministry = _text_field(page_list, r"Ministry\s*/\s*State\s+Name|Ministry\s+Name")
    fields.department = _text_field(page_list, r"Department\s+Name")
    fields.organisation = _text_field(page_list, r"Organi[sz]ation\s+Name")
    if fields.ministry is None:
        chain = _text_field(page_list, r"Organi[sz]ation\s+Chain")
        if chain:
            parts = [p.strip() for p in re.split(r"\|\|", str(chain.value)) if p.strip()]
            if parts:
                fields.ministry = chain.model_copy(update={"value": parts[0], "confidence": 0.8})
            if len(parts) > 1 and fields.department is None:
                fields.department = chain.model_copy(update={"value": parts[1], "confidence": 0.75})

    if fields.bid_number is None:
        fields.warnings.append("No GeM bid number / CPPP tender ID found.")
    if fields.bid_end_datetime is None:
        fields.warnings.append("No bid end date found: check the PDF manually before relying on reminders.")
    return fields


def read_tender_pdf(source: str | Path | bytes) -> TenderFields:
    """Extract text from a bid PDF and parse it. Fields are empty if text is unavailable."""
    text = extract_pdf_text(source)
    if text.status != "ok":
        return TenderFields(source_status=text.status, pages_scanned=len(text.pages), warnings=[text.detail])
    fields = parse_tender_text(text.pages)
    fields.source_status = "ok"
    return fields


# ---------------------------------------------------------------------------
# Vault check
# ---------------------------------------------------------------------------


class CompanyVault(BaseModel):
    """Company facts used for eligibility. ``None`` = not recorded (gives "unknown")."""

    avg_annual_turnover_inr: float | None = None
    years_of_experience: float | None = None
    is_mse: bool | None = None
    is_startup: bool | None = None
    largest_similar_order_inr: float | None = None
    max_emd_inr: float | None = None
    documents: list[str] = Field(default_factory=list)


class RuleResult(BaseModel):
    rule: str
    status: RuleStatus
    required: str = ""
    have: str = ""
    reason: str = ""
    page: int | None = None


class VaultMatch(BaseModel):
    overall: RuleStatus
    rules: list[RuleResult] = Field(default_factory=list)

    def by_status(self, status: RuleStatus) -> list[RuleResult]:
        return [r for r in self.rules if r.status == status]


_DOC_SYNONYMS: dict[str, list[str]] = {
    "experience": ["experience", "work order", "completion certificate", "client certificate"],
    "past performance": ["past performance", "work order", "purchase order", "completion certificate"],
    "turnover": ["turnover", "ca certificate", "balance sheet", "itr", "audited", "profit and loss"],
    "oem": ["oem"],
    "gst": ["gst"],
    "pan": ["pan"],
    "msme": ["msme", "udyam", "mse"],
    "startup": ["startup", "dpiit"],
    "iso": ["iso"],
}
_DOC_STOPWORDS = {"certificate", "document", "documents", "copy", "criteria", "bidder", "the", "of", "and", "for", "proof"}


def _doc_matches(required: str, vault_docs: list[str]) -> bool:
    req = required.lower()
    docs = [d.lower() for d in vault_docs]
    for key, synonyms in _DOC_SYNONYMS.items():
        if key in req and any(s in d for s in synonyms for d in docs):
            return True
    tokens = [t for t in re.findall(r"[a-z0-9]+", req) if len(t) > 2 and t not in _DOC_STOPWORDS]
    return any(t in d for t in tokens for d in docs)


def match_against_vault(fields: TenderFields, vault: CompanyVault, *, now: datetime | None = None) -> VaultMatch:
    """Return pass / fail / unknown per eligibility rule. Missing data is always "unknown"."""
    rules: list[RuleResult] = []
    current = now or datetime.now()

    def exempt(kind: str) -> str:
        if fields.value("mse_exemption") is True and vault.is_mse is True:
            return f"Below the {kind} bar, but the bid allows an MSE exemption and we are an MSE."
        if fields.value("startup_exemption") is True and vault.is_startup is True:
            return f"Below the {kind} bar, but the bid allows a Startup exemption and we are a recognised startup."
        return ""

    # Deadline.
    end = fields.value("bid_end_datetime")
    if end is None:
        rules.append(RuleResult(rule="deadline", status="unknown", reason="Bid end date not found."))
    else:
        end_dt = datetime.fromisoformat(end)
        passed = end_dt < current
        rules.append(
            RuleResult(
                rule="deadline",
                status="fail" if passed else "pass",
                required=f"before {end}",
                have=current.replace(microsecond=0).isoformat(),
                reason="The bid has closed." if passed else "Still open.",
                page=fields.bid_end_datetime.page if fields.bid_end_datetime else None,
            )
        )

    # Turnover.
    need = fields.value("min_avg_turnover_inr")
    page = fields.min_avg_turnover_inr.page if fields.min_avg_turnover_inr else None
    if need is None:
        rules.append(RuleResult(rule="turnover", status="unknown", reason="Turnover requirement not found in the bid."))
    elif vault.avg_annual_turnover_inr is None:
        rules.append(RuleResult(rule="turnover", status="unknown", required=format_inr(need), reason="Our turnover is not in the vault.", page=page))
    elif vault.avg_annual_turnover_inr >= need:
        rules.append(RuleResult(rule="turnover", status="pass", required=format_inr(need), have=format_inr(vault.avg_annual_turnover_inr), page=page))
    else:
        note = exempt("turnover")
        rules.append(
            RuleResult(
                rule="turnover",
                status="pass" if note else "fail",
                required=format_inr(need),
                have=format_inr(vault.avg_annual_turnover_inr),
                reason=note or "Our average turnover is below the requirement.",
                page=page,
            )
        )

    # Experience.
    years = fields.value("past_experience_years")
    page = fields.past_experience_years.page if fields.past_experience_years else None
    if years is None:
        rules.append(RuleResult(rule="experience", status="unknown", reason="Experience requirement not found in the bid."))
    elif vault.years_of_experience is None:
        rules.append(RuleResult(rule="experience", status="unknown", required=f"{years} years", reason="Our years of experience are not in the vault.", page=page))
    elif vault.years_of_experience >= years:
        rules.append(RuleResult(rule="experience", status="pass", required=f"{years} years", have=f"{vault.years_of_experience:g} years", page=page))
    else:
        note = exempt("experience")
        rules.append(
            RuleResult(
                rule="experience",
                status="pass" if note else "fail",
                required=f"{years} years",
                have=f"{vault.years_of_experience:g} years",
                reason=note or "We have fewer years of experience than required.",
                page=page,
            )
        )

    # Past performance (% of estimated value, single similar order).
    pct = fields.value("past_performance_pct")
    est = fields.value("estimated_value_inr")
    page = fields.past_performance_pct.page if fields.past_performance_pct else None
    if pct is None:
        rules.append(RuleResult(rule="past_performance", status="unknown", reason="Past-performance requirement not found in the bid."))
    elif est is None:
        rules.append(RuleResult(rule="past_performance", status="unknown", required=f"{pct:g}% of bid value", reason="Estimated bid value not found, so the amount can't be worked out.", page=page))
    elif vault.largest_similar_order_inr is None:
        rules.append(RuleResult(rule="past_performance", status="unknown", required=format_inr(est * pct / 100), reason="Our largest similar order is not in the vault.", page=page))
    else:
        need_value = est * pct / 100
        ok = vault.largest_similar_order_inr >= need_value
        rules.append(
            RuleResult(
                rule="past_performance",
                status="pass" if ok else "fail",
                required=format_inr(need_value),
                have=format_inr(vault.largest_similar_order_inr),
                reason="Assumes past performance is measured on value; confirm in the bid's ATC."
                + ("" if ok else " Our largest similar order is too small."),
                page=page,
            )
        )

    # EMD.
    emd = fields.value("emd_amount_inr")
    emd_required = fields.value("emd_required")
    page = fields.emd_amount_inr.page if fields.emd_amount_inr else None
    if emd_required is False or emd == 0:
        rules.append(RuleResult(rule="emd", status="pass", required="none", reason="No EMD required."))
    elif emd is None:
        rules.append(RuleResult(rule="emd", status="unknown", reason="EMD amount not found in the bid."))
    elif vault.max_emd_inr is None:
        rules.append(RuleResult(rule="emd", status="unknown", required=format_inr(emd), reason="Set the EMD we can pay, or confirm an MSE/Startup EMD exemption.", page=page))
    else:
        ok = vault.max_emd_inr >= emd
        rules.append(RuleResult(rule="emd", status="pass" if ok else "fail", required=format_inr(emd), have=format_inr(vault.max_emd_inr), page=page))

    # OEM authorisation.
    oem = fields.value("oem_authorization_required")
    if oem is None:
        rules.append(RuleResult(rule="oem_authorization", status="unknown", reason="The bid does not say whether OEM authorisation is needed."))
    elif oem is False:
        rules.append(RuleResult(rule="oem_authorization", status="pass", required="not required"))
    else:
        have = any("oem" in d.lower() for d in vault.documents)
        rules.append(
            RuleResult(
                rule="oem_authorization",
                status="pass" if have else "fail",
                required="OEM authorisation certificate",
                have="in vault" if have else "missing",
                page=fields.oem_authorization_required.page if fields.oem_authorization_required else None,
            )
        )

    # Documents.
    for doc in fields.value("documents_required") or []:
        if re.search(r"requested in atc|additional doc|as per atc", doc, re.I):
            rules.append(RuleResult(rule=f"document: {doc}", status="unknown", required=doc, reason="Defined in the bid's ATC; check it manually."))
            continue
        if "oem" in doc.lower():
            continue  # covered by the OEM rule
        ok = _doc_matches(doc, vault.documents)
        rules.append(
            RuleResult(
                rule=f"document: {doc}",
                status="pass" if ok else "fail",
                required=doc,
                have="in vault" if ok else "missing",
                reason="" if ok else "Not found in the document vault (check the name used in the vault).",
                page=fields.documents_required.page if fields.documents_required else None,
            )
        )

    statuses = {r.status for r in rules}
    overall: RuleStatus = "fail" if "fail" in statuses else "unknown" if "unknown" in statuses else "pass"
    return VaultMatch(overall=overall, rules=rules)
