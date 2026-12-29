"""End-to-end Pillar 3 (Q/A & Community Agent) pipeline orchestration."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.approvals.service import approve_item
from core.config import get_settings, load_routing_config
from core.db.models import ApprovalItem, PipelineRun, QAOpportunity, QASetting, QASource, QAWatchlist
from core.knowledge_base import KnowledgeBase
from core.llm.router import LLMRouter
from core.llm.types import DraftReplyResult, DraftVariationsResult, FollowUpResult, TriageResult
from pillar3_qa.adapters.base import IngestedPost, get_adapter
from pillar3_qa.prompts import build_draft_prompts, build_triage_prompts, check_safety_flags


class Pillar3Pipeline:
    """Runs discovery -> deduplication -> Gemini triage -> Claude draft -> Approval Queue."""

    def __init__(
        self,
        kb: KnowledgeBase | None = None,
        force_llm_mode: str | None = None,
    ) -> None:
        self.kb = kb or KnowledgeBase()
        self.force_llm_mode = force_llm_mode
        self.settings = get_settings()
        self.routing = load_routing_config()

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
        router: LLMRouter,
        entity_id: str,
        post: IngestedPost,
        triage: TriageResult,
        angle: str = "Diagnostic Checklist",
        case_study_id: str = "",
        platform_preset: str = "",
        cta_mode: str = "no_link",
        tone_modifier: str = "default",
    ) -> tuple[DraftReplyResult, str, list[str]]:
        """Shared Stage-2 drafting helper with case-study lookup and zero-spam verification."""
        entity = self.kb.get_entity(entity_id)
        entity_ctx = self.kb.build_prompt_context(entity_id)
        case_study = None
        if case_study_id:
            case_study = next((c for c in entity.case_studies if c.id == case_study_id), None)
        if case_study is None:
            case_study = self.kb.match_case_study(
                entity_id,
                f"{post.title}\n{post.body}",
                service_line=None if triage.matched_service == "none" else triage.matched_service,
            )
        draft_sys, draft_usr = build_draft_prompts(entity, entity_ctx, post, triage, case_study)
        controls = (
            f"\nOPERATOR_CONTROLS:\n"
            f"ANGLE: {angle}\n"
            f"PLATFORM_PRESET: {platform_preset or post.platform}\n"
            f"CTA_MODE: {cta_mode}\n"
            f"TONE_MODIFIER: {tone_modifier}\n"
            "FORMATTING_RULE: Never use em dashes or double-dash horizontal dividers."
        )
        draft_exec = router.run(
            tier="craft_nuance",
            task_name="qa_reply_drafting",
            pillar="pillar3_qa",
            entity_id=entity_id,
            system_prompt=draft_sys,
            user_prompt=draft_usr + controls,
            schema=DraftReplyResult,
        )
        draft_res = draft_exec.parsed
        ai_mode = "practice" if draft_exec.meta.provider == "mock" else "real"
        resolved_cs = draft_res.matched_case_study_id or (case_study.id if case_study else "")
        safety_flags = check_safety_flags(
            draft_res.reply_text,
            entity.brand_voice,
            post.platform,
            draft_res.safety_flags,
        )
        return draft_res, resolved_cs, safety_flags, ai_mode

    def _process_post(
        self,
        *,
        db: Session,
        router: LLMRouter,
        entity_id: str,
        source_id: int | None,
        post: IngestedPost,
        min_score: int,
        remaining_draft_budget: int,
    ) -> tuple[bool, bool, bool]:
        """Persist post if unseen, triage with Gemini, and draft with Claude if qualified.

        Returns `(triaged, qualified, drafted)`.
        """
        existing = db.scalar(
            select(QAOpportunity).where(
                QAOpportunity.platform == post.platform,
                QAOpportunity.external_id == post.external_id,
            )
        )
        if existing is not None:
            return False, False, False

        entity = self.kb.get_entity(entity_id)
        entity_ctx = self.kb.build_prompt_context(entity_id)

        payload_meta = post.raw_payload or {}
        origin = str(
            payload_meta.get("origin")
            or ("sample" if payload_meta.get("fixture") or post.external_id.startswith("demo_") else "manual" if payload_meta.get("captured") else "live")
        )
        opp = QAOpportunity(
            entity_id=entity_id,
            source_id=source_id,
            external_id=post.external_id,
            platform=post.platform,
            url=post.url,
            author=post.author,
            title=post.title[:510],
            body=post.body,
            origin=origin,
            status="new",
            discovered_at=post.discovered_at,
            raw_json=post.raw_payload,
        )
        db.add(opp)
        db.flush()

        # Stage 1: Fast Gemini triage
        triage_sys, triage_usr = build_triage_prompts(entity, entity_ctx, post)
        triage_res = router.run(
            tier="triage_fast",
            task_name="qa_intent_scoring",
            pillar="pillar3_qa",
            entity_id=entity_id,
            system_prompt=triage_sys,
            user_prompt=triage_usr,
            schema=TriageResult,
        ).parsed

        opp.intent_score = triage_res.intent_score
        opp.intent_category = triage_res.intent_category
        opp.matched_service = triage_res.matched_service
        opp.region_match = triage_res.region_match
        opp.triage_rationale = triage_res.rationale

        qualified = triage_res.should_draft and triage_res.intent_score >= min_score
        if not qualified:
            opp.status = "filtered_out"
            db.commit()
            return True, False, False

        if remaining_draft_budget <= 0:
            opp.status = "qualified_queued"
            db.commit()
            return True, True, False

        # Stage 2: Match best case study + draft natural reply with Claude
        draft_res, case_study_id, safety_flags, ai_mode = self._draft_and_build_reply(
            db=db,
            router=router,
            entity_id=entity_id,
            post=post,
            triage=triage_res,
        )

        opp.matched_case_study_id = case_study_id
        opp.status = "drafted"

        source_ref = f"{post.platform}:{post.external_id}"
        if post.platform == "discord" and post.raw_payload.get("channel_id"):
            source_ref = f"discord:{post.raw_payload['channel_id']}:{post.raw_payload['message_id']}"

        db.add(
            ApprovalItem(
                pillar="pillar3_qa",
                entity_id=entity_id,
                source_ref=source_ref,
                opportunity_id=opp.id,
                platform=post.platform,
                channel_label=post.channel_label or post.platform,
                source_url=post.url,
                title=post.title[:510],
                context_preview=post.body[:1200],
                draft_text=draft_res.reply_text,
                matched_case_study_id=case_study_id,
                intent_score=triage_res.intent_score,
                safety_flags_json=safety_flags,
                status="pending",
                origin=origin,
                ai_mode=ai_mode,
                send_mode="not_sent",
            )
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
    ) -> PipelineRun:
        """Scan enabled Pillar 3 sources, triage via Gemini, and queue Claude drafts."""
        policy = self.routing.get("routing_policies", {}).get("pillar3_qa", {})
        draft_budget = max_drafts if max_drafts is not None else int(policy.get("max_drafts_per_run", 15))
        min_score = self._min_intent_score(db, entity_id)

        run_log = PipelineRun(
            pillar="pillar3_qa",
            entity_id=entity_id,
            trigger=trigger,
            status="running",
        )
        db.add(run_log)
        db.commit()
        db.refresh(run_log)

        stmt = select(QASource).where(QASource.entity_id == entity_id, QASource.enabled.is_(True))
        if source_ids:
            stmt = stmt.where(QASource.id.in_(source_ids))
        sources = list(db.scalars(stmt).all())
        if fixtures_only:
            sources = [s for s in sources if s.ingestion_mode == "fixture"]
        elif not include_fixtures:
            sources = [s for s in sources if s.ingestion_mode != "fixture"]

        router = LLMRouter(db=db, force_mode=self.force_llm_mode)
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
                        router=router,
                        entity_id=entity_id,
                        source_id=source.id,
                        post=post,
                        min_score=min_score,
                        remaining_draft_budget=draft_budget - drafted,
                    )
                    triaged += int(t)
                    qualified += int(q)
                    drafted += int(d)
                except Exception as exc:  # noqa: BLE001
                    db.rollback()
                    errors.append(f"{post.external_id}: {exc}")

        run_log.ingested_count = ingested
        run_log.triaged_count = triaged
        run_log.qualified_count = qualified
        run_log.drafted_count = drafted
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
    ) -> dict:
        """Ingest a single captured thread (Quora, LinkedIn, FB Group, webhook) through Gemini + Claude."""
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
        router = LLMRouter(db=db, force_mode=self.force_llm_mode)
        triaged, qualified, drafted = self._process_post(
            db=db,
            router=router,
            entity_id=entity_id,
            source_id=None,
            post=post,
            min_score=self._min_intent_score(db, entity_id),
            remaining_draft_budget=1,
        )
        opp = db.scalar(
            select(QAOpportunity).where(
                QAOpportunity.platform == post.platform,
                QAOpportunity.external_id == post.external_id,
            )
        )
        approval = (
            db.scalar(select(ApprovalItem).where(ApprovalItem.opportunity_id == opp.id))
            if opp is not None
            else None
        )
        return {
            "duplicate": not triaged and opp is not None,
            "qualified": qualified,
            "drafted": drafted,
            "opportunity": opp,
            "approval": approval,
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
    ) -> ApprovalItem:
        """Approve a Pillar 3 reply and route publishing through the platform adapter."""

        def _publisher(item: ApprovalItem, final_text: str) -> dict:
            adapter = get_adapter("", item.platform)
            return adapter.publish(item, final_text)

        return approve_item(
            db,
            approval_id,
            edited_text=edited_text,
            reviewer_notes=reviewer_notes,
            publish_now=publish_now,
            mark_posted=mark_posted,
            reviewed_by=reviewed_by,
            publisher_fn=_publisher,
        )

    def preview_source(self, db: Session, source_id: int, limit: int = 10) -> dict:
        """Fetch live raw posts for a Pillar 3 source with watchlist trigger matches without DB insert."""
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
    ) -> dict:
        """Run Stage-1 Gemini triage interactively without persisting to DB."""
        entity = self.kb.get_entity(entity_id)
        entity_ctx = self.kb.build_prompt_context(entity_id)
        post = IngestedPost(
            external_id="dry_run",
            platform=platform,
            title=title,
            body=body,
            channel_label=channel_label or platform,
        )
        triage_sys, triage_usr = build_triage_prompts(entity, entity_ctx, post)
        router = LLMRouter(db=db, force_mode=self.force_llm_mode)
        res = router.run(
            tier="triage_fast",
            task_name="qa_triage_dry_run",
            pillar="pillar3_qa",
            entity_id=entity_id,
            system_prompt=triage_sys,
            user_prompt=triage_usr,
            schema=TriageResult,
        )
        min_score = self._min_intent_score(db, entity_id)
        t = res.parsed
        return {
            "intent_score": t.intent_score,
            "intent_category": t.intent_category,
            "matched_service": t.matched_service,
            "region_match": t.region_match,
            "rationale": t.rationale,
            "would_qualify": bool(t.should_draft and t.intent_score >= min_score),
            "threshold": min_score,
            "provider": res.meta.provider,
            "model": res.meta.model,
        }

    def _opportunity_to_post_and_triage(self, opp: QAOpportunity) -> tuple[IngestedPost, TriageResult]:
        post = IngestedPost(
            external_id=opp.external_id,
            platform=opp.platform,
            url=opp.url,
            author=opp.author,
            title=opp.title,
            body=opp.body,
            channel_label=opp.platform,
        )
        category = (
            opp.intent_category
            if opp.intent_category in ("high_intent", "medium_intent", "low_intent", "noise")
            else "medium_intent"
        )
        svc = (
            opp.matched_service
            if opp.matched_service
            in ("tech_amc", "tech_outsourcing", "web_portfolio", "marketing_retainer", "assignx_core", "gem_contracts", "none")
            else "tech_amc"
        )
        triage = TriageResult(
            intent_score=max(1, min(10, opp.intent_score or 7)),
            intent_category=category,  # type: ignore[arg-type]
            matched_service=svc,  # type: ignore[arg-type]
            region_match=opp.region_match or "global",
            rationale=opp.triage_rationale or "Promoted by operator",
            should_draft=True,
        )
        return post, triage

    def promote_opportunity(
        self,
        db: Session,
        opp_id: int,
        *,
        angle: str = "Diagnostic Checklist",
        case_study_id: str = "",
    ) -> ApprovalItem:
        """Promote any filtered/queued opportunity directly into Claude drafting + Approval Queue."""
        opp = db.get(QAOpportunity, opp_id)
        if opp is None:
            raise KeyError(f"Opportunity {opp_id} not found")

        existing = db.scalar(select(ApprovalItem).where(ApprovalItem.opportunity_id == opp.id))
        if existing is not None:
            return existing

        post, triage = self._opportunity_to_post_and_triage(opp)
        router = LLMRouter(db=db, force_mode=self.force_llm_mode)
        draft_res, resolved_cs, safety_flags, ai_mode = self._draft_and_build_reply(
            db=db,
            router=router,
            entity_id=opp.entity_id,
            post=post,
            triage=triage,
            angle=angle,
            case_study_id=case_study_id,
        )
        opp.matched_case_study_id = resolved_cs
        opp.status = "drafted"

        item = ApprovalItem(
            pillar="pillar3_qa",
            entity_id=opp.entity_id,
            source_ref=f"{opp.platform}:{opp.external_id}",
            opportunity_id=opp.id,
            platform=opp.platform,
            channel_label=opp.platform,
            source_url=opp.url,
            title=opp.title[:510],
            context_preview=opp.body[:1200],
            draft_text=draft_res.reply_text,
            matched_case_study_id=resolved_cs,
            intent_score=opp.intent_score or 7,
            safety_flags_json=safety_flags,
            status="pending",
            origin=opp.origin or "live",
            ai_mode=ai_mode,
            send_mode="not_sent",
        )
        db.add(item)
        db.commit()
        db.refresh(item)
        return item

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
    ) -> ApprovalItem:
        """Rewrite a queued Pillar 3 reply in-place with new angle, proof, CTA, and tone controls."""
        item = db.get(ApprovalItem, approval_id)
        if item is None:
            raise KeyError(f"Approval item {approval_id} not found")

        opp = db.get(QAOpportunity, item.opportunity_id) if item.opportunity_id else None
        if opp is not None:
            post, triage = self._opportunity_to_post_and_triage(opp)
        else:
            post = IngestedPost(
                external_id=item.source_ref or f"item_{item.id}",
                platform=item.platform,
                url=item.source_url,
                title=item.title,
                body=item.context_preview,
                channel_label=item.channel_label,
            )
            triage = TriageResult(
                intent_score=max(1, min(10, item.intent_score or 8)),
                intent_category="high_intent",
                matched_service="tech_amc",
                region_match="global",
                rationale="Operator rewrite",
                should_draft=True,
            )

        router = LLMRouter(db=db, force_mode=self.force_llm_mode)
        draft_res, resolved_cs, safety_flags, ai_mode = self._draft_and_build_reply(
            db=db,
            router=router,
            entity_id=item.entity_id,
            post=post,
            triage=triage,
            angle=angle,
            case_study_id=case_study_id or item.matched_case_study_id,
            platform_preset=platform_preset or item.platform,
            cta_mode=cta_mode,
            tone_modifier=tone_modifier,
        )
        item.ai_mode = ai_mode
        item.draft_text = draft_res.reply_text
        item.edited_text = draft_res.reply_text
        item.matched_case_study_id = resolved_cs
        item.safety_flags_json = safety_flags
        db.commit()
        db.refresh(item)
        return item

    def generate_variations(self, db: Session, opp_id: int) -> list[dict]:
        """Generate 3 distinct reply hook/angle variations for an opportunity."""
        opp = db.get(QAOpportunity, opp_id)
        if opp is None:
            raise KeyError(f"Opportunity {opp_id} not found")
        entity_ctx = self.kb.build_prompt_context(opp.entity_id)
        router = LLMRouter(db=db, force_mode=self.force_llm_mode)
        res = router.run(
            tier="craft_nuance",
            task_name="qa_reply_variations",
            pillar="pillar3_qa",
            entity_id=opp.entity_id,
            system_prompt=(
                "Write 3 distinct, non-spammy community reply options following the 90/10 rule with zero unsolicited links, "
                "no hype, and no em dashes."
            ),
            user_prompt=(
                f"{entity_ctx}\n\n"
                f"PLATFORM: {opp.platform}\n"
                f"MATCHED_SERVICE: {opp.matched_service or 'tech_amc'}\n"
                f"TITLE: {opp.title}\n"
                f"BODY: {opp.body[:1800]}\n"
                "Provide Option A (Diagnostic Checklist), Option B (Outcome Proof), and Option C (Concise Peer Reply)."
            ),
            schema=DraftVariationsResult,
        )
        return [v.model_dump() for v in res.parsed.variations]

    def generate_followup(
        self,
        db: Session,
        approval_id: int,
        *,
        op_reply_text: str,
        booking_url: str = "",
    ) -> dict:
        """Draft a Step-2 conversational follow-up when a prospect responds to our comment."""
        item = db.get(ApprovalItem, approval_id)
        if item is None:
            raise KeyError(f"Approval item {approval_id} not found")
        entity_ctx = self.kb.build_prompt_context(item.entity_id)
        router = LLMRouter(db=db, force_mode=self.force_llm_mode)
        res = router.run(
            tier="craft_nuance",
            task_name="qa_followup_reply",
            pillar="pillar3_qa",
            entity_id=item.entity_id,
            system_prompt=(
                "Write a helpful, zero-pressure Step-2 conversational reply to an engaged prospect. "
                "Only include the booking URL if provided and natural; never use em dashes."
            ),
            user_prompt=(
                f"{entity_ctx}\n\n"
                f"PLATFORM: {item.platform}\n"
                f"THREAD_TITLE: {item.title}\n"
                f"OUR_INITIAL_REPLY: {(item.edited_text or item.draft_text)[:800]}\n"
                f"PROSPECT_RESPONSE: {op_reply_text[:1000]}\n"
                f"BOOKING_URL: {booking_url}\n"
            ),
            schema=FollowUpResult,
        )
        return res.parsed.model_dump()
