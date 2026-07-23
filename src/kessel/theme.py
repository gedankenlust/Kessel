"""Kessel design system v2.1 — Editorial Warm (Creme-Papier, Terracotta, Fraunces).

Source of truth: design-system/tokens.json + design-system/DESIGN.md.
Ein Akzent (#C05A2E / Dark #E08A5C), warme Neutrals, Radien 8–12 px,
Haarlinien statt Schatten, keine Gradients. Schriften: Fraunces (Headings)
+ Archivo (Funktionales), beide gebündelt. Signature: der Kessel köchelt.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QWidget

FONT_FAMILY = "Archivo"
SERIF_FAMILY = "Fraunces"
# QSS-Stacks: gebündelte Fonts zuerst, sauberer System-Fallback falls Dateien fehlen.
FAMILY_STACK = '"Archivo", "Helvetica Neue", Arial, sans-serif'
SERIF_STACK = '"Fraunces", Georgia, serif'

# Letterspacing-Mapping (Qt) laut DESIGN.md §5 — nur Archivo-Labels/Buttons.
TRACK_HEADLINE = 98  # −0,02 em (nur Sans-Headlines; Fraunces ohne Tracking)
TRACK_SECTION = 99
TRACK_LABEL = 109  # +0,09 em → PercentageSpacing 109

# Aktiv-Zustand auf der Sidebar (immer Tinte → immer der Dark-Akzent).
RAIL_ACTIVE = "#E08A5C"


def _shade(hex_color: str, factor: float) -> str:
    """Dunkelt (<1) oder hellt (>1) einen #RRGGBB-Wert deterministisch ab."""
    h = hex_color.lstrip("#")
    channels = [min(255, max(0, round(int(h[i : i + 2], 16) * factor))) for i in (0, 2, 4)]
    return "#{:02X}{:02X}{:02X}".format(*channels)


def _base_light() -> dict[str, str]:
    return {
        # Flächen — warmes Creme-Papier
        "bg": "#F7F2EB",
        "surface": "#FFFDF9",
        "tonal": "#F0E8DC",
        "tonalHover": "#E8DDCE",
        "surfaceHover": "#F0E8DC",  # Alias (alt) → tonal
        # Text
        "text": "#221A14",
        "textMuted": "#6E5F52",
        "textSubtle": "#A08E7E",
        # Linien
        "hairline": "#E5DACB",
        "border": "#E5DACB",  # Alias (alt) → hairline
        # Akzent Terracotta
        "accent": "#C05A2E",
        "accentHover": "#A64A24",
        "primary": "#C05A2E",  # Alias (alt) → accent
        "primaryHover": "#A64A24",  # Alias (alt) → accentHover
        "accentFill": "#A64A24",
        "accentFillHover": "#8F3E1E",
        "onAccent": "#FFFFFF",
        "accentTint": "#F5E2D6",
        "borderFocus": "#C05A2E",  # Alias (alt) → accent
        # Semantik (nur Status, warm-gedeckt)
        "success": "#5A7A4A",
        "successTint": "#E6EBDF",
        "error": "#B3402F",
        "errorHover": _shade("#B3402F", 0.85),
        "errorTint": "#F5E4E0",
        # Sidebar (immer warme Tinte, identisch in beiden Themes)
        "rail": "#1C1410",
        "railText": "#F7F0E8",
        "railIcon": "#CBBCAF",
        "overlayShadow": "rgba(34,26,20,0.12)",
    }


def _base_dark() -> dict[str, str]:
    return {
        "bg": "#171210",
        "surface": "#201914",
        "tonal": "#2A211A",
        "tonalHover": "#332920",
        "surfaceHover": "#2A211A",
        "text": "#F5EDE4",
        "textMuted": "#C4B5A6",
        "textSubtle": "#8E7F70",
        "hairline": "#3A2C21",
        "border": "#3A2C21",
        "accent": "#E08A5C",
        "accentHover": "#EBA077",
        "primary": "#E08A5C",
        "primaryHover": "#EBA077",
        "accentFill": "#A64A24",  # bleibt dunkel (Kontrast auf Weiß)
        "accentFillHover": "#C05A2E",  # Hover hellt auf
        "onAccent": "#FFFFFF",
        "accentTint": "#3A2418",
        "borderFocus": "#E08A5C",
        "success": "#8FA876",
        "successTint": "#232A1B",
        "error": "#D06048",
        "errorHover": _shade("#D06048", 1.1),
        "errorTint": "#331C18",
        "rail": "#1C1410",
        "railText": "#F7F0E8",
        "railIcon": "#CBBCAF",
        "overlayShadow": "rgba(0,0,0,0.45)",
    }


