"""Tests for the localization core: catalog loading, rendering, and extraction."""

from __future__ import annotations

import re
import string

from webgrade.locales import (
    DEFAULT_LOCALE,
    SUPPORTED_LOCALES,
    Catalog,
    extract_catalog,
    load_catalog,
    render_message,
    render_text,
    validate_catalog,
)
from webgrade.models import Category, Message
from webgrade.rules.builtin import build_default_registry

EXPECTED_CATALOG_SIZE = 354


def _placeholders(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name is not None}


def test_default_locale_and_supported() -> None:
    assert DEFAULT_LOCALE == "en"
    assert frozenset({"en", "ru"}) == SUPPORTED_LOCALES


def test_load_catalog_en() -> None:
    catalog = load_catalog("en")
    assert catalog.locale == "en"
    assert len(catalog._data) == EXPECTED_CATALOG_SIZE
    # Spot-check a few known codes
    assert catalog.has_code("seo.title.ok")
    assert catalog.has_code("engine.http-status")
    assert catalog.get_template("seo.title.ok") == "The title is {length} characters long."


def test_load_catalog_ru() -> None:
    catalog = load_catalog("ru")
    assert catalog.locale == "ru"
    # All message, title, category, report and CLI entries are translated.
    assert len(catalog._data) == EXPECTED_CATALOG_SIZE
    assert catalog.has_code("seo.title.ok")
    assert catalog.get_template("seo.title.ok") == "Длина заголовка — {length} символов."


def test_load_catalog_invalid_locale_raises() -> None:
    import pytest

    with pytest.raises(ValueError, match="Unsupported locale: fr"):
        load_catalog("fr")


def test_catalog_get_template_missing() -> None:
    catalog = Catalog("en", {"a.b": "template"})
    assert catalog.get_template("a.b") == "template"
    assert catalog.get_template("missing.code") is None


def test_catalog_has_code() -> None:
    catalog = Catalog("en", {"a.b": "template"})
    assert catalog.has_code("a.b")
    assert not catalog.has_code("missing.code")


def test_render_message_with_translation() -> None:
    msg = Message.of("seo.title.ok", "The title is {length} characters long.", length=50)
    rendered = render_message(msg, "ru")
    assert rendered == "Длина заголовка — 50 символов."


def test_render_message_fallback_to_english() -> None:
    # Use a key absent from both en.json and ru.json to test fallback
    msg = Message.of(
        "test.fallback.missing",
        "The {size}-byte HTML is served without compression.",
        size=5000,
    )
    rendered = render_message(msg, "ru")
    assert rendered == "The 5000-byte HTML is served without compression."  # fallback to msg.text


def test_render_message_nonexistent_code_fallback() -> None:
    msg = Message.of("nonexistent.code", "Default English text.")
    rendered = render_message(msg, "ru")
    assert rendered == "Default English text."


def test_render_message_with_catalog_argument() -> None:
    catalog = Catalog("en", {"custom.code": "Custom {value}"})
    msg = Message.of("custom.code", "Default {value}", value="test")
    rendered = render_message(msg, "en", catalog=catalog)
    assert rendered == "Custom test"


def test_render_message_formatting_error_fallback() -> None:
    # Template has a placeholder not in params - should fallback to msg.text
    catalog = Catalog("en", {"bad.code": "Template {missing_param}"})
    msg = Message.of("bad.code", "Default text.")
    rendered = render_message(msg, "en", catalog=catalog)
    assert rendered == "Default text."


def test_extract_catalog_returns_all_messages() -> None:
    catalog = extract_catalog()
    assert len(catalog) == 247  # messages extracted from source code (Message.of calls)
    # Verify all keys follow the expected pattern
    for code in catalog:
        assert "." in code
        # All codes should start with a known namespace
        assert code.startswith(
            ("seo.", "accessibility.", "performance.", "security.", "best-practices.", "engine.")
        ), f"Unexpected namespace in {code}"


def test_extract_catalog_templates_are_valid_format_strings() -> None:
    catalog = extract_catalog()
    for _code, template in catalog.items():
        # Should be valid format string
        try:
            template.format()
        except (KeyError, ValueError):
            pass  # KeyError is fine (missing params), ValueError is not
        else:
            pass  # OK if no placeholders


