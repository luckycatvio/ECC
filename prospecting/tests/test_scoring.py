"""Quality filter, scoring and spend-guard tests."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

import pytest  # noqa: E402

from prospecting import cities, scoring  # noqa: E402
from prospecting.outscraper_client import (  # noqa: E402
    OutscraperClient, SpendGuardError, estimate_cost,
)


def firm(**kw):
    base = {"name": "A", "state": "OH", "rating": 4.8, "reviews": 40,
            "grade": "NONE"}
    base.update(kw)
    return base


def test_quality_filter_boundaries():
    assert scoring.passes_quality(firm(rating=4.3, reviews=15))
    assert not scoring.passes_quality(firm(rating=4.2, reviews=15))
    assert not scoring.passes_quality(firm(rating=4.3, reviews=14))


def test_missing_rating_is_rejected_not_crashed():
    assert not scoring.passes_quality(firm(rating=None, reviews=None))
    assert not scoring.passes_quality({"rating": "n/a", "reviews": "x"})


def test_score_formula():
    # min(40,100) * (4.8/5) * 1.0
    assert scoring.score_row(firm()) == pytest.approx(38.40)
    # DYING carries the 0.8 weight
    assert scoring.score_row(firm(grade="DYING")) == pytest.approx(30.72)


def test_review_count_is_capped_at_100():
    assert scoring.score_row(firm(reviews=500, rating=5.0)) == pytest.approx(100.0)


def test_ok_grade_is_discarded():
    rows = [firm(grade="OK"), firm(grade="NONE")]
    assert len(scoring.qualify(rows)) == 1


def test_qualify_sorts_by_score_desc():
    rows = [firm(name="low", reviews=20), firm(name="high", reviews=90)]
    out = scoring.qualify(rows)
    assert [r["name"] for r in out] == ["high", "low"]
    assert out[0]["score"] > out[1]["score"]


def test_none_outranks_dying_at_equal_stats():
    rows = [firm(name="dying", grade="DYING"), firm(name="none", grade="NONE")]
    assert [r["name"] for r in scoring.qualify(rows)] == ["none", "dying"]


def test_summary_counts_by_state_and_grade():
    rows = scoring.qualify([firm(state="OH"), firm(state="TX", grade="DYING")])
    out = scoring.summarize(rows)
    assert "Qualified firms: 2" in out
    assert "OH" in out and "TX" in out
    assert "NONE" in out and "DYING" in out


def test_csv_has_exact_requested_columns(tmp_path):
    import csv
    path = tmp_path / "out.csv"
    scoring.write_csv(scoring.qualify([firm()]), path)
    with open(path, encoding="utf-8") as fh:
        header = next(csv.reader(fh))
    assert header == ["score", "name", "city", "state", "phone", "email",
                      "rating", "reviews", "website", "grade", "problems"]


# --- spend guard -----------------------------------------------------------

def test_estimate_cost_applies_free_tier():
    assert estimate_cost(500) == 0.0
    assert estimate_cost(1500) == 3.00
    assert estimate_cost(4500) == 12.00


def test_pull_refuses_to_exceed_cap():
    client = OutscraperClient("fake-key", max_spend=5.0)
    plan = cities.build_query_plan()[:600]
    with pytest.raises(SpendGuardError):
        client.pull(plan, per_query_limit=10)


def test_client_requires_a_key():
    with pytest.raises(ValueError):
        OutscraperClient("")


# --- geography -------------------------------------------------------------

def test_metro_downtowns_are_excluded():
    assert cities.is_excluded_city("Dallas")
    assert cities.is_excluded_city("  philadelphia ")
    assert not cities.is_excluded_city("Plano")
    assert not cities.is_excluded_city("")


def test_query_plan_covers_all_states_and_terms():
    plan = cities.build_query_plan()
    assert {r["state"] for r in plan} == set(cities.STATES)
    assert {r["term"] for r in plan} == set(cities.QUERIES)
    assert len(plan) == 150 * 4


def test_plan_is_city_major_so_truncation_stays_balanced():
    """Trimming the plan must not leave one state over-represented."""
    head = cities.build_query_plan()[:40]
    assert len({r["state"] for r in head}) == 10


def test_no_target_city_is_an_excluded_downtown():
    for state, city_list in cities.TARGET_CITIES.items():
        for city in city_list:
            assert not cities.is_excluded_city(city), (state, city)
