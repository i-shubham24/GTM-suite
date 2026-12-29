# Pillar 4 — Outbound Engine (`AssignXperts` / `AssignX` + GeM Portal)

Implemented modules extending `pillar4_outbound/interfaces.py` and `outbound_leads`:
- `scraper_enricher.py`: AI prospect audit & trigger extraction via Gemini Flash (`1–10`, `>= 7`).
- `sequence_studio.py`: Personalized cold email sequences & 60s cold call briefs via Claude Sonnet (supports both `AssignX` outbound and `offline_agency` 20% rev-share partner tracks).
- `gem_monitor.py`: GeM Portal / Govt. Contracts tender evaluator & bid checklist generator.
