import gzip
import time
from collections.abc import Awaitable, Callable

import httpx
import pytest

from helpers import GOOD_HTML, openssl_available, serve_self_signed_https
from webgrade.config import HttpConfig
from webgrade.errors import (
    FetchTimeoutError,
    InvalidUrlError,
    NetworkError,
    RequestBudgetExceededError,
    ResponseTooLargeError,
    TlsError,
    TooManyRedirectsError,
    UnsafeRedirectError,
)
from webgrade.http_fetcher import HttpFetcher

FAST = HttpConfig(min_request_interval_s=0)


def _fetcher(
    handler: Callable[[httpx.Request], httpx.Response | Awaitable[httpx.Response]],
    config: HttpConfig = FAST,
) -> HttpFetcher:
    return HttpFetcher(config, transport=httpx.MockTransport(handler))  # type: ignore[arg-type]


def _html(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, text=GOOD_HTML, headers={"Content-Type": "text/html; charset=utf-8"})


async def test_fetch_ok_and_headers() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            text=GOOD_HTML,
            headers=[
                ("Content-Type", "text/html; charset=utf-8"),
                ("Set-Cookie", "a=1"),
                ("Set-Cookie", "b=2"),
            ],
        )

    async with _fetcher(handler) as fetcher:
        result = await fetcher.fetch("Example.com")
    assert result.final_url == "https://example.com/"
    assert result.status_code == 200
    assert result.text == GOOD_HTML
    assert result.media_type == "text/html"
    assert result.charset == "utf-8"
    assert result.header_values("set-cookie") == ("a=1", "b=2")
    assert result.header("SET-COOKIE") == "a=1, b=2"
    assert seen[0].headers["user-agent"].startswith("WebGrade/")


async def test_redirect_chain_is_followed_and_recorded() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return httpx.Response(301, headers={"Location": "/a"})
        if request.url.path == "/a":
            return httpx.Response(302, headers={"Location": "https://example.com/b"})
        return _html(request)

    async with _fetcher(handler) as fetcher:
        result = await fetcher.fetch("https://example.com/")
    assert result.final_url == "https://example.com/b"
    assert result.redirect_chain == ("https://example.com/", "https://example.com/a")
    assert result.requested_url == "https://example.com/"


async def test_too_many_redirects_and_loops() -> None:
    counter = {"n": 0}

    def endless(request: httpx.Request) -> httpx.Response:
        counter["n"] += 1
        return httpx.Response(302, headers={"Location": f"/{counter['n']}"})

    async with _fetcher(endless, HttpConfig(min_request_interval_s=0, max_redirects=3)) as fetcher:
        with pytest.raises(TooManyRedirectsError):
            await fetcher.fetch("https://example.com/")
    assert counter["n"] == 4  # initial request + 3 redirects

    def loop(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "/"})

    async with _fetcher(loop) as fetcher:
        with pytest.raises(TooManyRedirectsError, match="loop"):
            await fetcher.fetch("https://example.com/")


@pytest.mark.parametrize(
    "target",
    ["http://127.0.0.1/admin", "http://localhost/", "ftp://example.com/", "http://10.0.0.5/"],
)
async def test_redirects_to_unsafe_targets_are_blocked(target: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": target})

    async with _fetcher(handler) as fetcher:
        with pytest.raises(UnsafeRedirectError):
            await fetcher.fetch("https://example.com/")
    assert fetcher.requests_sent == 1  # the unsafe hop was never requested


async def test_response_size_limit_streaming_and_declared() -> None:
    config = HttpConfig(min_request_interval_s=0, max_response_bytes=1000)

    def streaming(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 5000, headers={"Content-Type": "text/html"})

    async with _fetcher(streaming, config) as fetcher:
        with pytest.raises(ResponseTooLargeError):
            await fetcher.fetch("https://example.com/")

    def declared(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x", headers={"Content-Length": "999999"})

    async with _fetcher(declared, config) as fetcher:
        with pytest.raises(ResponseTooLargeError, match="Content-Length"):
            await fetcher.fetch("https://example.com/")


async def test_size_limit_applies_to_decoded_body() -> None:
    bomb = gzip.compress(b"a" * 100_000)  # tiny on the wire, large when decoded
    assert len(bomb) < 1000

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=bomb, headers={"Content-Encoding": "gzip"})

    config = HttpConfig(min_request_interval_s=0, max_response_bytes=10_000)
    async with _fetcher(handler, config) as fetcher:
        with pytest.raises(ResponseTooLargeError):
            await fetcher.fetch("https://example.com/")


async def test_gzip_body_is_decoded() -> None:
    raw = GOOD_HTML.encode() * 50
    packed = gzip.compress(raw)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=packed, headers={"Content-Encoding": "gzip", "Content-Type": "text/html"}
        )

    async with _fetcher(handler) as fetcher:
        result = await fetcher.fetch("https://example.com/")
    assert result.body == raw


