import pytest
from pydantic import ValidationError

from helpers import make_result
from webgrade.config import ScoringConfig
from webgrade.models import Category, Status
from webgrade.scoring import ScoringEngine

SEO, A11Y = Category.SEO, Category.ACCESSIBILITY


def test_weighted_category_score() -> None:
    results = [
        make_result("seo.a", SEO, Status.PASS, 2.0),
        make_result("seo.b", SEO, Status.FAIL, 1.0),
        make_result("seo.c", SEO, Status.WARN, 1.0),
    ]
    card = ScoringEngine().score(results)
    assert card.categories[0].score == 62.5  # (2*1 + 0 + 0.5) / 4
    assert card.overall == 62.5
    assert card.grade == "D"


def test_skip_and_error_are_excluded_but_counted() -> None:
    results = [
        make_result("seo.a", SEO, Status.PASS),
        make_result("seo.b", SEO, Status.SKIP),
        make_result("seo.c", SEO, Status.ERROR),
    ]
    category = ScoringEngine().score(results).categories[0]
    assert category.score == 100.0
    assert category.counts[Status.SKIP] == 1
    assert category.counts[Status.ERROR] == 1
    assert sum(category.counts.values()) == 3


def test_nothing_scored_gives_none() -> None:
    card = ScoringEngine().score([make_result("seo.a", SEO, Status.SKIP)])
    assert card.categories[0].score is None
    assert card.categories[0].grade is None
    assert card.overall is None
    assert card.grade is None
    assert ScoringEngine().score([]).overall is None


def test_category_weights_affect_overall_only() -> None:
    results = [
        make_result("seo.a", SEO, Status.PASS),
        make_result("accessibility.a", A11Y, Status.FAIL),
    ]
    equal = ScoringEngine().score(results)
    assert equal.overall == 50.0
    weighted = ScoringEngine(ScoringConfig(category_weights={SEO: 3.0})).score(results)
    assert weighted.overall == 75.0
    assert [c.score for c in weighted.categories] == [100.0, 0.0]


def test_error_can_be_configured_as_failure() -> None:
    points = {**ScoringConfig().status_points, Status.ERROR: 0.0}
    card = ScoringEngine(ScoringConfig(status_points=points)).score(
        [make_result("seo.a", SEO, Status.PASS), make_result("seo.b", SEO, Status.ERROR)]
    )
    assert card.overall == 50.0


def test_is_deterministic_and_order_independent() -> None:
    results = [make_result(f"seo.r{i}", SEO, Status.WARN, 0.1 * (i + 1)) for i in range(20)]
    first = ScoringEngine().score(results)
    assert ScoringEngine().score(list(reversed(results))) == first
    assert ScoringEngine().score(results) == first


@pytest.mark.parametrize(
    ("score", "grade"),
    [(100, "A"), (90, "A"), (89.9, "B"), (80, "B"), (70, "C"), (60, "D"), (59.9, "F"), (0, "F")],
)
def test_grades(score: float, grade: str) -> None:
    assert ScoringEngine().grade(score) == grade


@pytest.mark.parametrize(
    "kwargs",
    [
        {"status_points": {Status.PASS: 1.0}},
        {"status_points": {**ScoringConfig().status_points, Status.PASS: 1.5}},
        {"category_weights": {SEO: 0}},
        {"grade_thresholds": (60.0, 70.0, 80.0, 90.0)},
        {"grade_thresholds": (90.0, 80.0, 70.0, float("nan"))},
        {"category_weights": {SEO: float("nan")}},
        {"category_weights": {SEO: float("inf")}},
        {"status_points": {**ScoringConfig().status_points, Status.PASS: float("nan")}},
        {"status_points": {**ScoringConfig().status_points, Status.WARN: float("inf")}},
    ],
)
def test_invalid_scoring_config(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ScoringConfig(**kwargs)
