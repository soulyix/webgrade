"""Cookie security flags rule (Secure, HttpOnly, SameSite)."""

import re

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule

_COOKIE_NAME_PATTERN: re.Pattern[str] = re.compile(r"^\s*([^=;\s]+)=", re.IGNORECASE)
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
            return Finding.skip(
                Message.of("security.cookie-flags.no-cookies", "No Set-Cookie headers present."),
                metrics=(Metric(name="cookie_count", value=0),),
            )

        cookies_with_issues = 0
        total_cookies = len(cookie_values)

        for cookie in cookie_values:
            name_match = _COOKIE_NAME_PATTERN.match(cookie)
            _ = name_match.group(1) if name_match else "unknown"  # cookie name, not used further

            has_secure = bool(_SECURE_PATTERN.search(cookie))
            has_httponly = bool(_HTTPONLY_PATTERN.search(cookie))
            samesite_match = _SAMESITE_PATTERN.search(cookie)
            samesite = samesite_match.group(1).lower() if samesite_match else "none"

            has_issue = False
            if not has_secure:
                has_issue = True
            if not has_httponly:
                has_issue = True
            if samesite not in ("lax", "strict", "none") or (samesite == "none" and not has_secure):
                has_issue = True

            if has_issue:
                cookies_with_issues += 1

        metrics = (
            Metric(name="cookie_count", value=total_cookies),
            Metric(name="cookies_with_issues", value=cookies_with_issues),
        )

        if cookies_with_issues > 0:
            return Finding.warn(
                Message.of(
                    "security.cookie-flags.issues",
                    "{count} of {total} cookie(s) have security flag issues.",
                    count=cookies_with_issues,
                    total=total_cookies,
                ),
                recommendation=advice,
                metrics=metrics,
            )

        return Finding.passed(
            Message.of(
                "security.cookie-flags.ok",
                "All {count} cookie(s) have Secure, HttpOnly, and valid SameSite flags.",
                count=total_cookies,
            ),
            metrics=metrics,
        )
