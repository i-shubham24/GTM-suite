"""Tests for the shared Knowledge Base and ICP/case-study matching."""

from __future__ import annotations

import pytest

from core.knowledge_base import KnowledgeBase


def test_entities_load_cleanly() -> None:
    kb = KnowledgeBase()
    ids = {e.id for e in kb.list_entities()}
    assert {"humble_solutions", "assignxperts"}.issubset(ids)

    hs = kb.get_entity("humble_solutions")
    assert "America" in hs.target_regions
    assert "UK" in hs.target_regions
    assert len(hs.service_lines) >= 4
    assert len(hs.case_studies) >= 3


def test_placeholder_case_studies_are_never_matched() -> None:
    kb = KnowledgeBase()
    # The shipped profile still has [CUSTOMIZE METRICS] case studies: writers must not get them.
    assert kb.match_case_study("humble_solutions", "white-label agency overflow", service_line="tech_outsourcing") is None
    assert any("cs_agency_whitelabel" in p for p in kb.placeholder_facts("humble_solutions"))
    assert "cs_amc_stability" not in kb.build_prompt_context("humble_solutions")


def test_case_study_matching_for_agency_and_amc(tmp_path) -> None:
    import shutil

    for f in (KnowledgeBase().entities_dir).glob("*.yaml"):
        text = f.read_text(encoding="utf-8").replace(" [CUSTOMIZE METRICS]", "")
        (tmp_path / f.name).write_text(text, encoding="utf-8")
    assert shutil.which  # keep import used
    kb = KnowledgeBase(entities_dir=tmp_path)
    agency_cs = kb.match_case_study(
        "humble_solutions",
        "Looking for a white-label dev partner for overflow agency landing pages",
        service_line="tech_outsourcing",
    )
    assert agency_cs is not None
    assert agency_cs.id == "cs_agency_whitelabel"

    amc_cs = kb.match_case_study(
        "humble_solutions",
        "Our Shopify Core Web Vitals LCP keeps failing, need monthly maintenance",
        service_line="tech_amc",
    )
    assert amc_cs is not None
    assert amc_cs.id == "cs_amc_stability"


def test_prompt_context_contains_voice_guardrails() -> None:
    kb = KnowledgeBase()
    ctx = kb.build_prompt_context("humble_solutions")
    assert "Humble Solutions" in ctx
    assert "no_unsolicited_links" in ctx
    assert "APPROVED CASE STUDIES" in ctx


def test_invalid_entity_lookup_raises() -> None:
    kb = KnowledgeBase()
    with pytest.raises(KeyError):
        kb.get_entity("nonexistent_entity")
