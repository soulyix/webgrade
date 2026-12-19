"""The only module that talks to the network (HTTPX).

Guarantees: GET only, mandatory TLS certificate verification, per-request timeout, decoded-size cap,
manual redirect following with every hop re-validated, request pacing, concurrency limit and
a hard per-instance request budget. One instance serves exactly one analysis run.

Network safety: host checks are lexical (see ``webgrade.url``); DNS results and connected IP
addresses are not validated, and proxies from the environment are honoured by default. This
client is meant for a local user analyzing URLs they chose, not for servers fetching
untrusted URLs.
"""

import asyncio
import logging
import ssl
import time
from dataclasses import dataclass
from types import TracebackType
from typing import Final, Self

import httpx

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
from webgrade.source import FetchResult
from webgrade.url import join_url, normalize_url

logger = logging.getLogger(__name__)

_REDIRECT_STATUSES: Final = frozenset({301, 302, 303, 307, 308})
_ACCEPT: Final = "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5"


class _Pacer:
    """Guarantees a minimum interval between request starts."""

    def __init__(self, min_interval_s: float) -> None:
        self._interval = min_interval_s
        self._lock = asyncio.Lock()
        self._next_start = 0.0

    async def wait(self) -> None:
        async with self._lock:
            delay = self._next_start - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            self._next_start = time.monotonic() + self._interval


@dataclass(frozen=True, slots=True)
class _Hop:
    status: int
    headers: tuple[tuple[str, str], ...]
    body: bytes
    transfer_bytes: int
    headers_ms: float
    total_ms: float
    location: str | None


class HttpFetcher:
    def __init__(
        self,
        config: HttpConfig | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._config = config if config is not None else HttpConfig()
        cfg = self._config
        self._client = httpx.AsyncClient(
            verify=True,
            timeout=httpx.Timeout(cfg.timeout_s),
            follow_redirects=False,
            trust_env=cfg.trust_env,
            headers={"User-Agent": cfg.user_agent, "Accept": _ACCEPT},
            limits=httpx.Limits(
                max_connections=cfg.max_concurrency,
                max_keepalive_connections=cfg.max_concurrency,
            ),
            transport=transport,
        )
        self._semaphore = asyncio.Semaphore(cfg.max_concurrency)
        self._pacer = _Pacer(cfg.min_request_interval_s)
        self._requests_sent = 0

    @property
    def requests_sent(self) -> int:
        return self._requests_sent

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def fetch(self, url: str) -> FetchResult:
        cfg = self._config
        current = normalize_url(url, allow_private_hosts=cfg.allow_private_hosts)
        requested = current
        chain: list[str] = []
        for _ in range(cfg.max_redirects + 1):
            hop = await self._get(current)
            if hop.location is None:
                return FetchResult(
                    requested_url=requested,
                    final_url=current,
                    status_code=hop.status,
                    headers=hop.headers,
                    body=hop.body,
                    transfer_bytes=hop.transfer_bytes,
                    headers_ms=hop.headers_ms,
                    total_ms=hop.total_ms,
                    redirect_chain=tuple(chain),
                )
            chain.append(current)
            try:
                current = join_url(
                    current, hop.location, allow_private_hosts=cfg.allow_private_hosts
                )
            except InvalidUrlError as exc:
                raise UnsafeRedirectError(f"Redirect to '{hop.location}' rejected: {exc}") from exc
            if current in chain:
                raise TooManyRedirectsError(f"Redirect loop detected at {current}")
            logger.debug("redirect %s -> %s", chain[-1], current)
        raise TooManyRedirectsError(f"More than {cfg.max_redirects} redirects from {requested}")

    def _reserve_request(self) -> None:
        if self._requests_sent >= self._config.max_requests:
            raise RequestBudgetExceededError(
                f"Request budget of {self._config.max_requests} requests exhausted"
            )
        self._requests_sent += 1

    async def _get(self, url: str) -> _Hop:
        cfg = self._config
        self._reserve_request()
        async with self._semaphore:
            await self._pacer.wait()
            started = time.perf_counter()
            logger.debug("GET %s", url)
            try:
                async with self._client.stream("GET", url) as response:
                    headers_ms = _ms(started)
                    headers = tuple((k.lower(), v) for k, v in response.headers.multi_items())
                    location = (
                        response.headers.get("location")
                        if response.status_code in _REDIRECT_STATUSES
                        else None
                    )
                    if location:
                        return _Hop(
                            response.status_code, headers, b"", 0, headers_ms, headers_ms, location
                        )
                    self._check_declared_length(response)
                    buffer = bytearray()
                    async for chunk in response.aiter_bytes():
                        buffer.extend(chunk)
                        if len(buffer) > cfg.max_response_bytes:
                            raise ResponseTooLargeError(
                                f"Response exceeds {cfg.max_response_bytes} bytes: {url}"
                            )
                    return _Hop(
                        response.status_code,
                        headers,
                        bytes(buffer),
                        response.num_bytes_downloaded,
                        headers_ms,
                        _ms(started),
                        None,
                    )
            except httpx.TimeoutException as exc:
                raise FetchTimeoutError(f"Timed out after {cfg.timeout_s:g}s: {url}") from exc
            except (httpx.HTTPError, httpx.InvalidURL) as exc:
                raise _translate(exc, url) from exc

    def _check_declared_length(self, response: httpx.Response) -> None:
        declared = response.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > self._config.max_response_bytes:
            raise ResponseTooLargeError(
                f"Declared Content-Length {declared} exceeds "
                f"{self._config.max_response_bytes} bytes"
            )


def _ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)


def _has_ssl_cause(exc: BaseException | None) -> bool:
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, ssl.SSLError):
            return True
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return False


def _translate(exc: Exception, url: str) -> NetworkError | TlsError:
    detail = str(exc) or type(exc).__name__
    if _has_ssl_cause(exc):
        return TlsError(f"TLS verification failed for {url}: {detail}")
    return NetworkError(f"Request failed for {url}: {detail}")
