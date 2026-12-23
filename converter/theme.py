"""Colors and Qt stylesheet for the File Converter UI."""

from __future__ import annotations

BG = "#F4F6FB"
CARD = "#FFFFFF"
BORDER = "#E4E9F2"
TEXT = "#1B2333"
MUTED = "#6B7890"
FAINT = "#94A3B8"
ACCENT = "#4F46E5"
ACCENT_HOVER = "#4338CA"
ACCENT_PRESSED = "#3730A3"
ACCENT_SOFT = "#EEF2FF"

READY = "#4338CA"
SUCCESS = "#15803D"
UP_TO_DATE = "#0F766E"
WARNING = "#B45309"
ERROR = "#DC2626"
DUP_SKIPPED = "#64748B"

STYLESHEET = f"""
* {{
    font-family: "Segoe UI", "Inter", "Noto Sans", sans-serif;
    font-size: 10pt;
}}
QMainWindow, QWidget#root {{
    background-color: {BG};
}}
QWidget {{
    color: {TEXT};
}}
QLabel {{
    background: transparent;
}}
QLabel#appTitle {{
    font-size: 20pt;
    font-weight: 700;
    color: #121A2B;
}}
QLabel#appSubtitle {{
    color: {MUTED};
    font-size: 9.5pt;
}}
QLabel#pill {{
    background-color: #E8ECFB;
    color: #4338CA;
    border-radius: 11px;
    padding: 5px 12px;
    font-size: 8.5pt;
    font-weight: 600;
}}
QLabel#sectionTitle {{
    font-size: 12.5pt;
    font-weight: 700;
    color: #172033;
}}
QLabel#countLabel {{
    color: {MUTED};
    font-size: 9.5pt;
}}
QLabel#fieldLabel {{
    color: #3D4A61;
    font-size: 10pt;
    font-weight: 600;
    padding-right: 4px;
}}
QLabel#statusLabel {{
    color: #334155;
    font-size: 9.5pt;
}}
QLabel#hintLabel {{
    color: {FAINT};
    font-size: 8.5pt;
}}
QFrame#card {{
    background-color: {CARD};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QWidget#editorWindow {{
    background-color: {BG};
}}
QFrame#editorPanel {{
    background-color: #F8FAFC;
    border: 1px solid #E8ECF3;
    border-radius: 12px;
}}
QLabel#editorTitle {{
    font-size: 15pt;
    font-weight: 700;
    color: #172033;
}}
QLabel#editorFile {{
    font-size: 10.5pt;
    font-weight: 600;
    color: #334155;
    padding-left: 0px;
}}
QLabel#editorPath {{
    font-size: 8.5pt;
    color: {FAINT};
}}
QLabel#editorTarget {{
    background-color: {ACCENT_SOFT};
    color: #3730A3;
    border-radius: 10px;
    padding: 5px 12px;
    font-size: 8.5pt;
    font-weight: 600;
}}
QLabel#editorInfo {{
    color: {MUTED};
    font-size: 9pt;
    padding: 2px 2px 0 2px;
}}
QLabel#editorInfo[tone="warning"] {{
    color: {WARNING};
    font-weight: 600;
}}
QLabel#editorInfo[tone="error"] {{
    color: {ERROR};
    font-weight: 600;
}}
QPlainTextEdit#markdownEditor {{
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 12px 14px;
    font-size: 11pt;
    color: #1E293B;
    selection-background-color: #DBEAFE;
    selection-color: {TEXT};
}}
QPlainTextEdit#markdownEditor:focus {{
    border-color: #A5B4FC;
}}
QPlainTextEdit#markdownEditor:disabled {{
    background-color: #F1F5F9;
    color: #94A3B8;
}}
QLineEdit#outputPath {{
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 9px;
    padding: 7px 12px;
    color: #334155;
    font-size: 9.5pt;
    selection-background-color: #DBEAFE;
    selection-color: {TEXT};
}}
QLineEdit#outputPath:focus {{
    border-color: #A5B4FC;
}}
QLineEdit#outputPath:disabled {{
    background-color: #F8FAFC;
    color: #94A3B8;
    border-color: #E7ECF4;
}}
QSplitter#filesSplitter::handle {{
    background: transparent;
}}
QSplitter#editorSplitter::handle {{
    background: transparent;
    width: 8px;
}}
QFrame#stylePanel {{
    background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
}}
QLabel#stylePanelTitle {{
    font-size: 10.5pt;
    font-weight: 700;
    color: #1E293B;
}}
QLabel#styleHint {{
    color: {MUTED};
    font-size: 8pt;
}}
QLabel#styleInfo {{
    color: #4338CA;
    font-size: 8.5pt;
    font-weight: 600;
    padding: 2px 0 0 0;
}}
QPushButton#styleButton {{
    background-color: #FFFFFF;
    color: #334155;
    border: 1px solid #D9E0EC;
    border-radius: 7px;
    padding: 5px 4px;
    font-size: 8.5pt;
    font-weight: 600;
}}
QPushButton#styleButton:hover {{
    background-color: {ACCENT_SOFT};
    border-color: #A5B4FC;
    color: #3730A3;
}}
QPushButton#styleButton:pressed {{
    background-color: #E0E7FF;
}}
QPushButton#styleButton:disabled {{
    color: #B0BACB;
    background-color: #F8FAFC;
    border-color: #E7ECF4;
}}
QListWidget#lineList {{
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    padding: 3px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 8.5pt;
    color: #334155;
    outline: 0;
}}
QListWidget#lineList::item {{
    padding: 3px 5px;
    border-radius: 4px;
}}
QListWidget#lineList::item:hover {{
    background-color: #F5F7FF;
}}
QListWidget#lineList::item:selected {{
    background-color: {ACCENT_SOFT};
    color: #1E293B;
}}
QListWidget#lineList:disabled {{
    background-color: #F8FAFC;
    color: #A9B4C6;
    border-color: #E7ECF4;
}}
QFrame#dropZone {{
    background-color: #F9FAFF;
    border: 2px dashed #C7D2FE;
    border-radius: 14px;
}}
QFrame#dropZone:hover {{
    background-color: #F3F5FF;
    border-color: #A5B4FC;
}}
QFrame#dropZone[dragActive="true"] {{
    background-color: #E9EDFF;
    border: 2px solid {ACCENT};
}}
QFrame#dropZone:disabled {{
    background-color: #F8FAFC;
    border-color: #E2E8F0;
}}
QLabel#dropTitle {{
    font-size: 13pt;
    font-weight: 700;
    color: #1E293B;
}}
QLabel#dropSubtitle {{
    font-size: 9pt;
    color: {MUTED};
}}
QFrame#dropZone:disabled QLabel#dropTitle {{
    color: #94A3B8;
}}
QFrame#dropZone:disabled QLabel#dropSubtitle {{
    color: #B0BACB;
}}

QPushButton {{
    outline: 0;
}}
QPushButton#primaryButton {{
    background-color: {ACCENT};
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 11px 28px;
    font-size: 10.5pt;
    font-weight: 700;
}}
QPushButton#primaryButton:hover {{
    background-color: {ACCENT_HOVER};
}}
QPushButton#primaryButton:pressed {{
    background-color: {ACCENT_PRESSED};
}}
QPushButton#primaryButton:disabled {{
    background-color: #CBD3E6;
    color: #F8FAFC;
}}
QPushButton#secondaryButton {{
    background-color: #FFFFFF;
    color: #334155;
    border: 1px solid #D9E0EC;
    border-radius: 9px;
    padding: 8px 16px;
    font-weight: 600;
}}
QPushButton#secondaryButton:hover {{
    background-color: #F5F7FC;
    border-color: #BFCBE0;
}}
QPushButton#secondaryButton:pressed {{
    background-color: #EEF2F9;
}}
QPushButton#secondaryButton:disabled {{
    color: #A9B4C6;
    background-color: #F8FAFC;
    border-color: #E7ECF4;
}}
QPushButton#ghostButton {{
    background: transparent;
    border: none;
    border-radius: 8px;
    color: #56637A;
    padding: 6px 11px;
    font-weight: 600;
}}
QPushButton#ghostButton:hover {{
    background-color: #EEF2F8;
    color: #1B2333;
}}
QPushButton#ghostButton:pressed {{
    background-color: #E3E9F3;
}}
QPushButton#ghostButton:disabled {{
    color: #BAC3D2;
    background: transparent;
}}
QPushButton#targetButton {{
    background-color: #FFFFFF;
    color: #475569;
    border: 1px solid #DCE3EF;
    border-radius: 9px;
    padding: 9px 15px;
    font-weight: 600;
}}
QPushButton#targetButton:hover {{
    background-color: #F7F8FD;
    border-color: #C3CCE3;
}}
QPushButton#targetButton:checked {{
    background-color: {ACCENT_SOFT};
    color: #3730A3;
    border: 1px solid #6366F1;
}}
QPushButton#targetButton:disabled {{
    color: #A9B4C6;
    background-color: #F8FAFC;
    border-color: #E7ECF4;
}}

QTableWidget#fileTable {{
    background: transparent;
    border: none;
    outline: 0;
    selection-background-color: {ACCENT_SOFT};
    selection-color: {TEXT};
}}
QTableWidget#fileTable::item {{
    padding: 4px 8px;
    border: none;
    border-bottom: 1px solid #F1F4F9;
}}
QTableWidget#fileTable::item:selected {{
    background-color: {ACCENT_SOFT};
    color: {TEXT};
}}
QHeaderView {{
    background: transparent;
}}
QHeaderView::section {{
    background-color: transparent;
    color: #7A869C;
    border: none;
    border-bottom: 1px solid #E7ECF4;
    padding: 4px 8px 10px 8px;
    font-size: 8.5pt;
    font-weight: 700;
}}
QTableCornerButton::section {{
    background: transparent;
    border: none;
}}

QProgressBar {{
    background-color: #E8EDF6;
    border: none;
    border-radius: 4px;
    min-height: 8px;
    max-height: 8px;
}}
QProgressBar::chunk {{
    background-color: {ACCENT};
    border-radius: 4px;
}}

QPlainTextEdit#logView {{
    background-color: #F8FAFC;
    border: 1px solid #E8ECF3;
    border-radius: 10px;
    padding: 6px 8px;
    color: #3B475C;
    selection-background-color: #DBEAFE;
    selection-color: {TEXT};
}}

QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px 1px 2px 1px;
}}
QScrollBar::handle:vertical {{
    background: #CBD5E1;
    border-radius: 4px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: #94A3B8;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 1px 2px 1px 2px;
}}
QScrollBar::handle:horizontal {{
    background: #CBD5E1;
    border-radius: 4px;
    min-width: 28px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
}}

QToolTip {{
    background-color: #1E293B;
    color: #F8FAFC;
    border: 1px solid #1E293B;
    padding: 5px 7px;
    font-size: 9pt;
}}
"""
