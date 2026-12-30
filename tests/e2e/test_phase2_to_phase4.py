"""Phase 2-4 tests: real connector resolution, golden eval gate, webhooks, suppression, case studies, money & autonomy."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from core.ai.eval import evaluate_all_helpers
from core.autonomy.service import toggle_auto_approve_rule
from core.connectors.factory import resolve_connector
from core.connectors.real import (
    ApolloRealConnector,
    FreelancerRealConnector,
    PostizRealConnector,
    WebSearchRealConnector,
    YouTubeRealConnector,
)
from core.connectors.registry import toggle_connection_mode
from core.db.connection import get_db
from core.db.models import CRMDeal, InboxItemRecord
from dashboard.api.main import create_app


def test_real_connector_factory_and_eval_helpers_gate(isolated_db: Session) -> None:
    # 1. Practice default -> switches cleanly to RealConnector once key saved in Connections
    toggle_connection_mode(
        isolated_db, client_id="humble_solutions", service="apollo", mode="real", config_updates={"APOLLO_API_KEY": "k1"}
    )
    toggle_connection_mode(
        isolated_db,
        client_id="humble_solutions",
        service="freelancer",
        mode="real",
        config_updates={"FREELANCER_OAUTH_TOKEN": "k2"},
    )
    toggle_connection_mode(
        isolated_db,
        client_id="humble_solutions",
        service="search_api",
        mode="real",
        config_updates={"BRAVE_SEARCH_API_KEY": "k3"},
    )
    toggle_connection_mode(
        isolated_db, client_id="humble_solutions", service="youtube", mode="real", config_updates={"YOUTUBE_API_KEY": "k4"}
    )
    toggle_connection_mode(
        isolated_db,
        client_id="humble_solutions",
        service="postiz",
        mode="real",
        config_updates={"POSTIZ_API_URL": "https://postiz.example/api", "POSTIZ_API_KEY": "k5"},
    )

    assert isinstance(resolve_connector(isolated_db, "humble_solutions", "apollo"), ApolloRealConnector)
    assert isinstance(resolve_connector(isolated_db, "humble_solutions", "freelancer"), FreelancerRealConnector)
    assert isinstance(resolve_connector(isolated_db, "humble_solutions", "search_api"), WebSearchRealConnector)
    assert isinstance(resolve_connector(isolated_db, "humble_solutions", "youtube"), YouTubeRealConnector)
    assert isinstance(resolve_connector(isolated_db, "humble_solutions", "postiz"), PostizRealConnector)

    # 2. Full 28-helper golden gate must pass >= 85% across all helpers
    report = evaluate_all_helpers(isolated_db, client_id="humble_solutions", prefer_real=False, pass_threshold=0.85)
    assert report["all_passed"] is True
    assert len(report["helpers"]) >= 28


def test_phase2_to_phase4_webhooks_suppression_money_and_autonomy(isolated_db: Session) -> None:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: isolated_db
    client = TestClient(app)

    # 1. Outbound reply unsubscribe -> global suppression entry
    unsub_res = client.post(
        "/api/webhooks/outbound-reply",
        json={
            "client_id": "assignxperts",
            "sender_email": "optout@meridianclinics.example",
            "company_name": "Meridian Clinics",
            "reply_text": "Please unsubscribe me and remove from future emails.",
        },
    )
    assert unsub_res.status_code == 200
    assert unsub_res.json()["category"] == "unsubscribe"
    assert unsub_res.json()["suppressed"] is True

    supp_list = client.get("/api/suppression?entity_id=assignxperts").json()
    assert any(x["email"] == "optout@meridianclinics.example" for x in supp_list)

    # 2. Interested reply -> auto-creates CRM deal
    int_res = client.post(
        "/api/webhooks/outbound-reply",
        json={
            "client_id": "assignxperts",
            "sender_email": "coo@thameslogistics.example",
            "company_name": "Thames Logistics",
            "reply_text": "Interested! Happy to book a 12-min walkthrough Thursday.",
        },
    )
    assert int_res.status_code == 200
    assert int_res.json()["category"] == "interested"
    assert int_res.json()["deal_id"] is not None

    # 3. Document vault & shop visits
    doc_res = client.post(
        "/api/documents",
        json={
            "entity_id": "humble_solutions",
            "doc_type": "msme",
            "label": "Udyam MSME Registration",
            "turnover_inr": 4500000,
        },
    )
    assert doc_res.status_code == 200

    visit_res = client.post(
        "/api/offline/visits",
        json={
            "entity_id": "humble_solutions",
            "shop_name": "Sector 17 Bakery",
            "area": "Chandigarh",
            "visit_status": "interested",
        },
    )
    assert visit_res.status_code == 200
    assert len(client.get("/api/offline/visits?entity_id=humble_solutions").json()) >= 1

    # 4. Money overview & Won Case Study generation
    won_deal = CRMDeal(
        entity_id="humble_solutions",
        company_entity="Humble Solutions",
        source_pillar="Pillar 1",
        company_name="Apex Storefront UK",
        deal_value=3200.0,
        mrr=850.0,
        stage="Won",
        notes="Cut mobile LCP from 4.7s to 1.8s and onboarded monthly AMC.",
    )
    isolated_db.add(won_deal)
    isolated_db.commit()
    isolated_db.refresh(won_deal)

    money = client.get("/api/money/overview?entity_id=humble_solutions").json()
    assert money["one_time_won_usd"] >= 3200.0
    assert money["active_mrr_usd"] >= 850.0

    cs_res = client.post(f"/api/case-studies/from-deal/{won_deal.id}?entity_id=humble_solutions")
    assert cs_res.status_code == 200
    assert "Apex Storefront UK" in cs_res.json()["title"]

    # 5. Telegram webhook approve + Phase 4 autonomy gate (< 20 samples blocked, >= 90% over 20 unlocked)
    from core.integrations.telegram_bot import sign_callback
    from core.team.service import seed_practice_team, teammate_for_role
    from core.team.telegram import PRACTICE_SECRET

    seed_practice_team(isolated_db)
    isolated_db.commit()
    reviewer = teammate_for_role(isolated_db, "humble_solutions", "content_communities")
    assert reviewer is not None
    chat_id = int(reviewer.telegram_chat_id)
    approval_id = cs_res.json()["approval_id"]
    # Unsigned callbacks remain rejected.
    unsigned_res = client.post("/api/webhooks/telegram", json={"callback_query": {"data": f"approve:{approval_id}"}})
    assert unsigned_res.status_code == 200
    assert unsigned_res.json()["ok"] is False

    signed = sign_callback("approve", f"ib.{approval_id}", PRACTICE_SECRET, chat_id=chat_id)
    tg_res = client.post(
        "/api/webhooks/telegram",
        json={
            "callback_query": {
                "id": "cbq-e2e",
                "data": signed,
                "from": {"id": chat_id},
                "message": {"message_id": 1, "chat": {"id": chat_id}},
            }
        },
    )
    assert tg_res.status_code == 200
    assert tg_res.json()["approval_id"] == approval_id

    blocked = client.post(
        "/api/autonomy/toggle",
        json={"entity_id": "humble_solutions", "workflow": "jobs_find_check", "enabled": True},
    )
    assert blocked.status_code == 400

    # Add 20 first-try approved Jobs items -> unlocks >= 90% threshold
    for idx in range(20):
        isolated_db.add(
            InboxItemRecord(
                pillar="jobs",
                client_id="humble_solutions",
                platform="upwork",
                title=f"High-fit item {idx}",
                draft_text="Proposal copy",
                decision="approved",
            )
        )
    isolated_db.commit()

    unlocked = toggle_auto_approve_rule(isolated_db, client_id="humble_solutions", workflow="jobs_find_check", enabled=True)
    assert unlocked["enabled"] is True

    # 6. Weekly learning loop -> stage & approve suggestion
    isolated_db.add(
        InboxItemRecord(
            pillar="communities",
            client_id="humble_solutions",
            platform="reddit",
            title="Show HN weekend tool",
            draft_text="Unneeded draft",
            reason="Show HN non-buyer trap",
            decision="rejected",
        )
    )
    isolated_db.commit()
    learn_res = client.post("/api/learning/run?entity_id=humble_solutions")
    assert learn_res.status_code == 200
    assert learn_res.json()["created_count"] >= 1
