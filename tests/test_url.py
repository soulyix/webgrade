import pytest

from webgrade.errors import InvalidUrlError
from webgrade.url import join_url, normalize_url, origin


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("example.com", "https://example.com/"),
        ("  EXAMPLE.com/Path?q=1#frag ", "https://example.com/Path?q=1"),
        ("http://example.com:80/a", "http://example.com/a"),
        ("https://example.com:443", "https://example.com/"),
        ("https://example.com:8443/x", "https://example.com:8443/x"),
        ("//example.com/x", "https://example.com/x"),
        ("https://example.com.", "https://example.com/"),
        ("https://bücher.example/straße", "https://xn--bcher-kva.example/stra%C3%9Fe"),
        ("https://[2606:4700:4700::1111]/", "https://[2606:4700:4700::1111]/"),
        ("https://8.8.8.8/", "https://8.8.8.8/"),
    ],
)
def test_normalizes(raw: str, expected: str) -> None:
    assert normalize_url(raw) == expected


def test_is_idempotent() -> None:
    once = normalize_url("HTTPS://Example.COM:443/a b".replace(" ", "%20"))
    assert normalize_url(once) == once


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "ftp://example.com",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "https://user:pw@example.com",
        "https://",
        "https://example.com:99999",
        "https://exa mple.com",
        "https://example.com/\x00",
        "https://a..b.com",
        "x" * 3000,
        "http://localhost/",
        "http://app.localhost/",
        "http://127.0.0.1/",
        "http://10.0.0.1/",
        "http://192.168.1.1/",
        "http://169.254.169.254/",
        "http://[::1]/",
        "http://0.0.0.0/",
        "http://127.1/",
        "http://2130706433/",
        "http://intranet/",
        "http://printer.local/",
    ],
)
def test_rejects(raw: str) -> None:
    with pytest.raises(InvalidUrlError):
        normalize_url(raw)


def test_private_hosts_allowed_on_request() -> None:
    assert normalize_url("http://127.0.0.1:8000/x", allow_private_hosts=True) == (
        "http://127.0.0.1:8000/x"
    )
    assert normalize_url("localhost:3000", allow_private_hosts=True) == "https://localhost:3000/"


def test_join_url_resolves_relative_and_validates() -> None:
    assert join_url("https://example.com/a/b", "../c") == "https://example.com/c"
    assert join_url("https://example.com/", "//cdn.example.org/x") == "https://cdn.example.org/x"
    with pytest.raises(InvalidUrlError):
        join_url("https://example.com/", "http://127.0.0.1/admin")
    with pytest.raises(InvalidUrlError):
        join_url("https://example.com/", "javascript:alert(1)")


def test_origin() -> None:
    assert origin("https://example.com:8443/a?b=1") == "https://example.com:8443"
