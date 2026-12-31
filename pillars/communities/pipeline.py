"""End-to-end Pillar 3 (Communities / Q&A) pipeline backed by HelperRunner + WorkflowEngine."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.ai.runner import HelperRunner
from core.config import get_settings, load_routing_config
from core.db.models import (
    FindRecord,
    InboxItemRecord,
    OpportunityRecord,
    QASetting,
    QASource,
    QAWatchlist,
    RunRecord,
)
from core.knowledge_base import KnowledgeBase
from core.models.scope import scoped_select
from core.workflow.engine import WorkflowEngine
from core.workflow.gates import evaluate_lead_gates
from core.workflow.inbox_service import approve_inbox_item
from core.workflow.pillars import is_pillar_active_for_client
from pillars.communities.adapters.base import IngestedPost, get_adapter
from pillars.communities.prompts import check_safety_flags


def _strip_dashes(text: str) -> str:
    return (text or "").replace("\u2014", ", ").replace("\u2013", "-").replace("--", "-")


class Pillar3Pipeline:
    """Runs discovery -> deduplication -> 3 Lead Gates -> HelperRunner triage & draft -> single Inbox."""

    def __init__(
        self,
        kb: KnowledgeBase | None = None,
        force_llm_mode: str | None = None,
    ) -> None:
        self.kb = kb or KnowledgeBase()
        self.force_llm_mode = force_llm_mode
        self.settings = get_settings()
        self.routing = load_routing_config()
        self._last_draft_meta: dict[str, Any] = {}

    def _prefer_real(self) -> bool:
        if (self.force_llm_mode or "").lower() == "mock":
            return False
        return (self.settings.llm_mode or "auto").lower() != "mock"

    def _min_intent_score(self, db: Session | None = None, entity_id: str = "humble_solutions") -> int:
        if db is not None:
            cfg = db.get(QASetting, entity_id)
            if cfg is not None:
                return int(cfg.min_intent_score)
        policy = self.routing.get("routing_policies", {}).get("pillar3_qa", {})
        return int(policy.get("min_intent_score_for_claude", self.settings.pillar3_min_intent_score))

    def _draft_and_build_reply(
        self,
        *,
        db: Session,
        runner: HelperRunner,
        entity_id: str,
        post: IngestedPost,
        matched_service: str,
        intent_score: int,
        rationale: str,
        run_id: int | None = None,
        angle: str = "Diagnostic Checklist",
        case_study_id: str = "",
        platform_preset: str = "",
        cta_mode: str = "no_link",
        tone_modifier: str = "default",
    ) -> tuple[str, str, list[str], str, list[str]]:
        """Draft natural reply via HelperRunner('reply_writer') and verify anti-spam rules."""
        entity = self.kb.get_entity(entity_id)
        case_study = None
        if case_study_id:
            case_study = next((c for c in entity.case_studies if c.id == case_study_id), None)
        if case_study is None:
            case_study = self.kb.match_case_study(
                entity_id,
                f"{post.title}\n{post.body}",
                service_line=None if matched_service in ("none", "") else matched_service,
            )

        payload = {
            "platform": platform_preset or post.platform,
            "channel_label": post.channel_label or post.platform,
            "title": post.title,
            "body": post.body[:2500],
            "intent_score": intent_score,
            "matched_service": matched_service,
            "rationale": rationale,
            "case_study_id": case_study.id if case_study else "",
            "case_study_title": case_study.title if case_study else "",
            "case_study_outcome": case_study.outcome_metric if case_study else "",
            "angle": angle,
            "cta_mode": cta_mode,
            "tone_modifier": tone_modifier,
        }
        out, ai_mode, warnings = runner.run_with_meta(
            "reply_writer",
            payload,
            run_id=run_id,
            prefer_real=self._prefer_real(),
        )
        reply_text = _strip_dashes(str(out.get("reply_text") or "")).strip()
        self._last_draft_meta = {
            "confidence": out.get("confidence", 0.5),
            "confidence_reasons": out.get("confidence_reasons", []),
        }
        resolved_cs = case_study.id if case_study else ""
        safety_flags = check_safety_flags(reply_text, entity.brand_voice, post.platform, [])
        return reply_text, resolved_cs, safety_flags, ai_mode, warnings

    def _process_post(
        self,
        *,
        db: Session,
        runner: HelperRunner,
        engine: WorkflowEngine,
        entity_id: str,
        source_id: int | None,
        post: IngestedPost,
        min_score: int,
        remaining_draft_budget: int,
        run_id: int | None = None,
    ) -> tuple[bool, bool, bool]:
        """Deduplicate, score via lead_checker_threads + 3 Lead Gates, and draft via reply_writer."""
        # Dedupe on the shared finds table only (legacy qa_opportunities is no longer written)
        existing = db.scalars(
            scoped_select(
                FindRecord,
                entity_id,
                FindRecord.platform == post.platform,
                FindRecord.external_id == post.external_id,
            )
        ).first()
        if existing is not None:
            return False, False, False

        payload_meta = post.raw_payload or {}
        origin = str(
            payload_meta.get("origin")
            or ("sample" if payload_meta.get("fixture") or post.external_id.startswith("demo_") else "manual" if payload_meta.get("captured") else "live")
        )
        if origin not in ("live", "sample", "manual", "import"):
            origin = "manual"

        find, is_new = engine.ingest_find(
            pillar="communities",
            platform=post.platform,
            external_id=post.external_id,
            url=post.url,
            title=post.title,
            body=post.body,
            origin=origin,
            source_id=None,
            raw_json={**(post.raw_payload or {}), "qa_source_id": source_id, "author": post.author, "channel_label": post.channel_label},
        )
        if not is_new:
            return False, False, False

        scored, _, score_warnings = runner.run_with_meta(
            "lead_checker_threads",
            {
                "platform": post.platform,
                "channel_label": post.channel_label or post.platform,
                "author": post.author,
                "title": post.title,
                "body": post.body[:2500],
                "url": post.url,
            },
            run_id=run_id,
            prefer_real=self._prefer_real(),
        )
        score = max(1, min(10, int(scored.get("score", 1))))
        category = str(scored.get("category") or ("high_intent" if score >= 8 else "medium_intent" if score >= min_score else "low_intent"))
        matched_service = str(scored.get("matched_service") or "none")
        region_match = str(scored.get("region") or "global")
        reasons = [str(r) for r in scored.get("reasons", [])]
        tier_signals = [str(s) for s in scored.get("tier_signals", [])]
        rationale = "; ".join(reasons) or f"Scored {score}/10 for {matched_service}"

        gate = evaluate_lead_gates(
            db,
            client_id=entity_id,
            title=post.title,
            body=post.body,
            score=score,
            website_url=post.url,
            requested_service=matched_service,
        )
        if gate.dedup_audit_note:
            reasons.append(gate.dedup_audit_note)

        core_opp = engine.score_find(
            find,
            score=score,
            reasons=reasons,
            matched_service=matched_service,
            region=region_match,
            min_score=min_score,
            tier=gate.tier,
            tier_signals=tier_signals or gate.tier_signals,
            assigned_owner=gate.kept_owner,
        )

        qualified = core_opp.status == "qualified"
        if not qualified:
            db.commit()
            return True, False, False

        if remaining_draft_budget <= 0:
            db.commit()
            return True, True, False

        item_warnings = list(score_warnings)
        if not gate.may_ai_speak:
            reply_text = f"[HUMAN HANDOFF REQUIRED] {gate.ai_block_reason}\nThread: {post.title[:220]}"
            case_study_id = ""
            safety_flags = ["human_only_gate"]
            ai_mode = "none"
            draft_confidence = 0.0
            draft_conf_reasons = [f"Human only: {gate.ai_block_reason}"]
        else:
            reply_text, case_study_id, safety_flags, ai_mode, draft_warnings = self._draft_and_build_reply(
                db=db,
                runner=runner,
                entity_id=entity_id,
                post=post,
                matched_service=matched_service,
                intent_score=score,
                rationale=rationale,
                run_id=run_id,
            )
            item_warnings.extend(draft_warnings)
            safety_flags.append(f"tier_{gate.tier}")
            draft_confidence = float(self._last_draft_meta.get("confidence", 0.5))
            draft_conf_reasons = list(self._last_draft_meta.get("confidence_reasons", []))

        source_ref = f"{post.platform}:{post.external_id}"
        if post.platform == "discord" and post.raw_payload.get("channel_id"):
            source_ref = f"discord:{post.raw_payload['channel_id']}:{post.raw_payload['message_id']}"

        draft_rec = engine.save_draft(
            core_opp,
            kind="reply",
            text=reply_text,
            ai_mode=ai_mode,
            checks_passed={
                **({"warnings": item_warnings} if item_warnings else {}),
                "confidence": draft_confidence,
                "confidence_reasons": draft_conf_reasons,
                "source_text": f"{post.title}\n{post.body}"[:4000],
            },
        )
        engine.push_to_inbox(
            core_opp,
            draft_rec,
            assignee=gate.kept_owner,
            human_only=not gate.may_ai_speak,
            priority=max(1, 11 - score),
            channel_label=post.channel_label or post.platform,
            source_ref=source_ref,
            safety_flags=safety_flags,
            matched_case_study_id=case_study_id,
            workflow_name="communities_find_check",
        )
        db.commit()
        return True, True, True

    def run_scan(
        self,
        db: Session,
        *,
        entity_id: str = "humble_solutions",
        source_ids: list[int] | None = None,
        include_fixtures: bool = False,
        fixtures_only: bool = False,
        max_drafts: int | None = None,
        trigger: str = "manual",
    ) -> RunRecord:
        """Scan enabled Communities sources, enforce active_pillars + 3 Lead Gates, and queue Inbox drafts."""
        policy = self.routing.get("routing_policies", {}).get("pillar3_qa", {})
        draft_budget = max_drafts if max_drafts is not None else int(policy.get("max_drafts_per_run", 15))
        min_score = self._min_intent_score(db, entity_id)

        run_log = RunRecord(
            client_id=entity_id,
            workflow="communities_find_check",
            trigger=trigger,
            status="running",
            counts_json={"found": 0, "triaged": 0, "qualified": 0, "drafted": 0},
            warnings_json=[],
        )
        db.add(run_log)
        db.commit()
        db.refresh(run_log)

        if not is_pillar_active_for_client(db, entity_id, "communities"):
            run_log.status = "skipped"
            run_log.finished_at = datetime.now(timezone.utc)
            run_log.summary = f"Skipped communities scan: pillar inactive for {entity_id}."
            run_log.warnings_json = [run_log.summary]
            db.commit()
            db.refresh(run_log)
            return run_log

        stmt = select(QASource).where(QASource.entity_id == entity_id, QASource.enabled.is_(True))
        if source_ids:
            stmt = stmt.where(QASource.id.in_(source_ids))
        sources = list(db.scalars(stmt).all())
        if fixtures_only:
            sources = [s for s in sources if s.ingestion_mode == "fixture"]
        elif not include_fixtures:
            sources = [s for s in sources if s.ingestion_mode != "fixture"]

        runner = HelperRunner(db, entity_id)
        engine = WorkflowEngine(db, entity_id)
        ingested = 0
        triaged = 0
        qualified = 0
        drafted = 0
        errors: list[str] = []

        for source in sources:
            adapter = get_adapter(source.ingestion_mode, source.platform)
            try:
                posts = adapter.fetch(source)
                source.last_polled_at = datetime.now(timezone.utc)
                db.commit()
            except Exception as exc:  # noqa: BLE001
                short_err = str(exc).splitlines()[0][:140]
                errors.append(f"{source.display_name}: {short_err}")
                continue

            ingested += len(posts)
            for post in posts:
                try:
                    t, q, d = self._process_post(
                        db=db,
                        runner=runner,
                        engine=engine,
                        entity_id=entity_id,
                        source_id=source.id,
                        post=post,
                        min_score=min_score,
                        remaining_draft_budget=draft_budget - drafted,
                        run_id=run_log.id,
                    )
                    triaged += int(t)
                    qualified += int(q)
                    drafted += int(d)
                except Exception as exc:  # noqa: BLE001
                    db.rollback()
                    errors.append(f"{post.external_id}: {exc}")

        run_log.counts_json = {
            "found": ingested,
            "triaged": triaged,
            "qualified": qualified,
            "drafted": drafted,
        }
        run_log.warnings_json = errors
        run_log.finished_at = datetime.now(timezone.utc)
        run_log.status = "completed_with_warnings" if errors else "completed"
        run_log.summary = (
            f"Scanned {len(sources)} sources: {ingested} fetched, {triaged} new triaged, "
            f"{qualified} qualified (>= {min_score}), {drafted} drafts queued."
            + (f" Warnings: {'; '.join(errors[:3])}" if errors else "")
        )
        db.commit()
        db.refresh(run_log)
        return run_log

    def capture_manual_thread(
        self,
        db: Session,
        *,
        entity_id: str = "humble_solutions",
        platform: str,
        title: str,
        body: str,
        url: str = "",
        author: str = "founder",
        channel_label: str = "",
    ) -> dict[str, Any]:
        """Ingest a single captured thread (Quora, LinkedIn, FB Group, webhook) through HelperRunner + WorkflowEngine."""
        digest = hashlib.sha256(f"{platform}:{url}:{title}:{body[:200]}".encode("utf-8")).hexdigest()[:20]
        post = IngestedPost(
            external_id=f"capture_{digest}",
            platform=platform.lower(),
            url=url,
            author=author,
            title=title,
            body=body,
            channel_label=channel_label or f"{platform.title()} Capture",
            raw_payload={"captured": True},
        )
        runner = HelperRunner(db, entity_id)
        engine = WorkflowEngine(db, entity_id)
        triaged, qualified, drafted = self._process_post(
            db=db,
            runner=runner,
            engine=engine,
            entity_id=entity_id,
            source_id=None,
            post=post,
            min_score=self._min_intent_score(db, entity_id),
            remaining_draft_budget=1,
        )
        find_row = db.scalars(
            scoped_select(
                FindRecord,
                entity_id,
                FindRecord.platform == post.platform,
                FindRecord.external_id == post.external_id,
            )
        ).first()
        core_opp = (
            db.scalars(scoped_select(OpportunityRecord, entity_id, OpportunityRecord.find_id == find_row.id)).first()
            if find_row is not None
            else None
        )
        inbox_item = (
            db.scalars(scoped_select(InboxItemRecord, entity_id, InboxItemRecord.opportunity_id == core_opp.id)).first()
            if core_opp is not None
            else None
        )
        return {
            "duplicate": not triaged and find_row is not None,
            "qualified": qualified,
            "drafted": drafted,
            "opportunity": core_opp,
            "find": find_row,
            "approval": inbox_item,
        }

    def approve_and_dispatch(
        self,
        db: Session,
        *,
        approval_id: int,
        edited_text: str | None = None,
        reviewer_notes: str | None = None,
        publish_now: bool = False,
        mark_posted: bool = False,
        reviewed_by: str = "operator",
    ) -> InboxItemRecord:
        """Approve a Communities Inbox reply and dispatch cleanly through unified Connector send."""
        return approve_inbox_item(
            db,
            approval_id,
            edited_text=edited_text,
            reviewer_notes=reviewer_notes,
            publish_now=publish_now,
            mark_posted=mark_posted,
            reviewed_by=reviewed_by,
        )

    def preview_source(self, db: Session, source_id: int, limit: int = 10) -> dict[str, Any]:
        """Fetch raw posts for a Communities source with watchlist trigger matches without DB insert."""
        source = db.get(QASource, source_id)
        if source is None:
            raise KeyError(f"Source {source_id} not found")
        adapter = get_adapter(source.ingestion_mode, source.platform)
        posts = adapter.fetch(source)[:limit]
        watch_terms = list(
            db.scalars(
                select(QAWatchlist).where(QAWatchlist.entity_id == source.entity_id, QAWatchlist.enabled.is_(True))
            ).all()
        )
        items = []
        for p in posts:
            hay = f"{p.title}\n{p.body}".lower()
            pos_hits = [w.keyword for w in watch_terms if not w.is_negative and w.keyword.lower() in hay]
            neg_hits = [w.keyword for w in watch_terms if w.is_negative and w.keyword.lower() in hay]
            items.append(
                {
                    "external_id": p.external_id,
                    "platform": p.platform,
                    "title": p.title,
                    "body": p.body[:600],
                    "url": p.url,
                    "author": p.author,
                    "channel_label": p.channel_label,
                    "positive_matches": pos_hits,
                    "negative_matches": neg_hits,
                }
            )
        return {"source_id": source.id, "display_name": source.display_name, "count": len(items), "items": items}

    def dry_run_triage(
        self,
        db: Session,
        *,
        entity_id: str,
        platform: str,
        title: str,
        body: str,
        channel_label: str = "",
    ) -> dict[str, Any]:
        """Score a thread interactively via HelperRunner('lead_checker_threads') without DB persistence."""
        runner = HelperRunner(db, entity_id)
        out, ai_mode, warnings = runner.run_with_meta(
            "lead_checker_threads",
            {
                "platform": platform,
                "channel_label": channel_label or platform,
                "title": title,
                "body": body[:2500],
            },
            prefer_real=self._prefer_real(),
        )
        min_score = self._min_intent_score(db, entity_id)
        score = int(out.get("score", 1))
        return {
            "intent_score": score,
            "intent_category": str(out.get("category", "low_intent")),
            "matched_service": str(out.get("matched_service", "none")),
            "region_match": str(out.get("region", "global")),
            "rationale": "; ".join(out.get("reasons", [])),
            "would_qualify": score >= min_score,
            "threshold": min_score,
            "provider": ai_mode,
            "model": ai_mode,
            "warnings": warnings,
        }

    def _load_opportunity(self, db: Session, opp_id: int) -> tuple[OpportunityRecord, FindRecord]:
        opp = db.get(OpportunityRecord, opp_id)
        if opp is None:
            raise KeyError(f"Opportunity {opp_id} not found")
        find = db.get(FindRecord, opp.find_id)
        if find is None:
            raise KeyError(f"Find for opportunity {opp_id} not found")
        return opp, find

    @staticmethod
    def _post_from_find(find: FindRecord) -> IngestedPost:
        raw = find.raw_json or {}
        return IngestedPost(
            external_id=find.external_id,
            platform=find.platform,
            url=find.url,
            author=str(raw.get("author") or "anonymous"),
            title=find.title,
            body=find.body,
            channel_label=str(raw.get("channel_label") or find.platform),
        )

    def promote_opportunity(
        self,
        db: Session,
        opp_id: int,
        *,
        angle: str = "Diagnostic Checklist",
        case_study_id: str = "",
    ) -> InboxItemRecord:
        """Promote a skipped/queued Communities opportunity (opportunities.id) into the single Inbox."""
        core_opp, find = self._load_opportunity(db, opp_id)
        entity_id = core_opp.client_id
        engine = WorkflowEngine(db, entity_id)
        runner = HelperRunner(db, entity_id)

        existing = db.scalars(
            scoped_select(InboxItemRecord, entity_id, InboxItemRecord.opportunity_id == core_opp.id)
        ).first()
        if existing is not None:
            return existing

        rationale = "; ".join(core_opp.reasons_json or []) or "Promoted by operator"
        if core_opp.status in ("found", "skipped"):
            core_opp = engine.score_find(
                find,
                score=max(7, core_opp.score or 7),
                reasons=list(core_opp.reasons_json or []) + ["Promoted by operator"],
                matched_service=core_opp.matched_service or "tech_amc",
                region=core_opp.region or "global",
                min_score=7,
                tier=core_opp.tier,
                tier_signals=list(core_opp.tier_signals_json or []),
                assigned_owner=core_opp.assigned_owner,
            )

        post = self._post_from_find(find)
        reply_text, resolved_cs, safety_flags, ai_mode, warnings = self._draft_and_build_reply(
            db=db,
            runner=runner,
            entity_id=entity_id,
            post=post,
            matched_service=core_opp.matched_service or "tech_amc",
            intent_score=core_opp.score,
            rationale=rationale,
            angle=angle,
            case_study_id=case_study_id,
        )
        draft_rec = engine.save_draft(
            core_opp,
            kind="reply",
            text=reply_text,
            ai_mode=ai_mode,
            checks_passed={
                **({"warnings": warnings} if warnings else {}),
                "confidence": float(self._last_draft_meta.get("confidence", 0.5)),
                "confidence_reasons": list(self._last_draft_meta.get("confidence_reasons", [])),
                "source_text": f"{find.title}\n{find.body}"[:4000],
            },
        )
        inbox = engine.push_to_inbox(
            core_opp,
            draft_rec,
            channel_label=post.channel_label,
            source_ref=f"{find.platform}:{find.external_id}",
            safety_flags=safety_flags,
            matched_case_study_id=resolved_cs,
            workflow_name="communities_find_check",
            auto_dispatch_if_earned=False,
        )
        db.commit()
        db.refresh(inbox)
        return inbox

    def regenerate_draft(
        self,
        db: Session,
        approval_id: int,
        *,
        angle: str = "Diagnostic Checklist",
        case_study_id: str = "",
        platform_preset: str = "",
        cta_mode: str = "no_link",
        tone_modifier: str = "default",
    ) -> InboxItemRecord:
        """Rewrite a queued Communities reply in-place with updated angle, proof, CTA, and tone controls."""
        item = db.get(InboxItemRecord, approval_id)
        if item is None:
            raise KeyError(f"Inbox item {approval_id} not found")

        post = IngestedPost(
            external_id=item.source_ref or f"item_{item.id}",
            platform=item.platform,
            url=item.source_url,
            title=item.title,
            body=item.context_preview,
            channel_label=item.channel_label,
        )
        runner = HelperRunner(db, item.client_id)
        reply_text, resolved_cs, safety_flags, ai_mode, _warnings = self._draft_and_build_reply(
            db=db,
            runner=runner,
            entity_id=item.client_id,
            post=post,
            matched_service="tech_amc",
            intent_score=max(1, min(10, item.intent_score or 8)),
            rationale="Operator rewrite",
            angle=angle,
            case_study_id=case_study_id or item.matched_case_study_id,
            platform_preset=platform_preset or item.platform,
            cta_mode=cta_mode,
            tone_modifier=tone_modifier,
        )
        item.ai_mode = ai_mode
        item.draft_text = reply_text
        item.edited_text = reply_text
        item.matched_case_study_id = resolved_cs
        item.safety_flags_json = safety_flags
        item.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(item)
        return item

    def generate_variations(self, db: Session, opp_id: int) -> list[dict[str, str]]:
        """Generate 3 distinct reply hook/angle variations via HelperRunner('reply_writer')."""
        opp, find = self._load_opportunity(db, opp_id)
        runner = HelperRunner(db, opp.client_id)
        angles = [
            ("Diagnostic Checklist", "Peer Technical Checklist"),
            ("Outcome Proof", "Case Study Outcome Angle"),
            ("Concise Peer Reply", "Short Root-Cause Note"),
        ]
        variations: list[dict[str, str]] = []
        for angle, label in angles:
            out, _ = runner.run(
                "reply_writer",
                {
                    "platform": find.platform,
                    "title": find.title,
                    "body": find.body[:1800],
                    "matched_service": opp.matched_service or "tech_amc",
                    "angle": angle,
                },
                prefer_real=self._prefer_real(),
            )
            variations.append(
                {
                    "angle": angle,
                    "label": label,
                    "reply_text": _strip_dashes(str(out.get("reply_text") or "")),
                }
            )
        return variations

    def _profile_calendar_url(self, entity_id: str) -> str:
        """Calendar link comes only from the client Business Profile (never invented)."""
        try:
            return self.kb.safe_calendar_url(entity_id)
        except KeyError:
            return ""

    def generate_followup(
        self,
        db: Session,
        approval_id: int,
        *,
        op_reply_text: str,
        booking_url: str = "",
    ) -> dict[str, Any]:
        """Draft a Step-2 conversational follow-up via HelperRunner('inbound_replier')."""
        item = db.get(InboxItemRecord, approval_id)
        if item is None:
            raise KeyError(f"Inbox item {approval_id} not found")
        runner = HelperRunner(db, item.client_id)
        out, ai_mode = runner.run(
            "inbound_replier",
            {
                "platform": item.platform,
                "title": f"Follow-up on {item.platform} reply",
                "our_initial_reply": (item.edited_text or item.draft_text)[:800],
                "body": op_reply_text[:1000],
                "calendar_url": booking_url or self._profile_calendar_url(item.client_id),
            },
            prefer_real=self._prefer_real(),
        )
        followup_text = _strip_dashes(str(out.get("reply_text") or ""))
        if booking_url and booking_url not in followup_text:
            followup_text = f"{followup_text} Here is the booking link if helpful: {booking_url}"
        return {
            "followup_text": followup_text,
            "includes_link": bool(booking_url and booking_url in followup_text),
            "ai_mode": ai_mode,
        }
