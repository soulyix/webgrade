"""Performance rule: cache headers for static resources."""

import re
from typing import ClassVar

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class CacheHeadersRule(Rule):
    """Responses should have appropriate cache headers.

    Context matters: HTML caching strategy differs from static assets;
    API responses may intentionally avoid caching.
    """

    id = "performance.cache-headers"
    title = "Response has appropriate cache headers"
    category = Category.PERFORMANCE
    weight = 1.5

    _RECOMMENDED_MAX_AGE: ClassVar[int] = 86400  # 1 day
    _MIN_MAX_AGE_FOR_PASS: ClassVar[int] = 3600  # 1 hour

    _STATIC_EXTENSIONS: ClassVar[frozenset[str]] = frozenset(
        {
            ".js",
            ".css",
            ".png",
            ".jpg",
            ".jpeg",
            ".gif",
            ".webp",
            ".avif",
            ".svg",
            ".ico",
            ".woff",
            ".woff2",
            ".ttf",
            ".eot",
            ".wasm",
        }
    )

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        url = ctx.page.final_url
        cc_header = ctx.header("cache-control")
        etag = ctx.header("etag")
        last_modified = ctx.header("last-modified")
        expires = ctx.header("expires")

        is_static = any(url.lower().endswith(ext) for ext in self._STATIC_EXTENSIONS)
        content_type = ctx.header("content-type")
        is_html = content_type is not None and content_type.startswith("text/html")

        metrics = (
            Metric(name="is_static", value=is_static, unit="bool"),
            Metric(name="is_html", value=is_html, unit="bool"),
            Metric(name="has_cache_control", value=bool(cc_header), unit="bool"),
            Metric(name="has_etag", value=bool(etag), unit="bool"),
            Metric(name="has_last_modified", value=bool(last_modified), unit="bool"),
        )

        evidence = []
        if cc_header:
            evidence.append(f"Cache-Control: {cc_header}")
        if etag:
            evidence.append(f"ETag: {etag}")
        if last_modified:
            evidence.append(f"Last-Modified: {last_modified}")
        if expires:
            evidence.append(f"Expires: {expires}")

        # Parse max-age from Cache-Control
        max_age = 0
        if cc_header:
            match = re.search(r"max-age\s*=\s*(\d+)", cc_header, re.IGNORECASE)
            if match:
                max_age = int(match.group(1))

        no_store = "no-store" in cc_header.lower() if cc_header else False
        no_cache = "no-cache" in cc_header.lower() if cc_header else False

        # For HTML, we expect some cache control or validators
        if is_html:
            if no_store:
                return Finding.warn(
                    Message.of(
                        "performance.cache-headers.html-no-store",
                        "HTML response uses Cache-Control: no-store, preventing any caching.",
                    ),
                    recommendation=Message.of(
                        "performance.cache-headers.advice",
                        "Use a short max-age with must-revalidate for HTML, "
                        "or add ETag/Last-Modified for conditional requests. "
                        "Context: HTML caching strategy depends on content freshness needs.",
                    ),
                    metrics=metrics,
                    evidence=tuple(evidence),
                )

            if max_age >= self._MIN_MAX_AGE_FOR_PASS or etag or last_modified:
                return Finding.passed(
                    Message.of(
                        "performance.cache-headers.html-ok",
                        "HTML response has caching headers "
                        "(max-age={max_age}s, ETag={has_etag}, Last-Modified={has_lm}).",
                        max_age=max_age,
                        has_etag=bool(etag),
                        has_lm=bool(last_modified),
                    ),
                    metrics=metrics,
                    evidence=tuple(evidence),
                )

            return Finding.warn(
                Message.of(
                    "performance.cache-headers.html-weak",
                    "HTML response lacks strong caching headers "
                    "(max-age={max_age}s, no ETag/Last-Modified).",
                    max_age=max_age,
                ),
                recommendation=Message.of(
                    "performance.cache-headers.advice",
                    "Use a short max-age with must-revalidate for HTML, "
                    "or add ETag/Last-Modified for conditional requests. "
                    "Context: HTML caching strategy depends on content freshness needs.",
                ),
                metrics=metrics,
                evidence=tuple(evidence),
            )

        # For static resources, expect long max-age or immutable
        if is_static:
            if no_store or no_cache:
                return Finding.fail(
                    Message.of(
                        "performance.cache-headers.static-no-cache",
                        "Static resource has Cache-Control: {directive}, preventing caching.",
                        directive="no-store" if no_store else "no-cache",
                    ),
                    recommendation=Message.of(
                        "performance.cache-headers.advice-static",
                        "Serve static assets with a long max-age (e.g., 1 year) "
                        "and immutable, or use content hashing in filenames. "
                        "Context: static assets benefit most from long-term caching.",
                    ),
                    metrics=metrics,
                    evidence=tuple(evidence),
                )

            if "immutable" in cc_header.lower() if cc_header else False:
                return Finding.passed(
                    Message.of(
                        "performance.cache-headers.static-immutable",
                        "Static resource has Cache-Control: immutable.",
                    ),
                    metrics=metrics,
                    evidence=tuple(evidence),
                )

            if max_age >= self._RECOMMENDED_MAX_AGE:
                return Finding.passed(
                    Message.of(
                        "performance.cache-headers.static-ok",
                        "Static resource has max-age={max_age}s ({days:.0f} days).",
                        max_age=max_age,
                        days=max_age / 86400,
                    ),
                    metrics=metrics,
                    evidence=tuple(evidence),
                )

            if max_age > 0:
                return Finding.warn(
                    Message.of(
                        "performance.cache-headers.static-short",
                        "Static resource has short max-age={max_age}s; recommended >= {rec}s.",
                        max_age=max_age,
                        rec=self._RECOMMENDED_MAX_AGE,
                    ),
                    recommendation=Message.of(
                        "performance.cache-headers.advice-static",
                        "Serve static assets with a long max-age (e.g., 1 year) "
                        "and immutable, or use content hashing in filenames. "
                        "Context: static assets benefit most from long-term caching.",
                    ),
                    metrics=metrics,
                    evidence=tuple(evidence),
                )

            if etag or last_modified:
                return Finding.warn(
                    Message.of(
                        "performance.cache-headers.static-validators-only",
                        "Static resource has no max-age but provides "
                        "validators (ETag/Last-Modified).",
                    ),
                    recommendation=Message.of(
                        "performance.cache-headers.advice-static",
                        "Serve static assets with a long max-age (e.g., 1 year) "
                        "and immutable, or use content hashing in filenames. "
                        "Context: static assets benefit most from long-term caching.",
                    ),
                    metrics=metrics,
                    evidence=tuple(evidence),
                )

            return Finding.fail(
                Message.of(
                    "performance.cache-headers.static-none",
                    "Static resource has no cache headers at all.",
                ),
                recommendation=Message.of(
                    "performance.cache-headers.advice-static",
                    "Serve static assets with a long max-age (e.g., 1 year) "
                    "and immutable, or use content hashing in filenames. "
                    "Context: static assets benefit most from long-term caching.",
                ),
                metrics=metrics,
                evidence=tuple(evidence),
            )

        # For other resources (API, etc.), just inform
        return Finding.skip(
            Message.of(
                "performance.cache-headers.non-static-skipped",
                "Cache headers check skipped for non-HTML, non-static resource. "
                "Context: API responses may intentionally avoid caching.",
            ),
            metrics=metrics,
        )
