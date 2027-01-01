"""Business Profile wizard: read, completeness, saving each step, and the AI prompt block.

All writes go to a temporary copy of config/entities, never the real client files.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml
from sqlalchemy.orm import Session

import core.profile_wizard as wiz
from core.db.models import EntityRecord
from core.knowledge_base import KnowledgeBase

ROOT = Path(__file__).resolve().parents[2]
CID = "humble_solutions"


@pytest.fixture()
def tmp_entities(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    d = tmp_path / "entities"
    shutil.copytree(ROOT / "config" / "entities", d)
    monkeypatch.setattr(wiz, "KnowledgeBase", lambda: KnowledgeBase(entities_dir=d))
    return d


def test_read_shows_all_steps_and_what_is_missing(isolated_db: Session, tmp_entities: Path) -> None:
    prof = wiz.get_profile(isolated_db, CID)
    assert list(prof["sections"]) == list(wiz.SECTIONS)
    assert prof["sections"]["basics"]["name"] == "Humble Solutions"
    # the shipped profile is a draft: booking link, sender names, pricing, questions, do-not-offer are missing
    assert prof["status"]["basics"] == "todo"
    assert any("Booking link" in m for m in prof["missing"]["basics"])
    assert any("placeholder" in m for m in prof["missing"]["proof"])  # [CUSTOMIZE METRICS]
    assert prof["status"]["questions"] == "todo" and prof["status"]["rules"] == "todo"
    assert 0 <= prof["percent_complete"] < 100


def test_saving_basics_writes_the_yaml_and_validates(isolated_db: Session, tmp_entities: Path) -> None:
    prof = wiz.save_section(isolated_db, CID, "basics", {"calendar_url": "https://cal.com/humble/intro", "sender_names": "Asha, Ravi", "target_regions": ["UK", "USA"]})
    assert prof["sections"]["basics"]["calendar_url"] == "https://cal.com/humble/intro"
    assert prof["sections"]["basics"]["sender_names"] == ["Asha", "Ravi"]
    assert prof["status"]["basics"] == "done"
    raw = yaml.safe_load((tmp_entities / f"{CID}.yaml").read_text(encoding="utf-8"))
    assert raw["calendar_url"] == "https://cal.com/humble/intro"
    assert raw["service_lines"] and raw["brand_voice"]["persona"]  # other sections untouched
    with pytest.raises(wiz.ProfileError):
        wiz.save_section(isolated_db, CID, "basics", {"name": "  "})


def test_services_keep_pricing_in_db(isolated_db: Session, tmp_entities: Path) -> None:
    current = wiz.get_profile(isolated_db, CID)["sections"]["services"]["service_lines"]
    for s in current:
        s["price_guide"] = "from $300/month"
    current[0]["share_price"] = True
    prof = wiz.save_section(isolated_db, CID, "services", {"service_lines": current})
    assert prof["status"]["services"] == "done"
    ent = isolated_db.get(EntityRecord, CID)
    assert ent.offer_profile_json["pricing"][current[0]["id"]] == {"price_guide": "from $300/month", "share_price": True}
    with pytest.raises(wiz.ProfileError):
        wiz.save_section(isolated_db, CID, "services", {"service_lines": []})


def test_case_study_must_use_a_known_service(isolated_db: Session, tmp_entities: Path) -> None:
    with pytest.raises(wiz.ProfileError, match="pick one of the services"):
        wiz.save_section(isolated_db, CID, "proof", {"case_studies": [{"title": "Big win", "service_line": "nope"}]})
    ok = wiz.save_section(isolated_db, CID, "proof", {"case_studies": [
        {"title": "Shop speed rescue", "service_line": "tech_amc", "outcome_metric": "LCP 4.5s to 1.8s", "approved_for_public": True},
        {"title": "Agency white-label", "service_line": "tech_outsourcing", "outcome_metric": "10 sites in 6 weeks"},
    ]})
    assert ok["status"]["proof"] == "done"
    assert [c["id"] for c in ok["sections"]["proof"]["case_studies"]] == ["cs_shop_speed_rescue", "cs_agency_white_label"]


def test_questions_rules_and_prompt_block(isolated_db: Session, tmp_entities: Path) -> None:
    qs = [{"question": f"Question {i}?", "answer": f"Answer {i}."} for i in range(10)]
    prof = wiz.save_section(isolated_db, CID, "questions", {"buyer_questions": qs + [{"question": "  "}]})
    assert len(prof["sections"]["questions"]["buyer_questions"]) == 10 and prof["status"]["questions"] == "done"
    prof = wiz.save_section(isolated_db, CID, "rules", {"do_not_offer": "Crypto projects\nAdult sites", "banned_phrases": ["Guaranteed #1"]})
    assert prof["sections"]["rules"]["do_not_offer"] == ["Crypto projects", "Adult sites"]
    assert isolated_db.get(EntityRecord, CID).do_not_offer_json == ["Crypto projects", "Adult sites"]

    services = wiz.get_profile(isolated_db, CID)["sections"]["services"]["service_lines"]
    services[0]["price_guide"] = "from $300/month"
    wiz.save_section(isolated_db, CID, "services", {"service_lines": services})
    block = wiz.prompt_block(isolated_db, CID)
    assert "APPROVED ANSWERS" in block and "Q: Question 3?" in block and "A: Answer 3." in block
    assert "PRICING GUIDE" in block and "INTERNAL ONLY" in block  # share_price defaults to False


def test_prompt_block_reaches_the_ai_prompt(isolated_db: Session, tmp_entities: Path) -> None:
    from core.ai.runner import HelperRunner

    wiz.save_section(isolated_db, CID, "questions", {"buyer_questions": [{"question": "Do you do Shopify?", "answer": "Yes, Shopify and WooCommerce."}]})
    prompt = HelperRunner(isolated_db, CID)._build_full_system_prompt("You are a test helper.", [])
    assert "Do you do Shopify?" in prompt and "Shopify and WooCommerce" in prompt


def test_unknown_section_is_refused(isolated_db: Session, tmp_entities: Path) -> None:
    with pytest.raises(wiz.ProfileError):
        wiz.save_section(isolated_db, CID, "secrets", {})
