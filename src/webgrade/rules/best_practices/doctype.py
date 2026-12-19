"""Doctype rule: page must have a valid HTML5 doctype."""

from bs4 import Doctype

from webgrade.context import AnalysisContext
from webgrade.models import Category, Finding, Message, Metric
from webgrade.rules.base import Rule


class DoctypeRule(Rule):
    """Page has a valid HTML5 doctype declaration."""

    id = "best-practices.doctype"
    title = "Page has a valid HTML5 doctype"
    category = Category.BEST_PRACTICES
    weight = 1.0

    def evaluate(self, ctx: AnalysisContext) -> Finding:
        soup = ctx.soup
        # Check if the first child of the document is a doctype declaration
        first_child = next(soup.children, None)
        has_doctype = isinstance(first_child, Doctype) and first_child.strip().lower() == "html"

        metrics = (Metric(name="has_doctype", value=has_doctype),)

        if not has_doctype:
            return Finding.fail(
                Message.of(
                    "best-practices.doctype.missing",
                    "The page is missing a valid HTML5 doctype declaration.",
                ),
                recommendation=Message.of(
                    "best-practices.doctype.advice",
                    "Add <!doctype html> as the very first line of the document.",
                ),
                metrics=metrics,
            )

        return Finding.passed(
            Message.of("best-practices.doctype.ok", "The page has a valid HTML5 doctype."),
            metrics=metrics,
        )
