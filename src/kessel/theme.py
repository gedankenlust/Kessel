"""Kessel design system v2 — Editorial-Brutalismus (Tinte, Papier, Burgund).

Source of truth: design-system/tokens.json + design-system/DESIGN.md.
Ein Akzent (#A62639 / Dark #E0556B), tintenschwarze Neutrals, Radius 0,
Tiefe nur über Farbzonen + 1-px-Haarlinien. Schrift: Archivo (gebündelt).
"""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QWidget

FONT_FAMILY = "Archivo"
# QSS-Stack: Archivo zuerst, sauberer System-Fallback falls Dateien fehlen.
FAMILY_STACK = '"Archivo", "Helvetica Neue", Arial, sans-serif'

# Letterspacing-Mapping (Qt) laut DESIGN.md §5.
TRACK_HEADLINE = 98  # −0,02 em → PercentageSpacing 98
TRACK_SECTION = 99  # −0,01 em → PercentageSpacing 99
TRACK_LABEL = 109  # +0,09 em → PercentageSpacing 109

# Aktiv-Zustand auf der Rail (immer Tinte → immer der Dark-Akzent).
RAIL_ACTIVE = "#E0556B"

_GRADIENT_STOPS = "stop:0 #A62639, stop:0.55 #5E1220, stop:1 #1A0B0E"


def _shade(hex_color: str, factor: float) -> str:
    """Dunkelt (<1) oder hellt (>1) einen #RRGGBB-Wert deterministisch ab."""
    h = hex_color.lstrip("#")
    channels = [min(255, max(0, round(int(h[i : i + 2], 16) * factor))) for i in (0, 2, 4)]
    return "#{:02X}{:02X}{:02X}".format(*channels)


def _base_light() -> dict[str, str]:
    return {
        # Flächen
        "bg": "#F5F1EE",
        "surface": "#FFFFFF",
        "tonal": "#ECE5E1",
        "tonalHover": "#E4DBD6",
        "surfaceHover": "#ECE5E1",  # Alias (alt) → tonal
        # Text
        "text": "#191314",
        "textMuted": "#6E6265",
        "textSubtle": "#9A8F92",
        # Linien
        "hairline": "#E0D8D3",
        "border": "#E0D8D3",  # Alias (alt) → hairline
        # Akzent
        "accent": "#A62639",
        "accentHover": "#8C1F30",
        "primary": "#A62639",  # Alias (alt) → accent
        "primaryHover": "#8C1F30",  # Alias (alt) → accentHover
        "accentFill": "#A62639",
        "accentFillHover": "#8C1F30",
        "onAccent": "#FFFFFF",
        "accentTint": "#F3E4E6",
        "borderFocus": "#A62639",  # Alias (alt) → accent
        # Semantik (nur Status)
        "success": "#2F7D4F",
        "successTint": "#E4EFE7",
        "error": "#B3402F",
        "errorHover": _shade("#B3402F", 0.85),
        "errorTint": "#F5E4E0",
        # Rail (immer Tinte, identisch in beiden Themes)
        "rail": "#141011",
        "railText": "#F4EEEF",
        "railIcon": "#8A7E81",
        "overlayShadow": "rgba(25,19,20,0.10)",
    }


