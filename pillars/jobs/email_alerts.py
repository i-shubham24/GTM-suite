"""Parse Upwork job-alert and Fiverr Brief emails into JobListing-compatible dicts.

Why: Upwork RSS ended in Aug 2024 and Fiverr has no public API, so job leads
arrive as emails (saved-search alerts, Brief matches, buyer messages). This
module turns one email into zero or more job dicts with the
:class:`pillars.jobs.interfaces.JobListing` keys (``platform``,
``external_id``, ``title``, ``description``, ``budget_label``,
``client_region``, ``url``, ``channel_label``, ``origin``) plus extras
(``posted_at``, ``budget_type``, ``budget_min``, ``budget_max``,
``budget_currency``, ``skills``, ``alert_kind``, ``parse_strategy``,
``parse_confidence``, ``warnings``). ``to_job_listing()`` builds the model.

How it works (defensive, several strategies, first one that finds jobs wins):

1. **Link strategy (HTML):** the HTML is flattened to text while remembering
   every link's position. Links to a job (``upwork.com/jobs/...~0<id>``,
   ``/freelance-jobs/apply/..._~0<id>``, Fiverr ``.../briefs/<id>`` or
   ``.../requests/<id>``) are grouped by job id; each group's text block runs
   until the next job's block. Title = the job link's text.
2. **Link strategy (plain text):** same, using URLs found in the text part.
   Title = the line next to the URL.
3. **Text-block fallback:** if the email is clearly an alert but no job link
   could be read (e.g. links hidden behind click tracking), blocks are found
   by budget lines ("Hourly: ...", "Fixed-price ...", "Budget: ..."). These
   get ``parse_confidence`` ≤ 0.4 and an id hashed from title + budget.

URLs are unwrapped from redirect wrappers (``?url=``/``?q=``, AWS SES
``/L0/<encoded url>``) and tracking parameters are dropped; the ``external_id``
is a stable hash of the canonical job URL (Upwork: ``/jobs/~0<id>``, so the
same job from two alerts gets the same id). Non-job emails (payments,
messages, proposals, contracts, security) return ``kind="not_a_job_alert"``.
Nothing is guessed: a field that is not in the email stays empty / None.

!!! VALIDATE AGAINST REAL EMAILS BEFORE TRUSTING THIS (written without real
samples; fixtures in tests/integrations/fixtures are hand-written) !!!
Collect 10+ real emails of each type (Gmail "Show original" -> save .eml) and
check:

* Sender addresses / domains (assumed: ``*@upwork.com``, ``*@fiverr.com``,
  incl. subdomains like ``notifications.upwork.com``).
* Subject wording of Upwork saved-search alerts, Fiverr Brief matches and
  Fiverr buyer messages (see ``_UPWORK_ALERT_SUBJECT`` and friends).
* Job link shapes: does the alert link straight to ``upwork.com/jobs/~0...``
  or through a click-tracking host? If tracking links are opaque (no
  embedded target URL), only the text-block fallback works -> lower accuracy.
* The Fiverr Brief link shape and whether it contains a stable brief id.
* Budget wording ("Hourly: $25.00-$45.00", "Fixed-price", "Est. budget:",
  "Budget: $100 - $250", other currencies).
* Whether client country / "Posted X ago" / skills appear in the alert at all,
  and their labels ("Client location:", "Country:", "Skills:").
* Footer markers used to stop the last job's block ("Unsubscribe",
  "Manage your job alerts", ...).
* Multiple jobs per email: confirm each job gets its own block and title.
* That non-job Upwork/Fiverr emails (proposal viewed, interview invite,
  payment, order, message) are ignored; decide whether interview invites
  should become leads.
Then add those real emails as fixtures and adjust the patterns.
"""

from __future__ import annotations

import hashlib
import html as html_lib
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

from pydantic import BaseModel, Field

# "upwork_job_alert" | "fiverr_brief" | "fiverr_buyer_message" | "<platform>_job_alert" | "not_a_job_alert".
# A plain string so a platform added to ``EMAIL_PLATFORMS`` needs no type change.
AlertKind = str

TITLE_MAX = 200
DESCRIPTION_MAX = 2000

# ---------------------------------------------------------------------------
# Email classification
# ---------------------------------------------------------------------------

_UPWORK_ALERT_SUBJECT = re.compile(
    r"job alert|new jobs?\b|jobs? (?:matching|for you|you might like)|saved search|recommended jobs?|"
    r"\bjobs? posted\b|new (?:opportunit|project)",
    re.I,
)
_UPWORK_NEGATIVE_SUBJECT = re.compile(
    r"proposal|offer\b|contract|payment|invoice|receipt|withdraw|password|security|verify|verification|"
    r"interview|milestone|timesheet|message from|sent you a message|new message|connects|membership|"
    r"identity|tax|weekly summary|feedback|review",
    re.I,
)
_FIVERR_BRIEF_SUBJECT = re.compile(r"\bbriefs?\b|buyer requests?|new requests?|request (?:that )?match", re.I)
_FIVERR_MESSAGE_SUBJECT = re.compile(r"new message|sent you a message|messaged you|message from|inbox", re.I)
_FIVERR_NEGATIVE_SUBJECT = re.compile(
    r"\border\b|payment|withdraw|revenue|earning|review|rating|level|security|password|verify|"
    r"promot|invoice|receipt|tax|delivered|cancel|dispute",
    re.I,
)
_BODY_ALERT_SIGNAL = re.compile(
    r"job alert|saved search|new jobs?\b|jobs? (?:matching|for you)|recommended jobs?|\bbriefs?\b|buyer request",
    re.I,
)

