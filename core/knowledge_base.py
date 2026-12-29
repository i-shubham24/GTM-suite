"""Shared Business, ICP, Case Study, and Brand Voice Knowledge Base."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from core.config import get_settings


class ServiceLine(BaseModel):
    id: str
    name: str
    billing_model: str
    description: str
    keywords: list[str] = Field(default_factory=list)


class ICPProfile(BaseModel):
    id: str
    name: str
    regions: list[str] = Field(default_factory=list)
    pain_points: list[str] = Field(default_factory=list)
    offer: str
    buying_signals: list[str] = Field(default_factory=list)


class CaseStudy(BaseModel):
    id: str
    title: str
    service_line: str
    client_archetype: str
    problem: str
    solution: str
    outcome_metric: str
    tags: list[str] = Field(default_factory=list)
    approved_for_public: bool = True


class BrandVoice(BaseModel):
    persona: str
    tone_rules: list[str] = Field(default_factory=list)
    banned_phrases: list[str] = Field(default_factory=list)
    link_policy: str = "no_unsolicited_links"
    cta_style: str = ""


class EntityProfile(BaseModel):
    id: str
    name: str
    parent_entity: str
    product_name: str
    tagline: str
    website_url: str = ""
    portfolio_url: str = ""
    target_regions: list[str] = Field(default_factory=list)
    revenue_model: list[str] = Field(default_factory=list)
    active_pillars: list[str] = Field(default_factory=list)
    service_lines: list[ServiceLine] = Field(default_factory=list)
    icps: list[ICPProfile] = Field(default_factory=list)
    case_studies: list[CaseStudy] = Field(default_factory=list)
    brand_voice: BrandVoice


class KnowledgeBase:
    """Reads, validates, and queries entity YAML definitions under `config/entities/`."""

    def __init__(self, entities_dir: Path | None = None) -> None:
        self.entities_dir = entities_dir or (get_settings().config_dir / "entities")
        self._cache: dict[str, EntityProfile] = {}
        self.reload()

    def reload(self) -> None:
        self._cache.clear()
        if not self.entities_dir.exists():
            return
        for yaml_path in sorted(self.entities_dir.glob("*.yaml")):
            raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                profile = EntityProfile.model_validate(raw)
                self._cache[profile.id] = profile

    def list_entities(self) -> list[EntityProfile]:
        return list(self._cache.values())

    def get_entity(self, entity_id: str) -> EntityProfile:
        if entity_id not in self._cache:
            raise KeyError(f"Unknown entity '{entity_id}'. Available: {list(self._cache.keys())}")
        return self._cache[entity_id]

    def get_entity_yaml(self, entity_id: str) -> str:
        path = self._resolve_entity_path(entity_id)
        return path.read_text(encoding="utf-8")

    def save_entity_yaml(self, entity_id: str, yaml_text: str) -> EntityProfile:
        raw = yaml.safe_load(yaml_text)
        if not isinstance(raw, dict):
            raise ValueError("Entity YAML must define a mapping at root.")
        profile = EntityProfile.model_validate(raw)
        if profile.id != entity_id:
            raise ValueError(f"Entity id mismatch: expected '{entity_id}', got '{profile.id}'.")
        path = self._resolve_entity_path(entity_id)
        path.write_text(yaml_text, encoding="utf-8")
        self._cache[entity_id] = profile
        return profile

    def _resolve_entity_path(self, entity_id: str) -> Path:
        if not re.fullmatch(r"[a-z0-9_]+", entity_id):
            raise ValueError("Invalid entity_id format.")
        path = self.entities_dir / f"{entity_id}.yaml"
        if not path.exists():
            raise FileNotFoundError(f"Entity config not found: {path}")
        return path

    def compute_hash(self, entity_id: str) -> str:
        raw = self.get_entity_yaml(entity_id)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def create_entity(
        self,
        *,
        name: str,
        tagline: str = "",
        website_url: str = "",
        target_regions: list[str] | None = None,
        primary_service: str = "Full-Stack Tech & Growth",
        brand_tone: str = "Helpful, peer-to-peer, practical, non-spammy",
        cta_style: str = "Invite conversation or offer a helpful diagnostic",
        active_pillars: list[str] | None = None,
    ) -> EntityProfile:
        """Create and persist a brand-new client project YAML under config/entities/."""
        base_slug = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_") or "client"
        slug = base_slug
        counter = 2
        while slug in self._cache or (self.entities_dir / f"{slug}.yaml").exists():
            slug = f"{base_slug}_{counter}"
            counter += 1

        regions = target_regions or ["America", "Canada", "Europe", "Australia", "UK"]
        pillars = active_pillars or ["pillar1", "pillar2", "pillar3", "pillar4"]
        profile = EntityProfile(
            id=slug,
            name=name.strip(),
            parent_entity=name.strip(),
            product_name=primary_service.strip() or name.strip(),
            tagline=tagline.strip() or f"Tailored GTM workspace for {name.strip()}",
            website_url=website_url.strip(),
            portfolio_url=website_url.strip(),
            target_regions=regions,
            revenue_model=["One-Time Project", "Monthly Retainer / AMC"],
            active_pillars=pillars,
            service_lines=[
                ServiceLine(
                    id="primary_offer",
                    name=primary_service.strip() or "Core Offer",
                    billing_model="One-Time + Monthly Retainer",
                    description=tagline.strip() or f"Primary client engagement for {name.strip()}",
                    keywords=[w.lower() for w in (primary_service or name).split() if len(w) > 2][:5],
                )
            ],
            icps=[
                ICPProfile(
                    id="primary_icp",
                    name=f"{name.strip()} Target Buyers",
                    regions=regions,
                    pain_points=["Slow execution", "Need reliable tech or growth partner"],
                    offer=primary_service.strip() or "Turnkey growth & engineering delivery",
                    buying_signals=["looking for", "need help", "recommend", "retainer"],
                )
            ],
            case_studies=[],
            brand_voice=BrandVoice(
                persona=brand_tone.strip(),
                tone_rules=["Lead with genuine diagnostic value", "Zero hype or hard-sell links"],
                banned_phrases=["game-changer", "revolutionary"],
                link_policy="no_unsolicited_links",
                cta_style=cta_style.strip(),
            ),
        )
        self.entities_dir.mkdir(parents=True, exist_ok=True)
        yaml_text = yaml.safe_dump(profile.model_dump(), sort_keys=False, allow_unicode=True)
        (self.entities_dir / f"{slug}.yaml").write_text(yaml_text, encoding="utf-8")
        self._cache[slug] = profile
        return profile

    def delete_entity(self, entity_id: str) -> None:
        """Delete a custom client project YAML while protecting built-in entities."""
        if entity_id in ("humble_solutions", "assignxperts"):
            raise ValueError("Built-in default workspace entities cannot be deleted.")
        path = self._resolve_entity_path(entity_id)
        path.unlink(missing_ok=True)
        self._cache.pop(entity_id, None)

    def match_case_study(
        self,
        entity_id: str,
        text: str,
        service_line: str | None = None,
        public_only: bool = True,
    ) -> CaseStudy | None:
        """Select the highest-relevance case study for a thread or prospect."""
        profile = self.get_entity(entity_id)
        lowered = text.lower()
        best: tuple[int, CaseStudy] | None = None

        for cs in profile.case_studies:
            if public_only and not cs.approved_for_public:
                continue
            score = 0
            if service_line and cs.service_line == service_line:
                score += 4
            for tag in cs.tags:
                if tag.lower() in lowered:
                    score += 2
            if score > 0 and (best is None or score > best[0]):
                best = (score, cs)

        if best is not None:
            return best[1]
        if service_line:
            for cs in profile.case_studies:
                if (not public_only or cs.approved_for_public) and cs.service_line == service_line:
                    return cs
        return None

    def build_prompt_context(self, entity_id: str, include_case_studies: bool = True) -> str:
        """Format entity capabilities, ICPs, voice, and proof points for LLM prompts."""
        p = self.get_entity(entity_id)
        services = "\n".join(
            f"- {s.id} ({s.name}, {s.billing_model}): {s.description}"
            for s in p.service_lines
        )
        icps = "\n".join(
            f"- {i.name} [{'/'.join(i.regions)}]: Offer='{i.offer}'. Pains={'; '.join(i.pain_points)}"
            for i in p.icps
        )
        lines = [
            f"ENTITY: {p.name} (Product/Offer: {p.product_name})",
            f"TAGLINE: {p.tagline}",
            f"TARGET REGIONS: {', '.join(p.target_regions)}",
            f"REVENUE MODEL: {'; '.join(p.revenue_model)}",
            f"SERVICE LINES:\n{services}",
            f"TARGET ICPs:\n{icps}",
            f"PERSONA: {p.brand_voice.persona}",
            f"TONE RULES: {' | '.join(p.brand_voice.tone_rules)}",
            f"BANNED PHRASES: {', '.join(p.brand_voice.banned_phrases)}",
            f"LINK POLICY: {p.brand_voice.link_policy}",
            f"CTA STYLE: {p.brand_voice.cta_style}",
        ]
        if include_case_studies:
            studies = "\n".join(
                f"- {c.id} ({c.service_line}, {c.client_archetype}): Problem={c.problem} | Outcome={c.outcome_metric}"
                for c in p.case_studies
                if c.approved_for_public
            )
            if studies:
                lines.append(f"APPROVED CASE STUDIES:\n{studies}")
        return "\n".join(lines)
