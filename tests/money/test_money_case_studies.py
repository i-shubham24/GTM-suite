"""Case-study drafts: only real numbers from the deal, placeholders block approval, honest publish hand-off."""

from __future__ import annotations

import pytest
from money_helpers import CID, OTHER, add_deal
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.crm.service import update_deal_stage
from core.db.models import InboxItemRecord
from core.money.case_studies import (
    approve_case_study,
    check_case_study,
    draft_case_study,
    grounding_for,
    list_case_studies,
    mark_case_study_published,
)
from core.workflow.validators import extract_numbers

NOTES = (
    "Their Shopify store was slow on mobile and losing checkouts. "
    "We rebuilt the theme and moved scripts off the checkout. "
    "Mobile LCP went from 4.7s to 1.8s. Invoice total $3,200 paid upfront."
)


def test_draft_on_win_uses_only_real_numbers(db: Session) -> None:
    deal = add_deal(db, company_name="Apex Storefront", stage="Proposal", deal_value=3200, mrr=850, notes=NOTES)
    update_deal_stage(db, deal.id, stage="Won")
    item = db.scalars(select(InboxItemRecord).where(InboxItemRecord.source_ref == f"case_study:{deal.id}")).one()
    assert item.decision == "pending" and item.task_key == "case_studies" and item.automation_level in ("L1", "L2")
    text = item.draft_text
    assert "4.7s" in text and "1.8s" in text
    assert "3,200" not in text and "3200" not in text and "850" not in text  # invoice values never copied in
    assert "Apex Storefront" not in text  # not named without approval in the notes
    allowed = set(extract_numbers(grounding_for(deal)))
    assert set(extract_numbers(text)) <= allowed
    assert check_case_study(text, grounding_for(deal)) == []
    assert "\u2014" not in text
    # Idempotent per deal.
    assert draft_case_study(db, CID, deal.id).id == item.id
    with pytest.raises(KeyError):
        draft_case_study(db, OTHER, deal.id)


def test_invented_numbers_and_placeholders_are_blocked(db: Session) -> None:
    deal = add_deal(db, company_name="Bravo Labs", stage="Won", notes="We set up their help desk. Tickets answered within 2 hours.")
    item = draft_case_study(db, CID, deal.id)
    db.commit()
    g = grounding_for(deal)
    assert [v["code"] for v in check_case_study("Revenue grew 300% in a month.", g)] == ["invented_number"]
    assert "placeholder" in [v["code"] for v in check_case_study("Result: [insert metric here].", g)]
    with pytest.raises(ValueError, match="Blocked"):
        approve_case_study(db, CID, item.id, edited_text=item.draft_text + "\n\nThey saved [insert metric] every week.")
    with pytest.raises(ValueError, match="Blocked"):
        approve_case_study(db, CID, item.id, edited_text=item.draft_text + "\n\nSales went up 45% overnight.")
    still = db.get(InboxItemRecord, item.id)
    assert still.decision == "pending"


def test_approve_marks_ready_to_publish_without_sending(db: Session) -> None:
    deal = add_deal(db, company_name="Cobalt Health", stage="Won", notes="Ok to name. Their booking site kept crashing. We moved it to managed hosting.")
    item = draft_case_study(db, CID, deal.id)
    assert "Cobalt Health" in item.draft_text  # naming approved in the notes
    res = approve_case_study(db, CID, item.id)
    assert res["status"] == "ready_to_publish" and res["send_mode"] == "not_sent" and res["decision"] == "handed_off"
    with pytest.raises(ValueError):
        mark_case_study_published(db, CID, item.id, live_url="not a link")
    pub = mark_case_study_published(db, CID, item.id, live_url="https://humblesolutions.test/work/cobalt")
    assert pub["status"] == "published" and pub["send_mode"] == "manual"
    assert list_case_studies(db, CID)[0]["live_url"] == "https://humblesolutions.test/work/cobalt"
    assert list_case_studies(db, OTHER) == []
