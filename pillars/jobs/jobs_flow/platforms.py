"""Every Pillar 1 platform in one list: how it brings jobs, what it needs, and its live status for a client.

Add a platform = add one ``PlatformSpec`` here (plus, if it sends job emails, one entry in
``pillars.jobs.email_alerts.EMAIL_PLATFORMS``; if it has a profile to draft, one in
``profiles.PLATFORM_SPECS``). The status is worked out on every call from what the app actually sees:
Connections (Real / Practice and live checks), Gmail, Jobs settings, jobs received, and profile drafts.
Nothing is stored, so it cannot go stale.

Statuses (plain words for the team):
* ``live``        real jobs arrived in the last ``LIVE_WINDOW_DAYS`` days, or a profile was pasted (profile-only).
* ``ready``       everything the app needs is connected; waiting for the first real job or alert.
* ``practice``    works now on practice samples; switch the connection to Real to go live.
* ``needs_setup`` something is missing (the list in ``next_steps`` says what).
* ``off``         switched off in Jobs settings.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from core.db.models import FindRecord
from core.models.scope import require_client_id, scoped_select
from pillars.jobs.jobs_flow.common import PILLAR, as_utc, get_settings, iso, utcnow

LIVE_WINDOW_DAYS = 14

# How a platform brings jobs in.
VIA_API = "api"  # official API through a Connections row
VIA_PUBLIC_FEED = "public_feed"  # free feed, no account, through a Connections row
VIA_EMAIL = "email_alert"  # alert emails read from Gmail
VIA_NONE = "none"  # no jobs: profile / listing only


@dataclass(frozen=True)
class JobSource:
    via: str
    connection: str = ""  # Connections service key (api / public_feed)
    scan_source: str = ""  # Jobs settings ``sources`` key that switches it on or off
    needs_account: bool = True
    detail: str = ""


@dataclass(frozen=True)
class PlatformSpec:
    key: str
    label: str
    group: str  # marketplace | job_board | talent_network | directory
    sources: tuple[JobSource, ...]
    can: str
    cannot: str
    alternative: str
    setup: tuple[str, ...]
    profile: str = ""  # key in profiles.PLATFORM_SPECS, "" = no profile to draft
    find_platforms: tuple[str, ...] = ()  # FindRecord.platform values counted as this platform's jobs
    signup_url: str = ""
    notes: tuple[str, ...] = field(default_factory=tuple)


_GMAIL_STEPS = (
    "Connect the team Gmail in Settings > Connections (Gmail to Real, then Check).",
    "In Gmail, add a filter that puts these alert emails under one label (for example GTM/Job alerts).",
)

PLATFORMS: tuple[PlatformSpec, ...] = (
    PlatformSpec(
        key="freelancer", label="Freelancer.com", group="marketplace",
        sources=(JobSource(VIA_API, connection="freelancer", scan_source="freelancer", needs_account=False,
                           detail="Official project search every 30 minutes. Works without a token; a token adds client details."),),
        can="Search live projects with budget, bid count and (with a token) client country, payment status and hires. Draft profile text.",
        cannot="Submit bids automatically.",
        alternative="None needed: the best-automated platform.",
        setup=("Settings > Connections: switch Freelancer.com API to Real (no token needed).",
               "Optional, after the account exists: create an OAuth token in Freelancer's developer settings and set FREELANCER_OAUTH_TOKEN.",
               "Jobs > Settings: add search keywords (empty = built from the Business Profile)."),
        profile="freelancer", find_platforms=("freelancer",), signup_url="https://www.freelancer.com/signup",
    ),
    PlatformSpec(
        key="upwork", label="Upwork", group="marketplace",
        sources=(JobSource(VIA_EMAIL, detail="Saved-search alert emails, read from Gmail."),
                 JobSource(VIA_API, connection="upwork_api", scan_source="upwork_api",
                           detail="Official GraphQL job search, once Upwork approves API access.")),
        can="Read saved-search alert emails and turn them into scored jobs with proposals. Use the official API once approved. Draft profile text.",
        cannot="Use RSS (shut down August 2024), scrape the site, or submit proposals automatically.",
        alternative="Email alerts now; apply for API access with a business case (approval can take weeks).",
        setup=("Create the account and profile (paste the approved profile draft).",
               "Save 3 to 5 job searches with email alerts on.", *_GMAIL_STEPS,
               "Optional: apply for Upwork API access; when approved set UPWORK_API_ACCESS_TOKEN and switch Upwork API to Real."),
        profile="upwork", find_platforms=("upwork",), signup_url="https://www.upwork.com/nx/signup/",
    ),
    PlatformSpec(
        key="fiverr", label="Fiverr", group="marketplace",
        sources=(JobSource(VIA_EMAIL, detail="Fiverr Brief and buyer-message emails, read from Gmail."),),
        can="Read Brief and buyer-message emails. Draft gig titles, descriptions, packages (one-time and monthly), tags and FAQs.",
        cannot="Pull a job feed: Fiverr has none; buyers come to the gigs.",
        alternative="Focus on strong gigs; Briefs by email cover the rest.",
        setup=("Create the seller account and publish gigs from approved drafts.", "Turn on email notifications for Briefs.", *_GMAIL_STEPS),
        profile="fiverr", find_platforms=("fiverr",), signup_url="https://www.fiverr.com/join",
    ),
    PlatformSpec(
        key="peopleperhour", label="PeoplePerHour", group="marketplace",
        sources=(JobSource(VIA_EMAIL, detail="Project alert emails, read from Gmail."),),
        can="Read project alert emails and turn them into scored jobs with proposals. Draft profile and fixed-price offer text.",
        cannot="Pull jobs through a public API (none we know of) or send proposals automatically.",
        alternative="Email alerts, same as Upwork.",
        setup=("Create the account and profile (paste the approved draft).", "Turn on project alert emails for our skills.", *_GMAIL_STEPS),
        profile="peopleperhour", find_platforms=("peopleperhour",), signup_url="https://www.peopleperhour.com/site/register",
        notes=("Email format not yet checked on real alerts: check the first 10 emails once the account exists.",),
    ),
    PlatformSpec(
        key="contra", label="Contra", group="marketplace",
        sources=(JobSource(VIA_EMAIL, detail="Opportunity emails, read from Gmail."),),
        can="Read opportunity emails and turn them into scored jobs with proposals. Draft profile text.",
        cannot="Pull jobs through a public API or apply automatically.",
        alternative="Email alerts plus a strong profile: many Contra clients find freelancers directly.",
        setup=("Create the account and profile (paste the approved draft).", "Turn on opportunity emails.", *_GMAIL_STEPS),
        profile="contra", find_platforms=("contra",), signup_url="https://contra.com/sign-up",
        notes=("Email format not yet checked on real alerts: check the first 10 emails once the account exists.",),
    ),
    PlatformSpec(
        key="toptal", label="Toptal", group="talent_network",
        sources=(JobSource(VIA_NONE, detail="No job feed: Toptal matches you to clients after its screening."),),
        can="Draft the application bio and keep a checklist of the screening steps.",
        cannot="Find or bid on jobs.",
        alternative="Treat it as a one-time application project, not a job source.",
        setup=("Approve the Toptal bio draft.", "Apply on toptal.com and note the stage in the monthly check."),
        profile="toptal", signup_url="https://www.toptal.com/talent/apply",
    ),
    PlatformSpec(
        key="remotive", label="Remotive", group="job_board",
        sources=(JobSource(VIA_PUBLIC_FEED, connection="job_boards", scan_source="job_boards", needs_account=False,
                           detail="Free public job feed, no account."),),
        can="Read remote job posts live, labelled Job board. Keep only contract and part-time roles.",
        cannot="Treat posts as freelance gigs: most are full-time roles.",
        alternative="Contract-only filter on (Jobs settings); full-time roles are dropped before scoring.",
        setup=("Settings > Connections: switch Public job boards to Real (no account needed).",),
        find_platforms=("remotive",), signup_url="https://remotive.com/",
    ),
    PlatformSpec(
        key="hn", label="HN Who is hiring", group="job_board",
        sources=(JobSource(VIA_PUBLIC_FEED, connection="job_boards", scan_source="job_boards", needs_account=False,
                           detail="The monthly Hacker News hiring thread, through the free Algolia API."),),
        can="Read this month's hiring posts live, labelled Job board, matched to our keywords. Keep only contract roles.",
        cannot="Reply automatically: posts list their own contact details.",
        alternative="Contract-only filter on; reply by email from the Inbox draft.",
        setup=("Settings > Connections: switch Public job boards to Real (no account needed).",),
        find_platforms=("hn",), signup_url="https://news.ycombinator.com/",
    ),
    PlatformSpec(
        key="wellfound", label="Wellfound", group="job_board",
        sources=(JobSource(VIA_EMAIL, detail="Job alert emails, read from Gmail."),),
        can="Read job alert emails, labelled Job board, and score them.",
        cannot="Apply automatically or pull a feed (no public API).",
        alternative="Email alerts; full-time roles are scored as traps.",
        setup=("Create the account and turn on job alert emails for contract roles.", *_GMAIL_STEPS),
        find_platforms=("wellfound",), signup_url="https://wellfound.com/",
        notes=("Email format not yet checked on real alerts: check the first 10 emails once the account exists.",),
    ),
    *(
        PlatformSpec(
            key=key, label=label, group="directory",
            sources=(JobSource(VIA_NONE, detail="No jobs: brings inbound leads through the listing."),),
            can="Draft listing text within the site's limits and run a monthly health check (reviews, portfolio, posts).",
            cannot="Find jobs there or edit the listing automatically.",
            alternative="Keep the listing fresh and ask for a review after every won deal.",
            setup=("Create the listing and paste the approved draft.", "Mark it as pasted in Jobs > Profiles.", "Tick the monthly health check task."),
            profile=key, signup_url=url,
        )
        for key, label, url in (
            ("clutch", "Clutch", "https://clutch.co/"),
            ("goodfirms", "GoodFirms", "https://www.goodfirms.co/"),
            ("designrush", "DesignRush", "https://www.designrush.com/"),
            ("google_business", "Google Business Profile", "https://business.google.com/"),
            ("linkedin_page", "LinkedIn company page", "https://www.linkedin.com/company/setup/new/"),
        )
    ),
)

PLATFORMS_BY_KEY: dict[str, PlatformSpec] = {p.key: p for p in PLATFORMS}

STATUS_LABELS = {
    "live": "Live",
    "ready": "Ready, waiting for first jobs",
    "practice": "Working on practice data",
    "needs_setup": "Needs setup",
    "off": "Switched off",
}


# ---------------------------------------------------------------------------- facts the status is built from


def _connections(db: Session, cid: str) -> dict[str, dict[str, Any]]:
    from core.connectors.registry import list_client_connections

    return {c["service"]: c for c in list_client_connections(db, cid)}


def _job_counts(db: Session, cid: str, since: Any) -> dict[tuple[str, str], tuple[int, Any]]:
    """(platform, origin) -> (jobs since ``since``, newest created_at ever)."""
    rows = db.execute(
        scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR)
        .with_only_columns(FindRecord.platform, FindRecord.origin, func.count(FindRecord.id), func.max(FindRecord.created_at))
        .where(FindRecord.created_at >= since)
        .group_by(FindRecord.platform, FindRecord.origin)
    ).all()
    newest = db.execute(
        scoped_select(FindRecord, cid, FindRecord.pillar == PILLAR)
        .with_only_columns(FindRecord.platform, FindRecord.origin, func.max(FindRecord.created_at))
        .group_by(FindRecord.platform, FindRecord.origin)
    ).all()
    out: dict[tuple[str, str], tuple[int, Any]] = {(p, o): (0, last) for p, o, last in newest}
    for p, o, n, _last in rows:
        out[(p, o)] = (int(n), out.get((p, o), (0, None))[1])
    return out


def _profiles(db: Session, cid: str) -> dict[str, dict[str, Any]]:
    from pillars.jobs.jobs_flow.profiles import list_profiles

    return {p["platform"]: p for p in list_profiles(db, cid)}


def _is_live(conn: dict[str, Any] | None) -> bool:
    return bool(conn and conn.get("mode") == "real" and conn.get("health_status") == "healthy")


# ---------------------------------------------------------------------------- status


def _source_state(src: JobSource, conns: dict[str, dict[str, Any]], enabled: dict[str, bool]) -> dict[str, Any]:
    """One job source's state: on/off, practice/real, healthy, and what is missing."""
    state: dict[str, Any] = {**asdict(src), "state": "none", "missing": []}
    if src.via == VIA_NONE:
        return state
    if src.via == VIA_EMAIL:
        gmail = conns.get("gmail")
        if _is_live(gmail):
            state["state"] = "ready"
        elif gmail and gmail.get("mode") == "real":
            state["state"] = "needs_setup"
            state["missing"].append("Gmail is set to Real but its live check has not passed: press Check in Connections.")
        else:
            state["state"] = "practice"
            state["missing"].append("Connect Gmail (Settings > Connections) so alert emails can be read.")
        return state
    if src.scan_source and not enabled.get(src.scan_source, True):
        state["state"] = "off"
        return state
    conn = conns.get(src.connection)
    if _is_live(conn):
        state["state"] = "ready"
    elif conn and conn.get("mode") == "real":
        state["state"] = "needs_setup"
        state["missing"].append(f"{conn.get('display_name', src.connection)}: {conn.get('health_detail') or 'live check not passed yet'}")
    elif src.via == VIA_API and src.connection == "upwork_api":
        state["state"] = "needs_setup"
        state["missing"].append("Upwork API needs an approved key (UPWORK_API_ACCESS_TOKEN). Optional: email alerts work without it.")
    else:
        state["state"] = "practice"
        name = (conn or {}).get("display_name", src.connection)
        extra = " (no account needed)" if not src.needs_account else ""
        state["missing"].append(f"Switch {name} to Real in Settings > Connections{extra}.")
    return state


