"""Live job feeds that need no scraping: Remotive, Hacker News "Who is hiring", and the approved Upwork API.

Each ``fetch_*_live`` returns job dicts in the same shape as ``sources._freelancer_live`` so
``sources.ingest_jobs`` can dedupe, score and draft them. Every job names its true platform (Remotive and
HN are "Job board", never Upwork). Nothing here applies or bids.

HTTP goes through ``sources.HttpClient`` so the test suite's block on real HTTP covers these feeds too.
"""

from __future__ import annotations

import html as html_lib
import re
from typing import Any

from core.connectors.real.jobs_sources import HN_SEARCH_URL, REMOTIVE_URL, UPWORK_GRAPHQL_URL

HN_ITEM_URL = "https://news.ycombinator.com/item?id={id}"
HN_COMMENTS_URL = "https://hn.algolia.com/api/v1/search"

# Remotive job_type values -> our job_type (scoring traps full_time / internship).
_REMOTIVE_TYPES = {"contract": "contract", "freelance": "contract", "part_time": "part_time", "full_time": "full_time", "internship": "internship"}
# Job types a freelance / agency team can take. Others are dropped before scoring when contract_only is on.
TAKEABLE_TYPES = {"contract", "part_time", ""}

_CONTRACT_RE = re.compile(r"\b(?:contract(?:or)?|freelance|part[- ]time|project[- ]based|fractional|agency)\b", re.I)
_FULL_TIME_RE = re.compile(r"\bfull[- ]time\b|\bFTE\b|\bpermanent\b", re.I)
_TAG_RE = re.compile(r"<[^>]+>")


def _http() -> Any:
    from pillars.jobs.jobs_flow import sources

    return sources.HttpClient


def html_to_text(value: str) -> str:
    text = re.sub(r"<\s*(?:br|/p|/li|/div|p)\s*/?>", "\n", value or "", flags=re.I)
    text = html_lib.unescape(_TAG_RE.sub("", text))
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()


def _matches(text: str, queries: list[str]) -> bool:
    """True when no queries are set, or any query's words all appear in the text."""
    if not queries:
        return True
    low = text.lower()
    return any(all(w in low for w in q.lower().split()) for q in queries if q.strip())


# ---------------------------------------------------------------------------- Remotive


def normalise_remotive(job: dict[str, Any]) -> dict[str, Any]:
    jtype = _REMOTIVE_TYPES.get(str(job.get("job_type") or "").lower(), "")
    salary = str(job.get("salary") or "").strip()
    return {
        "external_id": f"remotive-{job.get('id')}",
        "platform": "remotive",
        "title": f"{job.get('title') or 'Remote role'} at {job.get('company_name') or 'a company'}",
        "body": html_to_text(str(job.get("description") or ""))[:4000],
        "url": str(job.get("url") or ""),
        "budget_label": salary,
        "budget_type": "",
        "currency": "USD",
        "client_region": str(job.get("candidate_required_location") or ""),
        "job_type": jtype,
        "skills": [str(t) for t in (job.get("tags") or [])][:15],
        "posted_at": job.get("publication_date"),
        "origin": "live",
        "source": "remotive_api",
    }


def fetch_remotive_live(queries: list[str], limit: int = 30) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for q in queries or [""]:
        params: dict[str, Any] = {"limit": max(1, min(100, limit))}
        if q.strip():
            params["search"] = q.strip()
        with _http()(timeout=15.0) as client:
            resp = client.get(REMOTIVE_URL, params=params)
            resp.raise_for_status()
            jobs = (resp.json() or {}).get("jobs") or []
        for job in jobs[:limit]:
            item = normalise_remotive(job)
            # Remotive's search is loose (a "wordpress" search can return customer-service roles): keep a job
            # only when the query's words appear in its title, tags or description.
            if not _matches(f"{item['title']}\n{' '.join(item['skills'])}\n{item['body']}", [q]):
                continue
            if item["external_id"] not in seen:
                seen.add(item["external_id"])
                out.append(item)
    return out


# ---------------------------------------------------------------------------- Hacker News


# HN posts that are not job offers: people looking for work, and closed roles.
_HN_SEEKER_RE = re.compile(
    r"^\s*(?:"
    r"(?:hi|hello|hey|dear)\b[^.\n]{0,40}\bI['\u2019]?m\b"  # "Hi there, I'm a ... dev"
    r"|(?:hi|hello|hey|dear)\s+[A-Z][\w.-]*\s*,"  # a cover letter: "Hi James,"
    r"|I['\u2019]?m an? \w+|I am an? \w+"
    r"|looking for (?:work|a (?:job|role|contract))"
    r"|seeking work\b"  # the "Who wants to be hired" template
    r")"
    r"|\bwilling to relocate\s*:",  # ... whose fields are Location / Remote / Willing to relocate / Technologies
    re.I,
)
_HN_CLOSED_RE = re.compile(r"\b(?:applications? closed|position (?:is )?filled|no longer hiring|role (?:is )?filled)\b", re.I)


