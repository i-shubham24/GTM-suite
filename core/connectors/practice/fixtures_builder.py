"""Deterministic generator for realistic recorded Phase 1 practice fixtures."""

from __future__ import annotations

import json
from pathlib import Path

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _write_jsonl(name: str, rows: list[dict]) -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    path = FIXTURES_DIR / name
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def build_jobs_fixture() -> list[dict]:
    """60 realistic job posts across Upwork, Freelancer, and Job Boards with labelled fit scores (2..9)."""
    anchors = [
        ("job-01", "upwork", "Need Shopify Plus developer to speed up checkout LCP from 4.6s to under 2s", "US Shopify store losing mobile conversion on checkout; need full Core Web Vitals optimization and monthly AMC support. Budget $3,500 + retainer.", 9, "tech_amc", "US", "contract"),
        ("job-02", "freelancer", "Looking for white-label Next.js and FastAPI partner for marketing agency overflow", "UK digital agency needs ongoing development partner for client builds and maintenance retainers.", 9, "tech_outsourcing", "UK", "contract"),
        ("job-03", "upwork", "Payments Operations Specialist (Full-time W2 Payroll Role)", "Handle daily payment reconciliation, chargeback queues, ACH settlement spreadsheets, and banking compliance.", 2, "none", "US", "full_time"),
        ("job-04", "job_board", "Remotive: Senior Backend Security Auditor (Kubernetes & Go)", "Full-time remote security engineer managing internal IAM and SOC2 controls.", 2, "none", "EU", "full_time"),
        ("job-05", "upwork", "Monthly WordPress Security & Uptime Maintenance Retainer (12 client sites)", "Australian agency wants fixed monthly AMC covering backups, malware monitoring, and plugin updates.", 9, "tech_amc", "AU", "contract"),
        ("job-06", "freelancer", "B2B SaaS SEO & Technical Content Retainer ($2,000/mo)", "Canadian SaaS team wants organic search audit, schema cleanup, and monthly growth execution.", 8, "marketing_retainer", "CA", "contract"),
        ("job-07", "upwork", "Free unpaid internship for student React learner", "Zero budget student school project looking for free volunteer tutor.", 1, "none", "global", "unpaid"),
        ("job-08", "freelancer", "React + Node SaaS MVP rebuild + conversion portfolio site", "London fintech startup needs production UI overhaul and lead capture funnel in 6 weeks.", 8, "web_portfolio", "UK", "contract"),
        ("job-09", "upwork", "Manual Data Entry Clerk for PDF Invoices ($4/hr)", "Copy rows from scanned invoices into Excel overnight.", 2, "none", "global", "contract"),
        ("job-10", "job_board", "HN Who's Hiring: Contract Next.js + Python Platform Lead", "Series A US B2B SaaS open to external agency sprint pod ($12k/mo contract).", 8, "tech_outsourcing", "US", "contract"),
    ]
    rows: list[dict] = []
    domains = [
        ("Shopify checkout speed optimization", "tech_amc", 9, "US"),
        ("Next.js agency white-label development", "tech_outsourcing", 9, "UK"),
        ("Technical SEO & performance marketing retainer", "marketing_retainer", 8, "CA"),
        ("Website redesign & Cal.com conversion funnel", "web_portfolio", 8, "AU"),
        ("Legacy PHP CRM maintenance & bugfix AMC", "tech_amc", 7, "EU"),
        ("SaaS analytics dashboard sprint pod", "tech_outsourcing", 7, "US"),
        ("Customer Support Tier-1 Call Center Rep", "none", 2, "US"),
        ("Graphic T-Shirt Illustrator for Etsy Store", "none", 2, "global"),
        ("Desktop IT Helpdesk Cable Installer (On-site)", "none", 1, "CA"),
        ("Crypto Meme Token Community Moderator", "none", 2, "global"),
    ]
    for eid, plat, title, body, label, svc, reg, jtype in anchors:
        rows.append({
            "external_id": eid,
            "platform": plat,
            "title": title,
            "body": body,
            "url": f"https://example.invalid/jobs/{eid}",
            "expected_score": label,
            "expected_service": svc,
            "region": reg,
            "job_type": jtype,
            "origin": "sample",
        })
    platforms = ("upwork", "freelancer", "job_board")
    for idx in range(11, 61):
        topic, svc, score, reg = domains[(idx - 11) % len(domains)]
        plat = platforms[idx % len(platforms)]
        is_trap = score <= 3
        jtype = "full_time" if is_trap and idx % 2 == 0 else "contract"
        budget = "$20/hr" if is_trap else "$2,800 project + $900/mo AMC"
        rows.append({
            "external_id": f"job-{idx:02d}",
            "platform": plat,
            "title": f"{topic} ({reg} #{idx})",
            "body": f"{'Internal salaried role' if is_trap else 'Agency / client project'} seeking {topic}. Estimated {budget}.",
            "url": f"https://example.invalid/jobs/job-{idx:02d}",
            "expected_score": score,
            "expected_service": svc,
            "region": reg,
            "job_type": jtype,
            "origin": "sample",
        })
    return rows


