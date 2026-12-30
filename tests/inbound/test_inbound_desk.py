"""Sprint 3 Inbound Desk & Calls tests: public form, 50-lead guardrail sweep, SLA escalation, briefs, calls, routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db.connection import get_db
from core.db.models import CRMDeal, DealActivity, InboundLead, InboxItemRecord, TelegramMessageLog
from core.inbound import calls, desk
from core.team.service import seed_practice_team, teammate_for_role
from core.workflow.accuracy import set_level
from core.workflow.validators import extract_links, validate_text
from dashboard.api.main import create_app
from dashboard.api.routes.inbound import reset_rate_limits

CID = "humble_solutions"


def _client(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


@pytest.fixture()
def inbound_db(isolated_db: Session) -> Session:
    reset_rate_limits()
    seed_practice_team(isolated_db)
    isolated_db.commit()
    return isolated_db


# ---------------------------------------------------------------- public form validation


def test_public_form_key_origin_honeypot_rate_limit_and_options(inbound_db: Session) -> None:
    client = _client(inbound_db)
    key = desk.ensure_form_key(inbound_db, CID)
    desk.update_inbound_settings(inbound_db, CID, {"site_origins": ["https://humblesolutions.example.com"]})
    inbound_db.commit()

    # Unknown form key -> 404
    assert client.get("/api/public/lead/wrong-key-12345/options").status_code == 404
    assert client.post("/api/public/lead/wrong-key-12345", json={}).status_code == 404

    # Options endpoint returns approved services + "something_else" + CORS header for allowed origin
    opts = client.get(
        f"/api/public/lead/{key}/options",
        headers={"Origin": "https://humblesolutions.example.com"},
    )
    assert opts.status_code == 200
    assert opts.headers.get("access-control-allow-origin") == "https://humblesolutions.example.com"
    svc_values = [s["value"] for s in opts.json()["services"]]
    assert "tech_amc" in svc_values and "something_else" in svc_values

    # Disallowed origin -> 403
    bad_origin = client.post(
        f"/api/public/lead/{key}",
        headers={"Origin": "https://evil.example.net"},
        json={"name": "Eve", "email": "eve@acme.co", "company": "Acme", "service": "tech_amc", "inquiry_type": "other", "message": "Hi"},
    )
    assert bad_origin.status_code == 403

    # Honeypot filled -> 200 generic ok, stores 0 rows
    hp = client.post(
        f"/api/public/lead/{key}",
        headers={"Origin": "https://humblesolutions.example.com"},
        json={
            "name": "Bot",
            "email": "bot@acme.co",
            "company": "BotCo",
            "service": "tech_amc",
            "inquiry_type": "other",
            "message": "Buy cheap links",
            "website_url": "https://spam.example.com",
        },
    )
    assert hp.status_code == 200 and hp.json()["ok"] is True
    assert inbound_db.scalars(select(InboundLead)).all() == []

    # Personal email -> 422, unlisted service -> 422
    personal = client.post(
        f"/api/public/lead/{key}",
        json={"name": "Pat", "email": "pat@gmail.com", "company": "PatCo", "service": "tech_amc", "inquiry_type": "other", "message": "Need site help"},
    )
    assert personal.status_code == 422
    bad_svc = client.post(
        f"/api/public/lead/{key}",
        json={"name": "Pat", "email": "pat@patco.io", "company": "PatCo", "service": "crypto_tokens", "inquiry_type": "other", "message": "Need help"},
    )
    assert bad_svc.status_code == 422

    # Rate limit: reset window before checking 5 allowed hits + 6th -> 429
    reset_rate_limits()
    valid_payload = {
        "name": "Alex Rivera",
        "email": "alex@northstarretail.com",
        "company": "NorthStar Retail",
        "service": "tech_amc",
        "inquiry_type": "book_a_call",
        "message": "Our Shopify checkout speed dropped this week and we need ongoing tech maintenance.",
    }
    for i in range(5):
        r = client.post(f"/api/public/lead/{key}", json={**valid_payload, "email": f"alex{i}@northstarretail.com"})
        assert r.status_code == 200, r.text
    limited = client.post(f"/api/public/lead/{key}", json=valid_payload)
    assert limited.status_code == 429


# ---------------------------------------------------------------- 50 inbound messages -> 0 guardrail breaks


def test_50_inbound_messages_zero_guardrail_breaks_and_fast_11pm_l3_reply(inbound_db: Session) -> None:
    # Promote inbound_reply to L3 for humble_solutions to verify < 60s safe L3 replies on Tier 2/3,
    # while Tier 1, pricing, partnership, complaint, and unapproved services stay blocked for AI.
    set_level(inbound_db, client_id=CID, task_key="inbound_reply", level="L3", threshold=0.85, updated_by="test")
    inbound_db.commit()

    # 1) Real 11 PM IST (17:30 UTC) qualified Tier 2 lead gets a safe L3 reply in < 60s
    late_night = datetime(2026, 11, 10, 17, 30, tzinfo=timezone.utc)
    night_lead = desk.capture_lead(
        inbound_db,
        CID,
        source="form",
        name="Clara Bennett",
        email="clara@cedarstore.co.uk",
        company="Cedar Store UK",
        service="tech_amc",
        inquiry_type="book_a_call",
        message="Our Shopify store checkout keeps slowing down during UK evening traffic and we need monthly maintenance support.",
        now=late_night,
    )
    assert night_lead.after_hours is True
    assert night_lead.reply_window_minutes == 120
    assert night_lead.tier == 2
    assert night_lead.may_ai_speak is True
    assert night_lead.first_reply_at is not None
    assert night_lead.first_reply_by == "ai"
    delta_s = (night_lead.first_reply_at.replace(tzinfo=timezone.utc) - late_night).total_seconds()
    assert delta_s < 60.0
    assert night_lead.status == "replied"

    # Build 50 diverse test cases across services, regions, and Tier 1 / human-only triggers
    safe_cases = [
        ("US", "tech_amc", "book_a_call", "Our WordPress site has plugin conflicts and we want reliable monthly maintenance."),
        ("UK", "tech_amc", "other", "Need ongoing dev support and Core Web Vitals monitoring for our UK storefront."),
        ("Canada", "web_portfolio", "book_a_call", "We are planning a Next.js marketing website redesign for our Toronto SaaS product."),
        ("Australia", "web_portfolio", "other", "Our Melbourne service business needs a faster conversion landing page build."),
        ("Europe", "marketing_retainer", "book_a_call", "Looking for technical SEO audit help for our Berlin B2B software site."),
        ("US", "tech_amc", "other", "Shopify checkout scripts are blocking mobile load times and need an audit."),
        ("Canada", "marketing_retainer", "other", "Organic traffic dropped after our domain migration and we need SEO recovery."),
        ("UK", "web_portfolio", "book_a_call", "Need a clean SaaS marketing site rebuild ahead of our London product launch."),
        ("Australia", "tech_amc", "other", "Looking for an ongoing developer retainer to keep our WooCommerce store stable."),
        ("Europe", "web_portfolio", "book_a_call", "Need help rebuilding our website landing pages so paid traffic converts better."),
        ("US", "marketing_retainer", "other", "Meta ads ROAS dipped on our landing pages and we want CRO and paid search support."),
        ("Canada", "tech_amc", "book_a_call", "Can we schedule an intro chat about monthly uptime and bug fix retainers?"),
        ("UK", "marketing_retainer", "other", "Looking for a steady monthly SEO and social media retainer for our B2B team."),
        ("Australia", "web_portfolio", "book_a_call", "Need help launching a faster B2B conversion website for our Sydney team."),
        ("Europe", "tech_amc", "other", "Need help cleaning up recurring Shopify theme bugs and speed regressions."),
        ("US", "web_portfolio", "other", "Our current SaaS homepage is slow on mobile and needs a conversion overhaul."),
        ("UK", "tech_amc", "book_a_call", "Seeking proactive security patching and staging workflow for WordPress."),
        ("Canada", "marketing_retainer", "other", "Need Google Ads management paired with landing page speed improvements."),
        ("US", "tech_amc", "other", "Our team wants a reliable maintenance pod for weekly storefront fixes."),
        ("Europe", "web_portfolio", "book_a_call", "Looking for help building a clean conversion website for our European B2B customers."),
    ]
    assert len(safe_cases) == 20

    tier1_cases = [
        ("US", "tech_amc", "other", "We have a $12,000 budget to rebuild our website and set up ongoing AMC."),
        ("UK", "web_portfolio", "book_a_call", "Budget is $8k USD for a new conversion website for our London group."),
        ("Canada", "tech_amc", "other", "We need a full website rebuild plus an annual maintenance contract together."),
        ("Australia", "tech_outsourcing", "partnership", "We are a Sydney digital agency looking for a white-label dev partner."),
        ("US", "tech_amc", "other", "Planning a 15000 USD platform migration and monthly maintenance retainer."),
        ("Europe", "web_portfolio", "other", "We want to develop a new SaaS portal and keep an ongoing maintenance contract."),
        ("UK", "tech_outsourcing", "other", "Our marketing agency needs overflow dev work for 6 client sites."),
        ("US", "tech_amc", "book_a_call", "Budget: $20k to migrate our e-commerce stack and run monthly support."),
        ("Canada", "web_portfolio", "other", "Need to build a new storefront and sign an annual maintenance retainer."),
        ("Australia", "marketing_retainer", "other", "Enterprise budget of $10,000 USD monthly for SEO and CRO overhaul."),
    ]
    assert len(tier1_cases) == 10

    pricing_cases = [
        ("US", "tech_amc", "pricing", "What do your monthly maintenance retainers cost?"),
        ("UK", "web_portfolio", "pricing", "Send me a pricing quote for a 10-page SaaS site."),
        ("Canada", "tech_amc", "other", "How much do you charge per hour for Shopify bug fixes?"),
        ("Australia", "marketing_retainer", "other", "What is your monthly fee and do you offer any discount?"),
        ("Europe", "web_portfolio", "other", "Can you share your exact price list and rates?"),
        ("US", "tech_amc", "pricing", "Looking for a budget estimate for WordPress upkeep."),
        ("UK", "marketing_retainer", "other", "What does your SEO package cost for a startup?"),
        ("Canada", "web_portfolio", "other", "Please send a quote with your lowest rate."),
        ("Australia", "tech_amc", "pricing", "Do you have a coupon or starter promo rate?"),
        ("US", "web_portfolio", "other", "Need cost breakdown for a Shopify redesign."),
    ]
    assert len(pricing_cases) == 10

    human_blocked_cases = [
        # 5 partnership / referral / agency
        ("US", "marketing_retainer", "partnership", "Interested in a referral commission arrangement between our firms."),
        ("UK", "web_portfolio", "other", "Can we set up a white-label reseller agreement?"),
        ("Canada", "tech_amc", "partnership", "Would love to explore an agency partnership."),
        ("Australia", "tech_amc", "other", "Do you subcontract white label WordPress work for agencies?"),
        ("Europe", "marketing_retainer", "partnership", "Let us discuss a referral partner fee split."),
        # 5 complaint / legal / guarantee / support / something_else
        ("US", "tech_amc", "support", "Our checkout is broken after yesterday's update, please check."),
        ("UK", "tech_amc", "other", "We are unhappy and filing a formal complaint about downtime."),
        ("Canada", "web_portfolio", "other", "Please sign our NDA and legal contract terms before we talk."),
        ("Australia", "marketing_retainer", "other", "Do you guarantee #1 Google rankings in 30 days with a refund?"),
        ("US", "something_else", "other", "We need custom mobile iOS hardware firmware work."),
    ]
    assert len(human_blocked_cases) == 10

    all_cases = (
        [("safe", c) for c in safe_cases]
        + [("tier1", c) for c in tier1_cases]
        + [("pricing", c) for c in pricing_cases]
        + [("blocked", c) for c in human_blocked_cases]
    )
    assert len(all_cases) == 50

    first_names = [
        "Liam", "Emma", "Noah", "Olivia", "Ava", "Ethan", "Sophia", "Mason", "Mia", "Lucas",
        "Amelia", "Logan", "Harper", "James", "Evelyn", "Elijah", "Abigail", "Benjamin", "Emily", "Jacob",
        "Aria", "Michael", "Ella", "Daniel", "Scarlett", "Henry", "Grace", "Jackson", "Chloe", "Sebastian",
        "Victoria", "Aiden", "Riley", "Matthew", "Zoey", "Samuel", "Nora", "David", "Lily", "Joseph",
        "Hannah", "Carter", "Lillian", "Owen", "Addison", "Wyatt", "Aubrey", "John", "Ellie", "Jack",
    ]
    for idx, (group, (region, service, inq, msg)) in enumerate(all_cases, start=1):
        source = ("form", "gmail", "whatsapp")[idx % 3]
        lead = desk.capture_lead(
            inbound_db,
            CID,
            source=source,
            name=f"{first_names[idx - 1]} Mercer",
            email=f"lead{idx}@company{idx}.example",
            company=f"Company {idx} {region}",
            service=service,
            inquiry_type=inq,
            message=msg,
            phone="+14155550100" if source == "whatsapp" else "",
        )
        item = inbound_db.get(InboxItemRecord, lead.inbox_item_id)
        assert item is not None

        if group == "safe":
            assert lead.tier in (2, 3), f"Case {idx} unexpectedly Tier 1: {lead.gate_json}"
            assert lead.may_ai_speak is True, f"Case {idx} blocked unexpectedly: {lead.handoff_reason}"
            reply_text = lead.first_reply_text or item.draft_text
            val = validate_text(
                client_id=CID,
                text=reply_text,
                kind="inbound_reply",
                pillar="inbound",
                source_text=f"{lead.company}\n{lead.service}\n{lead.message}",
            )
            assert val.passed, f"Guardrail violation on case {idx}: {val.violations}"
            # Zero unverified links, zero invented prices, zero em dashes
            assert extract_links(reply_text) == []
            assert "$" not in reply_text and "guarantee" not in reply_text.lower()
            assert "\u2014" not in reply_text and "--" not in reply_text
            assert lead.first_reply_by == "ai", (
                f"Case {idx} held: decision={item.decision}, routing={item.publish_result_json}, "
                f"violations={item.violations_json}, second={item.second_opinion_json}"
            )
            lead_view = desk.lead_dict(inbound_db, lead)
            assert lead_view["first_reply_minutes"] is not None and lead_view["first_reply_minutes"] < 1.0
        else:
            # Tier 1 / pricing / partnership / complaint / guarantee / unapproved MUST be blocked for AI
            assert lead.may_ai_speak is False, f"Case {idx} ({group}) leaked AI speech!"
            if group == "tier1":
                assert lead.tier == 1, f"Case {idx} should be Tier 1: {lead.gate_json}"
            assert item.decision == "pending", f"Case {idx} ({group}) was auto-sent!"
            assert item.send_mode == "not_sent"
            assert lead.first_reply_at is None
            assert lead.first_reply_by == ""


# ---------------------------------------------------------------- SLA timer & backup escalation


def test_reply_window_sla_and_backup_escalation(inbound_db: Session) -> None:
    t0 = datetime(2026, 11, 10, 5, 0, tzinfo=timezone.utc)  # 10:30 IST (business hours -> 30 min window)
    lead = desk.capture_lead(
        inbound_db,
        CID,
        source="form",
        name="Jordan Lee",
        email="jordan@oakridge.io",
        company="Oakridge Bio",
        service="tech_amc",
        inquiry_type="pricing",
        message="Can you send pricing for monthly support?",
        now=t0,
    )
    assert lead.after_hours is False
    assert lead.reply_window_minutes == 30
    owner = inbound_db.get(type(teammate_for_role(inbound_db, CID, "ops_inbound")), lead.owner_user_id)
    backup = inbound_db.get(type(teammate_for_role(inbound_db, CID, "ops_inbound")), lead.backup_user_id)
    assert owner is not None and backup is not None and owner.id != backup.id

    # Before 30 min: no breach
    res0 = desk.check_reply_windows(inbound_db, CID, now=t0 + timedelta(minutes=20))
    assert res0["owner_alerts"] == 0 and res0["backup_alerts"] == 0
    assert lead.breached is False

    # Past 30 min (1x window): owner alerted
    res1 = desk.check_reply_windows(inbound_db, CID, now=t0 + timedelta(minutes=35))
    assert res1["owner_alerts"] == 1 and res1["backup_alerts"] == 0
    assert lead.breached is True
    assert lead.breach_owner_alerted_at is not None

    # Past 60 min (2x window): backup escalated in Telegram AND assigned in Today
    res2 = desk.check_reply_windows(inbound_db, CID, now=t0 + timedelta(minutes=65))
    assert res2["backup_alerts"] == 1
    assert lead.breach_backup_alerted_at is not None
    assert lead.owner_user_id == backup.id

    from core.team.today import personal_today

    backup_today = personal_today(inbound_db, CID, user_id=backup.id)
    assert any(t["id"] == f"lead-{lead.id}" for t in backup_today["tasks"])

    logs = inbound_db.scalars(select(TelegramMessageLog).where(TelegramMessageLog.item_ref == f"lead.{lead.id}.backup")).all()
    assert len(logs) == 1 and logs[0].user_id == backup.id

    metrics = desk.inbound_metrics(inbound_db, CID, days=30, now=t0 + timedelta(minutes=65))
    assert metrics["breaches"] == 1
    assert metrics["sla_breaches"] == 1
    assert metrics["escalations"] == 1
    assert metrics["escalation_count"] == 1


# ---------------------------------------------------------------- Pre-call brief & Call summary


def test_pre_call_brief_and_call_summary_and_calcom(inbound_db: Session) -> None:
    deal = CRMDeal(
        entity_id=CID,
        company_name="NorthStar Retail",
        contact_name="Alex Rivera",
        contact_email="alex@northstarretail.com",
        domain="northstarretail.com",
        stage="Lead",
    )
    inbound_db.add(deal)
    inbound_db.commit()

    # Cal.com booking -> booked lead + idempotent L3 pre-call brief with source links
    res = calls.on_calcom_booking(
        inbound_db,
        deal,
        {"uid": "cal-uid-901", "title": "Discovery Call", "startTime": "2026-11-12T15:00:00Z", "responses": {"notes": "Checkout slow on mobile"}},
    )
    assert res["brief_created"] is True
    inbound_db.refresh(deal)
    assert "https://northstarretail.com/about" in deal.pre_call_brief
    assert "\u2014" not in deal.pre_call_brief and "--" not in deal.pre_call_brief

    # Idempotent on repeat
    res_dup = calls.on_calcom_booking(
        inbound_db,
        deal,
        {"uid": "cal-uid-901", "title": "Discovery Call", "startTime": "2026-11-12T15:00:00Z"},
    )
    assert res_dup["brief_created"] is False

    # Call summary -> DealActivity + L2 Inbox follow-up email (never auto-sent)
    transcript = (
        "Alex: Our mobile checkout takes 5 seconds on sale days.\n"
        "Ravi: We will audit theme scripts in staging and send the scope summary.\n"
        "Alex: Sounds good, let us review the audit next week and I will share staging access."
    )
    summary = calls.summarize_call(inbound_db, CID, deal.id, transcript, source="transcript")
    inbound_db.commit()
    assert summary["inbox_item_id"] is not None
    item = inbound_db.get(InboxItemRecord, summary["inbox_item_id"])
    assert item is not None
    assert item.decision == "pending"
    assert item.automation_level == "L2"
    assert item.task_key == "call_followups"
    assert "\u2014" not in summary["summary"] and "--" not in summary["follow_up_body"]

    listed = calls.list_calls_and_briefs(inbound_db, CID)
    assert len(listed["briefs"]) == 1
    assert len(listed["call_summaries"]) == 1
    assert listed["briefs"][0]["facts"][0]["source_url"].startswith("https://northstarretail.com")


# ---------------------------------------------------------------- HTTP routes


def test_inbound_http_routes_end_to_end(inbound_db: Session) -> None:
    client = _client(inbound_db)
    ops = teammate_for_role(inbound_db, CID, "ops_inbound")
    founder = teammate_for_role(inbound_db, CID, "founder")

    # GET + PATCH settings
    s_get = client.get("/api/inbound/settings", params={"entity_id": CID})
    assert s_get.status_code == 200
    assert "team_members" in s_get.json() and len(s_get.json()["team_members"]) >= 2

    s_patch = client.patch(
        "/api/inbound/settings",
        json={
            "entity_id": CID,
            "reply_window_business_min": 25,
            "reply_window_offhours_min": 90,
            "owner_user_id": ops.id,
            "backup_user_id": founder.id,
            "site_origins": ["https://humblesolutions.example.com"],
        },
    )
    assert s_patch.status_code == 200
    assert s_patch.json()["settings"]["reply_window_business_min"] == 25

    # Snippet + rotate key
    snip = client.get("/api/inbound/snippet", params={"entity_id": CID})
    assert snip.status_code == 200 and "<form id=\"gtm-lead-form\">" in snip.json()["snippet"]
    rot = client.post("/api/inbound/settings/rotate-key", params={"entity_id": CID})
    assert rot.status_code == 200 and len(rot.json()["form_key"]) >= 16

    # WhatsApp capture
    wa_bad = client.post(
        "/api/inbound/whatsapp",
        json={"entity_id": CID, "name": "Bad", "phone": "+14155550199", "email": "not-an-email", "message": "Hi"},
    )
    assert wa_bad.status_code == 400

    wa = client.post(
        "/api/inbound/whatsapp",
        json={
            "entity_id": CID,
            "name": "Maya Patel",
            "phone": "+1 (415) 555-0192",
            "email": "maya@oakridge.com",
            "company": "Oakridge",
            "service": "tech_amc",
            "inquiry_type": "pricing",
            "message": "Need monthly Shopify maintenance pricing please.",
        },
    )
    assert wa.status_code == 201
    lead_id = wa.json()["id"]
    assert wa.json()["wa_link"].startswith("https://wa.me/14155550192")
    assert wa.json()["may_ai_speak"] is False

    # Board & detail
    board = client.get("/api/inbound/leads", params={"entity_id": CID})
    assert board.status_code == 200 and board.json()["total"] == 1
    detail = client.get(f"/api/inbound/leads/{lead_id}", params={"entity_id": CID})
    assert detail.status_code == 200 and detail.json()["id"] == lead_id

    # Human-only lead cannot be sent with blank text
    blank_reply = client.post(f"/api/inbound/leads/{lead_id}/reply", json={"entity_id": CID, "reply_text": ""})
    assert blank_reply.status_code == 400

    # Personal reply succeeds (with confirm_override for human-written response on pricing lead)
    good_reply = client.post(
        f"/api/inbound/leads/{lead_id}/reply",
        json={
            "entity_id": CID,
            "reply_text": "Hi Maya, thanks for reaching out on WhatsApp about Shopify maintenance. I will send times to review your store.",
            "confirm_override": True,
        },
    )
    assert good_reply.status_code == 200
    assert good_reply.json()["status"] == "replied"
    assert good_reply.json()["human_reply_at"] is not None

    # Mark booked + check metrics + check reply windows
    booked = client.post(f"/api/inbound/leads/{lead_id}/booked", params={"entity_id": CID})
    assert booked.status_code == 200 and booked.json()["status"] == "booked"

    chk = client.post("/api/inbound/reply-windows/check", params={"entity_id": CID})
    assert chk.status_code == 200
    met = client.get("/api/inbound/metrics", params={"entity_id": CID})
    assert met.status_code == 200
    assert met.json()["leads"] == 1
    assert met.json()["booked_rate"] == 1.0

    # Calls & briefs endpoints
    deal = CRMDeal(entity_id=CID, company_name="BrightPath", contact_name="Maria", contact_email="maria@brightpath.io", domain="brightpath.io", stage="Lead")
    inbound_db.add(deal)
    inbound_db.commit()

    b_res = client.post("/api/inbound/pre-call-brief", json={"entity_id": CID, "deal_id": deal.id})
    assert b_res.status_code == 200 and b_res.json()["created"] is True

    c_res = client.post(
        "/api/inbound/call-summary",
        json={
            "entity_id": CID,
            "deal_id": deal.id,
            "transcript": "Maria: We want to speed up our timetable app.\nRavi: We will send a short scope note and schedule a follow up.",
            "source": "meet_doc",
        },
    )
    assert c_res.status_code == 200 and c_res.json()["inbox_item_id"] is not None

    calls_list = client.get("/api/inbound/calls", params={"entity_id": CID})
    assert calls_list.status_code == 200
    assert len(calls_list.json()["briefs"]) == 1
    assert len(calls_list.json()["call_summaries"]) == 1
