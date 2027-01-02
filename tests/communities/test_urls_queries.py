"""URL canonicalisation, honest platform labels and the search query builder."""

from __future__ import annotations

import pytest

from pillars.communities.communities.urls import canonicalize, platform_label, text_dedupe_key
from pillars.communities.communities.watchlists import (
    build_queries,
    phrase_variants,
    site_filter_for_target,
)


@pytest.mark.parametrize(
    ("url", "canon", "platform", "key"),
    [
        ("https://www.reddit.com/r/shopify/comments/1H8X2K/need_a_dev/?utm_source=share&utm_medium=web2x", "https://reddit.com/r/shopify/comments/1h8x2k/", "reddit", "reddit:1h8x2k"),
        ("https://old.reddit.com/r/shopify/comments/1h8x2k/other_slug/k1a/?context=3", "https://reddit.com/r/shopify/comments/1h8x2k/", "reddit", "reddit:1h8x2k"),
        ("https://redd.it/1h8x2k", "https://reddit.com/comments/1h8x2k/", "reddit", "reddit:1h8x2k"),
        ("https://www.quora.com/What-is-X/answer/Jane-Doe-12?ch=10&share=abc", "https://quora.com/What-is-X", "quora", None),
        ("https://m.quora.com/What-is-X", "https://quora.com/What-is-X", "quora", None),
        ("https://news.ycombinator.com/item?id=42000002&p=2", "https://news.ycombinator.com/item?id=42000002", "hackernews", "hackernews:42000002"),
        ("https://stackoverflow.com/questions/79000001/some-slug?noredirect=1", "https://stackoverflow.com/questions/79000001", "stackoverflow", "stackoverflow:stackoverflow.com:79000001"),
        ("https://www.linkedin.com/posts/maria_x-activity-7281234567890123456-AbCd?utm_source=share", "https://linkedin.com/posts/maria_x-activity-7281234567890123456-AbCd", "linkedin", "linkedin:7281234567890123456"),
        ("https://www.indiehackers.com/post/core-web-vitals-4f2a9c?ref=feed", "https://indiehackers.com/post/core-web-vitals-4f2a9c", "indiehackers", "indiehackers:core-web-vitals-4f2a9c"),
    ],
)
def test_canonicalize(url: str, canon: str, platform: str, key: str | None) -> None:
    c = canonicalize(url)
    assert c.url == canon
    assert c.platform == platform
    if key:
        assert c.dedupe_key == key


def test_quora_answer_and_question_share_a_key() -> None:
    a = canonicalize("https://www.quora.com/What-is-X/answer/Jane-Doe")
    b = canonicalize("https://quora.com/What-is-X?share=1")
    assert a.dedupe_key == b.dedupe_key


@pytest.mark.parametrize(
    ("url", "platform", "label"),
    [
        ("https://news.ycombinator.com/item?id=1", "hackernews", "Hacker News"),
        ("https://superuser.com/questions/1/x", "stackoverflow", "Stack Overflow"),
        ("https://webapps.stackexchange.com/questions/2/y", "stackoverflow", "Stack Overflow"),
        ("https://techcrunch.com/2026/12/28/x/", "news", "News"),
        ("https://somepub.substack.com/p/post/comment/123", "substack", "Substack"),
        ("https://www.facebook.com/groups/shopifyowners/posts/1", "facebook", "Facebook"),
        ("https://discord.com/channels/1/2/3", "discord", "Discord"),
        ("https://some-random-blog.dev/post", "web", "Web"),
    ],
)
def test_platform_label_from_domain_never_relabelled(url: str, platform: str, label: str) -> None:
    c = canonicalize(url)
    assert c.platform == platform
    assert c.platform_label == label == platform_label(platform)


def test_substack_comment_collapses_to_post() -> None:
    assert canonicalize("https://somepub.substack.com/p/post/comment/123").url == "https://somepub.substack.com/p/post"


