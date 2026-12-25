"""Tests for web imports and their protection of the local network."""

import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from kessel import web as web_module
from kessel.ingest import fetch_url, ingest_url
from kessel.web import is_public_ip, is_url


class FakeResponse:
    """The part of ``requests.Response`` that Kessel uses."""

    def __init__(self, body: str = "", location: str = "", content_type: str = "text/html") -> None:
        self.is_redirect = bool(location)
        self.headers = {"Content-Type": content_type, "Location": location}
        self._body = body.encode()

    def raise_for_status(self) -> None:
        pass

    def iter_content(self, chunk_size: int) -> list[bytes]:
        return [self._body]


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> dict[str, FakeResponse]:
    """Serve pages from a dictionary; ``internal.test`` resolves to a private address."""
    pages: dict[str, FakeResponse] = {}

    @contextmanager
    def request(url: str, timeout: int) -> Iterator[FakeResponse]:
        yield pages[url]

    def resolve(host: str) -> list[str]:
        return ["192.168.1.1" if host == "internal.test" else "93.184.216.34"]

    monkeypatch.setattr(web_module, "_request", request)
    monkeypatch.setattr(web_module, "_resolve_ips", resolve)
    return pages


def test_page_is_reduced_to_its_content(web: dict[str, FakeResponse]) -> None:
    web["https://example.com/a"] = FakeResponse(
        "<title>Title</title><nav>Menu</nav><main><p>Python</p></main><footer>Foot</footer>"
    )
    chunks = ingest_url("https://example.com/a")
    assert chunks[0].source == "https://example.com/a"
    assert chunks[0].content == "# Title\n\nPython"


def test_relative_redirect_is_followed(web: dict[str, FakeResponse]) -> None:
    web["https://example.com/a"] = FakeResponse(location="/b")
    web["https://example.com/b"] = FakeResponse("<p>Moved</p>")
    assert fetch_url("https://example.com/a") == "Moved"


def test_redirect_into_the_local_network_is_never_requested(web: dict[str, FakeResponse]) -> None:
    # A request to the internal address would raise a KeyError instead.
    web["https://example.com/a"] = FakeResponse(location="http://internal.test/admin")
    with pytest.raises(ValueError, match="internal.test"):
        fetch_url("https://example.com/a")


def test_endless_redirects_and_binary_content_are_rejected(web: dict[str, FakeResponse]) -> None:
    web["https://example.com/loop"] = FakeResponse(location="/loop")
    web["https://example.com/zip"] = FakeResponse(content_type="application/zip")
    for url in web:
        with pytest.raises(ValueError):
            fetch_url(url)


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("93.184.216.34", True),
        ("2606:2800:220:1::1", True),
        ("127.0.0.1", False),
        ("10.0.0.5", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("::1", False),
        ("fe80::1%en0", False),
        ("::ffff:127.0.0.1", False),
        ("not an address", False),
    ],
)
def test_only_public_addresses_are_allowed(address: str, public: bool) -> None:
    assert is_public_ip(address) is public


def test_the_address_really_reached_is_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    """A name may point somewhere public first and into the local network a moment later."""
    received: list[bytes] = []
    with socket.create_server(("127.0.0.1", 0)) as server:

        def serve() -> None:
            connection, _ = server.accept()
            with connection:
                received.append(connection.recv(1024))

        thread = threading.Thread(target=serve)
        thread.start()
        monkeypatch.setattr(web_module, "_resolve_ips", lambda _: ["93.184.216.34"])
        with pytest.raises(ValueError, match="localhost"):
            fetch_url(f"http://localhost:{server.getsockname()[1]}/")
        thread.join(10)
    assert received == [b""]


def test_is_url() -> None:
    assert is_url("https://example.com")
    assert not is_url("/path/to/file.txt")
    assert not is_url("just text")
    assert not is_url("file:///etc/passwd")
