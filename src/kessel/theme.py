"""Kessel design system v3.0 — Glut (graphite, one glowing accent, Geist).

Source of truth: design-system/tokens.json + design-system/DESIGN.md.
Neutral grays, ember orange as the only accent, radii of 6 to 10 px, hairlines instead of
shadows, no gradients. Fonts: Geist for everything and Geist Mono for facts such as
sources, topics and counts, both bundled. Signature element: the pot simmers.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase

FONT_FAMILY = "Geist"
MONO_FAMILY = "Geist Mono"
# Bundled fonts first, with a system fallback in case the files are missing.
FAMILY_STACK = '"Geist", "Helvetica Neue", Arial, sans-serif'
MONO_STACK = '"Geist Mono", Menlo, Consolas, monospace'

LIGHT = {
    # Surfaces
    "bg": "#F4F4F5",
    "surface": "#FFFFFF",
    "tonal": "#E9E9EC",
    "tonalHover": "#DEDEE3",
    # Text
    "text": "#131316",
    "textMuted": "#54545F",
    "textSubtle": "#686873",
    # Lines
    "hairline": "#DDDDE2",
    # Ember, the only accent
    "accent": "#C43306",
    "accentHover": "#A82B04",
    "accentFill": "#D93A0B",
    "accentFillHover": "#B52F07",
    "onAccent": "#FFFFFF",
    "accentTint": "#FDE6DE",
    # Status only
    "success": "#1C7348",
    "successTint": "#DDF1E6",
    "error": "#B4232C",
    "errorTint": "#FBE3E4",
    # Sidebar, dark in both themes
    "rail": "#131316",
    "railText": "#FFFFFF",
    "railIcon": "#A3A3AF",
    "railAccent": "#FF6A3D",
}

DARK = {
    # Surfaces
    "bg": "#0E0E10",
    "surface": "#18181B",
    "tonal": "#222227",
    "tonalHover": "#2C2C33",
    # Text
    "text": "#F4F4F6",
    "textMuted": "#A6A6B2",
    "textSubtle": "#8C8C98",
    # Lines
    "hairline": "#2A2A31",
    # Ember, the only accent
    "accent": "#FF6A3D",
    "accentHover": "#FF8A66",
    "accentFill": "#FF6A3D",
    "accentFillHover": "#FF8A66",
    "onAccent": "#1A0A04",
    "accentTint": "#3A1A10",
    # Status only
    "success": "#4CC38A",
    "successTint": "#12291E",
    "error": "#FF6B73",
    "errorTint": "#331518",
    # Sidebar, dark in both themes
    "rail": "#0A0A0C",
    "railText": "#FFFFFF",
    "railIcon": "#A3A3AF",
    "railAccent": "#FF6A3D",
}

_FONT_FILES = (
    "Geist-Regular.ttf",
    "Geist-Medium.ttf",
    "Geist-SemiBold.ttf",
    "Geist-Bold.ttf",
    "GeistMono-Medium.ttf",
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
}}
QLabel#sidebarTitle {{
    color: {c["railText"]};
    font-size: 18px;
    font-weight: 600;
}}
QLabel#sidebarSubtitle {{
    color: {c["railIcon"]};
    font-size: 12px;
}}
QPushButton#navButton, QPushButton#navAction {{
    background-color: transparent;
    color: {c["railIcon"]};
    border: none;
    border-radius: 8px;
    margin: 2px 10px;
    min-height: 36px;
    padding: 0px 10px;
    font-size: 14px;
    font-weight: 500;
    text-align: left;
}}
QPushButton#navButton:hover, QPushButton#navAction:hover,
QPushButton#navButton:focus, QPushButton#navAction:focus {{
    background-color: rgba(255, 255, 255, 0.06);
    color: {c["railText"]};
}}
QPushButton#navButton:checked {{
    background-color: rgba(255, 255, 255, 0.10);
    color: {c["railText"]};
    font-weight: 600;
}}

/* ---------- Drop overlay ---------- */
KesselWindow #dropOverlay {{
    background-color: rgba(255, 106, 61, 0.08);
    border: 2px dashed {c["accent"]};
    border-radius: 10px;
}}
KesselWindow #dropOverlay QLabel {{
    color: {c["accent"]};
    font-size: 26px;
    font-weight: 600;
}}

/* ---------- Header ---------- */
KesselWindow #headerFrame {{
    background-color: {c["bg"]};
    border: none;
}}
KesselWindow #headerPageTitle {{
    color: {c["text"]};
    font-size: 26px;
    font-weight: 600;
}}
KesselWindow #headerPageSubtitle {{
    color: {c["textMuted"]};
    font-size: 14px;
}}

/* ---------- Cards: flat with a hairline ---------- */
QFrame#card, QFrame#resultCard, QFrame#topicCard, QFrame#libraryCard {{
    background-color: {c["surface"]};
    border: 1px solid {c["hairline"]};
    border-radius: 10px;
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
    border-radius: 10px;
}}
QFrame#toastSuccess {{
    background-color: {c["successTint"]};
    border: 1px solid {c["success"]};
    border-radius: 10px;
}}
QFrame#toastError {{
    background-color: {c["errorTint"]};
    border: 1px solid {c["error"]};
    border-radius: 10px;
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
    border-radius: 8px;
    min-height: 18px;
    padding: 10px 20px;
    font-weight: 600;
    font-size: 14px;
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
    font-weight: 500;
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
    border-radius: 8px;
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
    border-radius: 10px;
}}
QFrame#composerFrame[focused="true"] {{
    background-color: {c["surface"]};
    border: 1px solid {c["accent"]};
}}
QTextEdit#chatComposerInput, QTextEdit#chatComposerInput:focus {{
    background-color: transparent;
    border: 1px solid transparent;
    min-height: 20px;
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
    border-radius: 10px;
    padding: 16px 20px;
}}

/* ---------- Menus ---------- */
QMenu {{
    background-color: {c["surface"]};
    border: 1px solid {c["hairline"]};
    border-radius: 6px;
    padding: 4px;
}}
QMenu::item {{
    background-color: transparent;
    color: {c["text"]};
    border-radius: 6px;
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
QLabel#bodyLabel {{ color: {c["text"]}; font-size: 15px; }}
QLabel#fieldLabel {{ color: {c["textMuted"]}; font-size: 13px; }}
QLabel#errorLabel {{ color: {c["error"]}; font-size: 13px; }}
QLabel#sectionTitle {{
    color: {c["text"]};
    font-size: 18px;
    font-weight: 600;
}}
QLabel#resultSource {{ color: {c["text"]}; font-size: 15px; font-weight: 600; }}
QLabel#topicBadge {{
    background-color: {c["tonal"]};
    color: {c["textMuted"]};
    border-radius: 6px;
    padding: 2px 8px;
    font-family: {MONO_STACK};
    font-size: 12px;
}}
QFrame#relevanceTrack {{ background-color: {c["tonal"]}; border-radius: 2px; }}
QFrame#relevanceFill {{ background-color: {c["accent"]}; border-radius: 2px; }}
QLabel#hintLabel {{ color: {c["textMuted"]}; font-size: 12px; }}
QLabel#statusLabel {{ color: {c["textMuted"]}; font-size: 13px; font-weight: 600; }}
QLabel#emptyTitle {{
    color: {c["text"]};
    font-size: 26px;
    font-weight: 600;
}}
QLabel#emptySubtitle {{ color: {c["textMuted"]}; font-size: 14px; }}
QLabel#resultPreview {{ color: {c["textMuted"]}; font-size: 14px; }}
QLabel#topicName {{
    color: {c["text"]};
    font-size: 17px;
    font-weight: 600;
}}
QLabel#topicCount {{
    color: {c["textMuted"]};
    font-family: {MONO_STACK};
    font-size: 12px;
}}
QLabel#typingIndicator {{
    color: {c["textSubtle"]};
    font-size: 15px;
}}
QLabel#spinnerDot {{ background-color: {c["accent"]}; border-radius: 4px; }}

/* ---------- Chat ---------- */
QFrame#chatBubbleUser {{
    background-color: {c["tonal"]};
    border: none;
    border-radius: 10px;
}}
QFrame#chatBubbleAssistant {{
    background-color: {c["surface"]};
    border: 1px solid {c["hairline"]};
    border-radius: 10px;
}}
QLabel#chatBubbleText {{ color: {c["text"]}; font-size: 15px; }}
QLabel#sourceChip, QPushButton#sourceChip {{
    background-color: {c["accentTint"]};
    color: {c["accent"]};
    border: 1px solid transparent;
    border-radius: 6px;
    min-height: 0px;
    padding: 4px 8px;
    font-family: {MONO_STACK};
    font-size: 12px;
    font-weight: 500;
}}
QPushButton#sourceChip:hover {{ border-color: {c["accent"]}; }}
QPushButton#sourceChip:focus {{ border: 2px solid {c["accent"]}; }}
QLabel#knowledgeBadge {{
    background-color: {c["tonal"]};
    color: {c["textMuted"]};
    border: 1px solid {c["hairline"]};
    border-radius: 6px;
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
    border-radius: 10px;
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
    border-radius: 6px;
    padding: 6px 8px;
    font-size: 12px;
}}
"""
