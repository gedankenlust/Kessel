"""Tests für URL-Ingestion."""

from unittest.mock import MagicMock, patch

from kessel.ingest import fetch_url, ingest_url, is_url


@patch("kessel.ingest._is_safe_url", return_value=(True, ""))
@patch("kessel.ingest.requests.get")
def test_fetch_url(mock_get: MagicMock, mock_safe_url: MagicMock) -> None:
    mock_response = MagicMock()
    html = """
    <html><head><title>Test Artikel</title></head>
    <body>
        <nav>Navigation</nav>
        <main>
            <h1>Willkommen</h1>
            <p>Dies ist ein Test-Artikel ueber Python.</p>
        </main>
        <footer>Fusszeile</footer>
    </body></html>
    """
    encoded = html.encode("utf-8")
    mock_response.url = "https://example.com/artikel"
    mock_response.iter_content = MagicMock(return_value=[encoded])
    mock_response.headers = {"Content-Type": "text/html; charset=utf-8"}
    mock_response.raise_for_status = MagicMock()
    mock_response.history = []
    mock_get.return_value = mock_response

    text = fetch_url("https://example.com/artikel")
    assert mock_safe_url.called
    assert "Test Artikel" in text
    assert "Python" in text
    assert "Navigation" not in text
    assert "Fusszeile" not in text


def test_is_url() -> None:
    assert is_url("https://example.com")
    assert is_url("http://localhost:8000/page")
    assert not is_url("/path/to/file.txt")
    assert not is_url("nur ein text")


@patch("kessel.ingest._is_safe_url", return_value=(True, ""))
@patch("kessel.ingest.requests.get")
def test_ingest_url(mock_get: MagicMock, mock_safe_url: MagicMock) -> None:
    mock_response = MagicMock()
    encoded = b"<html><body><p>Python ist eine Programmiersprache.</p></body></html>"
    mock_response.url = "https://example.com/python"
    mock_response.iter_content = MagicMock(return_value=[encoded])
    mock_response.headers = {"Content-Type": "text/html"}
    mock_response.raise_for_status = MagicMock()
    mock_response.history = []
    mock_get.return_value = mock_response

    chunks = ingest_url("https://example.com/python")
    assert mock_safe_url.called
    assert len(chunks) >= 1
    assert chunks[0].source == "https://example.com/python"
    assert "Python" in chunks[0].content
