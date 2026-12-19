"""Contract tests: immutability, finite numbers, message codes."""

import copy
import pickle

import pytest
from pydantic import ValidationError

from helpers import make_result
from webgrade.config import AnalysisConfig, HttpConfig, ScoringConfig
from webgrade.models import (
    Category,
    CategoryScore,
    Finding,
    FrozenMap,
    Message,
    Metric,
    RuleResult,
    Status,
)

NAN, INF = float("nan"), float("inf")


# ---- messages -------------------------------------------------------------------------------
def test_message_of_renders_text_and_keeps_params() -> None:
    msg = Message.of(
        "seo.title.length", "Title has {length} chars ({ratio:.1f}).", length=7, ratio=0.5
    )
    assert msg.code == "seo.title.length"
    assert msg.text == "Title has 7 chars (0.5)."
    assert dict(msg.params) == {"length": 7, "ratio": 0.5}


def test_message_without_params() -> None:
    msg = Message.of("seo.title.ok", "Fine.")
    assert msg.text == "Fine."
    assert len(msg.params) == 0


@pytest.mark.parametrize(
    ("template", "params"),
    [
        ("Hello {name}", {}),  # missing param
        ("Hello", {"name": "x"}),  # stale param
        ("Hello {}", {}),  # positional placeholder
        ("Hello {a.b}", {"a": "x"}),  # attribute access
        ("Hello {a[0]}", {"a": "x"}),  # indexing
    ],
)
def test_message_template_must_match_params(template: str, params: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="placeholder"):
        Message.of("seo.title.x", template, **params)


@pytest.mark.parametrize(
    "code", ["", "title", "Seo.Title", "seo..title", "seo.title.", "seo title.x", "-seo.x"]
)
def test_message_code_format(code: str) -> None:
    with pytest.raises(ValidationError):
        Message(code=code, text="x")


def test_finding_requires_message_objects() -> None:
    with pytest.raises(ValidationError):
        Finding.passed("plain string")  # type: ignore[arg-type]


def test_message_json_shape() -> None:
    data = Message.of("seo.title.length", "n={n}", n=3).model_dump(mode="json")
    assert data == {"code": "seo.title.length", "text": "n=3", "params": {"n": 3}}


# ---- immutability ---------------------------------------------------------------------------
def test_frozen_map_is_immutable_hashable_and_copyable() -> None:
    fm = FrozenMap({"a": 1})
    with pytest.raises(TypeError):
        fm["a"] = 2  # type: ignore[index]
    assert not hasattr(fm, "update")
    assert hash(fm) == hash(FrozenMap({"a": 1}))
    assert fm == {"a": 1}
    assert copy.deepcopy(fm) == fm
    assert pickle.loads(pickle.dumps(fm)) == fm


def test_source_dict_mutation_does_not_leak_into_models() -> None:
    weights = {Category.SEO: 2.0}
    config = ScoringConfig(category_weights=weights)
    weights[Category.SEO] = 99.0
    assert config.category_weights[Category.SEO] == 2.0


def test_config_is_deeply_immutable() -> None:
    config = AnalysisConfig()
    with pytest.raises(ValidationError):
        config.deadline_s = 1.0  # type: ignore[misc]
    with pytest.raises(ValidationError):
        config.http.timeout_s = 1.0  # type: ignore[misc]
    with pytest.raises(ValidationError):
        config.scoring = ScoringConfig()  # type: ignore[misc]
    with pytest.raises(TypeError):
        config.scoring.status_points[Status.PASS] = 0.0  # type: ignore[index]
    with pytest.raises(TypeError):
        config.scoring.category_weights[Category.SEO] = 5.0  # type: ignore[index]
    assert isinstance(config.only_categories, frozenset)
    assert isinstance(config.scoring.grade_thresholds, tuple)


def test_default_status_points_cannot_be_corrupted_through_a_config() -> None:
    first = ScoringConfig()
    with pytest.raises(TypeError):
        first.status_points[Status.FAIL] = 1.0  # type: ignore[index]
    assert ScoringConfig().status_points[Status.FAIL] == 0.0


def test_config_round_trips_and_copies() -> None:
    config = AnalysisConfig(
        scoring=ScoringConfig(category_weights={Category.SEO: 3.0}),
        only_categories=frozenset({Category.SEO}),
    )
    dumped = config.model_dump(mode="json")
    assert dumped["scoring"]["category_weights"] == {"seo": 3.0}
    assert AnalysisConfig.model_validate(dumped) == config
    assert copy.deepcopy(config) == config
    assert config.model_copy(deep=True) == config
    assert hash(config.scoring.status_points) == hash(ScoringConfig().status_points)


def test_report_models_are_immutable() -> None:
    result = make_result("seo.a", Category.SEO, Status.PASS)
    with pytest.raises(ValidationError):
        result.status = Status.FAIL  # type: ignore[misc]
    score = CategoryScore(category=Category.SEO, score=1.0, grade="F", counts={Status.PASS: 1})
    with pytest.raises(TypeError):
        score.counts[Status.PASS] = 5  # type: ignore[index]
    msg = Message.of("seo.title.length", "n={n}", n=1)
    with pytest.raises(TypeError):
        msg.params["n"] = 2  # type: ignore[index]


def test_unknown_config_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        HttpConfig(unknown=1)  # type: ignore[call-arg]


# ---- NaN / Infinity -------------------------------------------------------------------------
@pytest.mark.parametrize("value", [NAN, INF, -INF])
def test_non_finite_numbers_are_rejected_everywhere(value: float) -> None:
    with pytest.raises(ValidationError):
        Metric(name="m", value=value)
    with pytest.raises(ValidationError):
        Message.of("seo.title.x", "{v}", v=value)
    with pytest.raises(ValidationError):
        RuleResult(
            rule_id="seo.a", title="t", category=Category.SEO, weight=value, status=Status.PASS,
            message=Message.of("seo.a.m", "m"), duration_ms=0.0,
        )  # fmt: skip
    with pytest.raises(ValidationError):
        RuleResult(
            rule_id="seo.a", title="t", category=Category.SEO, weight=1.0, status=Status.PASS,
            message=Message.of("seo.a.m", "m"), duration_ms=value,
        )  # fmt: skip
    with pytest.raises(ValidationError):
        HttpConfig(timeout_s=value)
    with pytest.raises(ValidationError):
        HttpConfig(min_request_interval_s=value)
    with pytest.raises(ValidationError):
        AnalysisConfig(deadline_s=value)


def test_weights_must_be_positive_and_finite() -> None:
    for weight in (0.0, -1.0, NAN, INF):
        with pytest.raises(ValidationError):
            make_result("seo.a", Category.SEO, Status.PASS, weight)


def test_http_config_has_no_tls_switch() -> None:
    assert "verify_tls" not in HttpConfig.model_fields
    with pytest.raises(ValidationError):
        HttpConfig(verify_tls=False)  # type: ignore[call-arg]
