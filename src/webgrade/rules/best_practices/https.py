from typing import Final

from bs4.element import Tag

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule, evidence_sample

# (tag, attribute) pairs that load subresources and are blocked or downgraded as mixed content.
_SUBRESOURCES: Final = (
    ("script", "src"),
    ("img", "src"),
    ("iframe", "src"),
    ("audio", "src"),
    ("video", "src"),
    ("source", "src"),
    ("embed", "src"),
    ("object", "data"),
)
_LINK_RELS: Final = frozenset({"stylesheet", "icon", "preload", "modulepreload"})


class HttpsRule(Rule):
    """The page must be served over HTTPS without loading insecure subresources."""

    id = "best-practices.https"
    title = "Page is served over HTTPS without mixed content"
    category = Category.BEST_PRACTICES
    weight = 3.0

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        if not ctx.is_https:
            return Finding.fail(
                Message.of(
                    "best-practices.https.plain-http", "The page is served over plain HTTP."
                ),
                recommendation=Message.of(
                    "best-practices.https.advice-https",
                    "Serve the site over HTTPS and redirect all HTTP traffic to it.",
                ),
            )
        insecure = _insecure_subresources(ctx)
        metrics = (Metric(name="insecure_subresources", value=len(insecure)),)
        if insecure:
            return Finding.warn(
                Message.of(
                    "best-practices.https.mixed-content",
                    "{count} subresource(s) are referenced over plain HTTP (mixed content).",
                    count=len(insecure),
                ),
                recommendation=Message.of(
                    "best-practices.https.advice-mixed",
                    "Change these URLs to https:// or protocol-relative paths.",
                ),
                metrics=metrics,
                evidence=evidence_sample(insecure),
            )
        return Finding.passed(
            Message.of("best-practices.https.ok", "HTTPS is used and no mixed content was found."),
            metrics=metrics,
        )


def _insecure_subresources(ctx: AnalysisContext) -> list[str]:
    found: list[str] = []
    for tag_name, attr in _SUBRESOURCES:
        for element in ctx.soup.find_all(tag_name):
            if isinstance(element, Tag) and _is_http(element.get(attr)):
                found.append(f"<{tag_name} {attr}={element.get(attr)}>")
    for link in ctx.soup.find_all("link"):
        rel: object = link.get("rel") or []
        tokens = {str(t).lower() for t in (rel if isinstance(rel, list) else str(rel).split())}
        if tokens & _LINK_RELS and _is_http(link.get("href")):
            found.append(f"<link href={link.get('href')}>")
    return found


def _is_http(value: object) -> bool:
    return isinstance(value, str) and value.strip().lower().startswith("http://")
