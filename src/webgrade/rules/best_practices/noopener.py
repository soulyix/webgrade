"""Noopener rule: links with target=_blank should have rel=noopener."""

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule, evidence_sample


class NoopenerRule(Rule):
    """Links with target=_blank have rel=noopener to prevent reverse tabnabbing."""

    id = "best-practices.noopener"
    title = "Links with target=_blank use rel=noopener"
    category = Category.BEST_PRACTICES
    weight = 1.5

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        issues: list[str] = []

        for a in ctx.soup.find_all("a", target="_blank"):
            rel = a.get("rel")
            rel_tokens = set()
            if rel:
                if isinstance(rel, list):
                    rel_tokens = {r.lower() for r in rel}
                else:
                    rel_tokens = {r.lower() for r in rel.split()}

            if "noopener" not in rel_tokens:
                href = a.get("href", "")
                issues.append(f'<a href="{href}" target="_blank">')

        metrics = (Metric(name="missing_noopener_count", value=len(issues)),)

        if issues:
            return Finding.warn(
                Message.of(
                    "best-practices.noopener.missing",
                    "{count} link(s) with target=_blank are missing rel=noopener.",
                    count=len(issues),
                ),
                recommendation=Message.of(
                    "best-practices.noopener.advice",
                    'Add rel="noopener" (and optionally noreferrer) to all target="_blank" links.',
                ),
                metrics=metrics,
                evidence=evidence_sample(issues),
            )

        return Finding.passed(
            Message.of(
                "best-practices.noopener.ok",
                "All target=_blank links have rel=noopener.",
            ),
            metrics=metrics,
        )
