"""Tests for Sellbird-style 3-page site reader, free MX verifier, web company discovery, and SMTP sender."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from pillars.communities.communities.search import SearchBackend, SearchHit
from pillars.outbound.outbound_flow import sellbird_engine as sb


def test_read_company_site_extracts_title_facts_signals_and_emails(monkeypatch: pytest.MonkeyPatch) -> None:
    html = """
    <html><head><title>Northstar Ops | B2B SaaS</title></head>
    <body>
      <p>We help logistics teams automate weekly freight scheduling and carrier onboarding.</p>
      <p>Currently hiring React engineers and building Shopify integrations.</p>
      <a href="mailto:founders@northstar-ops.io">founders@northstar-ops.io</a>
    </body></html>
    """

    class _Resp:
        status_code = 200
        text = html
        headers = {"content-type": "text/html; charset=utf-8"}
        encoding = "utf-8"

        def __enter__(self) -> "_Resp":
            return self

        def __exit__(self, *a: Any) -> None:
            pass

        def iter_bytes(self) -> Any:
            yield html.encode("utf-8")

    class _Client:
        def __init__(self, *a: Any, **k: Any) -> None:
            pass
        def __enter__(self) -> "_Client":
            return self
        def __exit__(self, *a: Any) -> None:
            pass
        def get(self, *a: Any, **k: Any) -> _Resp:
            return _Resp()
        def stream(self, *a: Any, **k: Any) -> _Resp:
            return _Resp()

    monkeypatch.setattr(sb, "HttpClient", _Client)
    out = sb.read_company_site("https://northstar-ops.io")
    assert out["domain"] == "northstar-ops.io"
    assert out["title"] == "Northstar Ops | B2B SaaS"
    assert "founders@northstar-ops.io" in out["emails"]
    assert "hiring" in out["signals"] and "react" in out["signals"]
    assert any("logistics" in f.lower() for f in out["facts"])


def test_extract_clean_facts_rejects_css_comments_and_js() -> None:
    from pillars.outbound.outbound_flow.leads import extract_clean_facts

    dirty = (
        ":root{--ast-post-nav-space:0;color:#111;} "
        "<!-- Astra header --> "
        "var ct_local = { ajaxurl: '/wp-admin' }; "
        "<p>&gt; AssignXperts &amp; Partners provides dedicated remote product engineering squads for scaling startups.</p>"
    )
    facts = extract_clean_facts(dirty)
    assert facts == ["AssignXperts & Partners provides dedicated remote product engineering squads for scaling startups."]


def test_discover_companies_web_wires_into_leads_with_mx(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from pillars.outbound.outbound_flow import icp as ob_icp

    ob_icp.save_icp(
        db,
        "humble_solutions",
        {"name": "SaaS", "industries": ["SaaS"], "regions": ["US"], "titles": ["CTO"], "signals": ["shopify"]},
    )

    monkeypatch.setattr(
        "pillars.communities.communities.search.resolve_backend",
        lambda db, cid: SearchBackend(mode="real", tavily_key="tvly-test", detail="Tavily"),
    )
    monkeypatch.setattr(
        "pillars.communities.communities.search.search_real",
        lambda backend, query, limit=10, now=None: (
            [
                SearchHit(
                    url="https://craftshop.io/contact",
                    title="CraftShop — Ecommerce Operations",
                    snippet="Shopify Plus brand scaling warehouse fulfillment.",
                    published_at=None,
                    origin="live",
                    engine="tavily",
                )
            ],
            [],
        ),
    )
    monkeypatch.setattr(
        sb,
        "read_company_site",
        lambda url: {
            "domain": "craftshop.io",
            "title": "CraftShop",
            "facts": ["CraftShop runs a 40-person Shopify Plus fulfillment team."],
            "signals": ["shopify", "hiring"],
            "emails": ["hello@craftshop.io"],
        },
    )
    monkeypatch.setattr(sb, "verify_email_mx_free", lambda em: (True, "verified", {"mode": "mx_free"}))

    res = sb.discover_companies_web(db, "humble_solutions", limit=4, prefer_real_ai=False)
    assert res["discovered_sites"] == 1
    assert res["counts"]["verified"] == 1
    assert res["counts"]["qualified"] == 1


def test_public_url_guard_blocks_internal_targets() -> None:
    from core.browser.crawler import _validate_public_url

    for bad in ("http://169.254.169.254/latest/meta-data", "http://gtm-db:5432/", "http://127.0.0.1/", "http://10.0.0.5/", "http://[::1]/"):
        with pytest.raises(ValueError):
            _validate_public_url(bad)


def test_email_extraction_keeps_only_the_sites_own_addresses() -> None:
    assert sb._same_site("mail.acme.com", "acme.com") and sb._same_site("acme.com", "acme.com")
    assert not sb._same_site("shopify.com", "acme.com")
    assert not sb._same_site("dropbox.com", "x.com")  # old substring check blocked this
    assert sb._clean_email("u003einfo@acme.com") == "info@acme.com"
    assert sb._clean_email("logo@2x.avif") == ""
