"""Download web pages without ever reaching into the local network."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

from kessel.i18n import t

_MAX_BYTES = 10 * 1024 * 1024
_MAX_REDIRECTS = 5
_USER_AGENT = "Mozilla/5.0 (compatible; Kessel)"


def is_url(text: str) -> bool:
    """Return whether a string looks like a web address."""
    parsed = urlparse(text)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def is_public_ip(value: str) -> bool:
    """Return whether an address is publicly routable."""
    try:
        address = ipaddress.ip_address(value.split("%")[0])
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return address.is_global and not address.is_multicast


def _resolve_ips(hostname: str) -> list[str]:
    try:
        return [str(info[4][0]) for info in socket.getaddrinfo(hostname, None)]
    except (socket.gaierror, UnicodeError):
        return []


def _require_public_url(url: str) -> None:
    """Reject anything that is not a public web address."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError(t("error.url_invalid", url=url))
    addresses = _resolve_ips(parsed.hostname)
    if not addresses:
        raise ValueError(t("error.url_unresolved", host=parsed.hostname))
    if not all(is_public_ip(address) for address in addresses):
        raise ValueError(t("error.url_private", host=parsed.hostname))


def _require_public_peer(connection: socket.socket, host: str) -> socket.socket:
    """Check the address that was really reached, before anything is sent to it.

    A name can point to a public address when it is checked and to a private one a moment
    later, when the connection is made.
    """
    if not is_public_ip(str(connection.getpeername()[0])):
        connection.close()
        raise ValueError(t("error.url_private", host=host))
    return connection


class _PublicHTTPConnection(HTTPConnection):
    def _new_conn(self) -> socket.socket:
        return _require_public_peer(super()._new_conn(), self.host)


class _PublicHTTPSConnection(HTTPSConnection):
    def _new_conn(self) -> socket.socket:
        return _require_public_peer(super()._new_conn(), self.host)


class _PublicHTTPPool(HTTPConnectionPool):
    ConnectionCls = _PublicHTTPConnection


class _PublicHTTPSPool(HTTPSConnectionPool):
    ConnectionCls = _PublicHTTPSConnection


class _PublicAdapter(HTTPAdapter):
    def init_poolmanager(self, *args: Any, **kwargs: Any) -> None:
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {
            "http": _PublicHTTPPool,
            "https": _PublicHTTPSPool,
        }


@contextmanager
def _request(url: str, timeout: int) -> Iterator[requests.Response]:
    with requests.Session() as session:
        for scheme in ("http://", "https://"):
            session.mount(scheme, _PublicAdapter())
        with session.get(
            url,
            timeout=timeout,
            headers={"User-Agent": _USER_AGENT},
            stream=True,
            allow_redirects=False,
        ) as response:
            yield response


def download_page(url: str, timeout: int = 15, max_bytes: int = _MAX_BYTES) -> bytes:
    """Return the content of a public web page."""
    target = url
    try:
        # Redirects are followed by hand so every hop is checked before it is requested.
        for _ in range(_MAX_REDIRECTS + 1):
            _require_public_url(target)
            with _request(target, timeout) as response:
                if response.is_redirect:
                    target = urljoin(target, response.headers["Location"])
                    continue
                response.raise_for_status()
                content_type = (response.headers.get("Content-Type") or "").lower()
                if content_type and not (
                    content_type.startswith("text/") or "html" in content_type
                ):
                    raise ValueError(t("error.url_content_type", type=content_type))
                content = bytearray()
                for block in response.iter_content(chunk_size=65536):
                    content += block
                    if len(content) > max_bytes:
                        raise ValueError(t("error.url_too_large", limit=max_bytes // 1024 // 1024))
                return bytes(content)
    except requests.RequestException as exc:
        raise ValueError(t("error.url_failed", url=url, error=exc)) from exc
    raise ValueError(t("error.url_redirects", url=url))
