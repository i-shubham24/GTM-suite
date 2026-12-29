"""Optional external sync adapters for Twenty CRM, HubSpot, and n8n webhooks."""

from __future__ import annotations

from typing import Any

import httpx

from core.config import get_settings
from core.db.models import CRMDeal


def sync_deal_to_external_crm(deal: CRMDeal) -> dict[str, Any]:
    """Push deal metadata to configured Twenty CRM, HubSpot, or n8n endpoints."""
    settings = get_settings()
    payload = {
        "local_deal_id": deal.id,
        "company_entity": deal.company_entity,
        "source_pillar": deal.source_pillar,
        "source_detail": deal.source_detail,
        "region": deal.region,
        "revenue_model": deal.revenue_model,
        "deal_value": deal.deal_value,
        "mrr": deal.mrr,
        "partner_id": deal.partner_id,
        "commission_rate": deal.commission_rate,
        "stage": deal.stage,
        "company_name": deal.company_name,
        "contact_name": deal.contact_name,
        "contact_email": deal.contact_email,
        "domain": deal.domain,
    }
    results: dict[str, Any] = {"synced": []}

    if settings.twenty_crm_url and settings.twenty_crm_api_key:
        try:
            url = f"{settings.twenty_crm_url.rstrip('/')}/rest/opportunities"
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(
                    url,
                    headers={"Authorization": f"Bearer {settings.twenty_crm_api_key}"},
                    json={"name": f"{deal.company_name or deal.contact_name} ({deal.company_entity})", **payload},
                )
                results["twenty"] = {"status_code": resp.status_code}
                if resp.is_success:
                    results["synced"].append("twenty")
        except Exception as exc:  # noqa: BLE001
            results["twenty"] = {"error": str(exc)}

    if settings.hubspot_access_token:
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(
                    "https://api.hubapi.com/crm/v3/objects/deals",
                    headers={"Authorization": f"Bearer {settings.hubspot_access_token}"},
                    json={
                        "properties": {
                            "dealname": f"{deal.company_name or deal.contact_name} - {deal.revenue_model}",
                            "amount": str(deal.deal_value or deal.mrr),
                        }
                    },
                )
                results["hubspot"] = {"status_code": resp.status_code}
                if resp.is_success:
                    results["synced"].append("hubspot")
        except Exception as exc:  # noqa: BLE001
            results["hubspot"] = {"error": str(exc)}

    if settings.n8n_webhook_url:
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(settings.n8n_webhook_url, json={"event": "crm_deal_synced", "deal": payload})
                results["n8n"] = {"status_code": resp.status_code}
                if resp.is_success:
                    results["synced"].append("n8n")
        except Exception as exc:  # noqa: BLE001
            results["n8n"] = {"error": str(exc)}

    return results
