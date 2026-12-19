"""Check that links and buttons have accessible names."""

from bs4 import Tag

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule, evidence_sample


class LinkButtonNamesRule(Rule):
    """Links (<a>) and buttons (<button>, <input type="button">) have accessible names.
    Static analysis cannot verify names from CSS pseudo-elements or JavaScript.
    """

    id = "accessibility.link-button-names"
    title = "Links and buttons have accessible names"
    category = Category.ACCESSIBILITY
    weight = 2.0

    def _get_accessible_name(self, element: Tag) -> str | None:
        """Get the accessible name of a link/button per HTML Accessibility API Mappings."""
        # 1. aria-labelledby (references other elements by ID)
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

        # 3. Native text content
        text = element.get_text(strip=True)
        if text:
            return str(text)

        # 4. title attribute (fallback, not recommended as sole name)
        title = element.get("title")
        if title:
            return str(title).strip()

        # 5. For <input type="button|submit|reset|image">, check value/alt
        if element.name == "input":
            input_type = str(element.get("type", "")).lower()
            if input_type in ("button", "submit", "reset"):
                value = element.get("value")
                if value:
                    return str(value).strip()
            elif input_type == "image":
                alt = element.get("alt")
                if alt:
                    return str(alt).strip()

        return None

    def _is_disabled_or_hidden(self, element: Tag) -> bool:
        """Check if element is disabled or hidden from accessibility tree."""
        # Check disabled attribute (boolean attribute: present = true)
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

        elements_checked = 0
        missing_names: list[str] = []
        generic_names: list[str] = []

        # Generic link texts that are not accessible names
        GENERIC_LINK_TEXTS: frozenset[str] = frozenset(
            {
                "click here",
                "click",
                "here",
                "read more",
                "more",
                "link",
                "continue",
                "go",
                "see more",
                "learn more",
                "view more",
                "details",
                "info",
            }
        )

        for element in ctx.soup.find_all(["a", "button"]):
            # Skip anchor links without href (not navigable)
            if element.name == "a" and not element.get("href"):
                continue
            if self._is_disabled_or_hidden(element):
                continue

            elements_checked += 1
            accessible_name = self._get_accessible_name(element)

            if not accessible_name:
                tag = element.name
                href = element.get("href", "")
                element_id = element.get("id", "")
                parts = [f"<{tag}"]
                if href:
                    parts.append(f' href="{href}"')
                if element_id:
                    parts.append(f' id="{element_id}"')
                parts.append(">")
                missing_names.append("".join(parts))
            elif accessible_name.lower() in GENERIC_LINK_TEXTS and element.name == "a":
                tag = element.name
                href = element.get("href", "")
                element_id = element.get("id", "")
                parts = [f"<{tag}"]
                if href:
                    parts.append(f' href="{href}"')
                if element_id:
                    parts.append(f' id="{element_id}"')
                parts.append(f">{accessible_name}</{tag}>")
                generic_names.append("".join(parts))

        # Also check <input type="button|submit|reset|image">
        for element in ctx.soup.find_all("input"):
            input_type = str(element.get("type", "")).lower()
            if input_type not in ("button", "submit", "reset", "image"):
                continue
            if self._is_disabled_or_hidden(element):
                continue

            elements_checked += 1
            accessible_name = self._get_accessible_name(element)

            if not accessible_name:
                element_id = element.get("id", "")
                value = element.get("value", "")
                parts = [f'<input type="{input_type}"']
                if value:
                    parts.append(f' value="{value}"')
                if element_id:
                    parts.append(f' id="{element_id}"')
                parts.append(">")
                missing_names.append("".join(parts))

        metrics = (
            Metric(name="elements_checked", value=elements_checked),
            Metric(name="elements_missing_names", value=len(missing_names)),
            Metric(name="elements_generic_names", value=len(generic_names)),
        )

        if elements_checked == 0:
            return Finding.skip(
                Message.of(
                    "accessibility.link-button-names.no-elements",
                    "The page has no links or buttons requiring accessible names.",
                ),
                metrics=metrics,
            )

        if missing_names:
            advice = Message.of(
                "accessibility.link-button-names.advice",
                "Provide visible text content, aria-label, or aria-labelledby "
                "for each link and button. Note: static analysis cannot detect "
                "names set via CSS pseudo-elements or JavaScript.",
            )
            evidence = evidence_sample(missing_names)
            return Finding.fail(
                Message.of(
                    "accessibility.link-button-names.missing",
                    "{count} of {total} link/button element(s) have no accessible name.",
                    count=len(missing_names),
                    total=elements_checked,
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=evidence,
            )

        if generic_names:
            advice = Message.of(
                "accessibility.link-button-names.advice-generic",
                "Use descriptive link text that indicates the destination or action.",
            )
            evidence = evidence_sample(generic_names)
            return Finding.warn(
                Message.of(
                    "accessibility.link-button-names.generic",
                    '{count} link(s) have generic link text (e.g., "click here").',
                    count=len(generic_names),
                ),
                recommendation=advice,
                metrics=metrics,
                evidence=evidence,
            )

        return Finding.passed(
            Message.of(
                "accessibility.link-button-names.ok",
                "All {total} link/button element(s) have accessible names "
                "(static analysis; CSS/JS names not verified).",
                total=elements_checked,
            ),
            metrics=metrics,
        )
