"""Kessel design system v2.1 — Editorial Warm (cream paper, terracotta, Fraunces).

Source of truth: design-system/tokens.json + design-system/DESIGN.md.
One accent (#C05A2E, dark #E08A5C), warm neutrals, radii of 8 to 12 px, hairlines instead
of shadows, no gradients. Fonts: Fraunces for headings and Archivo for everything
functional, both bundled. Signature element: the pot simmers.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QWidget

FONT_FAMILY = "Archivo"
SERIF_FAMILY = "Fraunces"
# Bundled fonts first, with a system fallback in case the files are missing.
FAMILY_STACK = '"Archivo", "Helvetica Neue", Arial, sans-serif'
SERIF_STACK = '"Fraunces", Georgia, serif'

# Letter spacing of uppercase labels and buttons in percent (+0.09 em).
TRACK_LABEL = 109

# The sidebar is dark in both themes, so its active state always uses the dark accent.
RAIL_ACTIVE = "#E08A5C"


def _shade(hex_color: str, factor: float) -> str:
    """Darken (< 1) or lighten (> 1) a #RRGGBB color."""
    h = hex_color.lstrip("#")
    channels = [min(255, max(0, round(int(h[i : i + 2], 16) * factor))) for i in (0, 2, 4)]
    return "#{:02X}{:02X}{:02X}".format(*channels)


def _base_light() -> dict[str, str]:
    return {
        # Surfaces
        "bg": "#F7F2EB",
        "surface": "#FFFDF9",
        "tonal": "#F0E8DC",
        "tonalHover": "#E8DDCE",
        # Text
        "text": "#221A14",
        "textMuted": "#6E5F52",
        "textSubtle": "#A08E7E",
        # Lines
        "hairline": "#E5DACB",
        # Terracotta accent
        "accent": "#C05A2E",
        "accentHover": "#A64A24",
        "accentFill": "#A64A24",
        "accentFillHover": "#8F3E1E",
        "onAccent": "#FFFFFF",
        "accentTint": "#F5E2D6",
        # Status only
        "success": "#5A7A4A",
        "successTint": "#E6EBDF",
        "error": "#B3402F",
        "errorTint": "#F5E4E0",
        # Sidebar, identical in both themes
        "rail": "#1C1410",
        "railText": "#F7F0E8",
        "railIcon": "#CBBCAF",
    }


def _base_dark() -> dict[str, str]:
    return {
        "bg": "#171210",
        "surface": "#201914",
        "tonal": "#2A211A",
        "tonalHover": "#332920",
        "text": "#F5EDE4",
        "textMuted": "#C4B5A6",
        "textSubtle": "#8E7F70",
        "hairline": "#3A2C21",
        "accent": "#E08A5C",
        "accentHover": "#EBA077",
        "accentFill": "#A64A24",  # Stays dark for contrast with white text
        "accentFillHover": "#C05A2E",
        "onAccent": "#FFFFFF",
        "accentTint": "#3A2418",
        "success": "#8FA876",
        "successTint": "#232A1B",
        "error": "#D06048",
        "errorTint": "#331C18",
        "rail": "#1C1410",
        "railText": "#F7F0E8",
        "railIcon": "#CBBCAF",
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
    """Possible font folders: installed package, source checkout and app bundle."""
    package = Path(__file__).resolve().parent
    candidates = [package / "fonts", package.parents[1] / "assets" / "fonts"]
    if getattr(sys, "frozen", False):
        meipass = Path(sys._MEIPASS)  # type: ignore[attr-defined]
        candidates += [
            meipass / "kessel" / "fonts",
            meipass.parent / "Resources" / "kessel" / "fonts",
            Path(sys.executable).parent.parent / "Resources" / "kessel" / "fonts",
        ]
    return candidates


def fonts_dir() -> Path:
    """Return the first font folder that exists."""
    for candidate in _font_candidates():
        if candidate.is_dir():
            return candidate
    return _font_candidates()[0]


def register_fonts() -> bool:
    """Register the bundled fonts; return whether at least one was loaded."""
    debug = os.environ.get("KESSEL_FONT_DEBUG") == "1"
    registered = 0
    for name in _FONT_FILES:
        path = fonts_dir() / name
        ok = path.exists() and QFontDatabase.addApplicationFont(str(path)) >= 0
        registered += 1 if ok else 0
        if debug:
            print(f"[fonts] {'OK ' if ok else 'MISSING'} {path}", file=sys.stderr)
    return registered > 0


def app_font() -> QFont:
    """Return the base font of the app."""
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
    """Set letter spacing, which Qt style sheets do not support."""
    font = widget.font()
    font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, percent)
    widget.setFont(font)