async def test_network_errors_are_translated() -> None:
    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    def refused(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    async with _fetcher(timeout) as fetcher:
        with pytest.raises(FetchTimeoutError):
            await fetcher.fetch("https://example.com/")
    async with _fetcher(refused) as fetcher:
        with pytest.raises(NetworkError):
            await fetcher.fetch("https://example.com/")


async def test_request_budget_is_enforced() -> None:
    config = HttpConfig(min_request_interval_s=0, max_requests=2)
    async with _fetcher(_html, config) as fetcher:
        await fetcher.fetch("https://example.com/")
        await fetcher.fetch("https://example.com/")
        with pytest.raises(RequestBudgetExceededError):
            await fetcher.fetch("https://example.com/")
    assert fetcher.requests_sent == 2


async def test_invalid_url_never_reaches_the_network() -> None:
    async with _fetcher(_html) as fetcher:
        with pytest.raises(InvalidUrlError):
            await fetcher.fetch("http://127.0.0.1/")
    assert fetcher.requests_sent == 0


async def test_requests_are_paced() -> None:
    config = HttpConfig(min_request_interval_s=0.1)
    async with _fetcher(_html, config) as fetcher:
        started = time.monotonic()
        for _ in range(3):
            await fetcher.fetch("https://example.com/")
        elapsed = time.monotonic() - started
    assert elapsed >= 0.19  # two enforced gaps of 0.1s (with tolerance)


async def test_concurrency_is_limited() -> None:
    import asyncio

    active = {"now": 0, "peak": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        active["now"] += 1
        active["peak"] = max(active["peak"], active["now"])
        await asyncio.sleep(0.02)
        active["now"] -= 1
        return httpx.Response(200, text="ok")

    config = HttpConfig(min_request_interval_s=0, max_concurrency=2)
    async with _fetcher(handler, config) as fetcher:
        await asyncio.gather(*(fetcher.fetch("https://example.com/") for _ in range(6)))
    assert active["peak"] == 2


async def test_real_server_end_to_end(local_site: str) -> None:
    config = HttpConfig(
        min_request_interval_s=0, allow_private_hosts=True, max_response_bytes=200_000
    )
    async with HttpFetcher(config) as fetcher:
        ok = await fetcher.fetch(f"{local_site}/redirect")
        assert ok.final_url == f"{local_site}/"
        assert ok.redirect_chain == (f"{local_site}/redirect",)
        assert ok.text == GOOD_HTML
        assert (await fetcher.fetch(f"{local_site}/missing")).status_code == 404
        with pytest.raises(TooManyRedirectsError):
            await fetcher.fetch(f"{local_site}/loop")
        with pytest.raises(ResponseTooLargeError):
            await fetcher.fetch(f"{local_site}/big")
        gz = await fetcher.fetch(f"{local_site}/gzip")
        assert gz.header("content-encoding") == "gzip"
        assert gz.transfer_bytes < len(gz.body)


async def test_real_server_blocked_without_allow_private(local_site: str) -> None:
    async with HttpFetcher(FAST) as fetcher:
        with pytest.raises(InvalidUrlError):
            await fetcher.fetch(local_site)


async def test_timings_split_headers_from_body(local_site: str) -> None:
    config = HttpConfig(min_request_interval_s=0, allow_private_hosts=True)
    async with HttpFetcher(config) as fetcher:
        slow = await fetcher.fetch(f"{local_site}/slow-body")
        fast = await fetcher.fetch(f"{local_site}/")
    assert slow.total_ms >= slow.headers_ms
    assert slow.total_ms - slow.headers_ms >= 250  # server sleeps 400 ms between headers and body
    assert slow.headers_ms < 250  # headers did not wait for the body
    assert fast.total_ms >= fast.headers_ms > 0


async def test_redirect_timings_describe_the_final_request_only(local_site: str) -> None:
    config = HttpConfig(min_request_interval_s=0.3, allow_private_hosts=True)
    async with HttpFetcher(config) as fetcher:
        result = await fetcher.fetch(f"{local_site}/redirect")
    assert result.redirect_chain
    assert result.total_ms < 250  # the 0.3 s pacing wait between hops is excluded


async def test_mock_transport_timings_are_ordered() -> None:
    async with _fetcher(_html) as fetcher:
        result = await fetcher.fetch("https://example.com/")
    assert 0 <= result.headers_ms <= result.total_ms


@pytest.mark.skipif(not openssl_available(), reason="openssl is required to create a certificate")
async def test_tls_certificate_is_always_verified() -> None:
    config = HttpConfig(min_request_interval_s=0, allow_private_hosts=True, trust_env=False)
    with serve_self_signed_https() as base:
        async with HttpFetcher(config) as fetcher:
            with pytest.raises(TlsError):
                await fetcher.fetch(base)