LIGHT = _base_light()
DARK = _base_dark()

_FONT_FILES = (
    "Archivo-Regular.ttf",
    "Archivo-Medium.ttf",
    "Archivo-SemiBold.ttf",
    "Archivo-Bold.ttf",
    "Archivo-ExtraBold.ttf",
    "Archivo-Italic.ttf",
    "Fraunces-Regular.ttf",
    "Fraunces-Medium.ttf",
    "Fraunces-SemiBold.ttf",
    "Fraunces-Bold.ttf",
    "Fraunces-Italic.ttf",
)


def _font_candidates() -> list[Path]:
    """Mögliche Font-Verzeichnisse: Dev-Checkout und PyInstaller-Varianten."""
    candidates = [Path(__file__).resolve().parents[2] / "assets" / "fonts"]
    if getattr(sys, "frozen", False):
        meipass = Path(sys._MEIPASS)  # type: ignore[attr-defined]
        candidates += [
            meipass / "kessel" / "fonts",
            meipass.parent / "Resources" / "kessel" / "fonts",
            Path(sys.executable).parent.parent / "Resources" / "kessel" / "fonts",
        ]
    return candidates


def fonts_dir() -> Path:
    """Erstes existierendes Font-Verzeichnis (Dev wie Bundle)."""
    for candidate in _font_candidates():
        if candidate.is_dir():
            return candidate
    return _font_candidates()[0]


def register_fonts() -> bool:
    """Registriert die gebündelten TTFs (Archivo + Fraunces). True, wenn ≥1 klappt."""
    debug = os.environ.get("KESSEL_FONT_DEBUG") == "1"
    registered = 0
    for name in _FONT_FILES:
        path = fonts_dir() / name
        ok = path.exists() and QFontDatabase.addApplicationFont(str(path)) >= 0
        registered += 1 if ok else 0
        if debug:
            print(f"[fonts] {'OK ' if ok else 'FEHLT'} {path}", file=sys.stderr)
    return registered > 0


def app_font() -> QFont:
    """App-Font: Archivo mit System-Fallback (Fallback nur, wenn Dateien fehlen)."""
    font = QFont()
    if sys.platform == "darwin":
        font.setFamilies(
            [FONT_FAMILY, ".AppleSystemUIFont", "Helvetica Neue", "Arial", "sans-serif"]
        )
    else:
        font.setFamilies([FONT_FAMILY, "Segoe UI", "Helvetica Neue", "Arial", "sans-serif"])
    font.setPointSize(13)
    font.setStyleHint(QFont.StyleHint.SansSerif)
    return font


def set_tracking(widget: QWidget, percent: int) -> None:
    """Letterspacing via QFont (QSS kann kein letter-spacing)."""
    font = widget.font()
    font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, percent)
    widget.setFont(font)


def set_tabular_nums(widget: QWidget) -> None:
    """Tabellarische Ziffern für Zähler/Stats (OpenType tnum, Qt ≥ 6.7)."""
    import contextlib

    font = widget.font()
    with contextlib.suppress(AttributeError, ValueError, TypeError):
        font.setFeature(QFont.Tag("tnum"), 1)  # Älteres Qt: bleibt proportional.
    widget.setFont(font)


def _parse_rgba(value: str) -> QColor:
    """rgba(r,g,b,a)-String aus den Tokens → QColor."""
    inner = value.strip().removeprefix("rgba(").removesuffix(")")
    parts = [p.strip() for p in inner.split(",")]
    r, g, b = (int(parts[i]) for i in range(3))
    a = round(float(parts[3]) * 255)
    return QColor(r, g, b, a)


def add_overlay_shadow(widget: QWidget, dark: bool) -> None:
    """Overlay-Schatten (Token overlayShadow) — NUR für Toasts/Dialogs/Popover."""
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(24)
    effect.setColor(_parse_rgba((DARK if dark else LIGHT)["overlayShadow"]))
    effect.setOffset(0, 4)
    widget.setGraphicsEffect(effect)