def build_threads_fixture() -> list[dict]:
    """80 realistic community Q/A threads incl. traps (Show HN, homework, memes, job seekers) and strong buyer pain."""
    anchors = [
        ("th-01", "reddit", "r/shopify", "Need a reliable dev to fix my Shopify checkout before Friday promos", "Checkout throws 502 on mobile Apple Pay and Lighthouse LCP is 5.1s. Ready to hire a contractor or agency.", 9, "tech_amc", "US"),
        ("th-02", "reddit", "r/WordPress", "Anyone know how to stop WordPress sites getting hacked after plugin updates?", "Two client sites in Berlin got hit with redirect malware this month. Looking for an ongoing maintenance & security partner.", 9, "tech_amc", "EU"),
        ("th-03", "hackernews", "Hacker News", "Show HN: I built a tiny Rust CLI for parsing TOML files over the weekend", "Open source side project just for fun, curious what folks think of the syntax.", 2, "none", "global"),
        ("th-04", "stackexchange", "Stack Overflow", "Homework help: Why does my React useEffect infinite loop in CS101 lab?", "My professor wants me to fix state updates in a toy todo assignment due tonight.", 1, "none", "global"),
        ("th-05", "linkedin", "LinkedIn Founder Post", "Drowning in client dev overflow — need white-label Next.js agency partner (UK)", "We signed 4 SEO retainers this month and our web team is booked solid for 8 weeks.", 9, "tech_outsourcing", "UK"),
        ("th-06", "reddit", "r/SaaS", "Fresh CS graduate looking for a frontend internship in Canada", "Attached my resume below, happy to work anywhere for experience.", 2, "none", "CA"),
        ("th-07", "quora", "Quora Business", "Why are we spending $4k/mo on Google Ads when our landing page converts at 0.4%?", "Australian B2B clinic wants conversion audit, website redesign, and technical SEO.", 8, "marketing_retainer", "AU"),
        ("th-08", "discord", "Discord #founders-help", "Funny SaaS pricing meme thread — drop your best screenshots", "Just sharing memes from SaaStr today, nothing serious.", 1, "none", "global"),
        ("th-09", "reddit", "r/operations", "Multi-branch clinics wasting 14 hours/week tracking handoffs in spreadsheets", "Looking for task assignment and SOP compliance software with role permissions.", 9, "assignx_saas", "US"),
        ("th-10", "substack", "Substack Founder Notes", "Looking for an external tech partner to handle ongoing client AMC retainers", "Our creative agency keeps losing hosting/maintenance tickets and needs a 20% partner.", 8, "tech_outsourcing", "US"),
    ]
    rows: list[dict] = []
    for eid, plat, ch, title, body, label, svc, reg in anchors:
        rows.append({
            "external_id": eid,
            "platform": plat,
            "channel_label": ch,
            "title": title,
            "body": body,
            "url": f"https://example.invalid/threads/{eid}",
            "expected_intent": label,
            "expected_service": svc,
            "region": reg,
            "origin": "sample",
        })
    patterns = [
        ("reddit", "r/agency", "White-label React & FastAPI overflow partner needed for Q1 client sprints", "Seeking reliable dev shop in US/UK timezones for recurring build + AMC work.", 9, "tech_outsourcing", "UK"),
        ("reddit", "r/ecommerce", "Shopify store speed crashed after app installs — agency recommendation?", "Conversion dropped 22% in Canada; need speed rescue and monthly monitoring.", 8, "tech_amc", "CA"),
        ("linkedin", "LinkedIn B2B", "Looking for technical SEO + performance marketing agency on monthly retainer", "Need clear reporting and conversion rate fixes for our US SaaS.", 8, "marketing_retainer", "US"),
        ("quora", "Quora SaaS", "How do growing logistics teams eliminate spreadsheet task chasing?", "Need structured task delegation, SLA timers, and branch audit logs.", 8, "assignx_saas", "AU"),
        ("hackernews", "Hacker News", "Show HN: Minimalist Pomodoro timer written in Zig", "Built this for fun, MIT licensed, feedback welcome.", 2, "none", "global"),
        ("stackexchange", "Stack Overflow", "University Data Structures Homework: Dijkstra shortest path bug", "Getting NullPointerException in Java lab assignment.", 1, "none", "global"),
        ("reddit", "r/webdev", "Meme Monday: CSS centering struggles in 2026", "Haha just venting about flexbox memes.", 1, "none", "global"),
        ("reddit", "r/forhire", "Junior dev looking for $15/hr part-time mentorship", "Looking to get hired as an apprentice.", 2, "none", "global"),
        ("facebook", "FB Shopify Founders", "Website keeps going down under Meta ad traffic — need emergency dev + AMC", "Looking for permanent technical team on monthly retainer.", 9, "tech_amc", "AU"),
        ("discord", "Discord #ops-leads", "We keep missing branch SOP handoffs every Monday shift", "Is there a lightweight ops tool like AssignX to track team tasks?", 8, "assignx_saas", "UK"),
    ]
    for idx in range(11, 81):
        plat, ch, title, body, intent, svc, reg = patterns[(idx - 11) % len(patterns)]
        rows.append({
            "external_id": f"th-{idx:02d}",
            "platform": plat,
            "channel_label": ch,
            "title": f"{title} (#{idx})",
            "body": body,
            "url": f"https://example.invalid/threads/th-{idx:02d}",
            "expected_intent": intent,
            "expected_service": svc,
            "region": reg,
            "origin": "sample",
        })
    return rows


