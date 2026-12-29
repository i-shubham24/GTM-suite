"""Multi-client SEO-style workspace isolation, handles CRUD, and tool settings tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.config import get_settings
from core.db import connection as db_conn
from core.db.connection import build_engine, init_db
from dashboard.api.main import create_app


def test_multi_client_crud_handles_settings_and_strict_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "test_multiclient.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("AUTH_ENABLED", "false")
    get_settings.cache_clear()

    eng = build_engine(db_url)
    init_db(target_engine=eng, seed_defaults=True)
    monkeypatch.setattr(db_conn, "engine", eng)

    created_slug = ""
    app = create_app()
    try:
        with TestClient(app) as client:
            # 1. Built-in clients come with starter handles & isolated settings
            entities = client.get("/api/entities").json()
            ids = {e["id"] for e in entities}
            assert "humble_solutions" in ids
            assert "assignxperts" in ids

            # 2. Create a custom client workspace
            res_create = client.post(
                "/api/entities",
                json={
                    "name": "Acme Clinic UK",
                    "tagline": "Private dental and skin clinics across London",
                    "website_url": "https://acmeclinic.co.uk",
                    "target_regions": ["UK"],
                    "primary_service": "Patient Booking Automation",
                    "initial_handles": [
                        {
                            "platform": "instagram",
                            "account_label": "London Clinic IG",
                            "handle_or_url": "@acmeclinicuk",
                            "publish_mode": "postiz_queue",
                        }
                    ],
                },
            )
            assert res_create.status_code == 201
            created_slug = res_create.json()["profile"]["id"]
            assert created_slug.startswith("acme_clinic_uk")

            # 3. Manage handles for the custom client
            handles = client.get(f"/api/entities/{created_slug}/handles").json()
            assert len(handles) == 1
            assert handles[0]["handle_or_url"] == "@acmeclinicuk"

            added_h = client.post(
                f"/api/entities/{created_slug}/handles",
                json={
                    "platform": "linkedin",
                    "account_label": "Founder LI",
                    "handle_or_url": "https://linkedin.com/company/acme-clinic-uk",
                    "publish_mode": "copy_only",
                },
            )
            assert added_h.status_code == 201
            h_id = added_h.json()["id"]
            assert len(client.get(f"/api/entities/{created_slug}/handles").json()) == 2

            # 4. Update per-client tool settings
            patched = client.patch(
                f"/api/entities/{created_slug}/settings",
                json={"min_intent_score": 8, "daily_post_cap": 3, "require_target_region": True},
            )
            assert patched.status_code == 200
            assert patched.json()["min_intent_score"] == 8
            assert patched.json()["daily_post_cap"] == 3
            assert patched.json()["require_target_region"] is True

            # Verify Humble Solutions settings remain untouched
            hs_settings = client.get("/api/entities/humble_solutions/settings").json()
            assert hs_settings["min_intent_score"] != 8 or hs_settings["daily_post_cap"] != 3

            # 5. Populate data ONLY in Humble Solutions + AssignXperts, confirm ZERO leakage into Acme Clinic UK
            hs_draft = client.post(
                "/api/approvals",
                json={
                    "pillar": "pillar3_qa",
                    "entity_id": "humble_solutions",
                    "platform": "reddit",
                    "channel_label": "r/SaaS",
                    "title": "Humble Solutions Only Draft",
                    "draft_text": "We build custom Next.js portals.",
                },
            )
            assert hs_draft.status_code == 201

            ax_enrich = client.post(
                "/api/pillar4/enrich",
                json={
                    "entity_id": "assignxperts",
                    "fetch_live_sites": False,
                    "prospects": [
                        {
                            "company_name": "AssignX Target Co",
                            "website": "https://assignxtarget.example",
                            "contact_name": "Alex",
                            "contact_email": "alex@assignxtarget.example",
                            "region": "UK",
                            "notes": "Hiring ops managers; manual spreadsheet triage",
                        }
                    ],
                },
            )
            assert ax_enrich.status_code == 200

            # Query everything scoped to acme_clinic_uk -> must be empty!
            acme_approvals = client.get("/api/approvals", params={"entity_id": created_slug}).json()
            assert sum(acme_approvals["counts"].values()) == 0
            assert len(acme_approvals["items"]) == 0

            acme_overview = client.get("/api/analytics/overview", params={"entity_id": created_slug}).json()
            assert acme_overview["funnel"]["pending_approval"] == 0
            assert acme_overview["crm_summary"]["total_deals"] == 0

            assert client.get("/api/pillar4/leads", params={"entity_id": created_slug}).json() == []
            assert client.get("/api/pillar2/trends", params={"entity_id": created_slug}).json() == []
            assert client.get("/api/pillar3/opportunities", params={"entity_id": created_slug}).json() == []

            # Add an item specifically under acme_clinic_uk and ensure it shows ONLY for acme_clinic_uk
            acme_draft = client.post(
                "/api/approvals",
                json={
                    "pillar": "pillar2_content",
                    "entity_id": created_slug,
                    "platform": "instagram",
                    "channel_label": "@acmeclinicuk",
                    "title": "London Clinic Patient Guide",
                    "draft_text": "3 quick recovery checks after whitening.",
                },
            )
            assert acme_draft.status_code == 201

            assert client.get("/api/approvals", params={"entity_id": created_slug}).json()["counts"].get("pending") == 1
            hs_titles = [it["title"] for it in client.get("/api/approvals", params={"entity_id": "humble_solutions"}).json()["items"]]
            assert "London Clinic Patient Guide" not in hs_titles

            # 6. Delete handle & custom client cleanly
            assert client.delete(f"/api/entities/{created_slug}/handles/{h_id}").status_code == 200
            del_ent = client.delete(f"/api/entities/{created_slug}")
            assert del_ent.status_code == 200
            created_slug = ""
    finally:
        if created_slug:
            yaml_path = Path("config/entities") / f"{created_slug}.yaml"
            if yaml_path.exists():
                yaml_path.unlink()
        eng.dispose()
        get_settings.cache_clear()
