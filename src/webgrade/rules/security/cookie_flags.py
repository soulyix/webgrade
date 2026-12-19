"""Cookie security flags rule (Secure, HttpOnly, SameSite)."""

import re

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule

_COOKIE_PATTERN: re.Pattern[str] = re.compile(r"([^=;\s]+)=([^;]*)(?:;\s*([^;]*))*", re.IGNORECASE)
_SAMESITE_PATTERN: re.Pattern[str] = re.compile(r"samesite=(\w+)", re.IGNORECASE)
_SECURE_PATTERN: re.Pattern[str] = re.compile(r"\bsecure\b", re.IGNORECASE)
_HTTPONLY_PATTERN: re.Pattern[str] = re.compile(r"\bhttponly\b", re.IGNORECASE)


class CookieFlagsRule(Rule):
    """Cookies should have Secure, HttpOnly, and SameSite flags set appropriately."""

    id = "security.cookie-flags"
    title = "Cookies have secure flags (Secure, HttpOnly, SameSite)"
    category = Category.SECURITY
    weight = 2.0

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        if not ctx.is_https:
            return Finding.skip(
                Message.of(
                    "security.cookie-flags.not-https",
                    "Cookie flag checks only apply to pages served over HTTPS.",
                )
            )

        cookie_values = ctx.header_values("set-cookie")
        advice = Message.of(
            "security.cookie-flags.advice",
            "Set Secure; HttpOnly; SameSite=Lax (or Strict) on all cookies. "
            "Use SameSite=None; Secure only for cross-site cookies.",
        )

        if not cookie_values:
            return Finding.passed(
                Message.of("security.cookie-flags.no-cookies", "No Set-Cookie headers present."),
                metrics=(Metric(name="cookie_count", value=0),),
            )

        issues: list[str] = []
        cookie_metrics: list[Metric] = []
        evidence_parts: list[str] = []

        for cookie in cookie_values:
            name_match = re.match(r"([^=;\s]+)=", cookie)
            name = name_match.group(1) if name_match else "unknown"

            has_secure = bool(_SECURE_PATTERN.search(cookie))
            has_httponly = bool(_HTTPONLY_PATTERN.search(cookie))
            samesite_match = _SAMESITE_PATTERN.search(cookie)
            samesite = samesite_match.group(1).lower() if samesite_match else "none"

            cookie_metrics.append(
                Metric(
                    name=f"cookie_{name}",
                    value=f"secure={has_secure}, httponly={has_httponly}, samesite={samesite}",
                )
            )

            evidence_parts.append(f"{name}: {cookie[:120]}")

            if not has_secure:
                issues.append(f"Cookie '{name}' missing Secure flag")
            if not has_httponly:
                issues.append(f"Cookie '{name}' missing HttpOnly flag")
            if samesite not in ("lax", "strict", "none"):
                issues.append(f"Cookie '{name}' has invalid SameSite value '{samesite}'")
            elif samesite == "none" and not has_secure:
                issues.append(f"Cookie '{name}' has SameSite=None without Secure flag")

        metrics = (
            Metric(name="cookie_count", value=len(cookie_values)),
            Metric(name="cookies_with_issues", value=len(issues)),
        )

        if issues:
            return Finding.warn(
                Message.of(
                    "security.cookie-flags.issues",
                    "{count} cookie(s) have security flag issues.",
                    count=len(issues),
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=tuple(evidence_parts[:5]),
            )

        return Finding.passed(
            Message.of(
                "security.cookie-flags.ok",
                "All {count} cookie(s) have Secure, HttpOnly, and valid SameSite flags.",
                count=len(cookie_values),
            ),
            metrics=metrics,
        )
