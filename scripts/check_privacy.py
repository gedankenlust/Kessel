"""Keep personal data and secrets out of this public repository.

Looks for home folders, email addresses, access keys, databases and the like. On your own
computer it also looks for your computer's name and your own name, without storing them anywhere.

    python scripts/check_privacy.py              # every tracked file
    python scripts/check_privacy.py --staged     # what the next commit would add
    python scripts/check_privacy.py --message F  # a commit message
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import socket
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path, PurePosixPath

# Folder names that stand for "some user" in documentation and tests.
_PLACEHOLDER_USERS = {"me", "name", "runner", "shared", "someone", "user", "username", "you"}
_PUBLIC_EMAIL_DOMAINS = {"example.com", "example.org", "example.net", "users.noreply.github.com"}

_HOME = re.compile(rb"(?:/Users/|/home/|[A-Za-z]:\\{1,2}Users\\{1,2})([A-Za-z0-9._-]+)")
_EMAIL = re.compile(rb"(?<![\w.+-])(?!noreply@)[\w.+-]+@((?:[\w-]+\.)+[A-Za-z]{2,})\b")
_SECRETS = {
    "private key": re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "access key": re.compile(
        rb"\b(?:gh[oprsu]_\w{30,}|github_pat_\w{30,}|sk-[\w-]{20,}|hf_[A-Za-z]{30,}"
        rb"|AKIA[0-9A-Z]{16}|xox[abpr]-[\w-]{20,})"
    ),
}
_PRIVATE_FILES = re.compile(
    r"(^|/)(\.env(\..*)?|\.DS_Store|config\.toml)$|\.(db|sqlite3?|log|pem|key|zip|bundle)$"
)
# Compressed pictures and fonts contain any short sequence of letters sooner or later. Only
# readable text, such as the path a screenshot tool leaves behind, is worth a look.
_BINARY_FILES = {".icns", ".png", ".ttf"}


def _git(*arguments: str) -> bytes:
    return subprocess.run(["git", *arguments], check=True, capture_output=True).stdout


def _own_names() -> list[bytes]:
    """Return names that identify the person or computer running this check."""
    names = {socket.gethostname().split(".")[0]}
    try:
        import pwd

        names.add(pwd.getpwnam(getpass.getuser()).pw_gecos.split(",")[0])
    except (ImportError, KeyError, OSError):
        pass
    # Short names are ordinary words too often.
    return [name.encode() for name in names if len(name) >= 6]


def find_problems(content: bytes, own_names: list[bytes]) -> Iterator[tuple[int, str]]:
    """Yield the line number and the kind of everything that looks private."""
    for number, line in enumerate(content.splitlines(), start=1):
        for match in _HOME.finditer(line):
            if match[1].decode().lower() not in _PLACEHOLDER_USERS:
                yield number, "home folder"
        for match in _EMAIL.finditer(line):
            if match[1].decode().lower() not in _PUBLIC_EMAIL_DOMAINS:
                yield number, "email address"
        for kind, pattern in _SECRETS.items():
            if pattern.search(line):
                yield number, kind
        for name in own_names:
            if re.search(rb"(?<!\w)" + re.escape(name) + rb"(?!\w)", line, re.IGNORECASE):
                yield number, "your name or your computer's name"


def _check_files(staged: bool, own_names: list[bytes]) -> list[str]:
    listing = ["diff", "--cached", "--name-only", "--diff-filter=d"] if staged else ["ls-files"]
    problems = []
    for name in _git(*listing, "-z").decode().split("\0"):
        if not name:
            continue
        if _PRIVATE_FILES.search(name):
            problems.append(f"{name}: this kind of file does not belong into the repository")
            continue
        content = _git("show", f":{name}")
        if PurePosixPath(name).suffix in _BINARY_FILES:
            content = b"\n".join(re.findall(rb"[\x20-\x7e]{12,}", content))
        problems += [
            f"{name}:{number}: {kind}" for number, kind in find_problems(content, own_names)
        ]
    return problems


def _check_author() -> list[str]:
    """Commits are public including the address of their author."""
    identity = _git("var", "GIT_AUTHOR_IDENT")
    if any(kind == "email address" for _, kind in find_problems(identity, [])):
        return ["git user.email: use your noreply address from the GitHub settings instead"]
    return []


def main() -> int:
    """Run the check and return the exit code."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--staged", action="store_true", help="check the next commit only")
    group.add_argument("--message", type=Path, help="check a commit message")
    arguments = parser.parse_args()

    # Names of a build server are not private and would only cause false alarms.
    own_names = [] if os.environ.get("CI") else _own_names()
    if arguments.message:
        content = arguments.message.read_bytes()
        found = find_problems(content, own_names)
        problems = [f"commit message:{number}: {kind}" for number, kind in found]
    else:
        problems = _check_files(arguments.staged, own_names)
        if arguments.staged:
            problems += _check_author()
    # The finding itself is not printed, because build logs are public, too.
    print("\n".join(problems) if problems else "No private data found.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