def build_youtube_fixture() -> list[dict]:
    """5 real-shaped YouTube competitor channels x 20 videos each (only ~15% >= 2.5x channel median)."""
    channels = [
        ("@agency_growth_lab", 4200, "B2B agency retainers & white-label delivery"),
        ("@shopify_cro_insider", 6800, "Shopify checkout speed & CRO teardowns"),
        ("@ops_automation_hq", 3100, "Multi-branch SOP & AssignX workflow automation"),
        ("@saas_seo_sprint", 5400, "Technical SEO & conversion funnels"),
        ("@gov_tender_desk", 2600, "GeM & enterprise compliance walkthroughs"),
    ]
    rows: list[dict] = []
    for c_idx, (handle, base_median, theme) in enumerate(channels):
        videos: list[dict] = []
        for v_idx in range(1, 21):
            # True outlier distribution: only 3 out of 20 videos are >= 2.5x median
            if v_idx in (4, 11, 18):
                views = int(base_median * (2.7 + (v_idx % 3) * 0.4))
            else:
                views = int(base_median * (0.65 + ((v_idx + c_idx) % 7) * 0.14))
            videos.append({
                "video_id": f"yt-{c_idx+1}-{v_idx:02d}",
                "title": f"{theme}: Case Breakdown #{v_idx}",
                "url": f"https://youtube.com/watch?v=sample_{c_idx+1}_{v_idx:02d}",
                "views": views,
                "published_days_ago": v_idx * 3,
            })
        rows.append({
            "profile_handle": handle,
            "platform": "youtube",
            "profile_url": f"https://www.youtube.com/{handle}",
            "recorded_median_views": base_median,
            "videos": videos,
            "origin": "sample",
        })
    return rows


def build_apollo_fixture() -> list[dict]:
    """25 Apollo-shaped B2B ICP prospects clearly marked origin=sample."""
    companies = [
        ("Meridian Clinics Group", "https://meridianclinics.example", "ops@meridianclinics.example", "US", "Healthcare Ops", 9, "Hiring 3 branch coordinators; reporting stuck in spreadsheets"),
        ("Thames Logistics Ltd", "https://thameslogistics.example", "coo@thameslogistics.example", "UK", "Supply Chain", 9, "Multi-depot dispatch delays and SLA misses"),
        ("MaplePeak Commerce", "https://maplepeak.example", "founder@maplepeak.example", "CA", "Ecommerce Agency", 8, "Agency scaling retainers needing white-label Next.js & AMC support"),
        ("HarbourBridge Accounting", "https://harbourbridge.example", "admin@harbourbridge.example", "AU", "Multi-office Finance", 8, "Manual client onboarding checklists across 4 offices"),
        ("NordicCraft Retail", "https://nordiccraft.example", "tech@nordiccraft.example", "EU", "Retail Ops", 7, "Legacy store maintenance and task tracking friction"),
    ]
    rows: list[dict] = []
    for idx in range(1, 26):
        comp, site, email, reg, ind, score, note = companies[(idx - 1) % len(companies)]
        suffix = "" if idx <= 5 else f" Division {idx}"
        rows.append({
            "external_id": f"apollo-{idx:02d}",
            "company_name": f"{comp}{suffix}",
            "website": site,
            "contact_email": email,
            "email_verified": idx % 5 != 0,
            "region": reg,
            "industry": ind,
            "expected_score": score if idx % 5 != 0 else 4,
            "notes": note if idx % 5 != 0 else "Unverified catch-all domain; skip outbound push",
            "origin": "sample",
        })
    return rows


