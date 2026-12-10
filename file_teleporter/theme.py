"""Platform-appropriate colours and a single stylesheet builder.

Each platform gets a :class:`Palette`. :func:`build_stylesheet` turns a palette
into the application stylesheet, so the three platform looks share one set of
rules instead of three copies.
"""

from __future__ import annotations

import platform
from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    accent: str
    accent_hover: str
    accent_pressed: str
    window: str
    toolbar: str
    border: str
    text: str
    muted: str
    tab_idle: str
    radius: int
    button_text: str = "#FFFFFF"


WINDOWS = Palette(
    accent="#0078D7",
    accent_hover="#005A9E",
    accent_pressed="#004578",
    window="#FFFFFF",
    toolbar="#F8F9FA",
    border="#DEE2E6",
    text="#212529",
    muted="#495057",
    tab_idle="#E9ECEF",
    radius=6,
)

MACOS = Palette(
    accent="#007AFF",
    accent_hover="#0051D5",
    accent_pressed="#0040A8",
    window="#FFFFFF",
    toolbar="#F5F5F7",
    border="#D2D2D7",
    text="#1D1D1F",
    muted="#86868B",
    tab_idle="#F5F5F7",
    radius=8,
)

LINUX = Palette(
    accent="#1976D2",
    accent_hover="#1565C0",
    accent_pressed="#0D47A1",
    window="#FFFFFF",
    toolbar="#FAFAFA",
    border="#E0E0E0",
    text="#2C2C2C",
    muted="#616161",
    tab_idle="#F0F0F0",
    radius=4,
)


def palette_for(system: str | None = None) -> Palette:
    system = system or platform.system()
    if system == "Windows":
        return WINDOWS
    if system == "Darwin":
        return MACOS
    return LINUX


def build_stylesheet(p: Palette) -> str:
    r = p.radius
    return f"""
QMainWindow {{ background-color: {p.window}; }}
QMenuBar {{ background-color: {p.toolbar}; color: {p.text}; padding: 4px; }}
QMenuBar::item:selected {{ background-color: {p.border}; border-radius: 4px; }}
QToolBar {{
    background-color: {p.toolbar};
    border-bottom: 1px solid {p.border};
    spacing: 8px;
    padding: 8px;
}}
QToolButton {{
    background-color: {p.window};
    border: 2px solid {p.accent};
    border-radius: {r}px;
    padding: 6px 14px;
    color: {p.accent};
    font-weight: 600;
    min-width: 90px;
}}
QToolButton:hover {{ background-color: {p.accent}; color: {p.button_text}; }}
QToolButton:pressed {{ background-color: {p.accent_pressed}; }}
QTabWidget::pane {{
    border: 1px solid {p.border};
    border-radius: {r}px;
    background: {p.window};
}}
QTabBar::tab {{
    background-color: {p.tab_idle};
    color: {p.muted};
    border: 1px solid {p.border};
    padding: 8px 18px;
    margin-right: 2px;
    border-top-left-radius: {r}px;
    border-top-right-radius: {r}px;
    font-weight: 600;
}}
QTabBar::tab:selected {{
    background: {p.window};
    color: {p.accent};
    border-bottom: 3px solid {p.accent};
}}
QPushButton {{
    background-color: {p.accent};
    color: {p.button_text};
    border: none;
    border-radius: {r}px;
    padding: 7px 14px;
    font-weight: 600;
}}
QPushButton:hover {{ background-color: {p.accent_hover}; }}
QPushButton:pressed {{ background-color: {p.accent_pressed}; }}
QPushButton:disabled {{ background-color: {p.border}; color: {p.muted}; }}
QPushButton#secondaryButton {{
    background-color: {p.window};
    color: {p.muted};
    border: 1px solid {p.muted};
}}
QPushButton#secondaryButton:hover {{ background-color: {p.toolbar}; }}
QRadioButton {{ color: {p.text}; spacing: 8px; }}
QLabel {{ color: {p.text}; }}
QStatusBar {{
    background-color: {p.toolbar};
    color: {p.muted};
    border-top: 1px solid {p.border};
}}
"""


def drop_area_style(p: Palette, state: str) -> str:
    """Stylesheet for the drop zone.

    ``state`` is ``idle``, ``active`` or ``disabled``.
    """
    if state == "active":
        return (
            f"QLabel {{ border: 3px solid {p.accent}; border-radius: {p.radius}px;"
            f" background-color: #CFE2FF; color: #084298; font-size: 15px;"
            f" font-weight: 600; padding: 20px; }}"
        )
    if state == "disabled":
        return (
            f"QLabel {{ border: 3px dashed {p.border}; border-radius: {p.radius}px;"
            f" background-color: {p.toolbar}; color: #6C757D; font-size: 14px;"
            f" padding: 20px; }}"
        )
    return (
        f"QLabel {{ border: 3px dashed {p.accent}; border-radius: {p.radius}px;"
        f" background-color: {p.toolbar}; color: {p.text}; font-size: 15px;"
        f" font-weight: 500; padding: 20px; }}"
    )
