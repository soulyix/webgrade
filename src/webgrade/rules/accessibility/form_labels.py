"""Check that form controls have accessible labels."""

from typing import ClassVar

from bs4 import Tag

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule, evidence_sample


class FormLabelsRule(Rule):
    """Form controls (<input>, <select>, <textarea>) have accessible names
    via <label>, aria-label, aria-labelledby, or title.
    Static analysis cannot verify names from CSS pseudo-elements or JavaScript.
    """

    id = "accessibility.form-labels"
    title = "Form controls have labels"
    category = Category.ACCESSIBILITY
    weight = 2.5

    # Input types that don't need labels
    _EXCLUDED_TYPES: ClassVar[frozenset[str]] = frozenset(
        {
            "hidden",
            "submit",
            "reset",
            "button",
            "image",
        }
    )

    # Elements that are form controls
    _CONTROL_TAGS: ClassVar[frozenset[str]] = frozenset({"input", "select", "textarea"})

    def _get_accessible_name(self, element: Tag) -> str | None:
        """Get the accessible name of a form control per HTML Accessibility API Mappings."""
        # 1. aria-labelledby
        labelledby = element.get("aria-labelledby")
        if labelledby:
            ids = str(labelledby).split()
            names = []
            for ref_id in ids:
                ref = self._soup.find(id=ref_id)
                if ref:
                    text = ref.get_text(strip=True)
                    if text:
                        names.append(text)
            if names:
                return " ".join(names)

        # 2. aria-label
        aria_label = element.get("aria-label")
        if aria_label:
            return str(aria_label).strip()

        # 3. <label for="..."> or wrapping <label>
        element_id = element.get("id")
        if element_id:
            label = self._soup.find("label", attrs={"for": element_id})
            if label:
                return label.get_text(strip=True)

        # Check for wrapping label
        parent_label = element.find_parent("label")
        if parent_label:
            return parent_label.get_text(strip=True)

        # 4. title attribute (fallback, not recommended as sole label)
        title = element.get("title")
        if title:
            return str(title).strip()

        return None

    def _is_excluded(self, element: Tag) -> bool:
        """Check if this form control type is excluded from label requirement."""
        if element.name == "input":
            input_type = str(element.get("type", "text")).lower()
            if input_type in self._EXCLUDED_TYPES:
                return True
        return False

    def _is_disabled_or_hidden(self, element: Tag) -> bool:
        """Check if element is disabled or hidden from accessibility tree."""
        # Check disabled attribute (boolean attribute: present = true, even without value)
        if element.has_attr("disabled"):
            return True
        # Check aria-hidden on element or any ancestor
        for el in element.parents:
            if str(el.get("aria-hidden", "")).lower() == "true":
                return True
        if str(element.get("aria-hidden", "")).lower() == "true":
            return True
        # Check role presentation/none on element or ancestor
        for el in element.parents:
            if str(el.get("role", "")).lower() in ("presentation", "none"):
                return True
        if str(element.get("role", "")).lower() in ("presentation", "none"):
            return True
        # Check for display: none or visibility: hidden via inline style (basic check)
        for el in element.parents:
            style = str(el.get("style", ""))
            style_clean = style.replace(" ", "")
            if "display:none" in style_clean or "visibility:hidden" in style_clean:
                return True
        style = str(element.get("style", ""))
        style_clean = style.replace(" ", "")
        return bool("display:none" in style_clean or "visibility:hidden" in style_clean)

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        self._soup = ctx.soup

        controls_checked = 0
        missing_labels: list[str] = []
        has_title_only: list[str] = []

        for element in ctx.soup.find_all(self._CONTROL_TAGS):
            if self._is_excluded(element):
                continue
            if self._is_disabled_or_hidden(element):
                continue

            controls_checked += 1
            accessible_name = self._get_accessible_name(element)

            if not accessible_name:
                # Build evidence string
                tag = element.name
                input_type = element.get("type", "")
                element_id = element.get("id", "")
                name_attr = element.get("name", "")
                parts = [f"<{tag}"]
                if input_type and tag == "input":
                    parts.append(f' type="{input_type}"')
                if element_id:
                    parts.append(f' id="{element_id}"')
                if name_attr:
                    parts.append(f' name="{name_attr}"')
                parts.append(">")
                missing_labels.append("".join(parts))
            elif (
                element.get("title")
                and not element.get("aria-label")
                and not element.get("aria-labelledby")
            ):
                # Only has title attribute as label - warn
                tag = element.name
                input_type = element.get("type", "")
                element_id = element.get("id", "")
                name_attr = element.get("name", "")
                parts = [f"<{tag}"]
                if input_type and tag == "input":
                    parts.append(f' type="{input_type}"')
                if element_id:
                    parts.append(f' id="{element_id}"')
                if name_attr:
                    parts.append(f' name="{name_attr}"')
                parts.append(">")
                has_title_only.append("".join(parts))

        metrics = (
            Metric(name="controls_checked", value=controls_checked),
            Metric(name="controls_missing_labels", value=len(missing_labels)),
            Metric(name="controls_title_only", value=len(has_title_only)),
        )

        if controls_checked == 0:
            return Finding.skip(
                Message.of(
                    "accessibility.form-labels.no-controls",
                    "The page has no form controls requiring labels.",
                ),
                metrics=metrics,
            )

        if missing_labels:
            advice = Message.of(
                "accessibility.form-labels.advice",
                'Add <label for="id">, aria-label, or aria-labelledby to each control. '
                "Note: static analysis cannot detect labels set via CSS pseudo-elements "
                "or JavaScript.",
            )
            evidence = evidence_sample(missing_labels)
            return Finding.fail(
                Message.of(
                    "accessibility.form-labels.missing",
                    "{count} of {total} form control(s) have no accessible name.",
                    count=len(missing_labels),
                    total=controls_checked,
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=evidence,
            )

        if has_title_only:
            advice = Message.of(
                "accessibility.form-labels.advice-title",
                "Prefer <label>, aria-label, or aria-labelledby over title attribute alone.",
            )
            evidence = evidence_sample(has_title_only)
            return Finding.warn(
                Message.of(
                    "accessibility.form-labels.title-only",
                    "{count} form control(s) rely only on title attribute for labelling.",
                    count=len(has_title_only),
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=evidence,
            )

        return Finding.passed(
            Message.of(
                "accessibility.form-labels.ok",
                "All {total} form control(s) have accessible names "
                "(static analysis; CSS/JS labels not verified).",
                total=controls_checked,
            ),
            metrics=metrics,
        )