def test_x_status_replies_collapse_to_canonical_status() -> None:
    a = canonicalize("https://x.com/Manashwebdev/status/2136766147769094283")
    b = canonicalize("https://twitter.com/Manashwebdev/status/2136766147769094283/replies?s=20")
    assert a.platform == "x" and b.platform == "x"
    assert a.url == b.url == "https://x.com/Manashwebdev/status/2136766147769094283"
    assert a.dedupe_key == b.dedupe_key == "x:2136766147769094283"


def test_text_key_is_stable() -> None:
    assert text_dedupe_key("Hello   World") == text_dedupe_key("hello world")


def test_site_filters() -> None:
    assert site_filter_for_target({"platform": "reddit", "name": "shopify"}) == "site:reddit.com/r/shopify"
    assert site_filter_for_target({"platform": "linkedin", "name": "posts"}) == "site:linkedin.com/posts"
    assert site_filter_for_target({"platform": "indiehackers", "name": "IH"}) == "site:indiehackers.com"
    assert site_filter_for_target({"platform": "hackernews", "name": "HN"}) == "site:news.ycombinator.com"
    assert site_filter_for_target({"platform": "substack", "name": "lenny"}) == "site:lenny.substack.com"
    # Manual-only communities are never searched.
    assert site_filter_for_target({"platform": "facebook", "name": "group", "manual": True}) == ""
    assert site_filter_for_target({"platform": "reddit", "name": "x", "manual": True}) == ""


def test_phrase_variants() -> None:
    assert phrase_variants("shopify bug", enabled=False) == [("exact", '"shopify bug"')]
    v = phrase_variants("shopify bug")
    assert v[0] == ("exact", '"shopify bug"')
    assert len(v) == 3
    assert len(phrase_variants("need a shopify developer")) == 1  # already buyer phrasing


def test_build_queries_site_negatives_order_and_freshness() -> None:
    wls = [{"id": 1, "name": "AMC", "service": "tech_amc", "keywords": ["shopify bug", "wordpress hacked"], "negative_keywords": ["for hire", "homework"], "phrase_variants": True, "active": True}]
    targets = [
        {"platform": "reddit", "name": "shopify", "active": True},
        {"platform": "reddit", "name": "wordpress", "active": True},
        {"platform": "facebook", "name": "FB group", "manual": True, "active": True},
        {"platform": "quora", "name": "Quora", "active": True, "services": ["marketing_retainer"]},
    ]
    qs = build_queries(wls, targets, default_freshness_days=3)
    assert qs, "expected queries"
    first = qs[0]
    assert first.variant == "exact" and first.keyword == "shopify bug"
    assert "(site:reddit.com/r/shopify OR site:reddit.com/r/wordpress)" in first.q
    assert '"shopify bug"' in first.q and '-"for hire"' in first.q and "-homework" in first.q
    assert all("facebook" not in q.q for q in qs)
    assert all("quora" not in q.q for q in qs)  # quora target belongs to another service
    variants = [q.variant for q in qs]
    assert variants.index("looking_for") > max(i for i, v in enumerate(variants) if v == "exact")
    assert first.freshness_days == 3 and first.brave_freshness == "pw" and first.tavily_time_range == "week"


def test_build_queries_default_sites_when_no_targets() -> None:
    qs = build_queries([{"id": 1, "keywords": ["seo agency"], "phrase_variants": False, "active": True}], [])
    assert len(qs) == 1
    assert "site:reddit.com" in qs[0].q and "site:quora.com" in qs[0].q and "site:linkedin.com/posts" in qs[0].q


def test_sites_split_into_groups_of_four() -> None:
    targets = [{"platform": "reddit", "name": f"sub{i}", "active": True} for i in range(6)]
    qs = build_queries([{"id": 1, "keywords": ["x y"], "phrase_variants": False, "active": True}], targets)
    assert len(qs) == 2
    assert all(q.q.count("site:") <= 4 for q in qs)