@dataclass(frozen=True)
class EmailPlatform:
    """One platform whose job leads arrive by email. Add a platform = add one entry to ``EMAIL_PLATFORMS``.

    ``link_patterns`` are matched against the path of a link to that platform's hosts; group 1 is the
    job's stable id. Upwork and Fiverr keep their own link rules in ``classify_link`` (cipher ids,
    Briefs vs buyer messages); the rest use these patterns.

    !!! Patterns for PeoplePerHour, Contra and Wellfound were written from their public job-page URL shapes
    without real alert emails. Validate on 10+ real emails each (see the module notes) before trusting them.
    """

    key: str
    label: str
    domains: tuple[str, ...]
    channel_label: str
    alert_subject: re.Pattern[str]
    negative_subject: re.Pattern[str]
    body_signal: re.Pattern[str]
    link_patterns: tuple[re.Pattern[str], ...] = ()
    canonical_host: str = ""
    # job_type given to every job from this platform ("" = read it from the email text).
    default_job_type: str = "contract"


_GENERIC_NEGATIVE = (
    r"payment|invoice|receipt|withdraw|password|security|verify|verification|sign[- ]?in|log[- ]?in|"
    r"new message|sent you a message|message from|review|feedback|tax|dispute|welcome to"
)

EMAIL_PLATFORMS: dict[str, EmailPlatform] = {
    "upwork": EmailPlatform(
        key="upwork", label="Upwork", domains=("upwork.com",), channel_label="Upwork saved-search alert (email)",
        alert_subject=_UPWORK_ALERT_SUBJECT, negative_subject=_UPWORK_NEGATIVE_SUBJECT, body_signal=_BODY_ALERT_SIGNAL,
        canonical_host="www.upwork.com",
    ),
    "fiverr": EmailPlatform(
        key="fiverr", label="Fiverr", domains=("fiverr.com",), channel_label="Fiverr Brief (email)",
        alert_subject=_FIVERR_BRIEF_SUBJECT, negative_subject=_FIVERR_NEGATIVE_SUBJECT,
        body_signal=re.compile(r"\bbriefs?\b|buyer request", re.I), canonical_host="www.fiverr.com",
    ),
    "peopleperhour": EmailPlatform(
        key="peopleperhour", label="PeoplePerHour", domains=("peopleperhour.com",),
        channel_label="PeoplePerHour project alert (email)",
        alert_subject=re.compile(r"new (?:jobs?|projects?)|projects? (?:matching|for you|you might like)|job alert|project alert|recommended (?:jobs?|projects?)|jobs? for you", re.I),
        negative_subject=re.compile(_GENERIC_NEGATIVE + r"|proposal (?:accepted|declined|viewed)|awarded|workstream|offer\b|hourlie", re.I),
        body_signal=re.compile(r"new (?:jobs?|projects?)|projects? (?:matching|for you)|job alert|project alert|send (?:a )?proposal", re.I),
        link_patterns=(
            re.compile(r"/freelance-jobs/(?:[^/]+/)*[^/]*?-(\d{5,})/?$", re.I),
            re.compile(r"/(?:jobs?|projects?)/(\d{5,})(?:[/-]|$)", re.I),
        ),
        canonical_host="www.peopleperhour.com",
    ),
    "contra": EmailPlatform(
        key="contra", label="Contra", domains=("contra.com",), channel_label="Contra opportunity (email)",
        alert_subject=re.compile(r"opportunit|new (?:jobs?|projects?|gigs?)|matches? for you|recommended (?:jobs?|projects?)|clients? (?:looking|hiring)", re.I),
        negative_subject=re.compile(_GENERIC_NEGATIVE + r"|paid\b|contract|proposal (?:accepted|declined|viewed)|invited you", re.I),
        body_signal=re.compile(r"opportunit|new (?:jobs?|projects?)|matches? for you", re.I),
        link_patterns=(re.compile(r"/opportunit(?:y|ies)/([A-Za-z0-9_]{6,})", re.I),),
        canonical_host="contra.com",
    ),
    "wellfound": EmailPlatform(
        key="wellfound", label="Wellfound", domains=("wellfound.com", "angel.co"), channel_label="Wellfound job alert (email)",
        alert_subject=re.compile(r"new (?:jobs?|roles?)|(?:jobs?|roles?) (?:for you|matching|you might like)|job alert|recommended (?:jobs?|roles?)|startups? (?:hiring|are hiring|looking)", re.I),
        negative_subject=re.compile(_GENERIC_NEGATIVE + r"|application|applied|interview|offer\b|intro request", re.I),
        body_signal=re.compile(r"new (?:jobs?|roles?)|jobs? (?:for you|matching)|job alert|is hiring", re.I),
        link_patterns=(re.compile(r"/jobs/(\d{4,})(?:[/-]|$)", re.I),),
        canonical_host="wellfound.com",
        default_job_type="",  # a job board: many roles are full-time; read it from the email
    ),
}

# Platforms the generic (table-driven) link and subject rules handle.
_TABLE_PLATFORMS = tuple(k for k in EMAIL_PLATFORMS if k not in ("upwork", "fiverr"))


def _host_platform(host: str) -> str | None:
    host = (host or "").lower()
    for key, spec in EMAIL_PLATFORMS.items():
        if any(host == d or host.endswith("." + d) for d in spec.domains):
            return key
    return None


# ---------------------------------------------------------------------------
# Line patterns
# ---------------------------------------------------------------------------

_CUR = r"(?:US\$|USD\s?|EUR\s?|GBP\s?|INR\s?|Rs\.?\s?|[$€£₹])"
_AMT = rf"{_CUR}\s?\d[\d,]*(?:\.\d+)?\s?[kK]?"
_RANGE = rf"{_AMT}(?:\s*(?:-|–|—|to)\s*{_AMT})?"

_HOURLY_RE = re.compile(rf"\bhourly\b(?:\s*(?:rate|range|budget))?\s*[:\-–]?\s*({_RANGE})?", re.I)
_PER_HOUR_RE = re.compile(rf"({_RANGE})\s*(?:/\s*h(?:ou)?r\b|per hour|an hour)", re.I)
_FIXED_RE = re.compile(r"\bfixed(?:[- ]price)?\b", re.I)
_BUDGET_LABEL_RE = re.compile(
    rf"\b(?:est(?:imated|\.)?\s*)?budget\s*[:\-–]?\s*(up to\s*|under\s*|from\s*)?({_RANGE})", re.I
)
_FIRST_AMOUNT_RE = re.compile(_RANGE)
_BUDGET_LINE_RE = re.compile(r"^(?:hourly|fixed|budget|est(?:imated|\.)?\s*budget)\b", re.I)

