"""Noopener rule: links with target=_blank should have rel=noopener."""

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule, evidence_sample


class NoopenerRule(Rule):
    """Links with target=_blank have rel=noopener to prevent reverse tabnabbing.

    Modern browsers (since ~2021) implicitly set noopener behavior for target=_blank
    links even without explicit rel=noopener. However, explicit declaration is still
    recommended for clarity and compatibility with older browsers.
    """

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

            # Check for noopener or noreferrer (which implies noopener in modern browsers)
            has_noopener = "noopener" in rel_tokens
            has_noreferrer = "noreferrer" in rel_tokens

            if not (has_noopener or has_noreferrer):
                href = a.get("href", "")
                issues.append(f'<a href="{href}" target="_blank">')

        metrics = (Metric(name="missing_noopener_count", value=len(issues)),)

        if issues:
            return Finding.warn(
                Message.of(
                    "best-practices.noopener.missing",
                    "{count} link(s) with target=_blank missing rel=noopener or rel=noreferrer.",
                    count=len(issues),
                ),
                recommendation=Message.of(
                    "best-practices.noopener.advice",
                    'Add rel="noopener" (or rel="noreferrer" which implies noopener) to all '
                    'target="_blank" links. Modern browsers implicitly set noopener behavior, '
                    "but explicit declaration ensures compatibility and clarity.",
                ),
                metrics=metrics,
                evidence=evidence_sample(issues),
            )

        return Finding.passed(
            Message.of(
                "best-practices.noopener.ok",
                "All target=_blank links have rel=noopener or rel=noreferrer.",
            ),
            metrics=metrics,
        )
