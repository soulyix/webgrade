"""Performance rule: images should use loading=lazy when appropriate."""

from typing import ClassVar

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class LazyLoadingRule(Rule):
    """Images below the fold should use loading="lazy".
    Static analysis cannot determine which images are below the fold.
    """

    id = "performance.lazy-loading"
    title = "Images use lazy loading where appropriate"
    category = Category.PERFORMANCE
    weight = 1.0

    _MIN_IMAGES_FOR_CHECK: ClassVar[int] = 3

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        images = ctx.soup.find_all("img")
        total_images = len(images)

        if total_images < self._MIN_IMAGES_FOR_CHECK:
            return Finding.skip(
                Message.of(
                    "performance.lazy-loading.too-few",
                    "Only {count} image(s) found; lazy loading check skipped.",
                    count=total_images,
                )
            )

        lazy_images = 0
        non_lazy_images: list[str] = []

        for img in images:
            loading_val = img.get("loading", "")
            loading = loading_val.lower() if isinstance(loading_val, str) else ""
            if loading == "lazy":
                lazy_images += 1
            else:
                src_val = img.get("src", "<no src>")
                src = src_val if isinstance(src_val, str) else "<no src>"
                non_lazy_images.append(src)

        metrics = (
            Metric(name="total_images", value=total_images, unit="count"),
            Metric(name="lazy_images", value=lazy_images, unit="count"),
            Metric(name="non_lazy_images", value=len(non_lazy_images), unit="count"),
        )

        # If most images are lazy, it's fine; warn if many are not lazy
        non_lazy_count = len(non_lazy_images)
        if non_lazy_count == 0:
            return Finding.passed(
                Message.of(
                    "performance.lazy-loading.all-lazy",
                    "All {count} image(s) use loading=lazy.",
                    count=total_images,
                ),
                metrics=metrics,
            )

        if non_lazy_count <= 2:
            return Finding.passed(
                Message.of(
                    "performance.lazy-loading.mostly-lazy",
                    "{lazy} of {count} image(s) use loading=lazy.",
                    lazy=lazy_images,
                    count=total_images,
                ),
                metrics=metrics,
            )

        return Finding.warn(
            Message.of(
                "performance.lazy-loading.warn",
                "{non_lazy} of {count} image(s) do not use loading=lazy. "
                "Static analysis cannot determine which are below the fold.",
                non_lazy=non_lazy_count,
                count=total_images,
            ),
            recommendation=Message.of(
                "performance.lazy-loading.advice",
                "Add loading=lazy to images below the fold; keep it off for LCP candidates. "
                "Static analysis cannot determine image position relative to viewport.",
            ),
            metrics=metrics,
            evidence=tuple(non_lazy_images[:5]),
        )
