"""Performance rule: render-blocking scripts and styles in <head>."""

from typing import ClassVar

from bs4 import Tag

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class RenderBlockingRule(Rule):
    """Render-blocking scripts and stylesheets in <head> delay first paint.

    Critical CSS needed for above-the-fold content is expected;
    separate recommendations for scripts vs styles.
    """

    id = "performance.render-blocking"
    title = "Render-blocking resources in <head>"
    category = Category.PERFORMANCE
    weight = 2.0

    _MAX_SCRIPTS: ClassVar[int] = 2
    _MAX_STYLESHEETS: ClassVar[int] = 2

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        head = ctx.soup.head
        if not head:
            return Finding.skip(
                Message.of(
                    "performance.render-blocking.no-head",
                    "The document has no <head> element.",
                )
            )

        scripts: list[Tag] = []
        stylesheets: list[Tag] = []

        for child in head.children:
            if not isinstance(child, Tag):
                continue
            if child.name == "script":
                # module scripts are deferred by default; async/defer also non-blocking
                if child.get("type") == "module":
                    continue
                if child.has_attr("async") or child.has_attr("defer"):
                    continue
                scripts.append(child)
            elif child.name == "link" and child.get("rel") == ["stylesheet"]:
                # Check if it's a preload/prefetch or has media="print" etc.
                media_val = child.get("media", "")
                media = media_val.lower() if isinstance(media_val, str) else ""
                if media and media != "all" and media != "screen":
                    continue
                stylesheets.append(child)

        script_count = len(scripts)
        stylesheet_count = len(stylesheets)
        total_blocking = script_count + stylesheet_count

        metrics = (
            Metric(name="blocking_scripts", value=script_count, unit="count"),
            Metric(name="blocking_stylesheets", value=stylesheet_count, unit="count"),
        )

        evidence = []
        for s in scripts:
            src = s.get("src")
            if src:
                evidence.append(f"<script src={src}>")
            else:
                evidence.append("<script>inline</script>")
        for link in stylesheets:
            href = link.get("href")
            if href:
                evidence.append(f'<link rel="stylesheet" href={href}>')

        if total_blocking > self._MAX_SCRIPTS + self._MAX_STYLESHEETS:
            return Finding.fail(
                Message.of(
                    "performance.render-blocking.fail",
                    "Found {count} render-blocking resources in <head> "
                    "({scripts} scripts, {stylesheets} stylesheets).",
                    count=total_blocking,
                    scripts=script_count,
                    stylesheets=stylesheet_count,
                ),
                recommendation=Message.of(
                    "performance.render-blocking.advice-both",
                    "Move scripts to end of <body> or add async/defer; "
                    "consider type=module for ES modules. "
                    "Inline critical CSS for above-the-fold content; "
                    "preload non-critical stylesheets with rel=preload as=style and apply "
                    "them with rel=stylesheet (for example, onload=\"this.rel='stylesheet'\").",
                ),
                metrics=metrics,
                evidence=tuple(evidence),
            )

        if total_blocking > 0:
            # Build specific recommendation based on what's blocking
            has_scripts = script_count > 0
            has_styles = stylesheet_count > 0

            if has_scripts and has_styles:
                return Finding.warn(
                    Message.of(
                        "performance.render-blocking.warn",
                        "Found {count} render-blocking resources in <head> "
                        "({scripts} scripts, {stylesheets} stylesheets).",
                        count=total_blocking,
                        scripts=script_count,
                        stylesheets=stylesheet_count,
                    ),
                    recommendation=Message.of(
                        "performance.render-blocking.advice-both",
                        "Move scripts to end of <body> or add async/defer; "
                        "consider type=module for ES modules. "
                        "Inline critical CSS for above-the-fold content; "
                        "preload non-critical stylesheets with rel=preload as=style and apply "
                        "them with rel=stylesheet (for example, onload=\"this.rel='stylesheet'\").",
                    ),
                    metrics=metrics,
                    evidence=tuple(evidence),
                )
            if has_scripts:
                return Finding.warn(
                    Message.of(
                        "performance.render-blocking.warn",
                        "Found {count} render-blocking resources in <head> "
                        "({scripts} scripts, {stylesheets} stylesheets).",
                        count=total_blocking,
                        scripts=script_count,
                        stylesheets=stylesheet_count,
                    ),
                    recommendation=Message.of(
                        "performance.render-blocking.advice-scripts-only",
                        "Move scripts to end of <body> or add async/defer; "
                        "consider type=module for ES modules.",
                    ),
                    metrics=metrics,
                    evidence=tuple(evidence),
                )
            # has_styles only
            return Finding.warn(
                Message.of(
                    "performance.render-blocking.warn",
                    "Found {count} render-blocking resources in <head> "
                    "({scripts} scripts, {stylesheets} stylesheets).",
                    count=total_blocking,
                    scripts=script_count,
                    stylesheets=stylesheet_count,
                ),
                recommendation=Message.of(
                    "performance.render-blocking.advice-styles-only",
                    "Inline critical CSS for above-the-fold content; "
                    "preload non-critical stylesheets with rel=preload as=style and apply "
                    "them with rel=stylesheet (for example, onload=\"this.rel='stylesheet'\").",
                ),
                metrics=metrics,
                evidence=tuple(evidence),
            )

        return Finding.passed(
            Message.of(
                "performance.render-blocking.ok",
                "No render-blocking scripts or stylesheets in <head>.",
            ),
            metrics=metrics,
        )
