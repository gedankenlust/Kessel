"""Tests for the check that keeps private data out of the repository."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_PATH = Path(__file__).parents[1] / "scripts" / "check_privacy.py"
_SPEC = importlib.util.spec_from_file_location("check_privacy", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
check_privacy = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(check_privacy)

# Written in pieces, so that the check does not stumble over its own tests.
_AT = "@"


@pytest.mark.parametrize(
    ("line", "kind"),
    [
        ("/Us" + "ers/petra/Documents/tax.pdf", "home folder"),
        ("C:\\Us" + "ers\\Petra\\file", "home folder"),
        ("/ho" + "me/petra/x", "home folder"),
        (f"petra{_AT}mail.test-provider.de", "email address"),
        ("ghp" + "_" + "a1" * 18, "access key"),
        ("-----BEGIN OPENSSH " + "PRIVATE KEY-----", "private key"),
        ("Built on Petras-MacBook today", "your name or your computer's name"),
    ],
)
def test_private_data_is_found(line: str, kind: str) -> None:
    content = f"harmless\n{line}\n".encode()
    assert (2, kind) in list(check_privacy.find_problems(content, [b"petras-macbook"]))


@pytest.mark.parametrize(
    "line",
    [
        "/Us" + "ers/me/notes and ~/Documents",
        f"someone{_AT}example.com",
        f"1234+name{_AT}users.noreply.github.com",
        f"noreply{_AT}company.com",
        "@pytest.fixture and actions/checkout@v7",
        "petras-macbooks",
    ],
)
def test_harmless_text_is_ignored(line: str) -> None:
    assert list(check_privacy.find_problems(line.encode(), [b"petras-macbook"])) == []


def test_commit_with_private_data_is_stopped(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()

    def git(*arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *arguments], cwd=repository, capture_output=True, text=True, check=False
        )

    git("init")
    git("config", "user.name", "someone")
    git("config", "user.email", f"1+someone{_AT}users.noreply.github.com")
    (repository / "scripts").mkdir()
    (repository / "scripts" / "check_privacy.py").write_text(_PATH.read_text())
    git("config", "core.hooksPath", str(_PATH.parents[1] / ".githooks"))

    (repository / "library.db").write_text("x")
    git("add", "-A")
    stopped = git("commit", "-m", "First")
    assert stopped.returncode != 0
    assert "library.db" in stopped.stdout + stopped.stderr

    git("rm", "--cached", "library.db")
    assert git("commit", "-m", f"Ask petra{_AT}mail.test-provider.de").returncode != 0
    accepted = git("commit", "-m", "First")
    assert accepted.returncode == 0, accepted.stdout + accepted.stderr