def stylesheet(dark: bool) -> str:
    """Komplettes App-Stylesheet nach design-system/DESIGN.md §5 (v2.1)."""
    c = DARK if dark else LIGHT
    return f"""
* {{
    font-family: {FAMILY_STACK};
}}
QMainWindow {{ background-color: {c["bg"]}; }}
QWidget {{ background-color: transparent; color: {c["text"]}; }}

KesselWindow #mainContent {{ background-color: {c["bg"]}; }}

/* ---------- Sidebar — eine Spalte, immer warme Tinte (#1C1410) ---------- */
QFrame#sidebarFrame {{
    background-color: {c["rail"]};
    border: none;
    border-right: 1px solid {c["hairline"]};
}}
QLabel#sidebarTitle {{
    color: {c["railText"]};
    font-family: {SERIF_STACK};
    font-size: 17px;
    font-weight: 600;
}}
QLabel#sidebarSubtitle {{
    color: {c["railIcon"]};
    font-size: 12px;
}}
QFrame#sidebarRule {{
    background-color: rgba(247, 240, 232, 0.12);
    border: none;
    max-height: 1px;
}}
QPushButton#navButton, QPushButton#navAction {{
    background-color: transparent;
    color: {c["railIcon"]};
    border: none;
    border-left: 2px solid transparent;
    padding: 0px 16px;
    font-size: 13px;
    text-align: left;
}}
QPushButton#navButton:hover, QPushButton#navAction:hover,
QPushButton#navButton:focus, QPushButton#navAction:focus {{
    background-color: rgba(247, 240, 232, 0.06);
    color: {c["railText"]};
}}
QPushButton#navButton:checked {{
    background-color: rgba(247, 240, 232, 0.08);
    border-left: 2px solid {RAIL_ACTIVE};
    color: {c["railText"]};
    font-weight: 600;
}}

/* ---------- Drop-Overlay ---------- */
KesselWindow #dropOverlay {{
    background-color: rgba(192, 90, 46, 0.08);
    border: 2px dashed {c["accent"]};
    border-radius: 12px;
}}
KesselWindow #dropOverlay QLabel {{
    color: {c["accent"]};
    font-family: {SERIF_STACK};
    font-size: 26px;
    font-weight: 600;
}}

/* ---------- Header ---------- */
KesselWindow #headerFrame {{
    background-color: {c["bg"]};
    border-bottom: 1px solid {c["hairline"]};
}}
KesselWindow #headerPageTitle {{
    color: {c["text"]};
    font-family: {SERIF_STACK};
    font-size: 30px;
    font-weight: 600;
}}
KesselWindow #headerPageSubtitle {{
    color: {c["textMuted"]};
    font-size: 13px;
}}

/* ---------- Cards — flach, Haarlinie, rund, kein Schatten ---------- */
QFrame#card, QFrame#cardElevated, QFrame#metricCard, QFrame#resultCard, QFrame#topicCard {{
    background-color: {c["surface"]};
    border: 1px solid {c["hairline"]};
    border-radius: 12px;
}}
QFrame#resultCard:hover, QFrame#topicCard:hover {{
    border: 1px solid {c["accent"]};
}}
QFrame#resultCard:focus, QFrame#topicCard:focus {{
    border: 2px solid {c["accent"]};
}}
QFrame#chatHistoryEmpty {{
    background-color: transparent;
    border: none;
}}

/* ---------- Danger-Zone ---------- */
QFrame#dangerCard {{
    background-color: {c["errorTint"]};
    border: none;
    border-left: 2px solid {c["error"]};
    border-radius: 12px;
}}
QLabel#dangerTitle {{
    color: {c["error"]};
    font-size: 11px;
    font-weight: 700;
}}
QPushButton#dangerButton {{
    background-color: {c["error"]};
    color: {c["onAccent"]};
    border: 2px solid transparent;
    border-radius: 10px;
    padding: 10px 20px;
    font-weight: 700;
    font-size: 12px;
}}
QPushButton#dangerButton:hover {{
    background-color: {c["errorHover"]};
}}
QPushButton#dangerButton:focus {{
    border: 2px solid {c["text"]};
}}

/* ---------- Badges ---------- */
QFrame#badge {{
    background-color: {c["accentTint"]};
    color: {c["accent"]};
    border: none;
    border-radius: 8px;
    padding: 2px 8px;
}}
QFrame#badgeSecondary {{
    background-color: {c["tonal"]};
    color: {c["textMuted"]};
    border: none;
    border-radius: 8px;
    padding: 2px 8px;
}}
QFrame#badgeAccent {{
    background-color: {c["accentTint"]};
    color: {c["accent"]};
    border: none;
    border-radius: 8px;
    padding: 2px 8px;
}}

/* ---------- Toasts (echte Overlays: einziger Schatten) ---------- */
QFrame#toast {{
    background-color: {c["surface"]};
    border: 1px solid {c["hairline"]};
    border-radius: 12px;
}}
QFrame#toastSuccess {{
    background-color: {c["successTint"]};
    border: 1px solid {c["hairline"]};
    border-left: 2px solid {c["success"]};
    border-radius: 12px;
}}
QFrame#toastError {{
    background-color: {c["errorTint"]};
    border: 1px solid {c["hairline"]};
    border-left: 2px solid {c["error"]};
    border-radius: 12px;
}}
QLabel#toastText {{ color: {c["text"]}; font-size: 13px; font-weight: 600; }}
QLabel#toastTextSuccess {{ color: {c["success"]}; font-size: 13px; font-weight: 600; }}
QLabel#toastTextError {{ color: {c["error"]}; font-size: 13px; font-weight: 600; }}

/* ---------- Buttons ---------- */
QPushButton {{
    background-color: {c["accentFill"]};
    color: {c["onAccent"]};
    border: 2px solid transparent;
    border-radius: 10px;
    padding: 10px 20px;
    font-weight: 700;
    font-size: 12px;
}}
QPushButton:hover {{ background-color: {c["accentFillHover"]}; }}
QPushButton:pressed {{ background-color: {c["accentFill"]}; }}
QPushButton:focus {{ border: 2px solid {c["accent"]}; }}
QPushButton:disabled {{
    background-color: {c["tonal"]};
    color: {c["textSubtle"]};
}}

QPushButton#secondary {{
    background-color: transparent;
    color: {c["text"]};
    border: 1px solid {c["hairline"]};
    padding: 11px 21px;
}}
QPushButton#secondary:hover {{
    background-color: {c["tonal"]};
}}
QPushButton#secondary:focus {{
    border: 2px solid {c["accent"]};
    padding: 10px 20px;
}}
QPushButton#secondary:disabled {{
    color: {c["textSubtle"]};
    border-color: {c["hairline"]};
}}

QPushButton#ghost {{
    background-color: transparent;
    color: {c["textMuted"]};
    border: 2px solid transparent;
    padding: 8px 10px;
}}
QPushButton#ghost:hover {{
    color: {c["accent"]};
}}
QPushButton#ghost:focus {{
    color: {c["accent"]};
    border: 2px solid {c["accent"]};
}}

QPushButton#expandToggle {{
    background-color: transparent;
    color: {c["accent"]};
    border: none;
    padding: 0px;
    min-height: 0px;
    font-size: 12px;
    font-weight: 600;
    text-align: left;
}}
QPushButton#expandToggle:hover {{ color: {c["accentHover"]}; }}

/* ---------- Inputs — filled tonal, Fokus = Akzent-Rahmen ---------- */
QLineEdit, QTextEdit, QSpinBox, QComboBox {{
    background-color: {c["tonal"]};
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 10px 12px;
    min-height: 34px;
    color: {c["text"]};
    font-size: 14px;
    selection-background-color: {c["accent"]};
    selection-color: {c["onAccent"]};
}}
QLineEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus {{
    background-color: {c["surface"]};
    border: 1px solid {c["accent"]};
}}

QFrame#composerFrame {{
    background-color: {c["tonal"]};
    border: 1px solid {c["hairline"]};
    border-radius: 12px;
}}
QTextEdit#chatComposerInput {{
    background-color: transparent;
    border: 1px solid transparent;
    min-height: 34px;
}}
QTextEdit#chatComposerInput:focus {{
    background-color: {c["surface"]};
    border: 1px solid {c["accent"]};
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    background-color: {c["surface"]};
    border: 1px solid {c["hairline"]};
    color: {c["text"]};
    selection-background-color: {c["tonal"]};
    selection-color: {c["text"]};
}}

/* ---------- Labels ---------- */
QLabel {{ color: {c["textMuted"]}; }}
QLabel#hintLabel {{ color: {c["textSubtle"]}; font-size: 12px; }}
QLabel#statusLabel {{ color: {c["textMuted"]}; font-size: 13px; font-weight: 600; }}
QLabel#emptyTitle {{
    color: {c["text"]};
    font-family: {SERIF_STACK};
    font-size: 30px;
    font-weight: 600;
}}
QLabel#emptySubtitle {{ color: {c["textMuted"]}; font-size: 14px; }}
QLabel#metricValue {{ color: {c["text"]}; font-size: 30px; font-weight: 700; }}
QLabel#metricLabel {{ color: {c["textSubtle"]}; font-size: 11px; font-weight: 600; }}
QLabel#resultPreview {{ color: {c["textMuted"]}; font-size: 13px; }}
QLabel#topicName {{
    color: {c["text"]};
    font-family: {SERIF_STACK};
    font-size: 20px;
    font-weight: 600;
}}
QLabel#topicCount {{ color: {c["textMuted"]}; font-size: 12px; }}
QLabel#typingIndicator {{
    color: {c["textSubtle"]};
    font-family: {SERIF_STACK};
    font-style: italic;
    font-size: 15px;
}}
QLabel#spinnerDot {{ background-color: {c["accent"]}; }}

/* ---------- Chat-Bubbles (Preview: user = tonal, assistant = surface+Haarlinie) ---------- */
QFrame#chatBubbleUser {{
    background-color: {c["tonal"]};
    border: none;
    border-radius: 12px;
}}
QFrame#chatBubbleAssistant {{
    background-color: {c["surface"]};
    border: 1px solid {c["hairline"]};
    border-radius: 12px;
}}
QLabel#chatBubbleText {{ color: {c["text"]}; font-size: 14px; }}
QLabel#sourceChip, QPushButton#sourceChip {{
    background-color: {c["accentTint"]};
    color: {c["accent"]};
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#sourceChip:hover {{ border-color: {c["accent"]}; }}
QPushButton#sourceChip:focus {{ border: 2px solid {c["accent"]}; }}
QLabel#knowledgeBadge {{
    background-color: {c["tonal"]};
    color: {c["textMuted"]};
    border: 1px solid {c["hairline"]};
    border-radius: 8px;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 600;
}}

QDialog {{ background-color: {c["bg"]}; }}

/* ---------- Scrollbars ---------- */
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 0px;
}}
QScrollBar::handle:vertical {{
    background: {c["hairline"]};
    min-height: 32px;
    border-radius: 5px;
}}
QScrollBar::handle:vertical:hover {{ background: {c["textSubtle"]}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}

QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 0px;
}}
QScrollBar::handle:horizontal {{
    background: {c["hairline"]};
    min-width: 32px;
    border-radius: 5px;
}}
QScrollBar::handle:horizontal:hover {{ background: {c["textSubtle"]}; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; }}

QScrollArea {{ border: none; }}

/* ---------- Tabs — Text-Tabs mit Akzent-Grundlinie ---------- */
QTabWidget::pane {{
    border: none;
    border-top: 1px solid {c["hairline"]};
    background-color: transparent;
}}
QTabBar::tab {{
    background-color: transparent;
    color: {c["textMuted"]};
    padding: 10px 16px;
    margin-right: 4px;
    border-bottom: 2px solid transparent;
    font-size: 13px;
    font-weight: 600;
}}
QTabBar::tab:selected {{
    color: {c["accent"]};
    border-bottom: 2px solid {c["accent"]};
}}
QTabBar::tab:hover:!selected {{
    background-color: {c["tonal"]};
    color: {c["text"]};
}}

/* ---------- File Drop Zone ---------- */
QFrame#fileDropZone {{
    border: 2px dashed {c["hairline"]};
    border-radius: 12px;
    background-color: {c["surface"]};
}}
QFrame#fileDropZone:hover {{
    border-color: {c["accent"]};
    background-color: {c["tonal"]};
}}

/* ---------- Tooltips — Tinte ---------- */
QToolTip {{
    background-color: {c["rail"]};
    color: {c["railText"]};
    border: none;
    border-radius: 8px;
    padding: 6px 8px;
    font-size: 12px;
}}
"""