def hn_job_type(text: str) -> str:
    """Contract / full_time from the post's header line first (HN posts put the type there), then the body.

    ``unspecified`` when the post does not say: HN roles that name no type are usually full-time, so the
    contract-only filter leaves them out.
    """
    header = text.split("\n", 1)[0]
    for part in (header, text):
        contract, full = bool(_CONTRACT_RE.search(part)), bool(_FULL_TIME_RE.search(part))
        if contract:
            return "contract"
        if full:
            return "full_time"
    return "unspecified"


def is_hn_job_post(text: str) -> bool:
    return not (_HN_SEEKER_RE.search(text) or _HN_CLOSED_RE.search(text.split("\n", 1)[0]))


def normalise_hn(hit: dict[str, Any]) -> dict[str, Any]:
    text = html_to_text(str(hit.get("comment_text") or ""))
    first = text.split("\n", 1)[0].strip()
    title = re.sub(r"\s+", " ", first)[:140] or "HN Who is hiring post"
    region = ""
    if re.search(r"\bremote\b", first, re.I):
        region = "Remote"
    return {
        "external_id": f"hn-{hit.get('objectID')}",
        "platform": "hn",
        "title": title,
        "body": text[:4000],
        "url": HN_ITEM_URL.format(id=hit.get("objectID")),
        "budget_label": "",
        "budget_type": "",
        "client_region": region,
        "job_type": hn_job_type(text),
        "posted_at": hit.get("created_at"),
        "origin": "live",
        "source": "hn_algolia",
    }


def latest_hiring_thread() -> dict[str, Any] | None:
    with _http()(timeout=15.0) as client:
        resp = client.get(HN_SEARCH_URL, params={"tags": "story,author_whoishiring", "hitsPerPage": 10})
        resp.raise_for_status()
        hits = (resp.json() or {}).get("hits") or []
    for hit in hits:
        if "who is hiring" in str(hit.get("title") or "").lower():
            return hit
    return None


def fetch_hn_live(queries: list[str], limit: int = 30) -> list[dict[str, Any]]:
    thread = latest_hiring_thread()
    if thread is None:
        return []
    story_id = str(thread.get("objectID"))
    with _http()(timeout=20.0) as client:
        resp = client.get(HN_COMMENTS_URL, params={"tags": f"comment,story_{story_id}", "hitsPerPage": 500})
        resp.raise_for_status()
        hits = (resp.json() or {}).get("hits") or []
    out: list[dict[str, Any]] = []
    for hit in hits:
        # Top-level comments are the job posts; replies are discussion.
        if str(hit.get("parent_id")) != story_id:
            continue
        item = normalise_hn(hit)
        if not is_hn_job_post(item["body"]) or not _matches(f"{item['title']}\n{item['body']}", queries):
            continue
        out.append(item)
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------- Upwork API

# Job search in Upwork's GraphQL API. Written from Upwork's public API docs before we had a key:
# re-check field names in Upwork's API explorer when access is approved; a renamed field shows up as a
# clear "Upwork API error" warning on the scan, never as silent bad data.
UPWORK_SEARCH_QUERY = """
query jobSearch($filter: MarketplaceJobPostingsSearchFilter, $sort: [MarketplaceJobPostingSearchSortAttribute]) {
  marketplaceJobPostingsSearch(marketPlaceJobFilter: $filter, searchType: USER_JOBS_SEARCH, sortAttributes: $sort) {
    edges {
      node {
        id title description ciphertext createdDateTime engagement
        amount { rawValue currency }
        hourlyBudgetMin { rawValue currency }
        hourlyBudgetMax { rawValue currency }
        skills { name }
        totalApplicants
        client { location { country } verificationStatus totalHires }
      }
    }
  }
}
""".strip()


def _raw(money: Any) -> float | None:
    try:
        val = float((money or {}).get("rawValue"))
    except (TypeError, ValueError):
        return None
    return val if val > 0 else None


