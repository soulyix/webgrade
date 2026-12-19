"""Check for proper landmark regions (main, nav, aside, etc.)."""

from typing import ClassVar

from bs4 import Tag

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class LandmarksRule(Rule):
    """Page has proper ARIA landmark regions (main, nav, aside, header, footer, search).
    Static analysis cannot verify landmark structure from JavaScript-rendered content.
    """

    id = "accessibility.landmarks"
    title = "Page has landmark regions"
    category = Category.ACCESSIBILITY
    weight = 1.5

    # Standard HTML5 landmark elements and their implicit ARIA roles
    _LANDMARK_ELEMENTS: ClassVar[dict[str, str]] = {
        "main": "main",
        "nav": "navigation",
        "aside": "complementary",
        "header": "banner",
        "footer": "contentinfo",
        "section": "region",  # only with aria-label/labelledby
        "article": "article",
        "form": "form",  # only with aria-label/labelledby
        "search": "search",
    }

    # ARIA role landmarks
    _ARIA_LANDMARK_ROLES: ClassVar[frozenset[str]] = frozenset(
        {
            "banner",
            "complementary",
            "contentinfo",
            "form",
            "main",
            "navigation",
            "region",
            "search",
        }
    )

    def _has_accessible_name(self, element: Tag) -> bool:
        """Check if element has an accessible name (aria-label, aria-labelledby, title)."""
        return bool(
            element.get("aria-label") or element.get("aria-labelledby") or element.get("title")
        )

    def _is_main_content_area(self, element: Tag) -> bool:
        """Check if this element serves as the main content area."""
        # HTML5 <main> or role="main"
        return element.name == "main" or str(element.get("role", "")).lower() == "main"

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        landmarks_found: list[str] = []
        landmarks_without_names: list[str] = []
        has_main = False

        # Check HTML5 semantic elements
        for tag, implicit_role in self._LANDMARK_ELEMENTS.items():
            for element in ctx.soup.find_all(tag):
                # For section, form, article - need accessible name to be a landmark
                if tag in ("section", "form", "article") and not self._has_accessible_name(element):
                    continue

                # For header/footer - only landmark if not inside another landmark
                if tag in ("header", "footer"):
                    # Check if nested inside main, article, aside, nav, section with name
                    parent_landmark = element.find_parent(
                        ["main", "article", "aside", "nav", "section"]
                    )
                    if parent_landmark and (
                        parent_landmark.name != "section"
                        or self._has_accessible_name(parent_landmark)
                    ):
                        continue

                role = implicit_role
                if element.get("role"):
                    role = str(element.get("role")).lower()

                if role in self._ARIA_LANDMARK_ROLES:
                    landmarks_found.append(role)
                    if self._is_main_content_area(element):
                        has_main = True

        # Check explicit ARIA roles on any element
        for element in ctx.soup.find_all(True):
            role_attr = element.get("role")
            if role_attr:
                role = str(role_attr).lower()
                if role in self._ARIA_LANDMARK_ROLES:
                    if role not in landmarks_found:
                        landmarks_found.append(role)
                    if role == "main":
                        has_main = True

                    # Check for accessible name on region/form landmarks
                    if role in ("region", "form") and not self._has_accessible_name(element):
                        tag = element.name or "div"
                        landmarks_without_names.append(f"{tag}[role={role}]")

        metrics = (
            Metric(name="landmarks_found", value=len(landmarks_found)),
            Metric(name="has_main", value=has_main),
            Metric(name="landmarks_without_names", value=len(landmarks_without_names)),
        )

        if not landmarks_found:
            return Finding.fail(
                Message.of(
                    "accessibility.landmarks.none",
                    "No landmark regions found on the page.",
                ),
                recommendation=Message.of(
                    "accessibility.landmarks.advice-none",
                    "Add landmark regions: <main>, <nav>, <aside>, <header>, "
                    "<footer>, or ARIA roles. Static analysis cannot verify "
                    "JS-rendered landmarks.",
                ),
                metrics=metrics,
            )

        issues = []
        if not has_main:
            issues.append("missing-main")
        if landmarks_without_names:
            issues.append("unnamed-regions")

        if issues:
            advice = Message.of(
                "accessibility.landmarks.advice-incomplete",
                "Ensure a <main> landmark exists and all region/form landmarks "
                "have accessible names.",
            )
            evidence_items = []
            if not has_main:
                evidence_items.append('No main landmark (use <main> or role="main")')
            evidence_items.extend(landmarks_without_names)
            return Finding.warn(
                Message.of(
                    "accessibility.landmarks.incomplete",
                    "Landmarks present but incomplete: {issues}.",
                    issues=", ".join(issues),
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=tuple(evidence_items[:5]),
            )

        return Finding.passed(
            Message.of(
                "accessibility.landmarks.ok",
                "Page has {count} landmark region(s) including main "
                "(static analysis; JS-rendered landmarks not verified).",
                count=len(landmarks_found),
            ),
            metrics=metrics,
        )
