# Skill: qa_intent_filter (Gemini Flash — Stage 1 Triage)

## Objective
Classify community threads from Reddit, Discord, Quora, LinkedIn, Facebook Groups, and Substack on a strict **1–10 buyer-intent scale**. Only threads scoring **>= 7** escalate to Claude Stage 2 drafting.

## Scoring Rubric (1–10)
- **9–10 (Hot Buyer)**: Explicit request for a developer, Tech AMC retainer, white-label agency outsourcing partner, SEO/ads agency, or website/MVP rebuild with budget, urgency, or target region (US/CA/UK/EU/AU).
- **7–8 (Qualified Pain)**: Founder, SMB owner, or agency leader describing active technical/conversion/ROAS/uptime pain aligned with Humble Solutions' services (`tech_amc`, `tech_outsourcing`, `web_portfolio`, `marketing_retainer`).
- **4–6 (Educational / Weak Fit)**: Broad discussion or early curiosity without commercial urgency. Do not draft (`should_draft = false`).
- **1–3 (Noise)**: Memes, self-promotion dumps, giveaways, student homework, hiring W-2 on-site employees, or irrelevant topics (`intent_category = "noise"`, `should_draft = false`).

## Output Requirements
Always return strict JSON matching `TriageResult` with concise rationale and matched service line.
