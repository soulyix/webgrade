"""Basic ARIA attribute sanity checks."""

from typing import ClassVar

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule, evidence_sample


class AriaSanityRule(Rule):
    """Basic ARIA attribute validation: valid roles, required attributes,
    no invalid combinations."""

    id = "accessibility.aria-sanity"
    title = "ARIA attributes are valid"
    category = Category.ACCESSIBILITY
    weight = 2.0

    # Valid ARIA roles (subset of common ones; full list is large)
    _VALID_ROLES: ClassVar[frozenset[str]] = frozenset(
        {
            # Landmarks
            "banner",
            "complementary",
            "contentinfo",
            "form",
            "main",
            "navigation",
            "region",
            "search",
            # Widgets
            "alert",
            "alertdialog",
            "button",
            "checkbox",
            "dialog",
            "gridcell",
            "link",
            "listbox",
            "menu",
            "menubar",
            "menuitem",
            "menuitemcheckbox",
            "menuitemradio",
            "option",
            "progressbar",
            "radio",
            "radiogroup",
            "scrollbar",
            "searchbox",
            "separator",
            "slider",
            "spinbutton",
            "status",
            "switch",
            "tab",
            "table",
            "tablist",
            "tabpanel",
            "textbox",
            "timer",
            "tooltip",
            "tree",
            "treegrid",
            "treeitem",
            # Document structure
            "article",
            "cell",
            "columnheader",
            "definition",
            "directory",
            "document",
            "figure",
            "group",
            "heading",
            "img",
            "list",
            "listitem",
            "math",
            "none",
            "note",
            "presentation",
            "row",
            "rowgroup",
            "rowheader",
            "term",
            "toolbar",
            # Live regions
            "log",
            "marquee",
        }
    )

    # Roles that require specific owned elements or attributes
    _ROLE_REQUIREMENTS: ClassVar[dict[str, dict[str, list[str]]]] = {
        "radiogroup": {"required_owned": ["radio"]},
        "listbox": {"required_owned": ["option"]},
        "menu": {"required_owned": ["menuitem", "menuitemcheckbox", "menuitemradio"]},
        "menubar": {"required_owned": ["menuitem", "menuitemcheckbox", "menuitemradio"]},
        "tablist": {"required_owned": ["tab"]},
        "tree": {"required_owned": ["treeitem"]},
        "treegrid": {"required_owned": ["row"]},
        "grid": {"required_owned": ["row"]},
        "table": {"required_owned": ["row"]},
        "list": {"required_owned": ["listitem"]},
        "combobox": {"required_attributes": ["aria-controls", "aria-expanded"]},
        "slider": {"required_attributes": ["aria-valuemin", "aria-valuemax", "aria-valuenow"]},
        "spinbutton": {"required_attributes": ["aria-valuemin", "aria-valuemax", "aria-valuenow"]},
        "progressbar": {"required_attributes": ["aria-valuemin", "aria-valuemax", "aria-valuenow"]},
        "scrollbar": {"required_attributes": ["aria-valuemin", "aria-valuemax", "aria-valuenow"]},
        "separator": {},
        "tab": {"required_attributes": ["aria-selected"]},
        "option": {"required_attributes": ["aria-selected"]},
        "checkbox": {"required_attributes": ["aria-checked"]},
        "radio": {"required_attributes": ["aria-checked"]},
        "switch": {"required_attributes": ["aria-checked"]},
        "menuitemcheckbox": {"required_attributes": ["aria-checked"]},
        "menuitemradio": {"required_attributes": ["aria-checked"]},
        "treeitem": {"required_attributes": ["aria-selected", "aria-expanded"]},
    }

    # Attributes that must reference existing IDs
    _IDREF_ATTRIBUTES: ClassVar[frozenset[str]] = frozenset(
        {
            "aria-activedescendant",
            "aria-controls",
            "aria-describedby",
            "aria-details",
            "aria-errormessage",
            "aria-flowto",
            "aria-labelledby",
            "aria-owns",
        }
    )

    # Boolean-like ARIA attributes
    _BOOLEAN_ATTRIBUTES: ClassVar[frozenset[str]] = frozenset(
        {
            "aria-atomic",
            "aria-busy",
            "aria-disabled",
            "aria-expanded",
            "aria-grabbed",
            "aria-hidden",
            "aria-invalid",
            "aria-multiline",
            "aria-multiselectable",
            "aria-pressed",
            "aria-readonly",
            "aria-required",
            "aria-selected",
            "aria-sort",
        }
    )

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        issues: list[str] = []
        warnings: list[str] = []
        elements_with_aria = 0
        all_ids = {
            str(el.get("id", "")).strip() for el in ctx.soup.find_all(id=True) if el.get("id")
        }

        for element in ctx.soup.find_all(True):  # All elements
            attrs = element.attrs
            aria_attrs = {k: v for k, v in attrs.items() if k.startswith("aria-") or k == "role"}
            if not aria_attrs:
                continue

            elements_with_aria += 1

            # Check role
            role = str(aria_attrs.get("role", "")).lower().strip()
            if role:
                if role not in self._VALID_ROLES:
                    warnings.append(f'Unknown ARIA role: role="{role}" on <{element.name}>')

                # Check role requirements
                if role in self._ROLE_REQUIREMENTS:
                    req = self._ROLE_REQUIREMENTS[role]
                    # Required attributes
                    for req_attr in req.get("required_attributes", []):
                        if req_attr not in aria_attrs:
                            issues.append(f'role="{role}" requires {req_attr} on <{element.name}>')

            # Check IDREF attributes point to existing IDs
            for attr_name in self._IDREF_ATTRIBUTES:
                if attr_name in aria_attrs:
                    ref_ids = str(aria_attrs[attr_name]).split()
                    for ref_id in ref_ids:
                        if ref_id not in all_ids:
                            issues.append(
                                f'{attr_name}="{ref_id}" references non-existent '
                                f"id on <{element.name}>"
                            )

            # Check boolean attributes have valid values
            for attr_name in self._BOOLEAN_ATTRIBUTES:
                if attr_name in aria_attrs:
                    value = str(aria_attrs[attr_name]).lower().strip()
                    if value not in ("true", "false"):
                        issues.append(
                            f'{attr_name}="{value}" should be "true" or "false" on <{element.name}>'
                        )

            # Check aria-level (must be positive integer)
            if "aria-level" in aria_attrs:
                try:
                    level = int(str(aria_attrs["aria-level"]).strip())
                    if level < 1:
                        issues.append(f'aria-level="{level}" must be >= 1 on <{element.name}>')
                except ValueError:
                    issues.append(f"aria-level must be an integer on <{element.name}>")

            # Check aria-posinset and aria-setsize (positive integers, posinset <= setsize)
            if "aria-posinset" in aria_attrs and "aria-setsize" in aria_attrs:
                try:
                    pos = int(str(aria_attrs["aria-posinset"]).strip())
                    size = int(str(aria_attrs["aria-setsize"]).strip())
                    if pos < 1 or size < 1:
                        issues.append(
                            f"aria-posinset/aria-setsize must be >= 1 on <{element.name}>"
                        )
                    elif pos > size:
                        issues.append(
                            f"aria-posinset ({pos}) > aria-setsize ({size}) on <{element.name}>"
                        )
                except ValueError:
                    issues.append(
                        f"aria-posinset/aria-setsize must be integers on <{element.name}>"
                    )

            # Check aria-labelledby/aria-describedby not empty
            for attr in ("aria-labelledby", "aria-describedby"):
                if attr in aria_attrs:
                    value = str(aria_attrs[attr]).strip()
                    if not value:
                        issues.append(f"{attr} is empty on <{element.name}>")

            # Warn on aria-hidden="true" on focusable elements
            is_focusable = element.name in ("a", "button", "input", "select", "textarea") or (
                element.get("tabindex") and int(str(element.get("tabindex", "0"))) >= 0
            )
            aria_hidden = aria_attrs.get("aria-hidden", "")
            if str(aria_hidden).lower() == "true" and is_focusable:
                warnings.append(
                    f'aria-hidden="true" on focusable <{element.name}> may hide it from AT'
                )

        metrics = (
            Metric(name="elements_with_aria", value=elements_with_aria),
            Metric(name="aria_errors", value=len(issues)),
            Metric(name="aria_warnings", value=len(warnings)),
        )

        if not issues and not warnings:
            return Finding.passed(
                Message.of(
                    "accessibility.aria-sanity.ok",
                    "ARIA attributes appear valid on {count} element(s).",
                    count=elements_with_aria,
                ),
                metrics=metrics,
            )

        all_messages = issues + warnings
        evidence = evidence_sample(all_messages)

        if issues:
            return Finding.fail(
                Message.of(
                    "accessibility.aria-sanity.errors",
                    "{errors} ARIA error(s) and {warnings} warning(s) found.",
                    errors=len(issues),
                    warnings=len(warnings),
                ),
                recommendation=Message.of(
                    "accessibility.aria-sanity.advice",
                    "Fix invalid roles, missing required attributes, and broken ID references.",
                ),
                metrics=metrics,
                evidence=evidence,
            )

        return Finding.warn(
            Message.of(
                "accessibility.aria-sanity.warnings",
                "{warnings} ARIA warning(s) found (no errors).",
                warnings=len(warnings),
            ),
            recommendation=Message.of(
                "accessibility.aria-sanity.advice-warn",
                "Review unknown roles and aria-hidden on focusable elements.",
            ),
            metrics=metrics,
            evidence=evidence,
        )
