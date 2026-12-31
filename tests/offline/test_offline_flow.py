"""Offline & Partners: QR campaigns + attribution, shop scoring + route, visit log -> deal, wa.me, referrals, agencies."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest
from offline_helpers import CID, LANDING, NOW, OTHER, enable_offline, grocery, setup_landing, shop_id
from sqlalchemy.orm import Session

from core.db.models import CRMDeal, InboundLead, OutboundLead, OutcomeRecord, SendRecord, ShopVisitLog


# ---------------------------------------------------------------- QR


def test_qr_campaign_png_scan_and_attribution(db: Session) -> None:
    from pillar6_offline import qr

    setup_landing(db)
    with pytest.raises(ValueError):
        qr.create_campaign(db, CID, {"name": ""})
    row = qr.create_campaign(db, CID, {"name": "Visiting cards Jan 2027", "owner": "founder"})
    db.commit()
    cfg = row.config_json
    assert cfg["utm_campaign"] == "visiting-cards-jan-2027" and cfg["landing_url"] == LANDING
    q = parse_qs(urlsplit(cfg["tracked_url"]).query)
    assert q["utm_source"] == ["qr"] and q["utm_medium"] == ["offline"] and q["utm_campaign"] == ["visiting-cards-jan-2027"]
    with pytest.raises(ValueError):
        qr.create_campaign(db, CID, {"name": "Visiting cards Jan 2027"})  # same utm_campaign
    png = qr.qr_png(db, CID, row.id)
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 200
    with pytest.raises(KeyError):
        qr.qr_png(db, OTHER, row.id)
    target = qr.log_scan(db, row.query, ip="1.2.3.4", user_agent="phone", now=NOW)
    assert target == cfg["tracked_url"]
    qr.log_scan(db, row.query, ip="1.2.3.4", now=NOW)
    qr.log_scan(db, row.query, ip="5.6.7.8", now=NOW)
    assert qr.log_scan(db, "nosuch1", ip="1.2.3.4") is None
    assert qr.log_scan(db, "../../x", ip="1.2.3.4") is None
    scans = [o for o in db.query(OutcomeRecord).filter_by(client_id=CID).all() if (o.metadata_json or {}).get("kind") == "qr_scan"]
    assert len(scans) == 3 and all(s.metadata_json["ip_hash"] and "1.2.3.4" not in s.metadata_json["ip_hash"] for s in scans)
    # Attribution: an inbound lead with the same utm_campaign that booked.
    db.add(InboundLead(client_id=CID, source="form", contact_name="Asha", company="Asha Bakery", status="booked",
                       metadata_json={"utm_campaign": "visiting-cards-jan-2027"}))
    db.add(CRMDeal(entity_id=CID, company_name="Walk-in Co", source_detail="utm_campaign=visiting-cards-jan-2027", cal_booking_uid="cal-1"))
    db.add(InboundLead(client_id=OTHER, source="form", contact_name="X", status="booked", metadata_json={"utm_campaign": "visiting-cards-jan-2027"}))
    db.commit()
    d = qr.campaign_dict(db, row)
    assert d["scans"] == 3 and d["unique_scans"] == 2 and d["leads"] == 1 and d["deals"] == 1 and d["bookings"] == 2
    # Paused campaign: no redirect, nothing logged.
    qr.set_active(db, CID, row.id, False)
    assert qr.log_scan(db, row.query, ip="9.9.9.9") is None
    assert qr.list_campaigns(db, OTHER) == []


def test_qr_rate_limit() -> None:
    from pillar6_offline import qr

    qr.reset_rate_limits()
    verdicts = [qr.rate_check("ip:code", now=100.0 + i) for i in range(qr.HARD_LIMIT + 1)]
    assert verdicts[0] == "ok" and verdicts[qr.COUNT_LIMIT] == "uncounted" and verdicts[-1] == "blocked"
    assert qr.rate_check("ip:code", now=100.0 + qr.WINDOW_S * 3) == "ok"  # window passed


def test_qr_needs_active_pillar(db: Session) -> None:
    from pillar6_offline import qr

    with pytest.raises(PermissionError):
        qr.create_campaign(db, OTHER, {"name": "x", "landing_url": LANDING})


# ---------------------------------------------------------------- shops + route


def test_shop_scoring_rules() -> None:
    from pillar6_offline.shops import score_shop

    weak = {"website": "", "reviews": 5, "online_ordering": False, "rating": 3.5, "phone": "+91 98765 01001"}
    strong = {"website": "https://x.example", "reviews": 300, "online_ordering": True, "rating": 4.6, "phone": "1"}
    s_weak, reasons, angles = score_shop(weak)
    s_strong, _r, _a = score_shop(strong)
    assert s_weak == 10 and s_strong == 3
    assert "No website." in reasons and any("Only 5 Google reviews" in r for r in reasons) and "No online ordering or booking." in reasons
    assert angles
    unknown = score_shop({"website": "", "reviews": 100, "online_ordering": None, "phone": "1"})
    assert "Online ordering unknown." in unknown[1]


def test_find_shops_practice_dedupe_and_route_determinism(db: Session) -> None:
    from pillar6_offline import shops as sh

    out = grocery(db)
    c = out["counts"]
    assert c["mode"] == "practice" and c["new_shops"] == 5 and c["good_fits"] == 4
    again = grocery(db)
    assert again["counts"]["new_shops"] == 0 and again["counts"]["duplicates"] == 5
    listed = sh.list_shops(db, CID)
    assert all(s["origin"] == "sample" for s in listed) and listed[0]["score"] >= listed[-1]["score"]
    assert sh.list_shops(db, OTHER) == []
    ids = [s["find_id"] for s in listed]
    r1 = sh.plan_route(db, CID, ids)
    r2 = sh.plan_route(db, CID, list(reversed(ids)))
    assert [s["find_id"] for s in r1["stops"]] == [s["find_id"] for s in r2["stops"]]
    assert r1["stops"][0]["lat"] == max(s["lat"] for s in r1["stops"])
    assert r1["total_km"] > 0 and r1["maps_url"].startswith("https://www.google.com/maps/dir/")
    started = sh.plan_route(db, CID, ids, start_lat=30.70, start_lng=76.70)
    assert started["stops"][0]["leg_km"] > 0 and started["start"] == {"lat": 30.70, "lng": 76.70}
    p = sh.pitch(db, CID, shop_id(db, "practice-shop-001"))
    assert "Sharma" in p["text"] and "\u2014" not in p["text"] and "Rs" not in p["text"]
    with pytest.raises(KeyError):
        sh.pitch(db, OTHER, shop_id(db, "practice-shop-001"))


# ---------------------------------------------------------------- visits


def test_visit_log_convert_to_deal_and_whatsapp_link_not_sent(db: Session) -> None:
    from pillar6_offline import shops as sh
    from pillar6_offline import visits as vs

    grocery(db)
    fid = shop_id(db, "practice-shop-001")
    [visit] = sh.add_to_visits(db, CID, [fid, fid])
    assert visit.visit_status == "planned" and sh.add_to_visits(db, CID, [fid])[0].id == visit.id
    with pytest.raises(ValueError):
        vs.convert_to_deal(db, CID, visit.id)  # planned visits cannot become deals
    with pytest.raises(ValueError):
        vs.update_visit(db, CID, visit.id, {"follow_up_date": "15/01/2027"})
    vs.update_visit(db, CID, visit.id, {"status": "interested", "follow_up_date": "2027-01-05", "notes": "Owner wants a WhatsApp catalogue"})
    with pytest.raises(ValueError):
        vs.update_visit(db, CID, visit.id, {"status": "won"})  # needs a deal first
    due = vs.list_visits(db, CID, status="due", now=NOW.replace(year=2027, month=1, day=6))
    assert [v["id"] for v in due] == [visit.id]
    out = vs.convert_to_deal(db, CID, visit.id, deal_value=25000, mrr=1500, by="ops")
    deal = db.get(CRMDeal, out["deal_id"])
    assert deal.entity_id == CID and deal.source_pillar == "Offline" and deal.stage == "Lead" and deal.company_name.startswith("Sharma")
    assert vs.convert_to_deal(db, CID, visit.id)["duplicate"] is True
    assert db.query(CRMDeal).filter_by(entity_id=CID).count() == 1
    wa = vs.whatsapp_followup(db, CID, visit.id, sender="Ravi", company="Humble Solutions", name="Mr Sharma")
    assert wa["wa_link"].startswith("https://wa.me/919876501001?text=") and wa["sent"] is False and wa["send_mode"] == "not_sent"
    assert "Mr%20Sharma" in wa["wa_link"] and "\u2014" not in wa["text"]
    assert db.query(SendRecord).filter_by(client_id=CID).count() == 0  # nothing was sent
    walk_in = vs.log_visit(db, CID, {"shop_name": "Gupta Sweets", "phone": "", "status": "interested"})
    with pytest.raises(ValueError):
        vs.whatsapp_followup(db, CID, walk_in.id)  # no phone: no link
    with pytest.raises(PermissionError):
        vs.convert_to_deal(db, OTHER, visit.id)  # offline is not active for the other client
    with pytest.raises(KeyError):
        vs.whatsapp_followup(db, OTHER, visit.id)
    assert vs.list_visits(db, OTHER) == []
    counts = vs.visit_counts(db, CID)
    assert counts["total"] == 2 and counts["deals"] == 1


# ---------------------------------------------------------------- referrals


def test_referral_codes_leads_and_reward_ledger(db: Session) -> None:
    from pillar6_offline import referrals as ref

    setup_landing(db)
    code = ref.create_code(db, CID, {"referrer_name": "Meera Textiles", "referrer_kind": "client", "reward_inr": 3000})
    db.commit()
    link_q = parse_qs(urlsplit(code.config_json["link"]).query)
    assert link_q["ref"] == [code.query] and link_q["utm_campaign"] == [f"ref-{code.query.lower()}"]
    lead = ref.add_referred_lead(db, CID, code.query, {"name": "Kiran", "company": "Kiran Prints"})
    db.add(InboundLead(client_id=CID, source="form", contact_name="Neha", company="Neha Foods", metadata_json={"ref": code.query.lower()}))
    db.add(InboundLead(client_id=CID, source="form", contact_name="Om", metadata_json={"utm_campaign": f"ref-{code.query.lower()}"}))
    db.add(InboundLead(client_id=CID, source="form", contact_name="Nobody", metadata_json={"ref": "NOPE1234"}))
    db.commit()
    assert ref.sync_inbound(db, CID) == 2 and ref.sync_inbound(db, CID) == 0  # idempotent
    won = ref.mark_lead_won(db, CID, lead.id, deal_value=40000)
    assert won["amount_inr"] == 3000 and ref.mark_lead_won(db, CID, lead.id)["duplicate"] is True
    rid = won["reward_id"]
    with pytest.raises(ValueError):
        ref.set_reward_status(db, CID, rid, "paid", paid_reference="UPI1")  # approve first
    assert ref.set_reward_status(db, CID, rid, "approved", by="founder")["status"] == "approved"
    with pytest.raises(ValueError):
        ref.set_reward_status(db, CID, rid, "paid")  # needs a payment reference
    paid = ref.set_reward_status(db, CID, rid, "paid", paid_reference="UPI-778899")
    assert paid["status"] == "paid" and [h["status"] for h in paid["history"]] == ["pending", "approved", "paid"]
    with pytest.raises(ValueError):
        ref.set_reward_status(db, CID, rid, "rejected")
    ov = ref.referrals_overview(db, CID)
    assert ov["codes"][0]["leads"] == 3 and ov["codes"][0]["won"] == 1 and ov["ledger_totals"]["paid"] == 3000
    assert ref.referrals_overview(db, OTHER)["codes"] == []
    enable_offline(db, OTHER)
    with pytest.raises(KeyError):
        ref.set_reward_status(db, OTHER, rid, "approved")
    with pytest.raises(KeyError):
        ref.add_referred_lead(db, OTHER, code.query, {"name": "x"})
    with pytest.raises(KeyError):
        ref.mark_lead_won(db, OTHER, lead.id)


# ---------------------------------------------------------------- agencies


def test_agency_finder_creates_outbound_leads_once(db: Session) -> None:
    from pillar6_offline import partners as agp

    out = agp.find_agencies(db, CID, area="Chandigarh")
    db.commit()
    assert out["counts"]["mode"] == "practice" and out["counts"]["new_agencies"] >= 2
    listed = agp.list_agencies(db, CID)
    top = listed[0]
    assert top["name"].startswith("PixelPeak") and top["score"] >= 8
    res = agp.create_outbound_leads(db, CID, [a["find_id"] for a in listed])
    assert len(res["created"]) == len(listed) and res["track"] == "agency_partner"
    again = agp.create_outbound_leads(db, CID, [top["find_id"]])
    assert again["created"] == [] and len(again["already_listed"]) == 1
    leads = db.query(OutboundLead).filter_by(entity_id=CID, track="agency_partner").all()
    assert len(leads) == len(listed) and all(lead.origin == "sample" and lead.status == "new" for lead in leads)
    assert db.query(SendRecord).filter_by(client_id=CID).count() == 0
    with pytest.raises(KeyError):
        agp.create_outbound_leads(db, CID, [999999])
    assert agp.list_agencies(db, OTHER) == []


def test_visit_records_are_client_scoped(db: Session) -> None:
    from pillar6_offline import visits as vs

    v = vs.log_visit(db, CID, {"shop_name": "Bansal Hardware", "phone": "9876501009", "status": "follow_up"})
    db.commit()
    with pytest.raises(KeyError):
        vs.whatsapp_followup(db, OTHER, v.id)
    with pytest.raises(KeyError):
        vs.update_visit(db, CID, 987654, {"status": "visited"})
    assert db.query(ShopVisitLog).filter_by(client_id=OTHER).count() == 0
