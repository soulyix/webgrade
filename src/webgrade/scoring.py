"""Deterministic weighted scoring. Pure: same results + same config => same score card."""

from collections.abc import Sequence
from math import fsum
from typing import Final

from webgrade.config import ScoringConfig
from webgrade.models import (
    Category,
    CategoryScore,
    Grade,
    RuleResult,
    ScoreCard,
    Status,
)

_GRADES: Final[tuple[Grade, ...]] = ("A", "B", "C", "D")


class ScoringEngine:
    """Category score = sum(weight * points) / sum(weight) * 100 over *scored* results.

    A result is scored unless its status maps to ``None`` points (SKIP and ERROR by default).
    Overall = category-weighted mean of the unrounded category scores. Output is rounded to
    one decimal; grades are derived from the rounded score.
    """

    def __init__(self, config: ScoringConfig | None = None) -> None:
        self._config = config or ScoringConfig()

    def score(self, results: Sequence[RuleResult]) -> ScoreCard:
        grouped: dict[Category, list[RuleResult]] = {}
        for result in results:
            grouped.setdefault(result.category, []).append(result)

        categories: list[CategoryScore] = []
        weighted: list[tuple[float, float]] = []  # (category weight, raw score)
        for category in Category:  # declaration order => stable output
            if category not in grouped:
                continue
            raw, counts = self._score_category(grouped[category])
            rounded = None if raw is None else round(raw, 1)
            categories.append(
                CategoryScore(
                    category=category, score=rounded, grade=self.grade(rounded), counts=counts
                )
            )
            if raw is not None:
                weighted.append((self._config.category_weights.get(category, 1.0), raw))

        overall = (
            fsum(w * s for w, s in weighted) / fsum(w for w, _ in weighted) if weighted else None
        )
        overall = None if overall is None else round(overall, 1)
        return ScoreCard(overall=overall, grade=self.grade(overall), categories=tuple(categories))

    def grade(self, score: float | None) -> Grade | None:
        if score is None:
            return None
        for grade, threshold in zip(_GRADES, self._config.grade_thresholds, strict=True):
            if score >= threshold:
                return grade
        return "F"

    def _score_category(
        self, results: Sequence[RuleResult]
    ) -> tuple[float | None, dict[Status, int]]:
        counts = dict.fromkeys(Status, 0)
        earned: list[float] = []
        possible: list[float] = []
        for result in sorted(results, key=lambda r: r.rule_id):
            counts[result.status] += 1
            points = self._config.status_points[result.status]
            if points is None:
                continue
            earned.append(result.weight * points)
            possible.append(result.weight)
        if not possible:
            return None, counts
        return min(100.0, max(0.0, fsum(earned) / fsum(possible) * 100)), counts