_REGION_RE = re.compile(
    r"\b(?:client(?:'s)?\s+|buyer(?:'s)?\s+)?(?:location|country)\s*[:\-–]\s*([A-Za-z][A-Za-z .,'()&-]{1,48})", re.I
)
_POSTED_RE = re.compile(r"^\s*posted\b\s*(?:on|at)?\s*[:\-–]?\s*(.+)$", re.I)
_RELATIVE_RE = re.compile(r"\b(\d+|an?|one)\s*(minute|min|hour|hr|day|week|month)s?\s+ago\b", re.I)
_SKILLS_RE = re.compile(r"^\s*(?:skills?|tags?|expertise)\s*[:\-–]\s*(.+)$", re.I)

_META_LINE_PATTERNS = [
    r"^(?:hourly|fixed|budget|est(?:imated|\.)?\s*budget)\b",
    rf"^{_RANGE}\s*(?:/\s*h(?:ou)?r|per hour)?\s*$",
    r"^posted\b",
    r"\bago\s*$",
    r"^just now$",
    r"^(?:client(?:'s)?\s+|buyer(?:'s)?\s+)?(?:location|country)\b",
    r"^(?:skills?|tags?|expertise)\b",
    r"payment (?:method )?(?:verified|unverified|not verified)",
    r"\b(?:total\s+)?spent\b",
    r"^proposals?\b|\bproposals?\s*:",
    r"^(?:entry level|intermediate|expert)\b|experience level",
    r"^(?:est(?:imated|\.)?\s*time|duration|project length)\b|hours? per week|hrs?/week|less than \d+ months?",
    r"^(?:delivery|deadline|due)\b",
    r"^(?:category|subcategory|languages?)\s*:",
    r"★|^\d(?:\.\d)?\s*(?:of 5|stars?)\b",
    r"^[\-–—_=•·|*~\s]+$",
    r"^<?https?://\S+>?$",
]
_META_LINE_RE = re.compile("|".join(f"(?:{p})" for p in _META_LINE_PATTERNS), re.I)

_GENERIC_LINK_TEXT = re.compile(
    r"^(?:(?:view|see|apply|open|read|check|reply|respond)"
    r"(?:\s+(?:the|this|job|brief|request|project|opportunity|role|details|message|it|now|more|all|offer|proposal|post(?:ing)?|on upwork|on fiverr|on peopleperhour|on contra|on wellfound|&\s*apply))*"
    r"|apply now|submit (?:a |an )?(?:proposal|offer)|send (?:an? )?(?:offer|proposal)|learn more|click here|more|details|here|link"
    r"|see more jobs|view all(?: jobs| briefs)?|see all(?: jobs| briefs)?)\s*[›»>→]*$",
    re.I,
)
_HEADER_LINE_RE = re.compile(
    r"^(?:hi|hello|hey|dear)\b|\b(?:new|recent|latest|recommended)\b.{0,40}\bjobs?\b|\bjob alert|saved search|"
    r"\bmatch(?:es|ing)?\b.{0,30}\b(?:search|gig|profile|skills)\b|^here (?:are|is)\b|\bbriefs?\b.{0,30}\b(?:for you|match|new)\b|"
    r"^we found\b|^(?:upwork|fiverr|peopleperhour|contra|wellfound)$|^\d+\s+new\b",
    re.I,
)
_FOOTER_RE = re.compile(
    r"unsubscribe|manage (?:your )?(?:job )?alerts|email (?:preferences|settings)|notification settings|"
    r"you(?:'re| are) receiving|this email was sent|©\s*\d{4}|\(c\)\s*\d{4}|privacy policy|edit (?:this )?saved search|"
    r"why am i getting|update your preferences|all rights reserved|download the app|turn off (?:these|this|job)",
    re.I,
)
_LABEL_ONLY_RE = re.compile(r"^(?:link|url|apply|view|job|brief)\s*[:\-–]?\s*$", re.I)

_TRACKING_PARAMS_PREFIXES = ("utm_", "mc_", "_hs", "trk")
_TRACKING_PARAMS = {
    "ref",
    "referrer",
    "referrer_url_path",
    "source",
    "src",
    "sid",
    "fbclid",
    "gclid",
    "campaign",
    "medium",
    "context",
    "pos",
    "position",
    "frcid",
    "frmid",
    "funnel",
    "email",
    "e",
    "uid",
    "token",
    "nlid",
}
_KEEP_PARAMS = {"id", "brief_id", "briefid", "request_id", "requestid"}
_REDIRECT_PARAMS = ("url", "u", "q", "target", "redirect", "redirect_url", "redirect_uri", "dest", "destination", "link", "to", "r")
_EMBEDDED_URL_RE = re.compile(r"/(https?(?::|%3A)(?://|%2F%2F)[^/]+)", re.I)
_UPWORK_CIPHER_RE = re.compile(r"(~0[0-9a-z]{8,24})", re.I)
_URL_IN_TEXT_RE = re.compile(r"<?(https?://[^\s<>\"')\]]+)>?")


# ---------------------------------------------------------------------------
# Result model
# ---------------------------------------------------------------------------


class ParsedAlert(BaseModel):
    platform: str | None = None  # a key of EMAIL_PLATFORMS
    kind: AlertKind = "not_a_job_alert"
    jobs: list[dict[str, Any]] = Field(default_factory=list)
    strategy: str = "none"  # html_links | text_links | text_blocks | none
    warnings: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------


def unwrap_url(url: str, _depth: int = 0) -> str:
    """Follow redirect wrappers that embed the real target in the URL (no network)."""
    candidate = html_lib.unescape((url or "").strip())
    if _depth >= 4 or not candidate.lower().startswith(("http://", "https://")):
        return candidate
    parts = urlsplit(candidate)
    host = (parts.hostname or "").lower()
    if _host_platform(host) is not None:
        return candidate
    for key, value in parse_qsl(parts.query, keep_blank_values=False):
        if key.lower() in _REDIRECT_PARAMS and value.lower().startswith(("http://", "https://")):
            return unwrap_url(value, _depth + 1)
    match = _EMBEDDED_URL_RE.search(parts.path)
    if match:
        return unwrap_url(unquote(match.group(1)), _depth + 1)
    return candidate