def set_tabular_nums(widget: QWidget) -> None:
    """Align digits in columns."""
    font = widget.font()
    font.setFeature(QFont.Tag("tnum"), 1)
    widget.setFont(font)


def stylesheet(dark: bool) -> str:
    """Return the style sheet of the whole app, following DESIGN.md section 5."""
    c = DARK if dark else LIGHT
    icons = (Path(__file__).resolve().parent / "icons").as_posix()
    return f"""
* {{
    font-family: {FAMILY_STACK};
}}
QMainWindow {{ background-color: {c["bg"]}; }}
QWidget {{ background-color: transparent; color: {c["text"]}; }}

QWidget#mainContent {{ background-color: {c["bg"]}; }}

/* ---------- Sidebar: dark in both themes ---------- */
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
    border-radius: 0px;
    min-height: 44px;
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

/* ---------- Drop overlay ---------- */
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

/* ---------- Cards: flat with a hairline ---------- */
QFrame#card, QFrame#resultCard, QFrame#topicCard, QFrame#libraryCard {{
    background-color: {c["surface"]};
    border: 1px solid {c["hairline"]};
    border-radius: 12px;
}}
QFrame#resultCard:hover, QFrame#topicCard:hover, QFrame#libraryCard:hover {{
    border: 1px solid {c["accent"]};
}}
QFrame#resultCard:focus, QFrame#topicCard:focus, QFrame#libraryCard:focus {{
    border: 2px solid {c["accent"]};
}}

/* ---------- Danger zone ---------- */
QPushButton#dangerOutline {{
    background-color: transparent;
    color: {c["error"]};
    border: 1px solid {c["error"]};
}}
QPushButton#dangerOutline:hover {{ background-color: {c["errorTint"]}; }}
QPushButton#dangerOutline:focus {{ border: 2px solid {c["error"]}; }}

/* ---------- Toasts ---------- */
QFrame#toast {{
    background-color: {c["surface"]};
    border: 1px solid {c["hairline"]};
    border-radius: 12px;
}}
QFrame#toastSuccess {{
    background-color: {c["successTint"]};
    border: 1px solid {c["success"]};
    border-radius: 12px;
}}
QFrame#toastError {{
    background-color: {c["errorTint"]};
    border: 1px solid {c["error"]};
    border-radius: 12px;
}}
QLabel#toastText {{ color: {c["text"]}; font-size: 13px; font-weight: 600; }}
QLabel#toastTextSuccess {{ color: {c["success"]}; font-size: 13px; font-weight: 600; }}
QLabel#toastTextError {{ color: {c["error"]}; font-size: 13px; font-weight: 600; }}

QPushButton#toastClose {{
    background-color: transparent;
    color: {c["textMuted"]};
    border: none;
    min-height: 0px;
    padding: 0px;
    font-size: 16px;
}}
QPushButton#toastClose:hover {{ color: {c["text"]}; }}

/* ---------- Buttons ---------- */
QPushButton {{
    background-color: {c["accentFill"]};
    color: {c["onAccent"]};
    border: 2px solid transparent;
    border-radius: 10px;
    min-height: 18px;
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
QPushButton#ghost:disabled {{ color: {c["textSubtle"]}; }}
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

/* ---------- Inputs: tonal fill, accent border on focus ---------- */
QLineEdit, QTextEdit, QSpinBox, QComboBox {{
    background-color: {c["tonal"]};
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 10px 12px;
    min-height: 20px;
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
    min-height: 20px;
}}
QTextEdit#chatComposerInput:focus {{
    background-color: {c["surface"]};
    border: 1px solid {c["accent"]};
}}
QComboBox::drop-down {{
    border: none;
    width: 32px;
}}
QComboBox::down-arrow {{ image: url("{icons}/chevron-down.svg"); width: 16px; height: 16px; }}
QSpinBox::up-button, QSpinBox::down-button {{
    background-color: transparent;
    border: none;
    width: 28px;
}}
QSpinBox::up-arrow {{ image: url("{icons}/chevron-up.svg"); width: 12px; height: 12px; }}
QSpinBox::down-arrow {{ image: url("{icons}/chevron-down.svg"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{
    background-color: {c["surface"]};
    border: 1px solid {c["hairline"]};
    color: {c["text"]};
    selection-background-color: {c["tonal"]};
    selection-color: {c["text"]};
}}

/* ---------- Reading ---------- */
QTextEdit#reader, QTextEdit#reader:focus {{
    background-color: {c["surface"]};
    border: 1px solid {c["hairline"]};
    border-radius: 12px;
    padding: 16px 20px;
}}

/* ---------- Menus ---------- */
QMenu {{
    background-color: {c["surface"]};
    border: 1px solid {c["hairline"]};
    border-radius: 8px;
    padding: 4px;
}}
QMenu::item {{
    background-color: transparent;
    color: {c["text"]};
    border-radius: 8px;
    padding: 8px 20px;
    font-size: 13px;
}}
QMenu::item:selected {{ background-color: {c["tonal"]}; }}
QMenu::separator {{
    background-color: {c["hairline"]};
    height: 1px;
    margin: 4px 8px;
}}

/* ---------- Labels ---------- */
QLabel {{ color: {c["textMuted"]}; }}
QLabel#bodyLabel {{ color: {c["text"]}; font-size: 14px; }}
QLabel#fieldLabel {{ color: {c["textMuted"]}; font-size: 13px; }}
QLabel#errorLabel {{ color: {c["error"]}; font-size: 13px; }}
QLabel#sectionTitle {{
    color: {c["text"]};
    font-family: {SERIF_STACK};
    font-size: 20px;
    font-weight: 600;
}}
QLabel#resultSource {{ color: {c["text"]}; font-size: 14px; font-weight: 600; }}
QLabel#topicBadge {{
    background-color: {c["tonal"]};
    color: {c["textMuted"]};
    border-radius: 8px;
    padding: 2px 8px;
    font-size: 12px;
}}
QFrame#relevanceTrack {{ background-color: {c["tonal"]}; border-radius: 2px; }}
QFrame#relevanceFill {{ background-color: {c["accent"]}; border-radius: 2px; }}
QLabel#hintLabel {{ color: {c["textMuted"]}; font-size: 12px; }}
QLabel#statusLabel {{ color: {c["textMuted"]}; font-size: 13px; font-weight: 600; }}
QLabel#emptyTitle {{
    color: {c["text"]};
    font-family: {SERIF_STACK};
    font-size: 30px;
    font-weight: 600;
}}
QLabel#emptySubtitle {{ color: {c["textMuted"]}; font-size: 14px; }}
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
QLabel#spinnerDot {{ background-color: {c["accent"]}; border-radius: 4px; }}

/* ---------- Chat ---------- */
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
    min-height: 0px;
    padding: 4px 8px;
    font-size: 12px;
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
    font-size: 12px;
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

/* ---------- Tabs ---------- */
QTabWidget::pane {{
    border: none;
    border-top: 1px solid {c["hairline"]};
    background-color: transparent;
}}
QTabWidget::tab-bar {{ alignment: left; }}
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

/* ---------- File drop zone ---------- */
QFrame#fileDropZone {{
    border: 2px dashed {c["hairline"]};
    border-radius: 12px;
    background-color: {c["surface"]};
}}
QFrame#fileDropZone:hover {{
    border-color: {c["accent"]};
    background-color: {c["tonal"]};
}}

/* ---------- Tooltips ---------- */
QToolTip {{
    background-color: {c["rail"]};
    color: {c["railText"]};
    border: none;
    border-radius: 8px;
    padding: 6px 8px;
    font-size: 12px;
}}
"""
