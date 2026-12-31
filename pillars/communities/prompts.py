"""Prompt builders and anti-spam safety validation for Pillar 3 Q/A agent."""

from __future__ import annotations

import re

from core.knowledge_base import BrandVoice, CaseStudy, EntityProfile
from core.llm.types import TriageResult
from core.skills import load_skill
from pillars.communities.adapters.base import IngestedPost

_URL_PATTERN = re.compile(r"https?://\S+", re.IGNORECASE)


def build_triage_prompts(entity: EntityProfile, entity_context: str, post: IngestedPost) -> tuple[str, str]:
    """Construct Gemini Flash triage system & user prompts backed by `resources/skills/qa_intent_filter.md`."""
    skill_text = load_skill("qa_intent_filter")
    system_prompt = skill_text or (
        "You are a fast B2B buyer-intent classifier scoring threads on a 1 to 10 scale. "
        "Only items >= 7 qualify for drafting."
    )
    user_prompt = (
        f"{entity_context}\n\n"
        "--- CANDIDATE COMMUNITY THREAD ---\n"
        f"ENTITY_ID: {entity.id}\n"
        f"PLATFORM: {post.platform}\n"
        f"CHANNEL: {post.channel_label}\n"
        f"AUTHOR: {post.author}\n"
        f"TITLE: {post.title}\n"
        f"BODY: {post.body[:2500]}\n"
        "Score this thread from 1 to 10 and decide whether it merits a human-approved reply."
    )
    return system_prompt, user_prompt


def build_draft_prompts(
    entity: EntityProfile,
    entity_context: str,
    post: IngestedPost,
    triage: TriageResult,
    case_study: CaseStudy | None,
) -> tuple[str, str]:
    """Construct Claude Sonnet reply-drafting prompts backed by `resources/skills/humble_reply_writer.md`."""
    skill_text = load_skill("humble_reply_writer")
    system_prompt = skill_text or (
        "You write helpful, non-spammy community replies following the 90/10 rule with zero unsolicited links."
    )
    cs_block = (
        f"CASE_STUDY_ID: {case_study.id}\n"
        f"CASE_STUDY_TITLE: {case_study.title}\n"
        f"CASE_STUDY_PROBLEM: {case_study.problem}\n"
        f"CASE_STUDY_OUTCOME: {case_study.outcome_metric}"
        if case_study
        else "CASE_STUDY_ID: \nCASE_STUDY_NOTE: None matched; give pure diagnostic value."
    )
    user_prompt = (
        f"{entity_context}\n\n"
        "--- QUALIFIED OPPORTUNITY ---\n"
        f"PLATFORM: {post.platform}\n"
        f"CHANNEL: {post.channel_label}\n"
        f"INTENT_SCORE: {triage.intent_score}\n"
        f"MATCHED_SERVICE: {triage.matched_service}\n"
        f"RATIONALE: {triage.rationale}\n"
        f"{cs_block}\n\n"
        f"THREAD_TITLE: {post.title}\n"
        f"THREAD_BODY: {post.body[:2500]}\n"
        "Draft a natural, value-first reply ready for 1-click human review."
    )
    return system_prompt, user_prompt


def check_safety_flags(reply_text: str, brand_voice: BrandVoice, platform: str, initial_flags: list[str]) -> list[str]:
    """Verify generated draft against banned phrases, link policy, and platform rules."""
    flags = list(dict.fromkeys(initial_flags))
    lowered = reply_text.lower()

    for phrase in brand_voice.banned_phrases:
        if phrase.lower() in lowered:
            flags.append(f"banned_phrase:{phrase}")

    has_url = bool(_URL_PATTERN.search(reply_text))
    if brand_voice.link_policy == "no_unsolicited_links" and has_url:
        flags.append("contains_external_url")
    elif not has_url and "no_links_included" not in flags:
        flags.append("no_links_included")

    if platform.lower() in ("quora", "linkedin", "facebook") and "copy_only_platform" not in flags:
        flags.append("copy_only_platform")

    if len(reply_text.strip()) < 40:
        flags.append("too_short")

    return flags
