from typing import ClassVar

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule, evidence_sample


class ImgAltRule(Rule):
    """Every informative <img> needs an alt attribute (alt="" marks decorative images)."""

    id = "accessibility.img-alt"
    title = "Images have alternative text"
    category = Category.ACCESSIBILITY
    weight = 2.0

    _WARN_BELOW_RATIO: ClassVar[float] = 0.2

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        total = 0
        missing: list[str] = []
        for img in ctx.soup.find_all("img"):
            role = str(img.get("role", "")).lower()
            if (
                role in {"presentation", "none"}
                or str(img.get("aria-hidden", "")).lower() == "true"
            ):
                continue
            total += 1
            if img.get("alt") is None:
                missing.append(str(img.get("src") or "<img without src>"))
        if total == 0:
            return Finding.skip(
                Message.of("accessibility.img-alt.no-images", "The page has no informative images.")
            )

        metrics = (
            Metric(name="images_checked", value=total),
            Metric(name="images_missing_alt", value=len(missing)),
        )
        if not missing:
            return Finding.passed(
                Message.of(
                    "accessibility.img-alt.ok",
                    "All {total} image(s) have an alt attribute.",
                    total=total,
                ),
                metrics=metrics,
            )
        advice = Message.of(
            "accessibility.img-alt.advice",
            'Add a short alt text, or alt="" for purely decorative images.',
        )
        evidence = evidence_sample(missing)
        if len(missing) / total < self._WARN_BELOW_RATIO:
            return Finding.warn(
                Message.of(
                    "accessibility.img-alt.some-missing",
                    "{missing} of {total} image(s) have no alt attribute.",
                    missing=len(missing),
                    total=total,
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=evidence,
            )
        return Finding.fail(
            Message.of(
                "accessibility.img-alt.many-missing",
                "{missing} of {total} image(s) have no alt attribute.",
                missing=len(missing),
                total=total,
            ),
            recommendation=advice,
            metrics=metrics,
            evidence=evidence,
        )
