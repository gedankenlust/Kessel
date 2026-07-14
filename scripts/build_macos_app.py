#!/usr/bin/env python3
"""Build a standalone Kessel.app bundle for macOS."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
BUILD = ROOT / "build"
ENTRY = ROOT / "scripts" / "macos_app_entry.py"


def main() -> int:
    """Run PyInstaller to create Kessel.app."""
    if not ENTRY.exists():
        print(f"Entry script not found: {ENTRY}", file=sys.stderr)
        return 1

    # Clean previous build artifacts.
    if DIST.exists():
        shutil.rmtree(DIST)
    if BUILD.exists():
        shutil.rmtree(BUILD)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--windowed",
        "--noconfirm",
        "--name",
        "Kessel",
        "--distpath",
        str(DIST),
        "--workpath",
        str(BUILD / "work"),
        "--specpath",
        str(BUILD),
        "--hidden-import",
        "chromadb",
        "--hidden-import",
        "chromadb.config",
        "--hidden-import",
        "chromadb.api.segment",
        "--hidden-import",
        "ollama",
        "--hidden-import",
        "requests",
        "--hidden-import",
        "pydantic",
        "--hidden-import",
        "pydantic_settings",
        "--osx-bundle-identifier",
        "com.kessel.app",
        str(ENTRY),
    ]

    print("Building Kessel.app...")
    subprocess.run(cmd, check=True, cwd=ROOT)
    print(f"Built: {DIST / 'Kessel.app'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
