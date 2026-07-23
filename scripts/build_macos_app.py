#!/usr/bin/env python3
"""Build a standalone Kessel.app bundle for macOS."""

from __future__ import annotations

import plistlib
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

    # ChromaDB loads many runtime modules dynamically. Collect its submodules and
    # migrations, but explicitly leave server, CLI and test/development modules
    # out of the desktop bundle.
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
        "--collect-submodules",
        "chromadb",
        "--collect-data",
        "chromadb",
        "--exclude-module",
        "chromadb.app",
        "--exclude-module",
        "chromadb.cli",
        "--exclude-module",
        "chromadb.server",
        "--exclude-module",
        "chromadb.test",
        "--exclude-module",
        "mypy",
        "--exclude-module",
        "pytest",
        "--exclude-module",
        "uvicorn",
        "--add-data",
        f"{ROOT / 'src' / 'kessel' / 'icons'}:kessel/icons",
        "--add-data",
        f"{ROOT / 'assets' / 'app_icons'}:kessel/app_icons",
        "--add-data",
        f"{ROOT / 'assets' / 'fonts'}:kessel/fonts",
    ]
    for name in hidden_imports:
        cmd.extend(["--hidden-import", name])
    cmd.append(str(ENTRY))

    print("Building Kessel.app...")
    subprocess.run(cmd, check=True, cwd=ROOT)
    app_bundle = DIST / "Kessel.app"

    # --collect-data is required for Chroma's migrations, but it also copies
    # upstream notebooks and test fixtures that have no place in a release.
    for relative_path in (
        Path("Contents/Resources/chromadb/experimental"),
        Path("Contents/Resources/chromadb/test"),
    ):
        bundled_path = app_bundle / relative_path
        if bundled_path.exists():
            shutil.rmtree(bundled_path)

    info_plist = app_bundle / "Contents" / "Info.plist"
    with info_plist.open("rb") as handle:
        plist = plistlib.load(handle)
    plist["NSMicrophoneUsageDescription"] = (
        "Kessel uses the microphone only when you start local speech input."
    )
    with info_plist.open("wb") as handle:
        plistlib.dump(plist, handle)
    subprocess.run(
        ["codesign", "--force", "--deep", "--sign", "-", str(app_bundle)],
        check=True,
        cwd=ROOT,
    )
    print(f"Built: {DIST / 'Kessel.app'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
