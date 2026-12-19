"""Permissions-Policy header rule."""

import re

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule

# Common dangerous features that should be restricted
_DANGEROUS_FEATURES: frozenset[str] = frozenset(
    {
        "camera",
        "microphone",
        "geolocation",
        "payment",
        "usb",
        "magnetometer",
        "gyroscope",
        "accelerometer",
        "ambient-light-sensor",
        "autoplay",
        "encrypted-media",
        "fullscreen",
        "picture-in-picture",
        "screen-wake-lock",
        "web-share",
        "clipboard-read",
        "clipboard-write",
        "gamepad",
        "hid",
        "idle-detection",
        "local-fonts",
        "window-management",
    }
)

_FEATURE_PATTERN: re.Pattern[str] = re.compile(r"(\w+(?:-\w+)*)=([^;,]+)")
_WILDCARD: re.Pattern[str] = re.compile(r"\*")


class PermissionsPolicyRule(Rule):
    """Pages should send a Permissions-Policy header restricting powerful features.
    Only applicable when the page uses or embeds content that could access powerful features.
    """

    id = "security.permissions-policy"
    title = "Permissions-Policy header is set"
    category = Category.SECURITY
    weight = 1.5

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        values = ctx.header_values("permissions-policy")
        advice = Message.of(
            "security.permissions-policy.advice",
            "Set a Permissions-Policy header restricting powerful features "
            "(e.g., 'camera=(), microphone=(), geolocation=()') if the page "
            "or its embeds use such features. Not required for static pages.",
        )

        if not values:
            # Header missing - not necessarily a problem for static pages
            # We can't reliably detect feature usage from passive analysis
            return Finding.warn(
                Message.of(
                    "security.permissions-policy.missing",
                    "The Permissions-Policy header is missing. Consider adding it "
                    "if the page uses powerful features (camera, microphone, "
                    "geolocation, payment, etc.) or embeds third-party content.",
                ),
                recommendation=advice,
            )

        value = values[0]
        features = self._parse_features(value)
        restricts_dangerous = self._restricts_dangerous(features)
        metrics = (
            Metric(name="feature_count", value=len(features), unit="features"),
            Metric(name="restricts_dangerous", value=restricts_dangerous),
        )

        issues: list[str] = []

        # Check for wildcard (allows all origins)
        for feature, allowlist in features.items():
            if allowlist.strip() == "*":
                issues.append(f"Feature '{feature}' allows all origins ('*')")

        # Only warn about unrestricted dangerous features if none are restricted
        if not restricts_dangerous:
            unrestricted_dangerous = _DANGEROUS_FEATURES - set(features.keys())
            if unrestricted_dangerous:
                issues.append(
                    f"{len(unrestricted_dangerous)} dangerous feature(s) unrestricted: "
                    + ", ".join(sorted(unrestricted_dangerous)[:5])
                    + ("..." if len(unrestricted_dangerous) > 5 else "")
                )

        if issues:
            return Finding.warn(
                Message.of(
                    "security.permissions-policy.permissive",
                    "Permissions-Policy is permissive: {issues}.",
                    issues="; ".join(issues),
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=(value[:200],),
            )

        return Finding.passed(
            Message.of(
                "security.permissions-policy.ok",
                "Permissions-Policy restricts {count} feature(s).",
                count=len(features),
            ),
            metrics=metrics,
            evidence=(value[:200],),
        )

    def _parse_features(self, value: str) -> dict[str, str]:
        """Parse Permissions-Policy header into feature -> allowlist mapping."""
        features: dict[str, str] = {}
        # Split by comma, but be careful with parentheses
        parts = self._split_top_level(value)
        for part in parts:
            part = part.strip()
            if not part:
                continue
            match = _FEATURE_PATTERN.match(part)
            if match:
                feature = match.group(1).lower()
                allowlist = match.group(2).strip()
                features[feature] = allowlist
        return features

    def _split_top_level(self, value: str) -> list[str]:
        """Split by commas that are not inside parentheses."""
        parts: list[str] = []
        current = ""
        depth = 0
        for ch in value:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                parts.append(current)
                current = ""
                continue
            current += ch
        if current:
            parts.append(current)
        return parts

    def _restricts_dangerous(self, features: dict[str, str]) -> bool:
        """Check if at least some dangerous features are explicitly restricted."""
        restricted = 0
        for feature in _DANGEROUS_FEATURES:
            if feature in features:
                allowlist = features[feature].strip()
                if allowlist in ("()", "none", "'none'") or (
                    allowlist != "*" and self._has_origin(allowlist)
                ):
                    restricted += 1
        return restricted > 0

    def _has_origin(self, allowlist: str) -> bool:
        """Check if allowlist contains an explicit origin (not just * or none)."""
        allowlist = allowlist.strip()
        return allowlist not in ("*", "()", "none", "'none'")
