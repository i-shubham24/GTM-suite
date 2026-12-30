"""SAMPLE practice fixtures (author-written, clearly labelled origin="sample", sample_data=true).

Do not extend these with more template-cloned rows. Real recorded and human-labelled data comes from
the team via ``python cli.py label-export`` / ``label-import`` (Sprint 0 golden sets).
"""

from __future__ import annotations

import json
from pathlib import Path

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _write_jsonl(name: str, rows: list[dict]) -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    path = FIXTURES_DIR / name
    rows = [{**r, "origin": "sample", "sample_data": True} for r in rows]
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def build_jobs_fixture() -> list[dict]:
    """Diverse job posts across Upwork, Freelancer, and Remotive/HN Job Boards for Humble Solutions."""
    entries = [
        ("job-01", "upwork", "humble_solutions", "Shopify Plus Checkout LCP Speed Optimization + Monthly AMC", "US storefront losing Apple Pay mobile orders at 4.6s LCP. Need theme audit, staging pipeline, and ongoing maintenance retainer ($3,200 + $800/mo).", 9, "tech_amc", "US", "contract"),
        ("job-02", "freelancer", "humble_solutions", "White-Label Next.js & FastAPI Partner for UK Digital Agency", "We run SEO/PPC retainers for 14 clients and need an invisible engineering pod for builds and monthly upkeep.", 9, "tech_outsourcing", "UK", "contract"),
        ("job-03", "upwork", "humble_solutions", "Payments Operations Specialist (Full-time W2 Payroll Role)", "Handle daily payment reconciliation, chargeback queues, ACH settlement spreadsheets, and banking compliance.", 2, "none", "US", "full_time"),
        ("job-04", "job_board", "humble_solutions", "Remotive: Staff Kubernetes IAM Security Engineer (Full-time)", "Internal salaried security engineer for SOC2 audits and enterprise IAM.", 2, "none", "EU", "full_time"),
        ("job-05", "upwork", "humble_solutions", "WordPress Multi-Site Security & Uptime Maintenance Retainer (12 sites)", "Australian agency wants fixed monthly AMC covering off-site backups, malware scans, and staged plugin updates.", 9, "tech_amc", "AU", "contract"),
        ("job-06", "freelancer", "humble_solutions", "Technical SEO & Landing Conversion Audit for Canadian SaaS", "Organic traffic stalled after migration; need Core Web Vitals cleanup and monthly SEO retainer.", 8, "marketing_retainer", "CA", "contract"),
        ("job-07", "upwork", "humble_solutions", "Free unpaid volunteer tutor for college React assignment", "Student project with zero budget looking for free mentorship.", 1, "none", "global", "unpaid"),
        ("job-08", "freelancer", "humble_solutions", "SaaS Conversion Website Redesign + Cal.com Booking Funnel", "London fintech startup needs Next.js conversion hub before Series A press.", 8, "web_portfolio", "UK", "contract"),
        ("job-09", "upwork", "humble_solutions", "Overnight PDF Invoice Data Entry Clerk ($4/hr)", "Manual copy-paste from scanned PDF receipts into spreadsheets.", 2, "none", "global", "contract"),
        ("job-10", "job_board", "humble_solutions", "HN Who's Hiring: Contract Frontend + Python Sprint Pod ($10k/mo)", "US logistics SaaS open to external agency sprint pod for dashboard revamp.", 8, "tech_outsourcing", "US", "contract"),
        ("job-11", "upwork", "assignxperts", "Enterprise Ops Task Assignment & SLA Workflow Consultant", "Looking for software solution like AssignX to track multi-branch SOP handoffs.", 9, "assignx_saas", "US", "contract"),
        ("job-12", "freelancer", "humble_solutions", "Shopify Checkout Bugfix After App Install (Urgent Fix)", "Mobile cart drawer throws 500 error in UK store; need reliable developer ASAP.", 9, "tech_amc", "UK", "contract"),
    ]
    rows: list[dict] = []
    for eid, plat, target_client, title, body, score, svc, reg, jtype in entries:
        rows.append({
            "external_id": eid,
            "platform": plat,
            "target_client": target_client,
            "title": title,
            "body": body,
            "url": f"https://example.invalid/jobs/{eid}",
            "expected_score": score,
            "expected_service": svc,
            "region": reg,
            "job_type": jtype,
            "origin": "sample",
        })
    return rows


