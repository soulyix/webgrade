"""Check heading order (h1-h6) for proper hierarchy."""

from typing import ClassVar

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule, evidence_sample


class HeadingOrderRule(Rule):
    """Headings follow a logical hierarchy without skipping levels (e.g., h1 → h3 is a skip)."""

    id = "accessibility.heading-order"
    title = "Headings follow logical order"
    category = Category.ACCESSIBILITY
    weight = 2.0

    _HEADING_TAGS: ClassVar[tuple[str, ...]] = ("h1", "h2", "h3", "h4", "h5", "h6")

    def _get_heading_level(self, tag: str) -> int:
        """Extract numeric level from h1-h6."""
        return int(tag[1])

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        headings = ctx.soup.find_all(self._HEADING_TAGS)
        if not headings:
            return Finding.skip(
                Message.of(
                    "accessibility.heading-order.no-headings",
                    "The page has no headings.",
                ),
                metrics=(Metric(name="headings_found", value=0),),
            )

        levels = [self._get_heading_level(h.name) for h in headings]
        total_headings = len(levels)

        # Track skipped levels
        skips: list[dict[str, int | str]] = []
        prev_level = 0  # 0 means no previous heading yet

        for i, level in enumerate(levels):
            if prev_level == 0:
                # First heading should ideally be h1, but we only warn if it's not
                if level != 1:
                    skips.append(
                        {
                            "index": i,
                            "expected": 1,
                            "actual": level,
                            "text": headings[i].get_text(strip=True)[:80],
                            "tag": headings[i].name,
                        }
                    )
            elif level > prev_level + 1:
                # Skipped one or more levels (e.g., h2 -> h4)
                skips.append(
                    {
                        "index": i,
                        "expected": prev_level + 1,
                        "actual": level,
                        "text": headings[i].get_text(strip=True)[:80],
                        "tag": headings[i].name,
                    }
                )
            prev_level = level

        metrics = (
            Metric(name="headings_found", value=total_headings),
            Metric(name="level_skips", value=len(skips)),
        )

        if skips:
            advice = Message.of(
                "accessibility.heading-order.advice",
                "Use headings in sequential order (h1 → h2 → h3...) without skipping levels.",
            )
            evidence_items = [
                f"<{s['tag']}> {s['text']} (expected h{s['expected']}, got h{s['actual']})"
                for s in skips
            ]
            evidence = evidence_sample(evidence_items)

            # If first heading is not h1, that's a warning; other skips are also warnings
            has_first_not_h1 = any(s["index"] == 0 for s in skips)
            only_first_issue = len(skips) == 1 and has_first_not_h1

            if only_first_issue:
                return Finding.warn(
                    Message.of(
                        "accessibility.heading-order.first-not-h1",
                        "First heading is <h{actual}>, expected <h1>.",
                        actual=skips[0]["actual"],
                    ),
                    recommendation=advice,
                    metrics=metrics,
                    evidence=evidence,
                )
            return Finding.warn(
                Message.of(
                    "accessibility.heading-order.skipped-levels",
                    "{count} heading level skip(s) detected.",
                    count=len(skips),
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=evidence,
            )

        return Finding.passed(
            Message.of(
                "accessibility.heading-order.ok",
                "All {total} heading(s) follow a logical hierarchy.",
                total=total_headings,
            ),
            metrics=metrics,
        )