def platform_status(db: Session, client_id: str, *, now: Any = None) -> list[dict[str, Any]]:
    """Status of every platform for this client, built from live app state."""
    cid = require_client_id(client_id)
    cur = as_utc(now) or utcnow()
    since = cur - timedelta(days=LIVE_WINDOW_DAYS)
    conns = _connections(db, cid)
    enabled = dict(get_settings(db, cid).get("sources") or {})
    jobs = _job_counts(db, cid, since)
    profiles = _profiles(db, cid)
    out: list[dict[str, Any]] = []
    for spec in PLATFORMS:
        sources = [_source_state(s, conns, enabled) for s in spec.sources]
        live_recent = sum(jobs.get((p, "live"), (0, None))[0] for p in spec.find_platforms)
        sample_total = sum(1 for p in spec.find_platforms if (p, "sample") in jobs)
        last_live = max((as_utc(jobs[(p, "live")][1]) for p in spec.find_platforms if (p, "live") in jobs and jobs[(p, "live")][1]), default=None)
        profile = profiles.get(spec.profile) if spec.profile else None
        states = [s["state"] for s in sources if s["state"] != "none"]

        if not states:  # profile-only platform
            pstatus = (profile or {}).get("status", "not_started")
            status = {"live": "live", "approved": "ready"}.get(pstatus, "needs_setup")
        elif live_recent:
            status = "live"
        elif "ready" in states:
            status = "ready"
        elif states and all(s == "off" for s in states):
            status = "off"
        elif "practice" in states:
            status = "practice"
        else:
            status = "needs_setup"

        next_steps: list[str] = []
        for s in sources:
            if s["state"] in ("practice", "needs_setup"):
                next_steps += [m for m in s["missing"] if m not in next_steps]
        if spec.profile and (profile or {}).get("status") in (None, "not_started", "draft"):
            next_steps.append("Draft and approve the profile text in Jobs > Profiles.")
        if status == "ready" and any(s["via"] == VIA_EMAIL for s in sources):
            next_steps.append("Waiting for the first alert email: check the alert filter puts emails under the Gmail label.")

        out.append({
            "key": spec.key, "label": spec.label, "group": spec.group,
            "status": status, "status_label": STATUS_LABELS[status],
            "sources": sources,
            "needs_account": any(s.needs_account for s in spec.sources if s.via != VIA_NONE) or spec.group in ("marketplace", "talent_network", "directory"),
            "live_jobs_recent": live_recent, "has_sample_jobs": bool(sample_total), "last_live_job_at": iso(last_live),
            "profile": {"key": spec.profile, "status": (profile or {}).get("status", "not_started")} if spec.profile else None,
            "can": spec.can, "cannot": spec.cannot, "alternative": spec.alternative,
            "setup": list(spec.setup), "next_steps": next_steps, "notes": list(spec.notes), "signup_url": spec.signup_url,
        })
    return out


def platforms_overview(db: Session, client_id: str) -> dict[str, Any]:
    items = platform_status(db, client_id)
    totals: dict[str, int] = {}
    for item in items:
        totals[item["status"]] = totals.get(item["status"], 0) + 1
    return {"platforms": items, "totals": totals, "live_window_days": LIVE_WINDOW_DAYS, "status_labels": STATUS_LABELS}
