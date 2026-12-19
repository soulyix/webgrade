"""Shared test helpers: page factory, fake fetcher, local HTTP server."""

import gzip
import shutil
import ssl
import subprocess
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from webgrade.context import AnalysisContext
from webgrade.errors import NetworkError
from webgrade.models import Category, Message, Status
from webgrade.models import RuleResult as _RuleResult
from webgrade.source import FetchResult

GOOD_HTML = (
    '<!doctype html><html lang="en"><head><title>WebGrade demo page title</title></head>'
    '<body><img src="a.png" alt="A"><p>Hello</p></body></html>'
)
LARGE_HTML = (
    "<!doctype html><html><head><title>Large page</title></head><body>"
    + ("<p>filler text for compression</p>" * 2000)
    + "</body></html>"
)


def make_page(
    html: str = GOOD_HTML,
    *,
    url: str = "https://example.com/",
    headers: dict[str, str] | None = None,
    status: int = 200,
    content_type: str | None = "text/html; charset=utf-8",
    transfer_bytes: int | None = None,
    headers_ms: float = 1.0,
    total_ms: float = 2.0,
) -> FetchResult:
    header_items = {} if content_type is None else {"content-type": content_type}
    header_items.update({k.lower(): v for k, v in (headers or {}).items()})
    body = html.encode("utf-8")
    return FetchResult(
        requested_url=url,
        final_url=url,
        status_code=status,
        headers=tuple(header_items.items()),
        body=body,
        transfer_bytes=len(body) if transfer_bytes is None else transfer_bytes,
        headers_ms=headers_ms,
        total_ms=total_ms,
    )


def make_ctx(html: str = GOOD_HTML, **kwargs: object) -> AnalysisContext:
    return AnalysisContext(make_page(html, **kwargs))  # type: ignore[arg-type]


def make_result(
    rule_id: str, category: Category, status: Status, weight: float = 1.0
) -> _RuleResult:
    return _RuleResult(
        rule_id=rule_id,
        title=rule_id,
        category=category,
        weight=weight,
        status=status,
        message=Message.of(f"{rule_id}.m", "m"),
        duration_ms=0.0,
    )


class FakeFetcher:
    """In-memory Fetcher. Unknown URLs raise NetworkError."""

    def __init__(self, pages: dict[str, FetchResult]) -> None:
        self.pages = pages
        self.calls: list[str] = []

    async def fetch(self, url: str) -> FetchResult:
        self.calls.append(url)
        if url not in self.pages:
            raise NetworkError(f"no such page: {url}")
        return self.pages[url]


@contextmanager
def serve_local_site() -> Iterator[str]:
    """Serve a tiny deterministic site on 127.0.0.1 and yield its base URL."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = self.path
            if path == "/":
                self._send(200, GOOD_HTML)
            elif path == "/robots.txt":
                self._send(200, "User-agent: *\nDisallow:\n", "text/plain")
            elif path == "/redirect":
                self._send(302, "", extra={"Location": "/"})
            elif path == "/loop":
                self._send(302, "", extra={"Location": "/loop"})
            elif path == "/big":
                self._send(200, "<html>" + "x" * 300_000 + "</html>")
            elif path == "/json":
                self._send(200, "{}", "application/json")
            elif path == "/slow-body":
                self._send_slow_body(delay_s=0.4)
            elif path == "/gzip":
                self._send(200, LARGE_HTML, extra={"Content-Encoding": "gzip"}, compress=True)
            else:
                self._send(404, "<html><title>Not found page</title></html>")

        def _send(
            self,
            status: int,
            body: str,
            content_type: str = "text/html; charset=utf-8",
            extra: dict[str, str] | None = None,
            compress: bool = False,
        ) -> None:
            raw = body.encode("utf-8")
            if compress:
                raw = gzip.compress(raw)
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(raw)

        def _send_slow_body(self, delay_s: float) -> None:
            raw = GOOD_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.flush()  # headers leave immediately, the body follows later
            time.sleep(delay_s)
            self.wfile.write(raw)

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def openssl_available() -> bool:
    return shutil.which("openssl") is not None


@contextmanager
def serve_self_signed_https() -> Iterator[str]:
    """HTTPS server on 127.0.0.1 with a throw-away self-signed certificate (needs openssl)."""
    with tempfile.TemporaryDirectory() as tmp:
        cert, key = Path(tmp, "cert.pem"), Path(tmp, "key.pem")
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-subj", "/CN=localhost", "-keyout", str(key), "-out", str(cert)],
            check=True,
            capture_output=True,
        )  # fmt: skip

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                raw = GOOD_HTML.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args: object) -> None:
                pass

        class QuietServer(ThreadingHTTPServer):
            def handle_error(self, request: object, client_address: object) -> None:
                pass  # clients rejecting our certificate is the expected outcome

        server = QuietServer(("127.0.0.1", 0), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"https://127.0.0.1:{server.server_address[1]}"
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
