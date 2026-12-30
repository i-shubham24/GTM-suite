from __future__ import annotations

import builtins
from datetime import datetime
from pathlib import Path

import pytest

from tests.integrations._loader import load_module

tp = load_module("pillar4_outbound.tender_pdf")

SAMPLE = (Path(__file__).parent / "fixtures" / "tenders" / "gem_bid_sample.txt").read_text(encoding="utf-8")


def make_pdf(pages: list[list[str]]) -> bytes:
    """Build a minimal valid PDF (Helvetica text, one line per string) without any library."""

    def esc(text: str) -> str:
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    objects: list[bytes] = []
    page_ids = [4 + 2 * i for i in range(len(pages))]
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    for i, lines in enumerate(pages):
        content_id = page_ids[i] + 1
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {content_id} 0 R >>".encode()
        )
        ops = ["BT", "/F1 9 Tf", "14 TL", "40 800 Td"]
        for line in lines:
            ops.append(f"({esc(line)}) Tj T*")
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1")
        objects.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def test_parse_sample_text_all_fields() -> None:
    f = tp.parse_tender_text(SAMPLE)
    assert f.pages_scanned == 3
    assert f.bid_number.value == "GEM/2026/B/6543210" and f.bid_number.page == 1 and f.bid_number.confidence >= 0.95
    assert f.bid_end_datetime.value == "2026-01-22T15:00:00" and f.bid_end_datetime.page == 1
    assert f.bid_opening_datetime.value == "2026-01-22T15:30:00"
    assert f.pre_bid_datetime.value == "2026-01-12T11:00:00" and f.pre_bid_datetime.page == 2
    assert f.min_avg_turnover_inr.value == 5_000_000 and f.min_avg_turnover_inr.page == 2
    assert f.past_experience_years.value == 3
    assert f.past_performance_pct.value == 30.0 and f.past_performance_pct.page == 2
    assert f.mse_exemption.value is True and f.startup_exemption.value is False
    assert f.estimated_value_inr.value == 2_500_000
    assert f.estimated_value_inr.confidence == 0.85  # value on the next line
    assert f.emd_amount_inr.value == 50_000 and f.emd_amount_inr.page == 3
    assert f.emd_required.value is True
    assert f.oem_authorization_required.value is True and f.oem_authorization_required.confidence == 0.8
    assert f.item_category.value.startswith("Custom Bid for Services - Website Design")
    assert f.ministry.value == "Ministry Of Electronics And Information Technology"
    assert f.department.value == "Department Of Electronics And Information Technology"
    assert f.organisation.value == "National Informatics Centre Services Inc"
    assert f.documents_required.value == [
        "Experience Criteria",
        "Past Performance",
        "Bidder Turnover",
        "Certificate (Requested in ATC)",
        "OEM Authorization Certificate",
    ]
    assert f.missing_fields() == []
    for name in f.found_fields():
        hit = getattr(f, name)
        assert hit.page is not None and len(hit.snippet) <= tp.SNIPPET_MAX and 0 < hit.confidence <= 1
    assert "Turnover ≥ ₹50 lakh" in f.eligibility_summary()


def test_missing_fields_stay_none_never_guessed() -> None:
    text = "--- Page 1 ---\nSupply of office chairs\nSome text mentioning MSE and turnover in passing.\n"
    f = tp.parse_tender_text(text)
    assert f.found_fields() == []
    assert f.mse_exemption is None and f.min_avg_turnover_inr is None and f.oem_authorization_required is None
    assert any("bid number" in w for w in f.warnings)
    assert f.eligibility_summary() == "Eligibility not found in the bid document."


def test_past_performance_in_document_list_is_not_a_percentage() -> None:
    text = "Document required from seller Experience Criteria,Past Performance,Bidder Turnover\nTotal 45 % discount"
    f = tp.parse_tender_text(text)
    assert f.past_performance_pct is None


def test_cppp_style_labels() -> None:
    text = (
        "Tender ID 2026_MEITY_123456_1\n"
        "Organisation Chain Ministry of Railways||Northern Railway||Delhi Division\n"
        "Tender Value in ₹ 1.2 Crore\n"
        "EMD Amount in ₹ 2,40,000\n"
        "Bid Submission End Date 05-Feb-2026 03:00 PM\n"
        "Pre Bid Meeting Date 20-Jan-2026 11:30 AM\n"
    )
    f = tp.parse_tender_text([text])
    assert f.bid_number.value == "2026_MEITY_123456_1" and f.bid_number.confidence <= 0.9
    assert f.ministry.value == "Ministry of Railways" and f.department.value == "Northern Railway"
    assert f.estimated_value_inr.value == 12_000_000
    assert f.emd_amount_inr.value == 240_000
    assert f.bid_end_datetime.value == "2026-02-05T15:00:00"
    assert f.pre_bid_datetime.value == "2026-01-20T11:30:00"


def test_explicit_no_emd_and_no_oem() -> None:
    text = "EMD Detail\nRequired No\nOEM Authorization Required: No\nBid End Date/Time 01-03-2026 12:00:00"
    f = tp.parse_tender_text(text)
    assert f.emd_required.value is False
    assert f.oem_authorization_required.value is False


