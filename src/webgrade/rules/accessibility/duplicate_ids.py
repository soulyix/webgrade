"""Check for duplicate id attributes."""

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule, evidence_sample


class DuplicateIdsRule(Rule):
    """No duplicate id values on the page (breaks label associations,
    ARIA references, fragment navigation)."""

    id = "accessibility.duplicate-ids"
    title = "No duplicate IDs"
    category = Category.ACCESSIBILITY
    weight = 2.5

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        id_counts: dict[str, int] = {}
        id_elements: dict[str, list[str]] = {}

        for element in ctx.soup.find_all(id=True):
            element_id = str(element.get("id", "")).strip()
            if not element_id:
                continue
            id_counts[element_id] = id_counts.get(element_id, 0) + 1
            if element_id not in id_elements:
                id_elements[element_id] = []
            # Build a short representation
            tag = element.name
            classes = element.get("class")
            class_str = f".{'.'.join(classes)}" if classes else ""
            id_elements[element_id].append(f'<{tag}{class_str} id="{element_id}">')

        duplicates = {k: v for k, v in id_counts.items() if v > 1}
        metrics = (
            Metric(name="total_ids", value=len(id_counts)),
            Metric(name="duplicate_id_count", value=len(duplicates)),
            Metric(name="total_duplicate_occurrences", value=sum(duplicates.values())),
        )

        if not duplicates:
            return Finding.passed(
                Message.of(
                    "accessibility.duplicate-ids.ok",
                    "All {count} id attribute(s) are unique.",
                    count=len(id_counts),
                ),
                metrics=metrics,
            )

        evidence_items = []
        for dup_id, count in sorted(duplicates.items(), key=lambda x: (-x[1], x[0])):
            elements = id_elements[dup_id]
            evidence_items.append(f'id="{dup_id}" used {count} times: {"; ".join(elements[:3])}')

        return Finding.fail(
            Message.of(
                "accessibility.duplicate-ids.found",
                "{count} id value(s) are duplicated ({total} occurrences).",
                count=len(duplicates),
                total=sum(duplicates.values()),
            ),
            recommendation=Message.of(
                "accessibility.duplicate-ids.advice",
                "Ensure every id attribute value is unique on the page.",
            ),
            metrics=metrics,
            evidence=evidence_sample(evidence_items),
        )