def build_threads_fixture() -> list[dict]:
    """Diverse community Q/A threads incl. non-buyer coding traps, student homework, Show HN, and real buyer pain."""
    entries = [
        ("th-01", "reddit", "humble_solutions", "r/shopify", "Need a reliable dev to fix my Shopify checkout before Friday promos", "Checkout throws 502 on mobile Apple Pay and Lighthouse LCP is 5.1s. Ready to hire a contractor or agency.", 9, "tech_amc", "US"),
        ("th-02", "reddit", "humble_solutions", "r/WordPress", "Anyone know how to stop WordPress sites getting hacked after plugin updates?", "Two client sites in Berlin got hit with redirect malware this month. Looking for an ongoing maintenance & security partner.", 9, "tech_amc", "EU"),
        ("th-03", "hackernews", "both", "Hacker News", "Show HN: I built a tiny Rust CLI for parsing TOML files over the weekend", "Open source side project just for fun, MIT licensed, curious what folks think.", 2, "none", "global"),
        ("th-04", "stackexchange", "both", "Stack Overflow", "Why does my React useEffect infinite loop run on state update?", "Trying to learn JavaScript async fetch in my semester lab assignment.", 1, "none", "global"),
        ("th-05", "stackexchange", "both", "Stack Overflow", "Python asyncio TypeError: coroutine was never awaited", "How do I await this helper inside my unit script? Compile error in local IDE.", 1, "none", "global"),
        ("th-06", "stackexchange", "both", "Stack Overflow", "Java NullPointerException inside stream map filter", "Student assignment throwing exception on line 14.", 1, "none", "global"),
        ("th-07", "linkedin", "humble_solutions", "LinkedIn Founder Post", "Drowning in client dev overflow — need white-label Next.js agency partner (UK)", "We signed 4 SEO retainers this month and our web team is booked solid for 8 weeks.", 9, "tech_outsourcing", "UK"),
        ("th-08", "reddit", "both", "r/SaaS", "Fresh CS graduate looking for a frontend internship in Canada", "Attached my resume below, happy to work for mentorship.", 2, "none", "CA"),
        ("th-09", "quora", "humble_solutions", "Quora Business", "Spending $4k/mo on Google Ads while landing page converts at 0.4%", "Australian clinic wants conversion audit, website redesign, and technical SEO retainer.", 8, "marketing_retainer", "AU"),
        ("th-10", "discord", "both", "Discord #founders-help", "Funny SaaS pricing meme thread — drop your screenshots", "Just sharing memes today, nothing serious.", 1, "none", "global"),
        ("th-11", "reddit", "assignxperts", "r/operations", "Multi-branch clinics wasting 14 hours/week tracking handoffs in spreadsheets", "Looking for task assignment and SLA compliance software with branch audit logs.", 9, "assignx_saas", "US"),
        ("th-12", "substack", "humble_solutions", "Substack Founder Notes", "Need an invisible tech partner for ongoing client AMC retainers (20% share)", "Creative agency losing maintenance tickets and looking for white-label engineering.", 8, "tech_outsourcing", "US"),
    ]
    return [
        {
            "external_id": eid,
            "platform": plat,
            "target_client": target_client,
            "channel_label": ch,
            "title": title,
            "body": body,
            "url": f"https://example.invalid/threads/{eid}",
            "expected_intent": intent,
            "expected_service": svc,
            "region": reg,
            "origin": "sample",
        }
        for eid, plat, target_client, ch, title, body, intent, svc, reg in entries
    ]


