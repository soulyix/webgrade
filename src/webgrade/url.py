"""URL validation and normalization. Pure functions, no network access."""

import ipaddress
from typing import Final
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from webgrade.errors import InvalidUrlError

_MAX_URL_LENGTH: Final = 2048
_DEFAULT_PORTS: Final = {"http": 80, "https": 443}
_PATH_SAFE: Final = "/%:@!$&'()*+,;=-._~"
_QUERY_SAFE: Final = _PATH_SAFE + "?"
_PRIVATE_SUFFIXES: Final = (".localhost", ".local", ".internal", ".lan", ".home.arpa")


def normalize_url(raw: str, *, allow_private_hosts: bool = False) -> str:
    """Return a canonical http(s) URL or raise ``InvalidUrlError``.

    Adds ``https://`` when the scheme is missing, lowercases/punycodes the host, drops the
    fragment and default port, and percent-encodes path and query. Credentials, non-http(s)
    schemes and (unless allowed) localhost / non-public IP literals are rejected.

    The private-host check is LEXICAL and best-effort. It does not resolve DNS, so a public name
    that points to a private address (or changes its answer between check and connect, i.e. DNS
    rebinding) is not detected; it does not see the address a proxy connects to; exotic IP
    notations accepted by the OS resolver may slip through. It protects against accidents, not
    against a hostile URL author, and is not an SSRF defence.
    """
    text = raw.strip()
    if not text:
        raise InvalidUrlError("URL is empty")
    if len(text) > _MAX_URL_LENGTH:
        raise InvalidUrlError(f"URL is longer than {_MAX_URL_LENGTH} characters")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise InvalidUrlError("URL contains whitespace or control characters")

    if text.startswith("//"):
        text = "https:" + text
    elif "://" not in text:
        text = "https://" + text

    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError as exc:
        raise InvalidUrlError(f"Malformed URL: {exc}") from exc

    scheme = parts.scheme.lower()
    if scheme not in _DEFAULT_PORTS:
        raise InvalidUrlError(f"Unsupported scheme '{scheme}': only http and https are allowed")
    if parts.username is not None or parts.password is not None:
        raise InvalidUrlError("URLs with embedded credentials are not allowed")

    host = _normalize_host(parts.hostname)
    if not allow_private_hosts and _is_private_host(host):
        raise InvalidUrlError(f"Host '{host}' is not a public host")

    netloc = f"[{host}]" if ":" in host else host
    if port is not None and port != _DEFAULT_PORTS[scheme]:
        netloc = f"{netloc}:{port}"
    path = quote(parts.path or "/", safe=_PATH_SAFE)
    query = quote(parts.query, safe=_QUERY_SAFE)
    return urlunsplit((scheme, netloc, path, query, ""))


def join_url(base: str, location: str, *, allow_private_hosts: bool = False) -> str:
    """Resolve a (possibly relative) redirect ``Location`` against ``base`` and normalize it."""
    return normalize_url(urljoin(base, location), allow_private_hosts=allow_private_hosts)


def origin(url: str) -> str:
    """``scheme://host[:port]`` of an already normalized URL."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _normalize_host(host: str | None) -> str:
    if not host:
        raise InvalidUrlError("URL has no host")
    host = host.rstrip(".")
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    try:
        ascii_host = host.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise InvalidUrlError(f"Invalid host name '{host}'") from exc
    if not ascii_host or len(ascii_host) > 253:
        raise InvalidUrlError(f"Invalid host name '{host}'")
    return ascii_host


def _is_private_host(host: str) -> bool:
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        pass
    if host == "localhost" or host.endswith(_PRIVATE_SUFFIXES):
        return True
    # Single-label names and numeric "TLDs" (e.g. 127.1, 2130706433) resolve to local addresses.
    return "." not in host or host.rsplit(".", 1)[-1].isdigit()
