#!/usr/bin/env python3
"""Build a modern macOS ICNS file from one square PNG source."""

from __future__ import annotations

import struct
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "assets" / "app_icons" / "macos-default.png"
OUTPUT = ROOT / "assets" / "app_icon.icns"
ICON_TYPES = {
    16: b"icp4",
    32: b"icp5",
    64: b"icp6",
    128: b"ic07",
    256: b"ic08",
    512: b"ic09",
    1024: b"ic10",
}


def _png_for_size(source: Path, size: int, destination: Path) -> bytes:
    """Resize with the macOS image tool and return the PNG payload."""
    subprocess.run(
        ["sips", "-z", str(size), str(size), str(source), "--out", str(destination)],
        check=True,
        capture_output=True,
    )
    return destination.read_bytes()


def main() -> int:
    """Write an ICNS container with modern PNG-backed icon entries."""
    if not SOURCE.is_file():
        raise FileNotFoundError(SOURCE)

    entries: list[bytes] = []
    with tempfile.TemporaryDirectory(prefix="kessel-icon-") as temp_dir:
        temp = Path(temp_dir)
        for size, icon_type in ICON_TYPES.items():
            payload = _png_for_size(SOURCE, size, temp / f"icon-{size}.png")
            entries.append(icon_type + struct.pack(">I", len(payload) + 8) + payload)

    body = b"".join(entries)
    OUTPUT.write_bytes(b"icns" + struct.pack(">I", len(body) + 8) + body)
    print(f"Built {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
