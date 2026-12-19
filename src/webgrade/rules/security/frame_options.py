"""Clickjacking protection: X-Frame-Options and CSP frame-ancestors rules."""

import re

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule

_XFO_VALUES: frozenset[str] = frozenset({"deny", "sameorigin"})
_FRAME_ANCESTORS: re.Pattern[str] = re.compile(r"frame-ancestors\s+([^;]+)", re.IGNORECASE)
_WILDCARD_FA: re.Pattern[str] = re.compile(r"(?:^|\s)\*(?:\s|$)")


class FrameOptionsRule(Rule):
    """Pages should protect against clickjacking via X-Frame-Options or CSP frame-ancestors."""

    id = "security.frame-options"
    title = "Clickjacking protection header is set"
    category = Category.SECURITY
    weight = 2.0

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        xfo_values = ctx.header_values("x-frame-options")
        csp_values = ctx.header_values("content-security-policy")

        advice = Message.of(
            "security.frame-options.advice",
            "Set 'X-Frame-Options: DENY' (or 'SAMEORIGIN') and/or "
            "'Content-Security-Policy: frame-ancestors 'none''.",
        )

        xfo_value = xfo_values[0].lower() if xfo_values else None
        fa_directive = self._extract_frame_ancestors(csp_values[0]) if csp_values else None

        has_xfo = xfo_value in _XFO_VALUES
        has_fa = fa_directive is not None

        metrics = (
            Metric(name="x_frame_options", value=xfo_value or "missing"),
            Metric(name="frame_ancestors", value=fa_directive or "missing"),
        )

        issues: list[str] = []
        evidence_parts: list[str] = []

        if xfo_values:
            evidence_parts.append(f"X-Frame-Options: {xfo_values[0]}")
            if xfo_value not in _XFO_VALUES:
                issues.append(f"X-Frame-Options has invalid value '{xfo_values[0]}'")
        if fa_directive:
            evidence_parts.append(f"CSP frame-ancestors: {fa_directive}")
            if _WILDCARD_FA.search(fa_directive):
                issues.append("frame-ancestors allows wildcard ('*')")

        # No protection at all (no XFO header, no frame-ancestors directive)
        if not xfo_values and not fa_directive:
            return Finding.fail(
                Message.of(
                    "security.frame-options.missing",
                    "No clickjacking protection: X-Frame-Options and CSP "
                    "frame-ancestors are both missing.",
                ),
                recommendation=advice,
                metrics=metrics,
            )

        if issues:
            return Finding.warn(
                Message.of(
                    "security.frame-options.permissive",
                    "Clickjacking protection has issues: {issues}.",
                    issues="; ".join(issues),
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=tuple(evidence_parts),
            )

        protection = "X-Frame-Options" if has_xfo else "CSP frame-ancestors"
        if has_xfo and has_fa:
            protection = "X-Frame-Options and CSP frame-ancestors"

        return Finding.passed(
            Message.of(
                "security.frame-options.ok",
                "Clickjacking protection is enabled via {protection}.",
                protection=protection,
            ),
            metrics=metrics,
            evidence=tuple(evidence_parts) if evidence_parts else (),
        )

    def _extract_frame_ancestors(self, csp: str) -> str | None:
        match = _FRAME_ANCESTORS.search(csp)
        if match:
            return match.group(1).strip()
        return None
