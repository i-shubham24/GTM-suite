"""Budgets are shown in the client's own currency and judged on an approximate USD value."""

from pillars.jobs.email_alerts import extract_budget
from pillars.jobs.jobs_flow.money import fmt_money, fmt_with_usd, job_currency, to_usd
from pillars.jobs.jobs_flow.scoring import budget_band, job_signals, prefilter
from pillars.jobs.jobs_flow.sources import _budget_text


def test_rupee_hourly_rate_is_not_read_as_dollars():
    sig = job_signals({"budget_type": "hourly", "budget_max": 750, "currency": "INR"}, ["US"])
    assert sig.adjust == -1
    assert sig.red_flags == ["Hourly rate up to ₹750 (about $9) is very low."]
    assert not any("Healthy" in r for r in sig.reasons)


def test_dollar_rate_still_shows_dollars():
    sig = job_signals({"budget_type": "hourly", "budget_max": 40, "currency": "USD"}, ["US"])
    assert "Healthy hourly rate (up to $40)." in sig.reasons


def test_email_alert_currency_field_is_used():
    assert job_currency({"budget_currency": "INR"}) == "INR"
    assert job_currency({}) == "USD"
    sig = job_signals({"budget_type": "fixed", "budget_max": 5000, "budget_currency": "INR"}, ["US"])
    assert sig.red_flags == ["Small budget (₹5,000 (about $58))."]


def test_budget_band_uses_usd_value():
    assert budget_band(500000, 1000000, "fixed", "INR") == "5k_plus"
    assert budget_band(None, 20000, "fixed", "INR") == "under_250"
    assert budget_band(None, 750, "hourly", "INR") == "hourly_under_30"
    assert budget_band(None, 750, "hourly", "USD") == "hourly_30_plus"
    assert budget_band(None, 300, "fixed", "XYZ") == "unknown"


def test_tiny_rupee_budget_is_a_trap_but_same_number_in_dollars_is_not():
    assert prefilter("Build site", budget_max=2000, budget_type="fixed", currency="INR").is_trap
    assert not prefilter("Build site", budget_max=2000, budget_type="fixed", currency="USD").is_trap


def test_labels_keep_the_posted_currency():
    assert _budget_text({"budget_min": 500000, "budget_max": 1000000, "budget_type": "fixed", "currency": "INR"}) == "Fixed: ₹5,00,000-₹10,00,000"
    assert _budget_text({"budget_max": 40, "budget_type": "hourly", "currency": "USD"}) == "Hourly: $40"
    assert extract_budget("Hourly: ₹750 - ₹1,000")["budget_label"] == "Hourly: ₹750-₹1,000"
    assert fmt_money(1200, "SGD") == "S$1,200"
    assert fmt_with_usd(300, "XYZ") == "300 XYZ (not converted)"
    assert to_usd(None, "INR") is None
