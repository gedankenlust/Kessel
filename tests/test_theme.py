"""Tests for the design tokens."""

import json
from pathlib import Path

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from kessel import theme
from kessel.buckets import TopicPoint
from kessel.topic_map import heat_of, mix

TOKENS = json.loads(
    (Path(__file__).resolve().parents[1] / "design-system" / "tokens.json").read_text("utf-8")
)
MODES = {"light": theme.LIGHT, "dark": theme.DARK}
READABLE = [
    *((text, area) for text in ("text", "textMuted") for area in ("bg", "surface", "tonal")),
    ("textSubtle", "bg"),
    ("textSubtle", "surface"),
    ("textSubtle", "tonal"),
    ("accent", "bg"),
    ("accent", "surface"),
    ("accent", "accentTint"),
    ("onAccent", "accentFill"),
    ("success", "successTint"),
    ("error", "errorTint"),
    ("error", "surface"),
    ("railText", "rail"),
    ("railIcon", "rail"),
    ("railAccent", "rail"),
]


def _luminance(color: str) -> float:
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


@pytest.mark.parametrize("mode", MODES)
def test_theme_uses_the_documented_tokens(mode: str) -> None:
    assert MODES[mode] == {name: token["value"] for name, token in TOKENS["color"][mode].items()}


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize(("text", "area"), READABLE)
def test_text_is_readable(mode: str, text: str, area: str) -> None:
    light, dark = sorted((_luminance(MODES[mode][name]) for name in (text, area)), reverse=True)
    assert (light + 0.05) / (dark + 0.05) >= 4.5


def test_all_fonts_are_bundled(qt_app: QApplication) -> None:
    assert {path.name for path in theme.fonts_dir().glob("*.ttf")} == set(theme._FONT_FILES)
    assert theme.register_fonts()


def test_larger_topics_glow_more() -> None:
    def points(*counts: int) -> list[TopicPoint]:
        return [TopicPoint(name=str(count), count=count, x=0.5, y=0.5) for count in counts]

    small, medium, large = heat_of(points(1, 10, 40))
    assert small == 0 < medium < large == 1
    assert heat_of(points(3, 3)) == [0, 0]
    assert heat_of([]) == []
    assert mix("#000000", "#FF8000", 0) == QColor("#000000")
    assert mix("#000000", "#FF8000", 1) == QColor("#FF8000")
