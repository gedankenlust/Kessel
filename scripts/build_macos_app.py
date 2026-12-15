#!/usr/bin/env python3
"""Build Kessel.app and a zip archive of it for macOS.

Usage: uv run --group build python scripts/build_macos_app.py [--output FOLDER]
"""

from __future__ import annotations

import argparse
import importlib.util
import platform
import plistlib
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from kessel import __version__  # noqa: E402

# ChromaDB loads many modules dynamically, so all of them are collected except its server,
# command line and tests.
_EXCLUDED_MODULES = (
    "chromadb.app",
    "chromadb.cli",
    "chromadb.server",
    "chromadb.test",
    "mypy",
    "pytest",
    "uvicorn",
)
_DATA = (
    (ROOT / "src" / "kessel" / "icons", "kessel/icons"),
    (ROOT / "assets" / "app_icons", "kessel/app_icons"),
    (ROOT / "assets" / "fonts", "kessel/fonts"),
)
_PLIST = {
    "CFBundleShortVersionString": __version__,
    "CFBundleVersion": __version__,
    "NSMicrophoneUsageDescription": (
        "Kessel uses the microphone only when you start local speech input."
    ),
}


def _write_neutral_sysconfig(folder: Path) -> None:
    """Copy Python's build settings without the paths of this computer.

    Python installed by uv records its location in the home folder, user name included.
    """
    name = sysconfig._get_sysconfigdata_name()  # type: ignore[attr-defined]
    spec = importlib.util.find_spec(name)
    if spec is None or spec.origin is None:
        raise RuntimeError(f"{name} not found")
    text = Path(spec.origin).read_text(encoding="utf-8").replace(str(Path.home()), "/home")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.py").write_text(text, encoding="utf-8")


def _check_for_private_paths(bundle: Path) -> None:
    """Fail if anything in the app mentions the home folder of this computer."""
    from PyInstaller.archive.readers import CArchiveReader

    home = str(Path.home()).encode()
    found = [str(f) for f in bundle.rglob("*") if f.is_file() and home in f.read_bytes()]
    archive = CArchiveReader(str(bundle / "Contents" / "MacOS" / "Kessel"))
    for name in archive.toc:
        if name.startswith("PYZ"):
            modules = archive.open_embedded_archive(name)
            found += [m for m in modules.toc if home in (modules.extract(m, raw=True) or b"")]
        elif home in archive.extract(name):
            found.append(name)
    if found:
        raise RuntimeError("The app contains private paths: " + ", ".join(found))


def _run_pyinstaller(output: Path) -> None:
    work = ROOT / "build"
    _write_neutral_sysconfig(work / "neutral")
    command = [sys.executable, "-m", "PyInstaller", "--windowed", "--noconfirm", "--clean"]
    command += ["--name", "Kessel", "--osx-bundle-identifier", "com.kessel.app"]
    command += ["--icon", str(ROOT / "assets" / "app_icon.icns")]
    command += ["--distpath", str(output)]
    command += ["--workpath", str(work / "work"), "--specpath", str(work)]
    command += ["--collect-submodules", "chromadb", "--collect-data", "chromadb"]
    command += ["--paths", str(work / "neutral")]
    for module in _EXCLUDED_MODULES:
        command += ["--exclude-module", module]
    for source, target in _DATA:
        command += ["--add-data", f"{source}:{target}"]
    command.append(str(ROOT / "scripts" / "macos_app_entry.py"))
    subprocess.run(command, check=True, cwd=ROOT)


def _finish_bundle(bundle: Path) -> None:
    # ChromaDB's data files include notebooks and test fixtures that the app never needs.
    for name in ("experimental", "test"):
        shutil.rmtree(bundle / "Contents" / "Resources" / "chromadb" / name, ignore_errors=True)

    info = bundle / "Contents" / "Info.plist"
    with info.open("rb") as handle:
        plist = plistlib.load(handle)
    plist.update(_PLIST)
    with info.open("wb") as handle:
        plistlib.dump(plist, handle)
    # Changing the bundle breaks its signature, so it is signed again (ad hoc).
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(bundle)], check=True)


def main() -> int:
    """Build the app bundle and the archive."""
    parser = argparse.ArgumentParser(description="Build Kessel.app for macOS.")
    parser.add_argument("--output", type=Path, default=ROOT / "dist", help="target folder")
    output = parser.parse_args().output.resolve()
    if sys.platform != "darwin":
        print("Kessel.app can only be built on macOS.", file=sys.stderr)
        return 1

    _run_pyinstaller(output)
    bundle = output / "Kessel.app"
    _finish_bundle(bundle)
    _check_for_private_paths(bundle)
    shutil.rmtree(output / "Kessel", ignore_errors=True)  # PyInstaller's unbundled copy.

    archive = output / f"Kessel-{__version__}-macOS-{platform.machine()}.zip"
    archive.unlink(missing_ok=True)
    subprocess.run(
        ["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(bundle), str(archive)],
        check=True,
    )
    print(f"Built {bundle}\nBuilt {archive}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