def strip_tracking(url: str) -> str:
    """Drop tracking query parameters and fragments; normalise host case."""
    parts = urlsplit(url)
    kept = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() in _KEEP_PARAMS
        or (k.lower() not in _TRACKING_PARAMS and not k.lower().startswith(_TRACKING_PARAMS_PREFIXES))
    ]
    return urlunsplit((parts.scheme.lower() or "https", parts.netloc.lower(), parts.path, urlencode(kept), ""))


@dataclass
class JobLink:
    platform: str
    kind: str  # job | brief | message
    key: str  # stable identity used for grouping
    canonical_url: str


def classify_link(url: str) -> JobLink | None:
    """Return the job identity behind ``url`` or ``None`` if it isn't a specific job/brief link."""
    target = unwrap_url(url)
    parts = urlsplit(target)
    host = (parts.hostname or "").lower()
    path = unquote(parts.path or "")
    if host == "upwork.com" or host.endswith(".upwork.com"):
        if not re.search(r"/(?:jobs?|freelance-jobs|proposals)/", path, re.I):
            return None
        match = _UPWORK_CIPHER_RE.search(path)
        if not match:
            return None
        cipher = match.group(1).lower()
        canonical = f"https://www.upwork.com/jobs/{cipher}"
        return JobLink("upwork", "job", canonical, canonical)
    if host == "fiverr.com" or host.endswith(".fiverr.com"):
        lowered = path.lower().rstrip("/")
        if re.search(r"/(?:briefs?|buyer[_-]?requests?|requests?)(?:/|$)", lowered):
            kind = "brief"
        elif re.search(r"/(?:inbox|conversations)(?:/|$)", lowered):
            kind = "message"
        else:
            return None
        params = [(k, v) for k, v in parse_qsl(parts.query) if k.lower() in _KEEP_PARAMS]
        segments = [s for s in lowered.split("/") if s]
        has_id = bool(params) or any(re.fullmatch(r"(?=.*\d)[a-z0-9_-]{6,}", s) for s in segments)
        if kind == "message":
            has_id = len(segments) >= 2  # /inbox/<buyer username>
        if not has_id:
            return None
        canonical = urlunsplit(("https", "www.fiverr.com", lowered, urlencode(sorted(params)), ""))
        return JobLink("fiverr", kind, canonical, canonical)
    platform = _host_platform(host)
    if platform in _TABLE_PLATFORMS:
        spec = EMAIL_PLATFORMS[platform]
        for pattern in spec.link_patterns:
            match = pattern.search(path)
            if match:
                canonical = urlunsplit(("https", spec.canonical_host or host, path.rstrip("/"), "", ""))
                return JobLink(platform, "job", f"{platform}:{match.group(1).lower()}", canonical)
    return None


def stable_id(platform: str, key: str) -> str:
    return f"{platform}_{hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]}"


# ---------------------------------------------------------------------------
# HTML flattening with link positions
# ---------------------------------------------------------------------------


@dataclass
class _Link:
    start: int
    end: int
    href: str
    text: str = ""


@dataclass
class _Doc:
    text: str
    links: list[_Link] = field(default_factory=list)


_BLOCK_TAGS = {
    "p", "div", "br", "tr", "li", "ul", "ol", "table", "tbody", "thead", "h1", "h2", "h3", "h4", "h5", "h6",
    "section", "article", "header", "footer", "hr", "blockquote", "center",
}  # fmt: skip
_SKIP_TAGS = {"style", "script", "head", "title", "noscript", "template"}
_WS_RE = re.compile(r"[\s\u00a0\u200b\u200c\u200d\u2060\ufeff\u034f]+")


