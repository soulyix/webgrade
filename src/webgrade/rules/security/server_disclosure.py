"""Server and X-Powered-By header disclosure rule."""

import re

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule

# Common server tokens that reveal version information
_VERSION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"apache/(\d+\.\d+\.\d+)"), "Apache"),
    (re.compile(r"nginx/(\d+\.\d+\.\d+)"), "nginx"),
    (re.compile(r"iis/(\d+\.\d+)"), "IIS"),
    (re.compile(r"openresty/(\d+\.\d+\.\d+)"), "OpenResty"),
    (re.compile(r"cloudflare"), "Cloudflare"),
    (re.compile(r"github\.com"), "GitHub Pages"),
    (re.compile(r"vercel"), "Vercel"),
    (re.compile(r"netlify"), "Netlify"),
    (re.compile(r"google"), "Google"),
    (re.compile(r"aws|amazon"), "AWS"),
    (re.compile(r"fastly"), "Fastly"),
    (re.compile(r"akamai"), "Akamai"),
]

# X-Powered-By often reveals framework versions
_POWERED_BY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"express", re.IGNORECASE), "Express"),
    (re.compile(r"php/(\d+\.\d+\.\d+)"), "PHP"),
    (re.compile(r"asp\.net", re.IGNORECASE), "ASP.NET"),
    (re.compile(r"django", re.IGNORECASE), "Django"),
    (re.compile(r"flask", re.IGNORECASE), "Flask"),
    (re.compile(r"next\.js", re.IGNORECASE), "Next.js"),
    (re.compile(r"nuxt", re.IGNORECASE), "Nuxt"),
    (re.compile(r"spring", re.IGNORECASE), "Spring"),
    (re.compile(r"laravel", re.IGNORECASE), "Laravel"),
    (re.compile(r"rails", re.IGNORECASE), "Rails"),
]


class ServerDisclosureRule(Rule):
    """Server and X-Powered-By headers should not reveal version details."""

    id = "security.server-disclosure"
    title = "Server and X-Powered-By headers do not disclose versions"
    category = Category.SECURITY
    weight = 1.0

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        server = ctx.header("server")
        powered_by = ctx.header("x-powered-by")

        advice = Message.of(
            "security.server-disclosure.advice",
            "Remove or minimize Server and X-Powered-By headers; avoid exposing version numbers.",
        )

        issues: list[str] = []
        evidence_parts: list[str] = []
        metrics_list: list[Metric] = []

        if server:
            evidence_parts.append(f"Server: {server}")
            metrics_list.append(Metric(name="server", value=server))
            server_lower = server.lower()
            for pattern, name in _VERSION_PATTERNS:
                match = pattern.search(server_lower)
                if match and match.lastindex and match.group(1):
                    issues.append(f"Server header reveals {name} version: {match.group(1)}")
                    break
                elif match and not match.lastindex:
                    # Matched a known server without version - less severe
                    pass

        if powered_by:
            evidence_parts.append(f"X-Powered-By: {powered_by}")
            metrics_list.append(Metric(name="x_powered_by", value=powered_by))
            powered_lower = powered_by.lower()
            for pattern, name in _POWERED_BY_PATTERNS:
                match = pattern.search(powered_lower)
                if match and match.lastindex and match.group(1):
                    issues.append(f"X-Powered-By reveals {name} version: {match.group(1)}")
                    break
                elif match and not match.lastindex:
                    issues.append(f"X-Powered-By reveals framework: {name}")

        metrics = (
            tuple(metrics_list) if metrics_list else (Metric(name="headers_present", value="none"),)
        )

        if not server and not powered_by:
            return Finding.passed(
                Message.of(
                    "security.server-disclosure.ok", "No Server or X-Powered-By headers present."
                ),
                metrics=metrics,
            )

        if issues:
            return Finding.warn(
                Message.of(
                    "security.server-disclosure.version-leak",
                    "Server headers disclose version information: {issues}.",
                    issues="; ".join(issues),
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=tuple(evidence_parts),
            )

        # Headers present but no version leaked
        present = []
        if server:
            present.append("Server")
        if powered_by:
            present.append("X-Powered-By")
        return Finding.warn(
            Message.of(
                "security.server-disclosure.present",
                "Server headers present ({headers}) but no version disclosed; "
                "consider removing them.",
                headers=", ".join(present),
            ),
            recommendation=advice,
            metrics=metrics,
            evidence=tuple(evidence_parts),
        )
