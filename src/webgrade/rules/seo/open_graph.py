from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class OpenGraphRule(Rule):
    """Page has basic Open Graph meta tags for social sharing."""

    id = "seo.open-graph"
    title = "Page has basic Open Graph tags"
    category = Category.SEO
    weight = 1.0

    # og:description is optional per Open Graph spec; og:image is strongly recommended
    _REQUIRED_PROPERTIES: tuple[str, ...] = ("og:title", "og:type", "og:url")
    _RECOMMENDED_PROPERTIES: tuple[str, ...] = ("og:image", "og:description")

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        found: dict[str, str] = {}
        for prop in (*self._REQUIRED_PROPERTIES, *self._RECOMMENDED_PROPERTIES):
            tag = ctx.soup.select_one(f'meta[property="{prop}" i]')
            if tag and tag.get("content"):
                found[prop] = " ".join(str(tag.get("content", "")).split())

        missing_required = tuple(p for p in self._REQUIRED_PROPERTIES if p not in found)
        has_image = "og:image" in found
        has_description = "og:description" in found

        metrics = (
            Metric(name="og_tags_present", value=len(found), unit="count"),
            Metric(name="og_tags_missing_required", value=len(missing_required), unit="count"),
            Metric(name="og_has_image", value=has_image, unit="bool"),
            Metric(name="og_has_description", value=has_description, unit="bool"),
        )

        if missing_required:
            return Finding.warn(
                Message.of(
                    "seo.open-graph.missing-required",
                    "Missing required Open Graph properties: {missing}",
                    missing=", ".join(missing_required),
                ),
                recommendation=Message.of(
                    "seo.open-graph.advice-missing-required",
                    "Add the required Open Graph meta tags: og:title, og:type, og:url.",
                ),
                metrics=metrics,
                evidence=tuple(found.values()) if found else (),
            )

        # All required present - validate og:type
        og_type = found.get("og:type", "")
        valid_types = {
            "website",
            "article",
            "profile",
            "book",
            "music.song",
            "music.album",
            "music.playlist",
            "music.radio_station",
            "video.movie",
            "video.episode",
            "video.tv_show",
            "video.other",
        }
        if og_type not in valid_types:
            return Finding.warn(
                Message.of(
                    "seo.open-graph.invalid-type",
                    "The og:type value '{og_type}' is not a standard type.",
                    og_type=og_type,
                ),
                recommendation=Message.of(
                    "seo.open-graph.advice-invalid-type",
                    "Use a standard og:type such as 'website' or 'article'.",
                ),
                metrics=metrics,
                evidence=tuple(found.values()),
            )

        # Check og:url matches page URL (optional but recommended)
        og_url = found.get("og:url", "")
        from urllib.parse import urlparse

        try:
            og_parsed = urlparse(og_url)
            final_parsed = urlparse(ctx.final_url)
            og_normalized = (
                og_parsed.scheme,
                og_parsed.netloc.lower(),
                og_parsed.path.rstrip("/"),
            )
            final_normalized = (
                final_parsed.scheme,
                final_parsed.netloc.lower(),
                final_parsed.path.rstrip("/"),
            )
            if og_normalized != final_normalized:
                return Finding.warn(
                    Message.of(
                        "seo.open-graph.url-mismatch",
                        "The og:url ({og_url}) does not match the page URL.",
                        og_url=og_url,
                    ),
                    recommendation=Message.of(
                        "seo.open-graph.advice-url-mismatch",
                        "Ensure og:url matches the page's canonical URL.",
                    ),
                    metrics=metrics,
                    evidence=tuple(found.values()),
                )
        except Exception:
            pass  # If parsing fails, skip this check

        # All required present and valid - PASS
        # Missing og:image or og:description is reported in metrics but doesn't affect status
        return Finding.passed(
            Message.of("seo.open-graph.ok", "All required Open Graph tags are present."),
            metrics=metrics,
            evidence=tuple(found.values()),
        )
