"""Content-Security-Policy header rule."""

import re
from typing import ClassVar, Final

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule

# Regex to extract directives from CSP header (directive names can contain hyphens)
_CSP_DIRECTIVE: Final = re.compile(r"([\w-]+)(?:\s+([^;]+))?")


class CspRule(Rule):
    """Pages should send a Content-Security-Policy header with a restrictive policy."""

    id = "security.csp"
    title = "Content-Security-Policy header is set"
    category = Category.SECURITY
    weight = 2.0

    _RECOMMENDED_DIRECTIVES: ClassVar[frozenset[str]] = frozenset(
        {
            "default-src",
            "script-src",
            "style-src",
            "img-src",
            "font-src",
            "connect-src",
            "frame-src",
            "object-src",
            "base-uri",
            "form-action",
            "frame-ancestors",
        }
    )
    # Match unsafe-inline/unsafe-eval with or without quotes, as whole tokens
    _UNSAFE_INLINE: ClassVar[re.Pattern[str]] = re.compile(
        r"(?:^|\s)['\"]?unsafe-inline['\"]?(?:\s|$)", re.IGNORECASE
    )
    _UNSAFE_EVAL: ClassVar[re.Pattern[str]] = re.compile(
        r"(?:^|\s)['\"]?unsafe-eval['\"]?(?:\s|$)", re.IGNORECASE
    )
    # Match * as a source token (standalone or in a list)
    _WILDCARD: ClassVar[re.Pattern[str]] = re.compile(r"(?:^|\s)\*(?:\s|$|,)")

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        values = ctx.header_values("content-security-policy")
        advice = Message.of(
            "security.csp.advice",
            "Set a Content-Security-Policy header with restrictive directives "
            "(avoid 'unsafe-inline', 'unsafe-eval', wildcards).",
        )

        if not values:
            return Finding.fail(
                Message.of(
                    "security.csp.missing", "The Content-Security-Policy header is missing."
                ),
                recommendation=advice,
            )

        value = values[0]
        directives = self._parse_directives(value)
        metrics = (
            Metric(name="directive_count", value=len(directives), unit="directives"),
            Metric(name="has_unsafe_inline", value=self._has_unsafe_inline(directives)),
            Metric(name="has_unsafe_eval", value=self._has_unsafe_eval(directives)),
            Metric(name="has_wildcard", value=self._has_wildcard(directives)),
        )

        issues: list[str] = []
        if self._has_unsafe_inline(directives):
            issues.append("'unsafe-inline'")
        if self._has_unsafe_eval(directives):
            issues.append("'unsafe-eval'")
        if self._has_wildcard(directives):
            issues.append("wildcard sources")

        if issues:
            return Finding.warn(
                Message.of(
                    "security.csp.permissive",
                    "CSP contains permissive directives: {issues}.",
                    issues=", ".join(issues),
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=(value[:200],),
            )

        # A CSP without permissive directives is considered PASS
        # Missing recommended directives is not a warning by itself
        return Finding.passed(
            Message.of(
                "security.csp.ok",
                "Content-Security-Policy is present with {count} directives.",
                count=len(directives),
            ),
            metrics=metrics,
            evidence=(value[:200],),
        )

    def _parse_directives(self, value: str) -> dict[str, str]:
        """Parse CSP header into directive -> value mapping."""
        directives: dict[str, str] = {}
        for part in value.split(";"):
            part = part.strip()
            if not part:
                continue
            match = _CSP_DIRECTIVE.match(part)
            if match:
                directives[match.group(1).lower()] = (match.group(2) or "").strip()
        return directives

    def _has_unsafe_inline(self, directives: dict[str, str]) -> bool:
        return any(self._UNSAFE_INLINE.search(v) for v in directives.values())

    def _has_unsafe_eval(self, directives: dict[str, str]) -> bool:
        return any(self._UNSAFE_EVAL.search(v) for v in directives.values())

    def _has_wildcard(self, directives: dict[str, str]) -> bool:
        return any(self._WILDCARD.search(v) for v in directives.values())
