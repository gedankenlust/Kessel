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

    # ChromaDB loads many submodules dynamically at runtime (e.g. the Rust API,
    # segment manager, SQLite backends, telemetry). Collect the whole package so
    # the frozen app does not fail with "No module named 'chromadb.xxx'".
    hidden_imports = [
        "ollama",
        "requests",
        "pydantic",
        "pydantic_settings",
    ]

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--windowed",
        "--icon",
        str(ROOT / "assets" / "app_icon.icns"),
        "--noconfirm",
        "--name",
        "Kessel",
        "--distpath",
        str(DIST),
        "--workpath",
        str(BUILD / "work"),
        "--specpath",
        str(BUILD),
        "--osx-bundle-identifier",
        "com.kessel.app",
        "--collect-all",
        "chromadb",
        "--add-data",
        f"{ROOT / 'src' / 'kessel' / 'icons'}:kessel/icons",
        "--add-data",
        f"{ROOT / 'assets' / 'fonts'}:kessel/fonts",
    ]
    for name in hidden_imports:
        cmd.extend(["--hidden-import", name])
    cmd.append(str(ENTRY))

    print("Building Kessel.app...")
    subprocess.run(cmd, check=True, cwd=ROOT)
    print(f"Built: {DIST / 'Kessel.app'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