class _Flattener(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self.length = 0
        self.links: list[_Link] = []
        self._open: _Link | None = None
        self._skip = 0

    def _emit(self, text: str) -> None:
        if text:
            self.chunks.append(text)
            self.length += len(text)

    def _newline(self) -> None:
        if self.chunks and not self.chunks[-1].endswith("\n"):
            self._emit("\n")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            self._skip += 1
            return
        if tag in _BLOCK_TAGS:
            self._newline()
        elif tag in {"td", "th"}:
            self._emit(" ")
        if tag == "a":
            href = dict(attrs).get("href") or ""
            self._close_link()
            self._open = _Link(start=self.length, end=self.length, href=href.strip())

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag.lower() == "a":
            self._close_link()

    def _close_link(self) -> None:
        if self._open is not None:
            self._open.end = self.length
            self.links.append(self._open)
            self._open = None

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
            return
        if tag == "a":
            self._close_link()
        if tag in _BLOCK_TAGS:
            self._newline()

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        cleaned = _WS_RE.sub(" ", data)
        if cleaned.strip() or (self.chunks and not self.chunks[-1].endswith((" ", "\n"))):
            self._emit(cleaned)


def flatten_html(html_body: str) -> _Doc:
    parser = _Flattener()
    try:
        parser.feed(html_body or "")
        parser.close()
    except Exception:  # noqa: BLE001 - malformed HTML should never crash the parser
        pass
    parser._close_link()
    text = "".join(parser.chunks)
    for link in parser.links:
        link.text = _WS_RE.sub(" ", text[link.start : link.end]).strip()
    return _Doc(text=text, links=parser.links)


def text_doc(text_body: str) -> _Doc:
    text = (text_body or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\u00a0\u200b\u200c\u200d\ufeff]", " ", text)
    links = []
    for match in _URL_IN_TEXT_RE.finditer(text):
        url = match.group(1).rstrip(".,;:!?")
        links.append(_Link(start=match.start(), end=match.end(), href=url, text=""))
    return _Doc(text=text, links=links)


# ---------------------------------------------------------------------------
# Field extraction
# ---------------------------------------------------------------------------


def _norm_amount(text: str) -> str:
    prefix_match = re.match(r"\s*(up to|under|from)\s*", text, re.I)
    prefix = prefix_match.group(1).lower() + " " if prefix_match else ""
    body = text[prefix_match.end() :] if prefix_match else text
    return prefix + _norm_range(body)


def _norm_range(text: str) -> str:
    out = re.sub(r"\s*(?:–|—|\bto\b)\s*", "-", text.strip(), flags=re.I)
    out = re.sub(r"\s*-\s*", "-", out)
    out = re.sub(r"(US\$|USD|EUR|GBP|INR|Rs\.?)\s+", r"\1 ", out)
    return out


def _amount_values(text: str) -> tuple[float | None, float | None, str]:
    nums: list[float] = []
    for raw in re.findall(r"\d[\d,]*(?:\.\d+)?\s?[kK]?", text):
        value_text = raw.replace(",", "").strip()
        multiplier = 1000.0 if value_text.lower().endswith("k") else 1.0
        try:
            nums.append(float(value_text.rstrip("kK").strip()) * multiplier)
        except ValueError:
            continue
    currency_match = re.search(r"US\$|USD|EUR|GBP|INR|Rs\.?|[$€£₹]", text)
    currency_map = {"$": "USD", "US$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "RS": "INR", "RS.": "INR"}
    currency = ""
    if currency_match:
        token = currency_match.group(0)
        currency = currency_map.get(token.upper(), currency_map.get(token, token.upper()))
    if not nums:
        return None, None, currency
    return nums[0], nums[-1] if len(nums) > 1 else nums[0], currency


def extract_budget(block: str) -> dict[str, Any]:
    """Return budget_label / budget_type / min / max / currency from a job block."""
    meta_lines = [
        ln
        for ln in block.split("\n")
        if _BUDGET_LINE_RE.match(ln.strip()) or _PER_HOUR_RE.search(ln) or re.match(rf"^\s*{_AMT}", ln)
    ]
    if meta_lines and block != "\n".join(meta_lines):
        from_meta = extract_budget("\n".join(meta_lines))
        if from_meta["budget_label"]:
            return from_meta
    flat = _WS_RE.sub(" ", block)
    result: dict[str, Any] = {
        "budget_label": "",
        "budget_type": "",
        "budget_min": None,
        "budget_max": None,
        "budget_currency": "",
    }
    amount = ""
    hourly = _HOURLY_RE.search(flat)
    per_hour = _PER_HOUR_RE.search(flat)
    if hourly or per_hour:
        result["budget_type"] = "hourly"
        amount = (hourly.group(1) if hourly and hourly.group(1) else "") or (per_hour.group(1) if per_hour else "")
        result["budget_label"] = f"Hourly: {_norm_amount(amount)}" if amount else "Hourly"
    elif _FIXED_RE.search(flat):
        result["budget_type"] = "fixed"
        label = _BUDGET_LABEL_RE.search(flat)
        if label:
            amount = (label.group(1) or "") + label.group(2)
        else:
            after = flat[_FIXED_RE.search(flat).end() :][:40]  # type: ignore[union-attr]
            near = _FIRST_AMOUNT_RE.search(after)
            amount = near.group(0) if near else ""
        result["budget_label"] = f"Fixed: {_norm_amount(amount)}" if amount else "Fixed"
    else:
        label = _BUDGET_LABEL_RE.search(flat)
        if label:
            amount = (label.group(1) or "") + label.group(2)
            result["budget_type"] = "unspecified"
            result["budget_label"] = f"Budget: {_norm_amount(amount)}"
    if amount:
        low, high, currency = _amount_values(amount)
        if amount.strip().lower().startswith(("up to", "under")):
            low = None
        result["budget_min"], result["budget_max"], result["budget_currency"] = low, high, currency
    return result


def extract_region(lines: list[str]) -> str:
    for line in lines:
        match = _REGION_RE.search(line)
        if match:
            value = re.split(r"\s{2,}|\s[|•·]\s|\s-\s", match.group(1).strip())[0]
            return value.strip(" .,-")[:48]
    return ""


def _to_datetime(value: datetime | str | None) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


_ABS_DATE_FORMATS = (
    "%b %d, %Y %I:%M %p",
    "%b %d, %Y",
    "%B %d, %Y",
    "%d %b %Y",
    "%d %B %Y",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%d/%m/%Y",
)


def parse_posted(lines: list[str], received_at: datetime | None) -> tuple[str | None, str]:
    """Return (ISO posted_at or None, raw label). Relative times need ``received_at``."""
    fallback_label = ""
    for line in lines:
        posted = _POSTED_RE.search(line)
        candidate = posted.group(1).strip() if posted else ""
        relative = _RELATIVE_RE.search(candidate or line)
        if relative and (posted or re.fullmatch(r"\s*" + _RELATIVE_RE.pattern + r"\s*", line, re.I)):
            if received_at is None:
                return None, relative.group(0)
            qty_text = relative.group(1).lower()
            qty = 1 if qty_text in {"a", "an", "one"} else int(qty_text)
            unit = relative.group(2).lower()
            delta = {
                "minute": timedelta(minutes=qty),
                "min": timedelta(minutes=qty),
                "hour": timedelta(hours=qty),
                "hr": timedelta(hours=qty),
                "day": timedelta(days=qty),
                "week": timedelta(weeks=qty),
                "month": timedelta(days=30 * qty),
            }[unit]
            return (received_at - delta).isoformat(), relative.group(0)
        if posted:
            if re.match(r"just now", candidate, re.I):
                return (received_at.isoformat() if received_at else None), candidate
            text = re.sub(r"\s+", " ", candidate.split("|")[0]).strip(" .")
            for fmt in _ABS_DATE_FORMATS:
                for length in (len(text), 21, 19, 16, 12, 11, 10):
                    try:
                        return datetime.strptime(text[:length].strip(), fmt).isoformat(), text
                    except ValueError:
                        continue
            fallback_label = fallback_label or text
    return None, fallback_label


def extract_skills(lines: list[str]) -> list[str]:
    for line in lines:
        match = _SKILLS_RE.match(line)
        if match:
            return [s.strip() for s in re.split(r"[,•·|;]", match.group(1)) if s.strip()][:20]
    return []


def _is_meta(line: str) -> bool:
    return bool(_META_LINE_RE.search(line)) or bool(_GENERIC_LINK_TEXT.match(line)) or bool(_LABEL_ONLY_RE.match(line))


def _clean_title(text: str) -> str:
    title = _WS_RE.sub(" ", text).strip().strip("\"'“”‘’").strip()
    title = re.sub(r"^(?:new job|job|brief|request)\s*[:\-–]\s*", "", title, flags=re.I)
    title = _URL_IN_TEXT_RE.sub("", title).strip(" :-–|")
    return title[:TITLE_MAX]


def _description(lines: list[str], title: str) -> str:
    keep = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped == title or _clean_title(stripped) == title:
            continue
        if _is_meta(stripped) or _SKILLS_RE.match(stripped) or _FOOTER_RE.search(stripped):
            continue
        stripped = _URL_IN_TEXT_RE.sub("", stripped).strip()
        if stripped:
            keep.append(stripped)
    return re.sub(r"\s+", " ", " ".join(keep)).strip()[:DESCRIPTION_MAX]


# ---------------------------------------------------------------------------
# Segmentation
# ---------------------------------------------------------------------------


@dataclass
class _Line:
    start: int
    end: int
    text: str


def _lines(text: str) -> list[_Line]:
    out = []
    pos = 0
    for raw in text.split("\n"):
        out.append(_Line(pos, pos + len(raw), raw.strip()))
        pos += len(raw) + 1
    return out


def _line_at(lines: list[_Line], offset: int) -> int:
    for idx, line in enumerate(lines):
        if line.start <= offset <= line.end:
            return idx
    return len(lines) - 1


@dataclass
class _Group:
    link: JobLink
    links: list[_Link]
    title: str = ""
    start: int = 0
    end: int = 0
    title_from_anchor: bool = False


def _title_candidate(line: _Line, first_group: bool) -> bool:
    text = line.text
    if not text or len(text) < 4 or _is_meta(text) or _FOOTER_RE.search(text):
        return False
    if _URL_IN_TEXT_RE.fullmatch(text):
        return False
    return not (first_group and _HEADER_LINE_RE.search(text))


def _segment_by_links(doc: _Doc, platform_filter: str | None) -> list[_Group]:
    groups: dict[str, _Group] = {}
    order: list[str] = []
    for link in doc.links:
        job = classify_link(link.href)
        if job is None or (platform_filter and job.platform != platform_filter):
            continue
        if job.key not in groups:
            groups[job.key] = _Group(link=job, links=[])
            order.append(job.key)
        groups[job.key].links.append(link)
    if not order:
        return []
    lines = _lines(doc.text)
    result = [groups[key] for key in order]

    # Titles from link text (HTML) where possible.
    for group in result:
        for link in group.links:
            # A whole job card can sit inside one link: use its first real line.
            raw_lines = [ln.strip() for ln in doc.text[link.start : link.end].split("\n") if ln.strip()]
            first = next((ln for ln in raw_lines if not _is_meta(ln)), raw_lines[0] if raw_lines else "")
            text = _clean_title(first if len(raw_lines) > 1 else link.text)
            if len(text) >= 4 and not _GENERIC_LINK_TEXT.match(text) and not _is_meta(text):
                group.title, group.start, group.title_from_anchor = text, link.start, True
                break

    # Titles from neighbouring lines (plain text): decide layout from the first group.
    title_after: bool | None = None
    prev_last_line = -1
    for idx, group in enumerate(result):
        first_link = min(group.links, key=lambda lk: lk.start)
        link_line_idx = _line_at(lines, first_link.start)
        if group.title_from_anchor:
            group.start = min(group.start, first_link.start)
        else:
            line = lines[link_line_idx]
            before = _clean_title(doc.text[line.start : first_link.start])
            if len(before) >= 4 and not _is_meta(before) and not (idx == 0 and _HEADER_LINE_RE.search(before)):
                group.title, group.start = before, line.start
            else:
                found = False
                if title_after is not True:
                    for j in range(link_line_idx - 1, prev_last_line, -1):
                        if _title_candidate(lines[j], first_group=idx == 0):
                            group.title, group.start, found = _clean_title(lines[j].text), lines[j].start, True
                            break
                    if idx == 0:
                        title_after = not found
                if not found:
                    for j in range(link_line_idx + 1, min(len(lines), link_line_idx + 4)):
                        if _title_candidate(lines[j], first_group=False):
                            group.title = _clean_title(lines[j].text)
                            break
                    group.start = line.start
        prev_last_line = _line_at(lines, max(lk.end for lk in group.links))

    # Block ends: next group's start, or footer, or end of text.
    for idx, group in enumerate(result):
        if idx + 1 < len(result):
            group.end = max(group.start, result[idx + 1].start)
        else:
            group.end = len(doc.text)
            last_link_end = max(lk.end for lk in group.links)
            for line in lines:
                if line.start >= last_link_end and _FOOTER_RE.search(line.text):
                    group.end = line.start
                    break
    return result


def _segment_by_budget_lines(doc: _Doc) -> list[tuple[str, str]]:
    """Fallback: (title, block) pairs located by budget lines. Low confidence."""
    lines = _lines(doc.text)
    footer_at = next((i for i, ln in enumerate(lines) if _FOOTER_RE.search(ln.text)), len(lines))
    anchors = [
        i
        for i, ln in enumerate(lines[:footer_at])
        if _BUDGET_LINE_RE.match(ln.text) or _PER_HOUR_RE.search(ln.text)
    ]
    starts: list[tuple[int, str]] = []
    last = -1
    for anchor in anchors:
        for j in range(anchor - 1, last, -1):
            if _title_candidate(lines[j], first_group=not starts):
                if not starts or j > starts[-1][0]:
                    starts.append((j, _clean_title(lines[j].text)))
                break
        last = anchor
    out = []
    for k, (line_idx, title) in enumerate(starts):
        end_idx = starts[k + 1][0] if k + 1 < len(starts) else footer_at
        block = "\n".join(ln.text for ln in lines[line_idx:end_idx])
        out.append((title, block))
    return out


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _domain_of(from_addr: str) -> str:
    match = re.search(r"@([A-Za-z0-9.-]+)", from_addr or "")
    return match.group(1).lower() if match else ""


def detect_platform(from_addr: str, subject: str, text_body: str, html_body: str) -> str | None:
    """Which ``EMAIL_PLATFORMS`` key sent this email (directly or forwarded), or ``None``."""
    platform = _host_platform(_domain_of(from_addr))
    if platform is not None:
        return platform
    # Forwarded alerts: decide by which platform's job links appear most, then by forwarded sender headers.
    blob = f"{text_body}\n{html_body}"
    hits: dict[str, int] = {
        "upwork": len(re.findall(r"upwork\.com/(?:jobs|freelance-jobs)", blob, re.I)),
        "fiverr": len(re.findall(r"fiverr\.com/[^\s\"'<>]*(?:brief|request|inbox|conversations)", blob, re.I)),
    }
    hits.update({key: 0 for key in _TABLE_PLATFORMS})
    for url in _URL_IN_TEXT_RE.findall(blob):
        link = classify_link(url)
        if link is not None and link.platform in _TABLE_PLATFORMS:
            hits[link.platform] += 1
    best = max(hits, key=lambda k: hits[k])  # dict order breaks ties: Upwork first, as before
    if hits[best]:
        return best
    for key, spec in EMAIL_PLATFORMS.items():
        domains = "|".join(re.escape(d) for d in spec.domains)
        if re.search(rf"From:\s*[^\n]*@(?:[a-z0-9.-]*\.)?(?:{domains})", blob, re.I):
            return key
    return None


def _strip_forward_prefix(subject: str) -> str:
    return re.sub(r"^\s*(?:(?:fwd?|fw|re)\s*:\s*)+", "", subject or "", flags=re.I)


def classify_email(platform: str | None, subject: str, body_text: str) -> tuple[AlertKind, float, list[str]]:
    """Return (kind, confidence multiplier, warnings) from subject/body wording."""
    subj = _strip_forward_prefix(subject)
    if platform == "upwork":
        if _UPWORK_ALERT_SUBJECT.search(subj):
            return "upwork_job_alert", 1.0, []
        if _UPWORK_NEGATIVE_SUBJECT.search(subj):
            return "not_a_job_alert", 0.0, []
        if _BODY_ALERT_SIGNAL.search(body_text[:3000]):
            return "upwork_job_alert", 0.9, []
        return "upwork_job_alert", 0.6, ["Unrecognised Upwork email wording; treated as a job alert only if job links are found."]
    if platform == "fiverr":
        if _FIVERR_BRIEF_SUBJECT.search(subj):
            return "fiverr_brief", 1.0, []
        if _FIVERR_MESSAGE_SUBJECT.search(subj):
            return "fiverr_buyer_message", 1.0, []
        if _FIVERR_NEGATIVE_SUBJECT.search(subj):
            return "not_a_job_alert", 0.0, []
        if re.search(r"\bbriefs?\b|buyer request", body_text[:3000], re.I):
            return "fiverr_brief", 0.9, []
        return "fiverr_brief", 0.6, ["Unrecognised Fiverr email wording; treated as a Brief only if Brief links are found."]
    spec = EMAIL_PLATFORMS.get(platform or "")
    if spec is not None:
        kind = f"{spec.key}_job_alert"
        if spec.alert_subject.search(subj):
            return kind, 1.0, []
        if spec.negative_subject.search(subj):
            return "not_a_job_alert", 0.0, []
        if spec.body_signal.search(body_text[:3000]):
            return kind, 0.9, []
        return kind, 0.6, [f"Unrecognised {spec.label} email wording; treated as a job alert only if job links are found."]
    return "not_a_job_alert", 0.0, []


_CHANNEL_LABELS = {
    **{f"{k}_job_alert": spec.channel_label for k, spec in EMAIL_PLATFORMS.items() if k != "fiverr"},
    "fiverr_brief": "Fiverr Brief (email)",
    "fiverr_buyer_message": "Fiverr buyer message (email)",
}

_JOB_TYPE_RES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("contract", re.compile(r"\b(?:contract(?:or)?|freelance|fixed[- ]term|project[- ]based)\b", re.I)),
    ("full_time", re.compile(r"\bfull[- ]time\b|\bpermanent\b", re.I)),
    ("part_time", re.compile(r"\bpart[- ]time\b", re.I)),
    ("internship", re.compile(r"\binternship\b", re.I)),
)


def extract_job_type(block: str, platform: str) -> str:
    """Job type for scoring: the platform's fixed type, else the first type named in the job's text."""
    spec = EMAIL_PLATFORMS.get(platform)
    if spec is not None and spec.default_job_type:
        return spec.default_job_type
    for job_type, pattern in _JOB_TYPE_RES:
        if pattern.search(block):
            return job_type
    return ""


def _job_dict(
    *,
    platform: str,
    kind: AlertKind,
    external_id: str,
    title: str,
    block: str,
    url: str,
    received: datetime | None,
    strategy: str,
    confidence: float,
    warnings: list[str],
) -> dict[str, Any]:
    lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
    budget = extract_budget(block)
    posted_at, posted_label = parse_posted(lines, received)
    job_warnings = list(warnings)
    if not budget["budget_label"]:
        confidence -= 0.15
        job_warnings.append("No budget found in the email.")
    if not title:
        job_warnings.append("No job title found.")
        confidence -= 0.3
    return {
        "platform": platform,
        "external_id": external_id,
        "title": title or "(untitled job)",
        "description": _description(lines, title),
        "budget_label": budget["budget_label"],
        "client_region": extract_region(lines),
        "url": url,
        "channel_label": _CHANNEL_LABELS.get(kind, "Email alert"),
        "origin": "live",
        "posted_at": posted_at,
        "posted_label": posted_label,
        "budget_type": budget["budget_type"],
        "budget_min": budget["budget_min"],
        "budget_max": budget["budget_max"],
        "budget_currency": budget["budget_currency"],
        "skills": extract_skills(lines),
        "job_type": extract_job_type(block, platform),
        "alert_kind": "buyer_message" if kind == "fiverr_buyer_message" else "job",
        "parse_strategy": strategy,
        "parse_confidence": round(max(0.05, min(1.0, confidence)), 2),
        "warnings": job_warnings,
    }


def parse_alert_email(
    *,
    subject: str = "",
    from_addr: str = "",
    text_body: str = "",
    html_body: str = "",
    received_at: datetime | str | None = None,
) -> ParsedAlert:
    """Parse one email. Returns ``kind="not_a_job_alert"`` with no jobs for anything else."""
    platform = detect_platform(from_addr, subject, text_body, html_body)
    if platform is None:
        return ParsedAlert(kind="not_a_job_alert")
    html_doc = flatten_html(html_body) if html_body else None
    body_for_signals = (html_doc.text if html_doc else "") + "\n" + (text_body or "")
    kind, multiplier, warnings = classify_email(platform, subject, body_for_signals)
    if kind == "not_a_job_alert":
        return ParsedAlert(platform=platform, kind=kind)
    received = _to_datetime(received_at)
    if received is not None and received.tzinfo is None:
        received = received.replace(tzinfo=timezone.utc)

    candidates: list[tuple[str, _Doc, list[_Group]]] = []
    if html_doc is not None:
        candidates.append(("html_links", html_doc, _segment_by_links(html_doc, platform)))
    if text_body:
        tdoc = text_doc(text_body)
        candidates.append(("text_links", tdoc, _segment_by_links(tdoc, platform)))
    best = max(candidates, key=lambda c: len(c[2]), default=None)

    jobs: list[dict[str, Any]] = []
    strategy = "none"
    if best is not None and best[2]:
        strategy, doc, groups = best
        for group in groups:
            if kind == "fiverr_buyer_message" and group.link.kind != "message":
                continue
            if kind == "fiverr_brief" and group.link.kind == "message":
                continue
            title = group.title
            block = doc.text[group.start : group.end]
            if kind == "fiverr_buyer_message":
                # The message text sits around a generic "View message" button: use the subject
                # as the title and the whole body (up to the footer) as the block.
                title = _clean_title(_strip_forward_prefix(subject))
                footer = _FOOTER_RE.search(doc.text)
                block = doc.text[: footer.start()] if footer else doc.text
            jobs.append(
                _job_dict(
                    platform=platform,
                    kind=kind,
                    external_id=stable_id(platform, group.link.key),
                    title=title,
                    block=block,
                    url=group.link.canonical_url,
                    received=received,
                    strategy=strategy,
                    confidence=0.95 * multiplier,
                    warnings=list(warnings) if multiplier < 1 else [],
                )
            )
    elif multiplier >= 0.9 and kind != "fiverr_buyer_message":
        # Clearly an alert, but no job links could be read: text-block fallback.
        doc = html_doc if html_doc is not None and html_doc.text.strip() else text_doc(text_body)
        blocks = _segment_by_budget_lines(doc)
        if blocks:
            strategy = "text_blocks"
            for title, block in blocks:
                budget_line = extract_budget(block)["budget_label"]
                jobs.append(
                    _job_dict(
                        platform=platform,
                        kind=kind,
                        external_id=stable_id(platform, f"text:{title.lower()}|{budget_line.lower()}"),
                        title=title,
                        block=block,
                        url="",
                        received=received,
                        strategy=strategy,
                        confidence=0.4,
                        warnings=["Job link could not be read (click tracking?). Open the email to find the job."],
                    )
                )

    result_warnings: list[str] = []
    if not jobs:
        if multiplier >= 0.9:
            result_warnings.append(
                "This looks like a job alert but no jobs were found. The email format may have changed; check the parser."
            )
            return ParsedAlert(platform=platform, kind=kind, strategy="none", warnings=result_warnings)
        return ParsedAlert(platform=platform, kind="not_a_job_alert", warnings=warnings)
    return ParsedAlert(platform=platform, kind=kind, jobs=jobs, strategy=strategy, warnings=result_warnings)


def parse_gmail_message(message: Any) -> ParsedAlert:
    """Convenience: accepts a ``GmailMessage``, raw RFC822 ``bytes``, or a dict with message keys."""
    if isinstance(message, (bytes, bytearray)):
        from core.integrations.gmail_client import parse_rfc822

        message = parse_rfc822(bytes(message))
    data = message.as_dict() if hasattr(message, "as_dict") else dict(message)
    return parse_alert_email(
        subject=str(data.get("subject", "")),
        from_addr=str(data.get("from", "") or data.get("from_", "")),
        text_body=str(data.get("text_body", "")),
        html_body=str(data.get("html_body", "")),
        received_at=data.get("date") or data.get("received_at") or None,
    )


def to_job_listing(job: dict[str, Any]) -> Any:
    """Build a :class:`JobListing` from a parsed job dict (extra keys are ignored)."""
    from pillars.jobs.interfaces import JobListing

    keys = ("platform", "external_id", "title", "description", "budget_label", "client_region", "url", "channel_label", "origin")
    return JobListing(**{k: job[k] for k in keys if k in job})


def jobs_from_emails(messages: list[Any]) -> list[dict[str, Any]]:
    """Parse many emails and drop duplicate jobs (same ``external_id``). Ready for ``email_alerts`` params."""
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for message in messages:
        for job in parse_gmail_message(message).jobs:
            if job["external_id"] in seen:
                continue
            seen.add(job["external_id"])
            out.append(job)
    return out


def ingest_alert_messages(
    db: Any,
    client_id: str,
    messages: list[Any],
    *,
    origin: str = "live",
    trigger: str = "gmail",
    prefer_real_ai: bool = True,
    auto_draft: bool = True,
) -> dict[str, Any]:
    """Parse alert emails, deduplicate via ``WorkflowEngine`` / ``FindRecord``, and route into ``jobs_flow``."""
    from pillars.jobs.jobs_flow.sources import ingest_alert_messages as _ingest

    return _ingest(
        db,
        client_id,
        messages,
        origin=origin,
        trigger=trigger,
        prefer_real_ai=prefer_real_ai,
        auto_draft=auto_draft,
    )
