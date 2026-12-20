"""Typed configuration. Immutable (including nested mappings); build once, pass explicitly."""

import math
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, Final, Literal, Self, TypeAlias

from pydantic import AfterValidator, Field, PlainSerializer, model_validator

from webgrade import __version__
from webgrade.models import (
    Category,
    FrozenMap,
    FrozenModel,
    Status,
)

DEFAULT_STATUS_POINTS: Final[Mapping[Status, float | None]] = FrozenMap(
    {
        Status.PASS: 1.0,
        Status.WARN: 0.5,
        Status.FAIL: 0.0,
        Status.SKIP: None,  # None = excluded from scoring
        Status.ERROR: None,
    }
)

Locale: TypeAlias = Literal["en", "ru"]

_StatusPoints: TypeAlias = Annotated[
    Mapping[Status, float | None],
    AfterValidator(FrozenMap),
    PlainSerializer(dict, return_type=dict[Status, float | None]),
]
_CategoryWeights: TypeAlias = Annotated[
    Mapping[Category, float],
    AfterValidator(FrozenMap),
    PlainSerializer(dict, return_type=dict[Category, float]),
]


class HttpConfig(FrozenModel):
    """Network limits. TLS certificate verification is always on and not configurable."""

    timeout_s: float = Field(default=10.0, gt=0, le=120)  # per request
    max_response_bytes: int = Field(default=5 * 1024 * 1024, gt=0)
    max_redirects: int = Field(default=5, ge=0, le=20)
    max_requests: int = Field(default=8, ge=1, le=50)  # hard budget per fetcher instance
    max_concurrency: int = Field(default=2, ge=1, le=10)
    min_request_interval_s: float = Field(default=0.25, ge=0)  # pause between request starts
    allow_private_hosts: bool = False  # localhost, private/reserved IPs (lexical check only)
    trust_env: bool = True  # honour HTTP(S)_PROXY / NO_PROXY
    user_agent: str = f"WebGrade/{__version__}"


class ScoringConfig(FrozenModel):
    # Points per status in [0, 1]; None excludes the result from the score entirely.
    status_points: _StatusPoints = Field(default_factory=lambda: FrozenMap(DEFAULT_STATUS_POINTS))
    # Missing categories weigh 1.0.
    category_weights: _CategoryWeights = Field(default_factory=FrozenMap)
    # Minimum score for grades A, B, C, D (anything lower is F). Must be descending.
    grade_thresholds: tuple[float, float, float, float] = (90.0, 80.0, 70.0, 60.0)

    @model_validator(mode="after")
    def _validate(self) -> Self:
        missing = set(Status) - set(self.status_points)
        if missing:
            raise ValueError(f"status_points is missing: {sorted(s.value for s in missing)}")
        for status, points in self.status_points.items():
            if points is not None and not 0.0 <= points <= 1.0:
                raise ValueError(f"status_points[{status.value}] must be within [0, 1] or None")
        if any(not (math.isfinite(w) and w > 0) for w in self.category_weights.values()):
            raise ValueError("category_weights must be finite and > 0")
        thresholds = list(self.grade_thresholds)
        if thresholds != sorted(thresholds, reverse=True) or not all(
            0 <= t <= 100 for t in thresholds
        ):
            raise ValueError("grade_thresholds must be descending values within [0, 100]")
        return self


class AnalysisConfig(FrozenModel):
    http: HttpConfig = Field(default_factory=HttpConfig)
    scoring: ScoringConfig = Field(default_factory=ScoringConfig)
    only_categories: frozenset[Category] = frozenset()  # empty = all categories
    # Overall wall-clock limit for one analysis (fetching, prefetching and rules). Network
    # timeouts and the request budget in ``http`` still apply. A running rule cannot be
    # interrupted; the deadline is checked between rules.
    deadline_s: float = Field(default=30.0, gt=0, le=600)
    # Output language for reports (text and JSON). CLI --lang overrides this.
    lang: Locale = "en"


# Known TOML keys for validation (top-level and nested)
_KNOWN_TOP_KEYS: Final = frozenset({"http", "scoring", "only_categories", "deadline_s", "lang"})
_KNOWN_HTTP_KEYS: Final = frozenset(
    {
        "timeout_s",
        "max_response_bytes",
        "max_redirects",
        "max_requests",
        "max_concurrency",
        "min_request_interval_s",
        "allow_private_hosts",
        "trust_env",
        "user_agent",
    }
)
_KNOWN_SCORING_KEYS: Final = frozenset({"status_points", "category_weights", "grade_thresholds"})


def _check_unknown_keys(data: dict[str, object], known_keys: frozenset[str], section: str) -> None:
    """Raise ValueError if data contains keys not in known_keys."""
    unknown = set(data.keys()) - known_keys
    if unknown:
        raise ValueError(
            f"Unknown key(s) in [{section}]: {', '.join(sorted(unknown))}. "
            f"Allowed: {', '.join(sorted(known_keys))}"
        )


def load_config_file(path: Path) -> AnalysisConfig:
    """Load an ``AnalysisConfig`` from a TOML file.

    The file maps to the nested structure of ``AnalysisConfig``:
    ``http``, ``scoring``, ``only_categories``, ``deadline_s``, ``lang``.
    Unknown keys at any level raise a clear error.
    ``only_categories`` is a list of category values.
    """
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    _check_unknown_keys(data, _KNOWN_TOP_KEYS, "root")

    http_data = data.get("http", {})
    if http_data:
        _check_unknown_keys(http_data, _KNOWN_HTTP_KEYS, "http")
    scoring_data = data.get("scoring", {})
    if scoring_data:
        _check_unknown_keys(scoring_data, _KNOWN_SCORING_KEYS, "scoring")

    only_categories = data.get("only_categories", [])
    deadline_s = data.get("deadline_s")
    lang = data.get("lang")

    http_cfg = HttpConfig(**http_data) if http_data else HttpConfig()
    scoring_cfg = ScoringConfig(**scoring_data) if scoring_data else ScoringConfig()
    categories = frozenset(Category(c) for c in only_categories) if only_categories else frozenset()

    return AnalysisConfig(
        http=http_cfg,
        scoring=scoring_cfg,
        only_categories=categories,
        deadline_s=deadline_s if deadline_s is not None else 30.0,
        lang=lang if lang is not None else "en",
    )