def _base_dark() -> dict[str, str]:
    return {
        "bg": "#100D0E",
        "surface": "#191415",
        "tonal": "#221B1D",
        "tonalHover": "#2A2124",
        "surfaceHover": "#221B1D",
        "text": "#F4EEEF",
        "textMuted": "#B0A4A7",
        "textSubtle": "#7E7477",
        "hairline": "#2C2426",
        "border": "#2C2426",
        "accent": "#E0556B",
        "accentHover": "#EA7184",
        "primary": "#E0556B",
        "primaryHover": "#EA7184",
        "accentFill": "#A62639",  # bleibt Burgund
        "accentFillHover": "#C02B40",
        "onAccent": "#FFFFFF",
        "accentTint": "#33191F",
        "borderFocus": "#E0556B",
        "success": "#4C9A6B",
        "successTint": "#1A2A20",
        "error": "#D06048",
        "errorHover": _shade("#D06048", 1.1),
        "errorTint": "#331C18",
        "rail": "#141011",
        "railText": "#F4EEEF",
        "railIcon": "#8A7E81",
        "overlayShadow": "rgba(0,0,0,0.50)",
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
    """Registriert die gebündelten Archivo-TTFs. True, wenn mindestens eine klappt."""
    import os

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
    font = widget.font()
    with contextlib.suppress(AttributeError, ValueError, TypeError):
        font.setFeature(QFont.Tag("tnum"), 1)  # Älteres Qt: Ziffern bleiben proportional.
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
    """Komplettes App-Stylesheet nach design-system/DESIGN.md §5."""
    c = DARK if dark else LIGHT
    return f"""
* {{
    font-family: {FAMILY_STACK};
}}
QMainWindow {{ background-color: {c["bg"]}; }}
QWidget {{ background-color: transparent; color: {c["text"]}; }}

KesselWindow #mainContent {{ background-color: {c["bg"]}; }}

/* ---------- Rail — immer Tinte (#141011), in beiden Themes ---------- */
QFrame#railFrame {{
    background-color: {c["rail"]};
    border: none;
    border-right: 1px solid {c["hairline"]};
}}
QLabel#railLogo {{
    background: qlineargradient(x1: 0, y1: 0, x2: 1, y2: 1, {_GRADIENT_STOPS});
    color: #FFFFFF;
    font-size: 13px;
    font-weight: 800;
}}
QPushButton#railButton, QPushButton#railAction {{
    background-color: transparent;
    border: none;
    border-left: 2px solid transparent;
}}
QPushButton#railButton:hover, QPushButton#railAction:hover,
QPushButton#railButton:focus, QPushButton#railAction:focus {{
    background-color: rgba(244, 238, 239, 0.06);
}}
QPushButton#railButton:checked {{
    background-color: rgba(244, 238, 239, 0.08);
    border-left: 2px solid {RAIL_ACTIVE};
}}
QPushButton#railAction:checked {{
    background-color: rgba(244, 238, 239, 0.06);
}}

/* ---------- Index-Spalte ---------- */
QFrame#indexFrame {{
    background-color: {c["bg"]};
    border-right: 1px solid {c["hairline"]};
}}
QLabel#indexTitle {{
    color: {c["text"]};
    font-size: 17px;
    font-weight: 700;
}}
QLabel#indexSubtitle {{
    color: {c["textSubtle"]};
    font-size: 12px;
}}
QFrame#indexRule {{
    background-color: {c["hairline"]};
    border: none;
    max-height: 1px;
}}
QPushButton#indexButton {{
    background-color: transparent;
    color: {c["textMuted"]};
    border: none;
    padding: 8px 18px;
    font-size: 13px;
    text-align: left;
}}
QPushButton#indexButton:hover, QPushButton#indexButton:focus {{
    background-color: {c["tonal"]};
    color: {c["text"]};
}}
QPushButton#indexButton:checked {{
    color: {c["accent"]};
    font-weight: 600;
}}

/* ---------- Drop-Overlay ---------- */
KesselWindow #dropOverlay {{
    background-color: rgba(166, 38, 57, 0.08);
    border: 2px dashed {c["accent"]};
}}
KesselWindow #dropOverlay QLabel {{
    color: {c["accent"]};
    font-size: 26px;
    font-weight: 800;
}}

/* ---------- Header ---------- */
KesselWindow #headerFrame {{
    background-color: {c["bg"]};
    border-bottom: 1px solid {c["hairline"]};
}}
KesselWindow #headerPageTitle {{
    color: {c["text"]};
    font-size: 26px;
    font-weight: 800;
}}
KesselWindow #headerPageSubtitle {{
    color: {c["textMuted"]};
    font-size: 13px;
}}
QFrame#gradBar {{
    background: qlineargradient(x1: 0, y1: 0, x2: 1, y2: 0, {_GRADIENT_STOPS});
    border: none;
}}

/* ---------- Cards — flach, Haarlinie, Radius 0, kein Schatten ---------- */
QFrame#card, QFrame#cardElevated, QFrame#metricCard, QFrame#resultCard, QFrame#topicCard {{
    background-color: {c["surface"]};
    border: 1px solid {c["hairline"]};
    border-radius: 0;
}}
QFrame#resultCard:hover, QFrame#topicCard:hover {{
    border: 1px solid {c["accent"]};
}}

/* ---------- Danger-Zone ---------- */
QFrame#dangerCard {{
    background-color: {c["errorTint"]};
    border: none;
    border-left: 2px solid {c["error"]};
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
    border-radius: 0;
    padding: 2px 8px;
}}
QFrame#badgeSecondary {{
    background-color: {c["tonal"]};
    color: {c["textMuted"]};
    border: none;
    border-radius: 0;
    padding: 2px 8px;
}}
QFrame#badgeAccent {{
    background-color: {c["accentTint"]};
    color: {c["accent"]};
    border: none;
    border-radius: 0;
    padding: 2px 8px;
}}

/* ---------- Toasts (echte Overlays: einziger Schatten) ---------- */
QFrame#toast {{
    background-color: {c["surface"]};
    border: 1px solid {c["hairline"]};
    border-radius: 0;
}}
QFrame#toastSuccess {{
    background-color: {c["successTint"]};
    border: 1px solid {c["hairline"]};
    border-left: 2px solid {c["success"]};
    border-radius: 0;
}}
QFrame#toastError {{
    background-color: {c["errorTint"]};
    border: 1px solid {c["hairline"]};
    border-left: 2px solid {c["error"]};
    border-radius: 0;
}}
QLabel#toastText {{ color: {c["text"]}; font-size: 13px; font-weight: 600; }}
QLabel#toastTextSuccess {{ color: {c["success"]}; font-size: 13px; font-weight: 600; }}
QLabel#toastTextError {{ color: {c["error"]}; font-size: 13px; font-weight: 600; }}

/* ---------- Buttons ---------- */
QPushButton {{
    background-color: {c["accentFill"]};
    color: {c["onAccent"]};
    border: 2px solid transparent;
    padding: 10px 20px;
    font-weight: 700;
    font-size: 12px;
}}
QPushButton:hover {{ background-color: {c["accentFillHover"]}; }}
QPushButton:pressed {{ background-color: {c["accentFill"]}; }}
QPushButton:focus {{ border: 2px solid {RAIL_ACTIVE}; }}
QPushButton:disabled {{
    background-color: {c["tonal"]};
    color: {c["textSubtle"]};
}}

QPushButton#secondary {{
    background-color: transparent;
    color: {c["text"]};
    border: 1px solid {c["text"]};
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
    border: none;
    padding: 10px 12px;
}}
QPushButton#ghost:hover, QPushButton#ghost:focus {{
    color: {c["accent"]};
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

/* ---------- Inputs — filled tonal, Fokus = 2-px-Akzent-Grundlinie ---------- */
QLineEdit, QTextEdit, QSpinBox, QComboBox {{
    background-color: {c["tonal"]};
    border: 1px solid transparent;
    border-bottom: 1px solid {c["hairline"]};
    padding: 10px 12px;
    min-height: 34px;
    color: {c["text"]};
    font-size: 14px;
    selection-background-color: {c["accent"]};
    selection-color: {c["onAccent"]};
}}
QLineEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border-bottom: 2px solid {c["accent"]};
    padding-bottom: 9px;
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
QLabel#emptyTitle {{ color: {c["text"]}; font-size: 26px; font-weight: 800; }}
QLabel#emptySubtitle {{ color: {c["textMuted"]}; font-size: 14px; }}
QLabel#metricValue {{ color: {c["text"]}; font-size: 30px; font-weight: 800; }}
QLabel#metricLabel {{ color: {c["textSubtle"]}; font-size: 11px; font-weight: 600; }}
QLabel#resultPreview {{ color: {c["textMuted"]}; font-size: 13px; }}
QLabel#topicName {{ color: {c["text"]}; font-size: 17px; font-weight: 700; }}
QLabel#topicCount {{ color: {c["textMuted"]}; font-size: 12px; }}
QLabel#typingIndicator {{ color: {c["textSubtle"]}; font-style: italic; font-size: 14px; }}
QLabel#spinnerDot {{ background-color: {c["textSubtle"]}; }}

/* ---------- Chat-Bubbles (Preview: user = tonal, assistant = Akzent-Kante) ---------- */
QFrame#chatBubbleUser {{
    background-color: {c["tonal"]};
    border: none;
    border-radius: 0;
}}
QFrame#chatBubbleAssistant {{
    background-color: transparent;
    border: none;
    border-left: 2px solid {c["accent"]};
    border-radius: 0;
}}
QLabel#chatBubbleText {{ color: {c["text"]}; font-size: 14px; }}
QLabel#sourceChip {{
    background-color: {c["accentTint"]};
    color: {c["accent"]};
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}}

QDialog {{ background-color: {c["bg"]}; }}

/* ---------- Scrollbars — eckig, Haarlinie ---------- */
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 0px;
}}
QScrollBar::handle:vertical {{
    background: {c["hairline"]};
    min-height: 32px;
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
    padding: 6px 8px;
    font-size: 12px;
}}
"""