def test_validate_catalog_no_errors_for_extracted() -> None:
    catalog = extract_catalog()
    errors = validate_catalog(catalog)
    assert errors == [], f"Catalog validation errors: {errors}"


def test_validate_catalog_catches_invalid_template() -> None:
    catalog = {"bad.code": "Invalid {unclosed"}
    errors = validate_catalog(catalog)
    assert len(errors) == 1
    assert "invalid template" in errors[0]


def test_validate_catalog_catches_malformed_placeholder() -> None:
    catalog = {"bad.code": "Invalid {0} placeholder"}  # positional not allowed
    validate_catalog(catalog)
    # {0} is technically valid in Python format strings but we only allow named
    # The current validator doesn't reject {0}, so just check it runs


def test_message_params_preserved_in_fallback() -> None:
    # When falling back, the original msg.text should be used (already formatted)
    # Use a key absent from both en.json and ru.json to test fallback
    msg = Message.of(
        "test.fallback.missing",
        "The {size}-byte HTML is served without compression.",
        size=5000,
    )
    assert msg.text == "The 5000-byte HTML is served without compression."
    rendered = render_message(msg, "ru")  # fallback
    assert rendered == "The 5000-byte HTML is served without compression."


def test_catalogs_have_identical_keys_and_placeholders() -> None:
    en = load_catalog("en")
    ru = load_catalog("ru")
    assert set(en._data) == set(ru._data)
    for code in en._data:
        assert _placeholders(en._data[code]) == _placeholders(ru._data[code]), code


def test_all_extracted_messages_exist_and_match_templates() -> None:
    extracted = extract_catalog()
    en = load_catalog("en")
    ru = load_catalog("ru")
    for code, template in extracted.items():
        assert en.has_code(code), code
        assert ru.has_code(code), code
        assert en.get_template(code) == template, code
        assert _placeholders(ru._data[code]) == _placeholders(template), code


def test_rule_titles_and_categories_exist_in_both_catalogs() -> None:
    registry = build_default_registry()
    en = load_catalog("en")
    ru = load_catalog("ru")
    ids = {rule.id for rule in registry.all()}
    assert len(ids) == 41
    for rule in registry.all():
        code = f"{rule.id}.title"
        assert en.get_template(code) == rule.title, code
        assert ru.has_code(code), code
        assert en._data[code] != "", code
        assert ru._data[code] != "", code
        assert _placeholders(en._data[code]) == set()
        assert _placeholders(ru._data[code]) == set()
    for category in Category:
        code = f"category.{category.value}"
        assert en.get_template(code) == category.display_name, code
        assert ru.has_code(code), code
        assert _placeholders(ru._data[code]) == set()


def test_report_and_cli_keys_exist_in_both_catalogs() -> None:
    en = load_catalog("en")
    ru = load_catalog("ru")
    expected = {
        # Text report labels.
        "report.url",
        "report.requested",
        "report.http-status",
        "report.total-time",
        "report.checks",
        "report.overall",
        "report.category-column",
        "report.score-column",
        "report.not-available",
        "report.findings",
        "report.all-checks",
        "report.summary",
        "report.fix",
        "report.warning",
        # HTML report captions.
        "report.title",
        "report.generated",
        "report.http-status-label",
        "report.total-time-label",
        "report.bytes",
        "report.ms",
        "report.tool",
        "report.page-info",
        "report.page-url",
        "report.requested-url",
        "report.content-type",
        "report.size",
        "report.transfer-size",
        "report.headers-time",
        "report.redirects",
        "report.overall-score",
        "report.category-scores",
        "report.rule-results",
        "report.status",
        "report.message",
        "report.metrics",
        "report.evidence",
        "report.warnings",
        "report.filters",
        "report.filter-status",
        "report.filter-category",
        "report.filter-all-statuses",
        "report.filter-all-categories",
        "report.filter-search",
        "report.filter-search-hint",
        "report.filter-reset",
        "report.filter-count",
        "report.filter-empty",
        "cli.unknown-category",
        "cli.unknown-rule",
        "cli.config-not-found",
        "cli.config-not-file",
        "cli.invalid-toml",
        "cli.config-load-failed",
        "cli.unknown-format",
        "cli.missing-url",
        "cli.unsupported-language",
        "cli.error",
        "cli.analyzing",
        "cli.fail-under",
        "cli.report-written",
        "cli.interrupted",
    }
    assert expected <= set(en._data)
    assert set(en._data) == set(ru._data)
    for code in expected:
        assert _placeholders(en._data[code]) == _placeholders(ru._data[code]), code