def test_value_parsers() -> None:
    assert tp.parse_inr("1,50,000") == 150000
    assert tp.parse_inr("2.5", "Crores") == 25_000_000
    assert tp.parse_tender_datetime("21/01/2026", "3:00 PM") == "2026-01-21T15:00:00"
    assert tp.parse_tender_datetime("31-02-2026") is None
    assert tp.format_inr(5_000_000) == "₹50 lakh" and tp.format_inr(None) == "unknown"
    assert tp.split_pages("a\fb") == ["a", "b"]


def test_match_against_vault_pass_fail_unknown() -> None:
    f = tp.parse_tender_text(SAMPLE)
    before_deadline = datetime(2026, 1, 15, 9, 0)
    strong = tp.CompanyVault(
        avg_annual_turnover_inr=8_000_000,
        years_of_experience=5,
        is_mse=True,
        largest_similar_order_inr=1_000_000,
        max_emd_inr=100_000,
        documents=["Work order - City portal 2024", "CA certificate turnover FY22-24", "OEM authorisation letter"],
    )
    result = tp.match_against_vault(f, strong, now=before_deadline)
    statuses = {r.rule: r.status for r in result.rules}
    assert statuses["deadline"] == "pass"
    assert statuses["turnover"] == "pass" and statuses["experience"] == "pass"
    assert statuses["past_performance"] == "pass"  # needs 30% of 25 lakh = 7.5 lakh
    assert statuses["emd"] == "pass" and statuses["oem_authorization"] == "pass"
    assert statuses["document: Certificate (Requested in ATC)"] == "unknown"
    assert result.overall == "unknown"

    small_mse = tp.CompanyVault(avg_annual_turnover_inr=1_000_000, years_of_experience=1, is_mse=True, documents=[])
    result2 = tp.match_against_vault(f, small_mse, now=before_deadline)
    by_rule = {r.rule: r for r in result2.rules}
    assert by_rule["turnover"].status == "pass" and "MSE exemption" in by_rule["turnover"].reason
    assert by_rule["experience"].status == "pass"
    assert by_rule["past_performance"].status == "unknown" and by_rule["emd"].status == "unknown"
    assert by_rule["oem_authorization"].status == "fail"
    assert by_rule["document: Bidder Turnover"].status == "fail"
    assert result2.overall == "fail"

    not_mse = tp.CompanyVault(avg_annual_turnover_inr=1_000_000, is_mse=False, is_startup=True)
    result3 = tp.match_against_vault(f, not_mse, now=datetime(2026, 2, 1))
    by_rule3 = {r.rule: r.status for r in result3.rules}
    assert by_rule3["turnover"] == "fail"  # startup exemption is "No" in this bid
    assert by_rule3["deadline"] == "fail"
    assert by_rule3["experience"] == "unknown"


def test_match_with_empty_fields_is_all_unknown() -> None:
    result = tp.match_against_vault(tp.TenderFields(), tp.CompanyVault(avg_annual_turnover_inr=1e7))
    assert result.overall == "unknown"
    assert {r.status for r in result.rules} == {"unknown"}


def test_pdf_text_unavailable_without_pypdf(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "pypdf" or name.startswith("pypdf."):
            raise ImportError("no pypdf")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    result = tp.extract_pdf_text(b"%PDF-1.4")
    assert result.status == "pdf_text_unavailable" and "pypdf" in result.detail
    fields = tp.read_tender_pdf(b"%PDF-1.4")
    assert fields.source_status == "pdf_text_unavailable" and fields.found_fields() == []


def test_read_generated_pdf_end_to_end(tmp_path: Path) -> None:
    pytest.importorskip("pypdf")
    page1 = [
        "Bid Details",
        "Bid Number: GEM/2026/B/7000123",
        "Bid End Date/Time 10-02-2026 15:00:00",
        "Ministry/State Name Ministry Of Defence",
        "Item Category Website Maintenance Service",
    ]
    page2 = [
        "Minimum Average Annual Turnover of the bidder (For 3 Years) 25 Lakh (s)",
        "Years of Past Experience Required for same/similar service 2 Year (s)",
        "Past Performance 40 %",
        "MSE Exemption for Years of Experience and Turnover Yes",
        "EMD Amount 30000",
    ]
    pdf = make_pdf([page1, page2])
    path = tmp_path / "bid.pdf"
    path.write_bytes(pdf)
    text = tp.extract_pdf_text(path)
    assert text.status == "ok" and len(text.pages) == 2
    fields = tp.read_tender_pdf(path)
    assert fields.source_status == "ok"
    assert fields.bid_number.value == "GEM/2026/B/7000123" and fields.bid_number.page == 1
    assert fields.bid_end_datetime.value == "2026-02-10T15:00:00"
    assert fields.min_avg_turnover_inr.value == 2_500_000 and fields.min_avg_turnover_inr.page == 2
    assert fields.past_experience_years.value == 2
    assert fields.past_performance_pct.value == 40.0
    assert fields.mse_exemption.value is True
    assert fields.emd_amount_inr.value == 30_000
    assert fields.ministry.value == "Ministry Of Defence"
    assert fields.item_category.value == "Website Maintenance Service"


def test_bad_pdfs() -> None:
    pytest.importorskip("pypdf")
    assert tp.extract_pdf_text(b"not a pdf at all").status == "error"
    assert tp.extract_pdf_text(Path("does/not/exist.pdf")).status == "error"
    blank = make_pdf([[]])
    assert tp.extract_pdf_text(blank).status == "no_text"