def normalise_upwork_node(node: dict[str, Any]) -> dict[str, Any]:
    hourly_min, hourly_max = _raw(node.get("hourlyBudgetMin")), _raw(node.get("hourlyBudgetMax"))
    fixed = _raw(node.get("amount"))
    hourly = bool(hourly_min or hourly_max)
    client = node.get("client") or {}
    verified = client.get("verificationStatus")
    cipher = str(node.get("ciphertext") or "")
    currency = ((node.get("amount") or node.get("hourlyBudgetMax") or {}).get("currency")) or "USD"
    return {
        # Same id as the email parser would give this job, so an alert email and the API never double-count it.
        "external_id": _upwork_external_id(cipher, str(node.get("id") or "")),
        "platform": "upwork",
        "title": node.get("title") or "Upwork job",
        "body": str(node.get("description") or "")[:4000],
        "url": f"https://www.upwork.com/jobs/{cipher}" if cipher else "https://www.upwork.com/nx/find-work/",
        "budget_min": hourly_min if hourly else fixed,
        "budget_max": hourly_max if hourly else fixed,
        "budget_type": "hourly" if hourly else ("fixed" if fixed else ""),
        "currency": currency,
        "client_region": str(((client.get("location") or {}).get("country")) or ""),
        "client_payment_verified": (str(verified).upper() == "VERIFIED") if verified is not None else None,
        "client_hires": client.get("totalHires"),
        "job_type": "contract",
        "skills": [str((s or {}).get("name")) for s in (node.get("skills") or []) if (s or {}).get("name")][:15],
        "posted_at": node.get("createdDateTime"),
        "bid_count": node.get("totalApplicants"),
        "origin": "live",
        "source": "upwork_api",
    }


def _upwork_external_id(cipher: str, node_id: str) -> str:
    from pillars.jobs.email_alerts import stable_id

    if cipher:
        return stable_id("upwork", f"https://www.upwork.com/jobs/{cipher.lower()}")
    return f"upwork-api-{node_id}"


def fetch_upwork_api_live(token: str, query: str, limit: int = 20) -> list[dict[str, Any]]:
    body = {
        "query": UPWORK_SEARCH_QUERY,
        "variables": {
            "filter": {"searchExpression_eq": query, "pagination_eq": {"after": "0", "first": max(1, min(50, limit))}},
            "sort": [{"field": "RECENCY"}],
        },
    }
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    with _http()(timeout=20.0, headers=headers) as client:
        resp = client.post(UPWORK_GRAPHQL_URL, json=body)
        resp.raise_for_status()
        data = resp.json() or {}
    if data.get("errors"):
        msg = "; ".join(str((e or {}).get("message", e)) for e in data["errors"][:2])
        raise RuntimeError(f"Upwork API error: {msg[:200]}")
    edges = (((data.get("data") or {}).get("marketplaceJobPostingsSearch") or {}).get("edges")) or []
    return [normalise_upwork_node((e or {}).get("node") or {}) for e in edges[:limit] if (e or {}).get("node")]


def fetch_jobspy_live(queries: list[str], limit: int = 15, *, contract_only: bool = True) -> list[dict[str, Any]]:
    """Best-effort live job board search via python-jobspy (Indeed / LinkedIn public listings)."""
    import hashlib
    import httpx as _httpx

    if _http() is not _httpx.Client:
        # In unit tests where HttpClient is blocked/mocked, skip unmocked external JobSpy calls.
        return []
    try:
        from jobspy import scrape_jobs  # type: ignore[import-not-found]
    except Exception:  # noqa: BLE001
        return []

    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for q in (queries or ["React developer"])[:2]:
        try:
            kwargs: dict[str, Any] = {
                "site_name": ["indeed"],
                "search_term": q,
                "results_wanted": max(1, min(10, limit)),
                "hours_old": 72,
                "country_indeed": "USA",
                "verbose": 0,
            }
            if contract_only:
                kwargs["job_type"] = "contract"
            df = scrape_jobs(**kwargs)
            if df is None or len(df) == 0:
                continue
            for row in df.to_dict(orient="records"):
                url = str(row.get("job_url") or row.get("job_url_direct") or "").strip()
                if not url:
                    continue
                ext_id = "jobspy-" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
                if ext_id in seen:
                    continue
                seen.add(ext_id)
                raw_type = str(row.get("job_type") or "").lower()
                jtype = "contract" if ("contract" in raw_type or contract_only) else ("part_time" if "part" in raw_type else ("full_time" if "full" in raw_type else ""))
                title = str(row.get("title") or "Contract role").strip()
                comp = str(row.get("company") or "a company").strip()
                desc = str(row.get("description") or "").strip()[:4000]
                loc = str(row.get("location") or "").strip()
                min_amt = row.get("min_amount")
                max_amt = row.get("max_amount")
                out.append({
                    "external_id": ext_id,
                    "platform": "job_board",
                    "title": f"{title} at {comp}",
                    "body": desc or f"{title} at {comp} ({loc})",
                    "url": url,
                    "budget_min": float(min_amt) if isinstance(min_amt, (int, float)) and min_amt == min_amt else None,
                    "budget_max": float(max_amt) if isinstance(max_amt, (int, float)) and max_amt == max_amt else None,
                    "budget_type": "hourly" if str(row.get("interval") or "").lower() == "hourly" else "",
                    "currency": str(row.get("currency") or "USD")[:8],
                    "client_region": loc[:64],
                    "job_type": jtype,
                    "skills": [],
                    "posted_at": str(row.get("date_posted") or "") or None,
                    "origin": "live",
                    "source": f"jobspy_{row.get('site') or 'indeed'}",
                })
        except Exception:  # noqa: BLE001
            continue
    return out[:limit]