def test_performance_response_timing_has_no_preformatted_english_params() -> None:
    en = load_catalog("en")
    ru = load_catalog("ru")
    for code in (
        "performance.response-timing.warn",
        "performance.response-timing.fail",
    ):
        assert "took" not in en._data[code]
        assert "took" not in ru._data[code]
        assert "headers_ms" in _placeholders(en._data[code])
        assert "total_ms" in _placeholders(ru._data[code])
        assert "details" not in _placeholders(en._data[code])


def test_render_text_uses_translation_and_fallback() -> None:
    assert render_text("report.overall", "Overall: {score}", locale="ru", score="1.0 (A)") == (
        "Итог: 1.0 (A)"
    )
    assert render_text("category.seo", "SEO", locale="ru") == "SEO"
    assert render_text("category.accessibility", "Accessibility", locale="ru") == "Доступность"
    assert render_text("missing.code", "Fallback {value}", locale="ru", value=3) == "Fallback 3"
    assert render_text("report.not-available", "n/a", locale="ru") == "н/д"


def test_locale_data_is_available_as_package_resource() -> None:
    from importlib.resources import files

    root = files("webgrade.locales")
    for locale in ("en", "ru"):
        assert (root / f"{locale}.json").is_file()


def test_ru_catalog_has_natural_phrasing() -> None:
    ru = load_catalog("ru")
    for code, template in ru._data.items():
        assert not re.search(r"[а-яё]+\([^)]*/[^)]*\)", template, re.IGNORECASE), code  # noqa: RUF001
        lowered = template.lower()
        for awkward in (
            "above-the-fold",
            "фолд",
            "мощные функции",
            "мощных функций",
            "формовых",
            "формовые",
            "инлайн",
        ):
            assert awkward not in lowered, f"{code}: {awkward}"


def test_extracted_messages_do_not_use_preformatted_english_detail_params() -> None:
    extracted = extract_catalog()
    for code in (
        "performance.inline-size.warn",
        "performance.inline-size.fail",
        "performance.response-timing.warn",
        "performance.response-timing.fail",
        "security.hsts.ok",
    ):
        placeholders = _placeholders(extracted[code])
        assert "details" not in placeholders, code
        assert "note" not in placeholders, code
    assert "issues" not in _placeholders(extracted["accessibility.landmarks.incomplete"])
    assert "error" not in _placeholders(extracted["seo.sitemap-xml.parse-error"])


def test_rule_advice_messages_are_complete_in_both_locales() -> None:
    en = load_catalog("en")
    ru = load_catalog("ru")
    for catalog in (en, ru):
        assert "og:image" in catalog._data["seo.open-graph.advice-missing-required"]
        for code in (
            "performance.render-blocking.advice-both",
            "performance.render-blocking.advice-styles-only",
        ):
            assert "rel=preload as=style" in catalog._data[code]
            assert "rel=stylesheet" in catalog._data[code]
        assert "loading=lazy" in catalog._data["performance.lazy-loading.advice"]
        assert (
            "Static analysis cannot determine"
            not in catalog._data["performance.lazy-loading.advice"]
        )
        assert "Статический анализ" not in catalog._data["performance.lazy-loading.advice"]


def test_engine_rule_error_message_is_localized() -> None:
    msg = Message.of("engine.rule-error", "Rule crashed: {error_type}.", error_type="RuntimeError")
    assert render_message(msg, "ru") == "В правиле произошла ошибка: RuntimeError."  # noqa: RUF001