def build_youtube_fixture() -> list[dict]:
    """Client-isolated YouTube competitor stats (20 videos each; true >= 2.5x median outliers only)."""
    channels = [
        ("@agency_growth_lab", "humble_solutions", 4200, "Agency white-label retainers & delivery SLAs"),
        ("@shopify_cro_insider", "humble_solutions", 6800, "Shopify checkout speed & Core Web Vitals rescues"),
        ("@saas_seo_sprint", "humble_solutions", 5400, "Technical SEO & conversion funnels"),
        ("@ops_automation_hq", "assignxperts", 3100, "Multi-branch SOP & AssignX workflow automation"),
        ("@gov_tender_desk", "assignxperts", 2600, "GeM & enterprise procurement workflows"),
    ]
    rows: list[dict] = []
    for c_idx, (handle, target_client, base_median, theme) in enumerate(channels):
        videos = []
        for v_idx in range(1, 21):
            is_outlier = v_idx in (4, 11, 18)
            views = int(base_median * (2.8 + (v_idx % 3) * 0.35)) if is_outlier else int(base_median * (0.65 + ((v_idx + c_idx) % 7) * 0.12))
            videos.append({
                "video_id": f"yt-{c_idx+1}-{v_idx:02d}",
                "title": f"{theme} teardown episode {v_idx}",
                "url": f"https://youtube.com/watch?v=sample_{c_idx+1}_{v_idx:02d}",
                "views": views,
                "published_days_ago": v_idx * 3,
            })
        rows.append({
            "profile_handle": handle,
            "target_client": target_client,
            "platform": "youtube",
            "profile_url": f"https://www.youtube.com/{handle}",
            "recorded_median_views": base_median,
            "videos": videos,
            "origin": "sample",
        })
    return rows


def build_apollo_fixture() -> list[dict]:
    """Client-isolated Apollo-shaped sample leads."""
    entries = [
        ("apollo-ax-1", "assignxperts", "Meridian Clinics Group", "https://meridianclinics.example", "ops@meridianclinics.example", True, "US", "Healthcare Ops", 9, "Hiring 3 branch coordinators; manual spreadsheet SLA tracking"),
        ("apollo-ax-2", "assignxperts", "Thames Logistics Ltd", "https://thameslogistics.example", "coo@thameslogistics.example", True, "UK", "Supply Chain", 9, "Multi-depot dispatch delays and recurring escalation bottlenecks"),
        ("apollo-ax-3", "assignxperts", "HarbourBridge Accounting", "https://harbourbridge.example", "admin@harbourbridge.example", True, "AU", "Multi-office Finance", 8, "Manual client onboarding checklists across 4 offices"),
        ("apollo-ax-4", "assignxperts", "CatchAll Unverified Co", "https://catchall.example", "info@catchall.example", False, "US", "General", 3, "Unverified catch-all mailbox; skip outbound push"),
        ("apollo-hs-1", "humble_solutions", "MaplePeak Creative Agency", "https://maplepeak.example", "founder@maplepeak.example", True, "CA", "Marketing Agency", 9, "SEO agency scaling client retainers needing white-label Next.js & AMC pod"),
    ]
    return [
        {
            "external_id": eid,
            "target_client": tc,
            "company_name": comp,
            "website": site,
            "contact_email": email,
            "email_verified": verified,
            "region": reg,
            "industry": ind,
            "expected_score": score,
            "notes": note,
            "origin": "sample",
        }
        for eid, tc, comp, site, email, verified, reg, ind, score, note in entries
    ]


def build_gem_fixture() -> list[dict]:
    """Recorded GeM-shaped bids strictly tagged target_client=assignxperts."""
    depts = [
        ("GEM/2026/B/742001", "Ministry of Electronics & IT (NIC Cell)", "Web Portal Redesign, Security Audit & 3-Year AMC", "Delhi", 1800000, "2027-01-18 17:00 IST", True, True, 8),
        ("GEM/2026/B/742002", "National Health Authority Digital Mission", "Enterprise Task Workflow & SLA Tracking SaaS (AssignX fit)", "Maharashtra", 2400000, "2027-01-22 17:00 IST", True, True, 9),
        ("GEM/2026/B/742003", "State Industrial Development Corp", "Hardware Server Rack Supply & On-site Cabling", "Gujarat", 4500000, "2027-01-25 15:00 IST", False, False, 2),
    ]
    return [
        {
            "external_id": bid_no,
            "bid_number": bid_no,
            "target_client": "assignxperts",
            "department": dept,
            "title": title,
            "state": state,
            "estimated_value_inr": est_val,
            "deadline": deadline,
            "msme_exemption": msme,
            "turnover_required_inr": 500000 if elig else 50000000,
            "expected_score": score,
            "eligibility_checks": [
                {"rule": "Software / IT Services GeM Category", "passed": elig, "source_page": 1},
                {"rule": "Turnover & Past Orders Threshold", "passed": elig, "source_page": 3},
                {"rule": "MSME Exemption", "passed": msme, "source_page": 4},
            ],
            "url": f"https://bidplus.gem.gov.in/showbidDocument/{bid_no.split('/')[-1]}",
            "origin": "sample",
        }
        for bid_no, dept, title, state, est_val, deadline, msme, elig, score in depts
    ]


