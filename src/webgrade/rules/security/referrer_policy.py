"""Referrer-Policy header rule."""

from typing import Final

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule

# Policies that provide good privacy protection (explicit or equivalent to modern default)
_RECOMMENDED_POLICIES: frozenset[str] = frozenset(
    {
        "no-referrer",
        "no-referrer-when-downgrade",
        "origin",
        "origin-when-cross-origin",
        "same-origin",
        "strict-origin",
        "strict-origin-when-cross-origin",
    }
)

# Modern browser default when header is absent
_DEFAULT_POLICY: Final = "strict-origin-when-cross-origin"

# Policies that leak more information than recommended
_LESS_SAFE_POLICIES: frozenset[str] = frozenset(
    {
        "unsafe-url",
    }
)


class ReferrerPolicyRule(Rule):
    """Pages should send a Referrer-Policy header with a privacy-preserving value.
    Modern browsers default to 'strict-origin-when-cross-origin' when the header is absent.
    """

    id = "security.referrer-policy"
    title = "Referrer-Policy header is set"
    category = Category.SECURITY
    weight = 1.5

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        values = ctx.header_values("referrer-policy")
        advice = Message.of(
            "security.referrer-policy.advice",
            "Set 'Referrer-Policy: strict-origin-when-cross-origin' or a "
            "stricter value (e.g., 'no-referrer', 'same-origin'). "
            "Modern browsers default to 'strict-origin-when-cross-origin' when absent.",
        )

        if not values:
            # Header is missing, but modern browsers apply a reasonable default
            return Finding.warn(
                Message.of(
                    "security.referrer-policy.missing",
                    "The Referrer-Policy header is missing; "
                    "browsers default to '{default_policy}'.",
                    default_policy=_DEFAULT_POLICY,
                ),
                recommendation=advice,
                metrics=(Metric(name="value", value=_DEFAULT_POLICY),),
            )

        value = values[0].lower().strip()
        metrics = (Metric(name="value", value=value),)

        if value in _LESS_SAFE_POLICIES:
            return Finding.warn(
                Message.of(
                    "security.referrer-policy.unsafe",
                    "Referrer-Policy is '{value}', which may leak full URLs cross-origin.",
                    value=values[0],
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=(values[0],),
            )

        if value not in _RECOMMENDED_POLICIES:
            return Finding.warn(
                Message.of(
                    "security.referrer-policy.unknown",
                    "Referrer-Policy has unrecognized value '{value}'.",
                    value=values[0],
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=(values[0],),
            )

        return Finding.passed(
            Message.of(
                "security.referrer-policy.ok",
                "Referrer-Policy is set to '{value}'.",
                value=value,
            ),
            metrics=metrics,
        )