def build_gem_fixture() -> list[dict]:
    """40 recorded GeM-shaped bids with real-format bid numbers, deadlines, turnover & EMD rules."""
    depts = [
        ("Ministry of Electronics & IT (NIC Cell)", "Web Portal Redesign, Security Audit & 3-Year AMC", "Delhi", 1800000, True, True),
        ("National Health Authority Digital Mission", "Enterprise Task Workflow & SLA Tracking SaaS (AssignX fit)", "Maharashtra", 2400000, True, False),
        ("Smart Cities Municipal Directorate", "Responsive Citizen Website + Performance Monitoring AMC", "Karnataka", 1250000, True, True),
        ("State Industrial Development Corp", "Hardware Server Rack Supply & On-site Cabling", "Gujarat", 4500000, False, False),
    ]
    rows: list[dict] = []
    for idx in range(1, 41):
        dept, title, state, est_val, msme_exempt, eligible = depts[(idx - 1) % len(depts)]
        bid_no = f"GEM/2026/B/{742000 + idx}"
        rows.append({
            "external_id": bid_no,
            "bid_number": bid_no,
            "department": dept,
            "title": f"{title} (Lot {idx})",
            "state": state,
            "estimated_value_inr": est_val,
            "deadline": f"2027-01-{(idx % 20) + 10:02d} 17:00 IST",
            "msme_exemption": msme_exempt,
            "turnover_required_inr": 500000 if eligible else 50000000,
            "expected_score": 8 if eligible else 3,
            "eligibility_checks": [
                {"rule": "IT / Software Services GeM Category", "passed": True, "source_page": 1},
                {"rule": "Minimum Turnover Threshold", "passed": eligible, "source_page": 3},
                {"rule": "MSME Exemption Available", "passed": msme_exempt, "source_page": 4},
            ],
            "url": f"https://bidplus.gem.gov.in/showbidDocument/{742000 + idx}",
            "origin": "sample",
        })
    return rows


def build_local_shops_fixture() -> list[dict]:
    """15 local shops for Offline & Partners shop-visit routes."""
    cats = ["Grocery Store", "Dental Clinic", "Auto Workshop", "Hardware Supplier", "Bakery & Cafe"]
    rows: list[dict] = []
    for idx in range(1, 16):
        cat = cats[(idx - 1) % len(cats)]
        has_site = idx % 3 == 0
        rows.append({
            "external_id": f"shop-{idx:02d}",
            "shop_name": f"Neighborhood {cat} #{idx}",
            "category": cat,
            "area": "Sector 17 Commercial Market" if idx % 2 == 0 else "Main High Street",
            "has_website": has_site,
            "google_rating": 4.1 if idx % 2 else 3.4,
            "review_count": 18 + idx * 3,
            "expected_score": 5 if has_site else 8,
            "pitch": "Google Business Profile + WhatsApp ordering + QR loyalty page (1-time build + monthly AMC)",
            "origin": "sample",
        })
    return rows


def write_all_fixtures() -> dict[str, int]:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    jobs = build_jobs_fixture()
    threads = build_threads_fixture()
    yt = build_youtube_fixture()
    apollo = build_apollo_fixture()
    gem = build_gem_fixture()
    shops = build_local_shops_fixture()

    _write_jsonl("jobs.jsonl", jobs)
    _write_jsonl("threads.jsonl", threads)
    (FIXTURES_DIR / "youtube_channels.json").write_text(json.dumps(yt, indent=2), encoding="utf-8")
    _write_jsonl("apollo_leads.jsonl", apollo)
    _write_jsonl("gem_tenders.jsonl", gem)
    _write_jsonl("local_shops.jsonl", shops)
    return {
        "jobs": len(jobs),
        "threads": len(threads),
        "youtube_channels": len(yt),
        "apollo_leads": len(apollo),
        "gem_tenders": len(gem),
        "local_shops": len(shops),
    }


if __name__ == "__main__":
    print(json.dumps(write_all_fixtures()))
