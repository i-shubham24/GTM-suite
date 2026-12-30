"""Proposal drafting, validators, manual submit -> manual Send, status tracking, win rates, profiles."""

from __future__ import annotations

import pytest
from jobs_helpers import CID, OTHER, proposal_item, scanned
from sqlalchemy.orm import Session

from core.db.models import OpportunityRecord, OutcomeRecord, SendRecord


def test_proposal_draft_is_l2_with_amc_and_one_question(db: Session) -> None:
    scanned(db)
    item = proposal_item(db)
    assert item.automation_level == "L2" and item.decision == "pending" and item.send_mode == "not_sent"
    text = item.draft_text
    assert len(text.split()) <= 180 and text.count("?") == 1 and "monthly" in text.lower()
    assert "tech amc" not in text.lower() and "$" not in text
    # every case study in the Business Profile still has placeholders: none may be cited
    assert item.matched_case_study_id == ""


def test_real_case_study_is_matched_when_available(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from core.knowledge_base import CaseStudy, KnowledgeBase

    cs = CaseStudy(id="cs_real", title="Store speed rescue", service_line="tech_amc", client_archetype="DTC brand",
                   problem="Slow checkout", solution="Removed blocking scripts", outcome_metric="Cut mobile load time under 1.8s", tags=["shopify"])
    monkeypatch.setattr(KnowledgeBase, "match_case_study", lambda self, *a, **k: cs)
    scanned(db)
    item = proposal_item(db)
    assert item.matched_case_study_id == "cs_real" and "1.8s" in item.draft_text


def test_validators_block_prices_and_missing_question() -> None:
    from pillar1_listings.jobs_flow.proposals import validate_proposal

    bad = validate_proposal(None, CID, "We can do it for $500. We also offer monthly maintenance.")
    codes = {v["code"] for v in bad.violations}
    assert {"price", "one_question"} <= codes
    two_q = validate_proposal(None, CID, "Your checkout is slow. We fix it and keep it healthy monthly. When can we start? Who owns it?")
    assert "one_question" in {v["code"] for v in two_q.violations}
    no_amc = validate_proposal(None, CID, "Your checkout is slow on mobile. We would fix the theme first. Could you share access?")
    assert "amc_upsell" in {v["code"] for v in no_amc.violations}


def test_manual_submit_creates_manual_send_and_is_idempotent(db: Session) -> None:
    from pillar1_listings.jobs_flow import proposals as prop

    scanned(db)
    item = proposal_item(db)
    with pytest.raises(ValueError):
        prop.mark_submitted(db, CID, item.id, "not a link")
    prop.approve_proposal(db, CID, item.id)
    copy = prop.copy_payload(db, CID, item.id)
    assert copy["send_mode"] == "manual" and copy["job_url"] and copy["submit_steps"]
    res = prop.mark_submitted(db, CID, item.id, "https://www.freelancer.com/projects/practice/proposals/1")
    db.commit()
    send = db.get(SendRecord, res["send_id"])
    assert send.send_mode == "manual" and send.live_url.endswith("/1") and send.idempotency_key == f"jobs:{item.id}:manual"
    assert db.get(OpportunityRecord, item.opportunity_id).status == "sent"
    dup = prop.mark_submitted(db, CID, item.id, "https://www.freelancer.com/projects/practice/proposals/1")
    assert dup["duplicate"] is True
    with pytest.raises(ValueError):
        prop.mark_submitted(db, CID, item.id, "https://www.freelancer.com/other")
    assert db.query(SendRecord).filter_by(inbox_item_id=item.id).count() == 1
    with pytest.raises(KeyError):
        prop.mark_submitted(db, OTHER, item.id, "https://x.test/1")


def test_status_updates_and_win_rate_math(db: Session) -> None:
    from pillar1_listings.jobs_flow import proposals as prop
    from pillar1_listings.jobs_flow.team_tasks import list_tasks

    scanned(db)
    ids = ["fl-90001", "fl-90002", "fl-90003", "fl-90007"]
    items = [proposal_item(db, e) for e in ids]
    for i, it in enumerate(items):
        prop.mark_submitted(db, CID, it.id, f"https://www.freelancer.com/p/{i}")
    o = [it.opportunity_id for it in items]
    prop.update_status(db, CID, o[0], "viewed")
    prop.update_status(db, CID, o[0], "interview")
    prop.update_status(db, CID, o[0], "hired", won_value=1200)
    prop.update_status(db, CID, o[1], "replied")
    prop.update_status(db, CID, o[2], "lost")
    db.commit()
    assert db.get(OpportunityRecord, o[0]).status == "won"
    assert db.get(OpportunityRecord, o[2]).status == "lost"
    with pytest.raises(ValueError):
        prop.update_status(db, CID, o[2], "hired")
    wr = prop.win_rates(db, CID)
    t = wr["total"]
    assert (t["submitted"], t["replied"], t["hired"], t["lost"], t["open"]) == (4, 2, 1, 1, 2)
    assert t["win_rate"] == 0.25 and t["reply_rate"] == 0.5 and t["won_value"] == 1200
    amc = next(s for s in wr["by_service"] if s["service"] == "tech_amc")
    assert amc["submitted"] >= 1
    assert sum(b["submitted"] for b in wr["by_budget_band"]) == 4
    tasks = list_tasks(db, CID, pillar="jobs", kind="review_request")
    assert len(tasks) == 1 and "review" in tasks[0]["details"]["template"]
    assert db.query(OutcomeRecord).filter_by(opportunity_id=o[0]).one().won_value == 1200


def test_profiles_stay_within_char_limits_and_need_approval(db: Session) -> None:
    from pillar1_listings.jobs_flow import profiles as prof

    for platform, spec in prof.PLATFORM_SPECS.items():
        p = prof.draft_profile(db, CID, platform, prefer_real=False)
        for fs in spec["fields"]:
            val = p["fields"][fs["key"]]
            if fs["kind"] == "text":
                assert 0 < len(val) <= fs["limit"], (platform, fs["key"], len(val))
                assert "\u2014" not in val and "[customize" not in val.lower()
            else:
                assert len(val) <= fs["limit"]
        assert not [v for v in p["violations"] if v["code"] in ("char_limit", "tag_limit")], (platform, p["violations"])
    fiverr = prof.list_profiles(db, CID)
    fv = next(x for x in fiverr if x["platform"] == "fiverr")
    kinds = {pk["kind"] for pk in fv["fields"]["packages"]}
    assert kinds == {"one-time", "monthly"} and all(pk["price"] == "" for pk in fv["fields"]["packages"])
    edited = prof.edit_profile(db, CID, "upwork", {"title": "x" * 90})
    assert any(v["code"] == "char_limit" for v in edited["violations"])
    with pytest.raises(ValueError):
        prof.approve_profile(db, CID, "upwork")
    prof.edit_profile(db, CID, "upwork", {"title": "Website speed and monthly support"})
    assert prof.approve_profile(db, CID, "upwork")["status"] == "approved"
    assert prof.mark_pasted(db, CID, "upwork")["send_mode"] == "manual"


def test_monthly_health_tasks_are_idempotent(db: Session) -> None:
    from datetime import UTC, datetime

    from pillar1_listings.jobs_flow.profiles import PLATFORM_SPECS, create_monthly_health_tasks
    from pillar1_listings.jobs_flow.team_tasks import complete_task, list_tasks

    now = datetime(2027, 1, 1, tzinfo=UTC)
    assert create_monthly_health_tasks(db, CID, now=now)["created"] == len(PLATFORM_SPECS)
    assert create_monthly_health_tasks(db, CID, now=now)["created"] == 0
    tasks = list_tasks(db, CID, pillar="jobs", kind="listing_health")
    done = complete_task(db, CID, tasks[0]["id"], checklist_done=["c0"])
    assert done["done"] and done["checklist"][0]["done"]
    assert list_tasks(db, OTHER, pillar="jobs") == []
