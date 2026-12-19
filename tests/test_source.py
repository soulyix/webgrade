"""HTML encoding detection: BOM > HTTP charset > <meta charset> > UTF-8."""

import codecs

import pytest

from helpers import make_page
from webgrade.source import detect_encoding

CYRILLIC = "Привет, мир"
META = '<html><head><meta charset="{}"><title>t</title></head><body>' + CYRILLIC + "</body></html>"


def _page(body: bytes, content_type: str | None):  # type: ignore[no-untyped-def]
    page = make_page("", content_type=content_type)
    from dataclasses import replace

    return replace(page, body=body)


@pytest.mark.parametrize(
    ("body", "http_charset", "expected"),
    [
        (b"<html>", None, "utf-8"),  # default
        (b"<html>", "windows-1251", "windows-1251"),  # HTTP charset
        (b"<html>", "UTF-8", "utf-8"),
        (b"<html>", "bogus-charset", "utf-8"),  # unknown label ignored
        (b"<html>", "rot13", "utf-8"),  # not a text encoding
        (b"<html>", "latin1", "cp1252"),  # WHATWG: latin-1 labels mean windows-1252
        (b"<html>", "ISO-8859-1", "cp1252"),
        (codecs.BOM_UTF8 + b"<html>", "windows-1251", "utf-8-sig"),  # BOM beats HTTP
        (codecs.BOM_UTF16_LE + b"<\x00", "utf-8", "utf-16"),
        (codecs.BOM_UTF16_BE + b"\x00<", None, "utf-16"),
        (b'<meta charset="windows-1251">', None, "windows-1251"),  # meta
        (b"<META CHARSET=koi8-r>", None, "koi8-r"),
        (b"<meta charset='  windows-1251'>", None, "windows-1251"),
        (
            b'<meta http-equiv="Content-Type" content="text/html; charset=windows-1251">',
            None,
            "windows-1251",
        ),
        (
            b'<meta content="text/html; charset=windows-1251" http-equiv="content-type">',
            None,
            "windows-1251",
        ),
        (b'<meta charset="windows-1251">', "utf-8", "utf-8"),  # HTTP beats meta
        (b'<meta charset="windows-1251">', "bogus", "windows-1251"),  # bad HTTP falls to meta
        (b'<meta charset="bogus">', None, "utf-8"),  # bad meta falls to default
        (codecs.BOM_UTF8 + b'<meta charset="windows-1251">', None, "utf-8-sig"),  # BOM beats meta
        (b'<meta charset="utf-16">', None, "utf-8"),  # spec: meta utf-16 means utf-8
        (
            b"x" * 5000 + b'<meta charset="windows-1251">',
            None,
            "utf-8",
        ),  # beyond the prescan window
        (b'<p>meta charset="windows-1251"</p>', None, "utf-8"),  # not a <meta> tag
    ],
)
def test_detect_encoding(body: bytes, http_charset: str | None, expected: str) -> None:
    assert detect_encoding(body, http_charset) == expected


def test_text_uses_http_charset() -> None:
    page = _page(CYRILLIC.encode("windows-1251"), "text/html; charset=windows-1251")
    assert page.charset == "windows-1251"
    assert page.text == CYRILLIC


def test_text_uses_meta_charset_when_header_has_none() -> None:
    page = _page(META.format("windows-1251").encode("windows-1251"), "text/html")
    assert page.encoding == "windows-1251"
    assert CYRILLIC in page.text


def test_text_http_charset_wins_over_meta() -> None:
    body = META.format("windows-1251").encode("utf-8")  # meta lies, server is right
    page = _page(body, "text/html; charset=utf-8")
    assert CYRILLIC in page.text


def test_bom_is_stripped_and_beats_wrong_header() -> None:
    page = _page(codecs.BOM_UTF8 + CYRILLIC.encode("utf-8"), "text/html; charset=windows-1251")
    assert page.text == CYRILLIC
    page = _page(CYRILLIC.encode("utf-16"), "text/html; charset=utf-8")  # utf-16 BOM included
    assert page.text == CYRILLIC


def test_invalid_bytes_are_replaced_not_raised() -> None:
    page = _page(b"ok \xff\xfe ok", "text/html; charset=utf-8")
    assert "\ufffd" in page.text


def test_latin1_label_decodes_windows_1252_punctuation() -> None:
    page = _page(b"price \x80 5", "text/html; charset=iso-8859-1")
    assert page.text == "price € 5"
