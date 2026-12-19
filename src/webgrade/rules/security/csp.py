"""Content-Security-Policy header rule."""

import re
from typing import ClassVar, Final

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule

# Regex to extract directives from CSP header (directive names can contain hyphens)
_CSP_DIRECTIVE: Final = re.compile(r"([\w-]+)(?:\s+([^;]+))?")

# Directives that provide meaningful protection when properly configured
_EFFECTIVE_DIRECTIVES: Final = frozenset(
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

# Tokens that effectively disable a directive's protection
_INEFFECTIVE_TOKENS: Final = frozenset(
    {
        "unsafe-inline",
        "unsafe-eval",
        "*",
        "data:",
        "https:",
        "http:",
    }
)


class CspRule(Rule):
    """Pages should send a Content-Security-Policy header with a restrictive policy."""

    id = "security.csp"
    title = "Content-Security-Policy header is set"
    category = Category.SECURITY
    weight = 2.0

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
            "(avoid 'unsafe-inline', 'unsafe-eval', wildcards, and broad schemes like 'https:').",
        )

        if not values:
            return Finding.fail(
                Message.of(
                    "security.csp.missing", "The Content-Security-Policy header is missing."
                ),
                recommendation=advice,
            )

        value = values[0].strip()
        if not value:
            return Finding.fail(
                Message.of("security.csp.empty", "The Content-Security-Policy header is empty."),
                recommendation=advice,
            )

        directives = self._parse_directives(value)
        has_unsafe_inline = self._has_unsafe_inline(directives)
        has_unsafe_eval = self._has_unsafe_eval(directives)
        has_wildcard = self._has_wildcard(directives)
        has_effective = self._has_effective_directives(directives)
        is_ineffective = self._is_ineffective_policy(directives)

        metrics = (
            Metric(name="directive_count", value=len(directives), unit="directives"),
            Metric(name="has_unsafe_inline", value=has_unsafe_inline),
            Metric(name="has_unsafe_eval", value=has_unsafe_eval),
            Metric(name="has_wildcard", value=has_wildcard),
            Metric(name="has_effective_directives", value=has_effective),
            Metric(name="is_ineffective", value=is_ineffective),
        )

        issues: list[str] = []
        if has_unsafe_inline:
            issues.append("'unsafe-inline'")
        if has_unsafe_eval:
            issues.append("'unsafe-eval'")
        if has_wildcard:
            issues.append("wildcard sources")

        # Empty, malformed, or ineffective policy (e.g., only 'default-src https:' or '*')
        if not directives or not has_effective or is_ineffective:
            if not directives:
                return Finding.fail(
                    Message.of(
                        "security.csp.malformed",
                        "The Content-Security-Policy header is malformed or unparseable.",
                    ),
                    recommendation=advice,
                    metrics=metrics,
                    evidence=(value[:200],),
                )
            elif is_ineffective:
                return Finding.fail(
                    Message.of(
                        "security.csp.ineffective",
                        "The Content-Security-Policy header is present but ineffective "
                        "(only broad schemes like 'https:' or '*', or all directives disabled).",
                    ),
                    recommendation=advice,
                    metrics=metrics,
                    evidence=(value[:200],),
                )
            else:
                return Finding.fail(
                    Message.of(
                        "security.csp.no-effective-directives",
                        "The CSP header has no effective restrictive directives.",
                    ),
                    recommendation=advice,
                    metrics=metrics,
                    evidence=(value[:200],),
                )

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

        return Finding.passed(
            Message.of(
                "security.csp.ok",
                "Content-Security-Policy is present with {count} effective directive(s).",
                count=len([d for d in directives if d in _EFFECTIVE_DIRECTIVES]),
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

    def _has_effective_directives(self, directives: dict[str, str]) -> bool:
        """Check if at least one effective directive is present with a non-ineffective value."""
        for directive, value in directives.items():
            if (
                directive in _EFFECTIVE_DIRECTIVES
                and value
                and not self._is_directive_ineffective(value)
            ):
                return True
        return False

    def _is_directive_ineffective(self, value: str) -> bool:
        """Check if a directive value consists only of ineffective tokens."""
        # Split by whitespace and check each token
        tokens = re.split(r"\s+", value.strip())
        meaningful_tokens = [t for t in tokens if t and t not in _INEFFECTIVE_TOKENS]
        return len(meaningful_tokens) == 0

    def _is_ineffective_policy(self, directives: dict[str, str]) -> bool:
        """Check if the entire policy is ineffective (all effective directives are ineffective)."""
        effective_directives_present = False
        for directive, value in directives.items():
            if directive in _EFFECTIVE_DIRECTIVES:
                effective_directives_present = True
                if not self._is_directive_ineffective(value):
                    return False
        # If there are effective directives but all are ineffective, policy is ineffective
        return effective_directives_present