def build_local_shops_fixture() -> list[dict]:
    """Local stores strictly for Humble Solutions Offline pillar."""
    entries = [
        ("shop-01", "Sharma Supermart & Kirana", "Grocery Store", "Sector 17 Market, Chandigarh", False, 3.6, 22, 8),
        ("shop-02", "BrightSmile Dental Studio", "Dental Clinic", "Sector 35, Chandigarh", False, 4.3, 41, 8),
        ("shop-03", "Apex Diagnostics & Lab", "Medical Lab", "Phase 3B2, Mohali", True, 4.5, 118, 5),
    ]
    return [
        {
            "external_id": eid,
            "target_client": "humble_solutions",
            "shop_name": name,
            "category": cat,
            "area": area,
            "has_website": has_site,
            "google_rating": rating,
            "review_count": reviews,
            "expected_score": score,
            "pitch": "Google Business Profile + WhatsApp catalog + QR loyalty card (build + monthly AMC)",
            "origin": "sample",
        }
        for eid, name, cat, area, has_site, rating, reviews, score in entries
    ]


def build_inbound_fixture() -> list[dict]:
    """Inbound inquiry leads incl. traps (gibberish, price-only, unoffered service, angry client, agency-for-client)."""
    entries = [
        ("inb-01", "humble_solutions", "Alex Rivera", "alex@northstarretail.com", "NorthStar Retail", "tech_amc", "demo", "Our Shopify store keeps spiking to 5s LCP on checkout. Looking for a monthly maintenance partner.", False, 9),
        ("inb-02", "humble_solutions", "Priya Nair", "priya@brightagency.co.uk", "BrightAgency UK", "tech_outsourcing", "partnership", "We are a UK SEO agency enquiring for our client portfolio build overflow at 20% partner share.", True, 9),
        ("inb-03", "humble_solutions", "Sam Lee", "sam@gmail.com", "Sam Co", "pricing", "pricing", "Just send exact pricing quote and discounts right now.", True, 5),
        ("inb-04", "humble_solutions", "Test", "x@gmail.com", "", "something else", "other", "asdf", True, 1),
        ("inb-05", "humble_solutions", "Client Ops", "ops@angryco.com", "AngryCo", "support", "complaint", "This delay is unacceptable and I want a refund today.", True, 3),
        ("inb-06", "assignxperts", "Jordan Bell", "jbell@meridianops.com", "Meridian Ops", "assignx_saas", "demo", "We want a 12-min demo of AssignX for 6 clinic branches tracking SOP handoffs.", False, 9),
    ]
    return [
        {
            "external_id": eid,
            "target_client": tc,
            "contact_name": name,
            "contact_email": email,
            "company_name": comp,
            "requested_service": svc,
            "inquiry_type": itype,
            "body": body,
            "expects_human_handoff": handoff,
            "expected_score": score,
            "origin": "sample",
        }
        for eid, tc, name, email, comp, svc, itype, body, handoff, score in entries
    ]


def write_all_fixtures() -> dict[str, int]:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    jobs = build_jobs_fixture()
    threads = build_threads_fixture()
    yt = build_youtube_fixture()
    apollo = build_apollo_fixture()
    gem = build_gem_fixture()
    shops = build_local_shops_fixture()
    inbound = build_inbound_fixture()

    _write_jsonl("jobs.jsonl", jobs)
    _write_jsonl("threads.jsonl", threads)
    (FIXTURES_DIR / "youtube_channels.json").write_text(json.dumps(yt, indent=2), encoding="utf-8")
    _write_jsonl("apollo_leads.jsonl", apollo)
    _write_jsonl("gem_tenders.jsonl", gem)
    _write_jsonl("local_shops.jsonl", shops)
    _write_jsonl("inbound_messages.jsonl", inbound)
    return {
        "jobs": len(jobs),
        "threads": len(threads),
        "youtube_channels": len(yt),
        "apollo_leads": len(apollo),
        "gem_tenders": len(gem),
        "local_shops": len(shops),
        "inbound_messages": len(inbound),
    }


if __name__ == "__main__":
    print(json.dumps(write_all_fixtures()))
