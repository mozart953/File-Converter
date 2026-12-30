"""Light and dark color palettes and Qt stylesheets for the File Converter UI."""

from __future__ import annotations

from string import Template

LIGHT: dict[str, str] = {
    "bg": "#F4F6FB",
    "card": "#FFFFFF",
    "border": "#E4E9F2",
    "text": "#1B2333",
    "muted": "#6B7890",
    "faint": "#94A3B8",
    "accent": "#4F46E5",
    "accent_hover": "#4338CA",
    "accent_pressed": "#3730A3",
    "accent_soft": "#EEF2FF",
    "accent_text": "#4338CA",
    "accent_text_strong": "#3730A3",
    "title": "#121A2B",
    "heading": "#172033",
    "field": "#3D4A61",
    "body": "#334155",
    "body_strong": "#1E293B",
    "subtle": "#475569",
    "ghost_text": "#56637A",
    "pill_bg": "#E8ECFB",
    "pill_text": "#4338CA",
    "panel_bg": "#F8FAFC",
    "panel_border": "#E8ECF3",
    "input_bg": "#F8FAFC",
    "input_border": "#E2E8F0",
    "input_text": "#334155",
    "editor_bg": "#FFFFFF",
    "editor_border": "#E2E8F0",
    "editor_text": "#1E293B",
    "editor_disabled_bg": "#F1F5F9",
    "editor_disabled_text": "#94A3B8",
    "focus_border": "#A5B4FC",
    "selection_bg": "#DBEAFE",
    "button_bg": "#FFFFFF",
    "button_text": "#334155",
    "button_border": "#D9E0EC",
    "button_hover_bg": "#F5F7FC",
    "button_hover_border": "#BFCBE0",
    "button_pressed_bg": "#EEF2F9",
    "disabled_bg": "#F8FAFC",
    "disabled_border": "#E7ECF4",
    "disabled_text": "#A9B4C6",
    "disabled_text_faint": "#B0BACB",
    "ghost_disabled": "#BAC3D2",
    "ghost_hover_bg": "#EEF2F8",
    "ghost_hover_text": "#1B2333",
    "ghost_pressed_bg": "#E3E9F3",
    "target_bg": "#FFFFFF",
    "target_text": "#475569",
    "target_border": "#DCE3EF",
    "target_hover_bg": "#F7F8FD",
    "target_hover_border": "#C3CCE3",
    "target_checked_bg": "#EEF2FF",
    "target_checked_text": "#3730A3",
    "target_checked_border": "#6366F1",
    "style_bg": "#FFFFFF",
    "style_text": "#334155",
    "style_border": "#D9E0EC",
    "style_hover_bg": "#EEF2FF",
    "style_hover_border": "#A5B4FC",
    "style_hover_text": "#3730A3",
    "style_pressed_bg": "#E0E7FF",
    "style_disabled_text": "#B0BACB",
    "line_bg": "#FFFFFF",
    "line_border": "#E2E8F0",
    "line_text": "#334155",
    "line_hover_bg": "#F5F7FF",
    "line_selected_bg": "#EEF2FF",
    "line_selected_text": "#1E293B",
    "line_disabled_bg": "#F8FAFC",
    "line_disabled_text": "#A9B4C6",
    "table_item_border": "#F1F4F9",
    "header_text": "#7A869C",
    "header_border": "#E7ECF4",
    "progress_bg": "#E8EDF6",
    "drop_bg": "#F9FAFF",
    "drop_border": "#C7D2FE",
    "drop_hover_bg": "#F3F5FF",
    "drop_hover_border": "#A5B4FC",
    "drop_active_bg": "#E9EDFF",
    "drop_disabled_bg": "#F8FAFC",
    "drop_disabled_border": "#E2E8F0",
    "drop_title": "#1E293B",
    "drop_disabled_title": "#94A3B8",
    "drop_disabled_subtitle": "#B0BACB",
    "primary_disabled_bg": "#CBD3E6",
    "primary_disabled_text": "#F8FAFC",
    "log_bg": "#F8FAFC",
    "log_border": "#E8ECF3",
    "log_text": "#3B475C",
    "scroll_handle": "#CBD5E1",
    "scroll_hover": "#94A3B8",
    "tooltip_bg": "#1E293B",
    "tooltip_text": "#F8FAFC",
    "tooltip_border": "#1E293B",
    "upload_bg": "#EEF2FF",
    "upload_fg": "#4F46E5",
    "empty_title": "#64748B",
    "empty_subtitle": "#94A3B8",
    "ready": "#4338CA",
    "success": "#15803D",
    "up_to_date": "#0F766E",
    "warning": "#B45309",
    "error": "#DC2626",
    "dup_skipped": "#64748B",
}

DARK: dict[str, str] = {
    "bg": "#0F172A",
    "card": "#151F33",
    "border": "#26344D",
    "text": "#E2E8F0",
    "muted": "#94A3B8",
    "faint": "#7C8BA1",
    "accent": "#6366F1",
    "accent_hover": "#818CF8",
    "accent_pressed": "#4F46E5",
    "accent_soft": "#263163",
    "accent_text": "#C7D2FE",
    "accent_text_strong": "#C7D2FE",
    "title": "#F8FAFC",
    "heading": "#F1F5F9",
    "field": "#CBD5E1",
    "body": "#CBD5E1",
    "body_strong": "#F1F5F9",
    "subtle": "#CBD5E1",
    "ghost_text": "#B6C2D6",
    "pill_bg": "#1E2A4A",
    "pill_text": "#C7D2FE",
    "panel_bg": "#111C31",
    "panel_border": "#26344D",
    "input_bg": "#101B2F",
    "input_border": "#2D3D59",
    "input_text": "#E2E8F0",
    "editor_bg": "#0F172A",
    "editor_border": "#2D3D59",
    "editor_text": "#E2E8F0",
    "editor_disabled_bg": "#111C31",
    "editor_disabled_text": "#64748B",
    "focus_border": "#818CF8",
    "selection_bg": "#334155",
    "button_bg": "#1B2740",
    "button_text": "#E2E8F0",
    "button_border": "#334155",
    "button_hover_bg": "#22304C",
    "button_hover_border": "#475569",
    "button_pressed_bg": "#1E293B",
    "disabled_bg": "#111C31",
    "disabled_border": "#26344D",
    "disabled_text": "#64748B",
    "disabled_text_faint": "#5B6982",
    "ghost_disabled": "#5B6A82",
    "ghost_hover_bg": "#1E2A44",
    "ghost_hover_text": "#F8FAFC",
    "ghost_pressed_bg": "#243250",
    "target_bg": "#1B2740",
    "target_text": "#CBD5E1",
    "target_border": "#334155",
    "target_hover_bg": "#22304C",
    "target_hover_border": "#475569",
    "target_checked_bg": "#263163",
    "target_checked_text": "#C7D2FE",
    "target_checked_border": "#818CF8",
    "style_bg": "#1B2740",
    "style_text": "#E2E8F0",
    "style_border": "#334155",
    "style_hover_bg": "#263163",
    "style_hover_border": "#818CF8",
    "style_hover_text": "#C7D2FE",
    "style_pressed_bg": "#2F3C75",
    "style_disabled_text": "#5B6982",
    "line_bg": "#101B2F",
    "line_border": "#2D3D59",
    "line_text": "#E2E8F0",
    "line_hover_bg": "#1E2A44",
    "line_selected_bg": "#263163",
    "line_selected_text": "#E2E8F0",
    "line_disabled_bg": "#111C31",
    "line_disabled_text": "#64748B",
    "table_item_border": "#22304A",
    "header_text": "#94A3B8",
    "header_border": "#2D3D59",
    "progress_bg": "#26344D",
    "drop_bg": "#131F36",
    "drop_border": "#3B4C7A",
    "drop_hover_bg": "#182642",
    "drop_hover_border": "#818CF8",
    "drop_active_bg": "#1F2F55",
    "drop_disabled_bg": "#111C31",
    "drop_disabled_border": "#26344D",
    "drop_title": "#F1F5F9",
    "drop_disabled_title": "#64748B",
    "drop_disabled_subtitle": "#5B6982",
    "primary_disabled_bg": "#334155",
    "primary_disabled_text": "#64748B",
    "log_bg": "#0F172A",
    "log_border": "#26344D",
    "log_text": "#C7D2DE",
    "scroll_handle": "#3B4A63",
    "scroll_hover": "#64748B",
    "tooltip_bg": "#E2E8F0",
    "tooltip_text": "#0F172A",
    "tooltip_border": "#CBD5E1",
    "upload_bg": "#263163",
    "upload_fg": "#A5B4FC",
    "empty_title": "#94A3B8",
    "empty_subtitle": "#64748B",
    "ready": "#A5B4FC",
    "success": "#4ADE80",
    "up_to_date": "#2DD4BF",
    "warning": "#FBBF24",
    "error": "#F87171",
    "dup_skipped": "#94A3B8",
}

PALETTES = {"light": LIGHT, "dark": DARK}

_QSS_TEMPLATE = Template(
    """
* {
    font-family: "Segoe UI", "Inter", "Noto Sans", sans-serif;
    font-size: 10pt;
}
QMainWindow, QWidget#root, QWidget#mainScrollViewport {
    background-color: $bg;
}
QScrollArea#mainScroll {
    background-color: $bg;
    border: none;
}
QWidget {
    color: $text;
}
QLabel {
    background: transparent;
}
QLabel#appTitle {
    font-size: 22pt;
    font-weight: 700;
    color: $title;
}
QLabel#appSubtitle {
    color: $muted;
    font-size: 10pt;
}
QLabel#pill {
    background-color: $pill_bg;
    color: $pill_text;
    border-radius: 11px;
    padding: 5px 12px;
    font-size: 8.5pt;
    font-weight: 600;
}
QPushButton#themeButton {
    background-color: $button_bg;
    color: $button_text;
    border: 1px solid $button_border;
    border-radius: 11px;
    padding: 5px 12px;
    font-size: 8.5pt;
    font-weight: 600;
}
QPushButton#themeButton:hover {
    background-color: $style_hover_bg;
    border-color: $style_hover_border;
    color: $style_hover_text;
}
QPushButton#themeButton:pressed {
    background-color: $style_pressed_bg;
}
QPushButton#themeButton:disabled {
    color: $disabled_text_faint;
    background-color: $disabled_bg;
    border-color: $disabled_border;
}
QLabel#sectionTitle {
    font-size: 13.5pt;
    font-weight: 700;
    color: $heading;
}
QLabel#countLabel {
    color: $muted;
    font-size: 10pt;
}
QLabel#fieldLabel {
    color: $field;
    font-size: 10pt;
    font-weight: 600;
    padding-right: 4px;
}
QLabel#statusLabel {
    color: $body;
    font-size: 9.5pt;
}
QLabel#hintLabel {
    color: $faint;
    font-size: 9pt;
}
QCheckBox#duplicatesCheck {
    color: $field;
    font-size: 9.5pt;
    font-weight: 600;
    spacing: 7px;
    padding: 3px 2px 5px 2px;
}
QCheckBox#duplicatesCheck:disabled {
    color: $disabled_text;
}
QFrame#card {
    background-color: $card;
    border: 1px solid $border;
    border-radius: 14px;
}
QWidget#editorWindow {
    background-color: $bg;
}
QFrame#editorPanel {
    background-color: $panel_bg;
    border: 1px solid $panel_border;
    border-radius: 12px;
}
QLabel#editorTitle {
    font-size: 15pt;
    font-weight: 700;
    color: $heading;
}
QLabel#editorFile {
    font-size: 10.5pt;
    font-weight: 600;
    color: $body;
    padding-left: 0px;
}
QLabel#editorPath {
    font-size: 8.5pt;
    color: $faint;
}
QLabel#editorTarget {
    background-color: $accent_soft;
    color: $accent_text_strong;
    border-radius: 10px;
    padding: 5px 12px;
    font-size: 8.5pt;
    font-weight: 600;
}
QLabel#editorInfo {
    color: $muted;
    font-size: 9pt;
    padding: 2px 2px 0 2px;
}
QLabel#editorInfo[tone="warning"] {
    color: $warning;
    font-weight: 600;
}
QLabel#editorInfo[tone="error"] {
    color: $error;
    font-weight: 600;
}
QPlainTextEdit#markdownEditor {
    background-color: $editor_bg;
    border: 1px solid $editor_border;
    border-radius: 12px;
    padding: 12px 14px;
    font-size: 11pt;
    color: $editor_text;
    selection-background-color: $selection_bg;
    selection-color: $text;
}
QPlainTextEdit#markdownEditor:focus {
    border-color: $focus_border;
}
QPlainTextEdit#markdownEditor:disabled {
    background-color: $editor_disabled_bg;
    color: $editor_disabled_text;
}
QLineEdit#outputPath {
    background-color: $input_bg;
    border: 1px solid $input_border;
    border-radius: 9px;
    padding: 9px 13px;
    color: $input_text;
    font-size: 10pt;
    selection-background-color: $selection_bg;
    selection-color: $text;
}
QLineEdit#outputPath:focus {
    border-color: $focus_border;
}
QLineEdit#outputPath:disabled {
    background-color: $disabled_bg;
    color: $disabled_text;
    border-color: $disabled_border;
}
QLineEdit#searchInput {
    background-color: $input_bg;
    border: 1px solid $input_border;
    border-radius: 8px;
    padding: 8px 11px;
    color: $input_text;
    font-size: 10pt;
    selection-background-color: $selection_bg;
    selection-color: $text;
}
QLineEdit#searchInput:focus {
    border-color: $focus_border;
}
QLineEdit#searchInput:disabled {
    background-color: $disabled_bg;
    color: $disabled_text;
    border-color: $disabled_border;
}
QDialog#renameDialog {
    background-color: $bg;
}
QLabel#renameTitle {
    font-size: 14pt;
    font-weight: 700;
    color: $heading;
}
QLabel#renameHint {
    color: $muted;
    font-size: 9pt;
}
QLabel#renameFieldLabel {
    color: $field;
    font-size: 9.5pt;
    font-weight: 600;
    padding-top: 4px;
}
QLineEdit#renameInput {
    background-color: $input_bg;
    border: 1px solid $input_border;
    border-radius: 8px;
    padding: 8px 11px;
    color: $input_text;
    font-size: 10pt;
    selection-background-color: $selection_bg;
    selection-color: $text;
}
QLineEdit#renameInput:focus {
    border-color: $focus_border;
}
QLabel#renameSuffix {
    background-color: $panel_bg;
    color: $muted;
    border: 1px solid $panel_border;
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 9.5pt;
    font-weight: 600;
}
QLabel#renameNote {
    color: $faint;
    font-size: 8.5pt;
}
QLabel#renameError {
    color: $error;
    font-size: 9pt;
    font-weight: 600;
}
QPlainTextEdit#hintBox {
    background-color: $panel_bg;
    border: 1px solid $panel_border;
    border-radius: 8px;
    padding: 7px 10px;
    color: $muted;
    font-size: 9.25pt;
    selection-background-color: $selection_bg;
    selection-color: $text;
}
QSplitter#filesSplitter::handle {
    background: transparent;
}
QSplitter#editorSplitter::handle {
    background: transparent;
    width: 8px;
}
QFrame#stylePanel {
    background-color: $panel_bg;
    border: 1px solid $input_border;
    border-radius: 12px;
}
QLabel#stylePanelTitle {
    font-size: 10.5pt;
    font-weight: 700;
    color: $body_strong;
}
QLabel#styleHint {
    color: $muted;
    font-size: 8pt;
}
QLabel#styleInfo {
    color: $accent_text;
    font-size: 8.5pt;
    font-weight: 600;
    padding: 2px 0 0 0;
}
QPushButton#styleButton {
    background-color: $style_bg;
    color: $style_text;
    border: 1px solid $style_border;
    border-radius: 7px;
    padding: 5px 4px;
    font-size: 8.5pt;
    font-weight: 600;
}
QPushButton#styleButton:hover {
    background-color: $style_hover_bg;
    border-color: $style_hover_border;
    color: $style_hover_text;
}
QPushButton#styleButton:pressed {
    background-color: $style_pressed_bg;
}
QPushButton#styleButton:disabled {
    color: $style_disabled_text;
    background-color: $disabled_bg;
    border-color: $disabled_border;
}
QListWidget#lineList {
    background-color: $line_bg;
    border: 1px solid $line_border;
    border-radius: 8px;
    padding: 3px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 8.5pt;
    color: $line_text;
    outline: 0;
}
QListWidget#lineList::item {
    padding: 3px 5px;
    border-radius: 4px;
}
QListWidget#lineList::item:hover {
    background-color: $line_hover_bg;
}
QListWidget#lineList::item:selected {
    background-color: $line_selected_bg;
    color: $line_selected_text;
}
QListWidget#lineList:disabled {
    background-color: $line_disabled_bg;
    color: $line_disabled_text;
    border-color: $disabled_border;
}
QFrame#dropZone {
    background-color: $drop_bg;
    border: 2px dashed $drop_border;
    border-radius: 14px;
}
QFrame#dropZone:hover {
    background-color: $drop_hover_bg;
    border-color: $drop_hover_border;
}
QFrame#dropZone[dragActive="true"] {
    background-color: $drop_active_bg;
    border: 2px solid $accent;
}
QFrame#dropZone:disabled {
    background-color: $drop_disabled_bg;
    border-color: $drop_disabled_border;
}
QLabel#dropTitle {
    font-size: 14.5pt;
    font-weight: 700;
    color: $drop_title;
}
QLabel#dropSubtitle {
    font-size: 9.5pt;
    color: $muted;
}
QFrame#dropZone:disabled QLabel#dropTitle {
    color: $drop_disabled_title;
}
QFrame#dropZone:disabled QLabel#dropSubtitle {
    color: $drop_disabled_subtitle;
}

QPushButton {
    outline: 0;
}
QPushButton#primaryButton {
    background-color: $accent;
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 12px 30px;
    font-size: 11pt;
    font-weight: 700;
}
QPushButton#primaryButton:hover {
    background-color: $accent_hover;
}
QPushButton#primaryButton:pressed {
    background-color: $accent_pressed;
}
QPushButton#primaryButton:disabled {
    background-color: $primary_disabled_bg;
    color: $primary_disabled_text;
}
QPushButton#secondaryButton {
    background-color: $button_bg;
    color: $button_text;
    border: 1px solid $button_border;
    border-radius: 9px;
    padding: 9px 18px;
    font-size: 9.75pt;
    font-weight: 600;
}
QPushButton#secondaryButton:hover {
    background-color: $button_hover_bg;
    border-color: $button_hover_border;
}
QPushButton#secondaryButton:pressed {
    background-color: $button_pressed_bg;
}
QPushButton#secondaryButton:disabled {
    color: $disabled_text;
    background-color: $disabled_bg;
    border-color: $disabled_border;
}
QPushButton#ghostButton {
    background: transparent;
    border: none;
    border-radius: 8px;
    color: $ghost_text;
    padding: 7px 12px;
    font-size: 9.5pt;
    font-weight: 600;
}
QPushButton#ghostButton:hover {
    background-color: $ghost_hover_bg;
    color: $ghost_hover_text;
}
QPushButton#ghostButton:pressed {
    background-color: $ghost_pressed_bg;
}
QPushButton#ghostButton:disabled {
    color: $ghost_disabled;
    background: transparent;
}
QPushButton#targetButton {
    background-color: $target_bg;
    color: $target_text;
    border: 1px solid $target_border;
    border-radius: 9px;
    padding: 10px 17px;
    font-size: 9.75pt;
    font-weight: 600;
}
QPushButton#targetButton:hover {
    background-color: $target_hover_bg;
    border-color: $target_hover_border;
}
QPushButton#targetButton:checked {
    background-color: $target_checked_bg;
    color: $target_checked_text;
    border: 1px solid $target_checked_border;
}
QPushButton#targetButton:disabled {
    color: $disabled_text;
    background-color: $disabled_bg;
    border-color: $disabled_border;
}

QTableWidget#fileTable {
    background: transparent;
    border: none;
    outline: 0;
    selection-background-color: $accent_soft;
    selection-color: $text;
}
QTableWidget#fileTable::item {
    padding: 4px 8px;
    border: none;
    border-bottom: 1px solid $table_item_border;
}
QTableWidget#fileTable::item:selected {
    background-color: $accent_soft;
    color: $text;
}
QHeaderView {
    background: transparent;
}
QHeaderView::section {
    background-color: transparent;
    color: $header_text;
    border: none;
    border-bottom: 1px solid $header_border;
    padding: 4px 8px 10px 8px;
    font-size: 8.5pt;
    font-weight: 700;
}
QTableCornerButton::section {
    background: transparent;
    border: none;
}

QProgressBar {
    background-color: $progress_bg;
    border: none;
    border-radius: 4px;
    min-height: 8px;
    max-height: 8px;
}
QProgressBar::chunk {
    background-color: $accent;
    border-radius: 4px;
}

QPlainTextEdit#logView {
    background-color: $log_bg;
    border: 1px solid $log_border;
    border-radius: 10px;
    padding: 8px 10px;
    color: $log_text;
    selection-background-color: $selection_bg;
    selection-color: $text;
}

QScrollBar:vertical {
    background: transparent;
    width: 12px;
    margin: 2px 1px 2px 1px;
}
QScrollBar::handle:vertical {
    background: $scroll_handle;
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: $scroll_hover;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
QScrollBar:horizontal {
    background: transparent;
    height: 12px;
    margin: 1px 2px 1px 2px;
}
QScrollBar::handle:horizontal {
    background: $scroll_handle;
    border-radius: 4px;
    min-width: 28px;
}
QScrollBar::handle:horizontal:hover {
    background: $scroll_hover;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: transparent;
}

QToolTip {
    background-color: $tooltip_bg;
    color: $tooltip_text;
    border: 1px solid $tooltip_border;
    padding: 5px 7px;
    font-size: 9pt;
}
"""
)


def normalize_mode(mode: object) -> str:
    """Return ``"dark"`` or ``"light"`` for any stored setting value."""
    if isinstance(mode, str) and mode.strip().lower() in {"dark", "dark_mode", "true", "1"}:
        return "dark"
    if isinstance(mode, (int, float)) and not isinstance(mode, bool):
        return "dark" if mode else "light"
    if isinstance(mode, bool):
        return "dark" if mode else "light"
    return "light"


def tokens_for(mode: object) -> dict[str, str]:
    return PALETTES[normalize_mode(mode)]


def stylesheet_for(mode: object) -> str:
    return _QSS_TEMPLATE.substitute(tokens_for(mode))


def palette_for(mode: object):
    """Build a QPalette that matches the selected theme for native dialogs."""
    from PySide6.QtGui import QColor, QPalette

    tokens = tokens_for(mode)
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(tokens["bg"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(tokens["text"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(tokens["editor_bg"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(tokens["panel_bg"]))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(tokens["tooltip_bg"]))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(tokens["tooltip_text"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(tokens["text"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(tokens["button_bg"]))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(tokens["button_text"]))
    palette.setColor(QPalette.ColorRole.BrightText, QColor(tokens["error"]))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(tokens["accent"]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.Link, QColor(tokens["accent_text"]))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(tokens["faint"]))
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(tokens["disabled_text"]))
    palette.setColor(
        QPalette.ColorGroup.Disabled,
        QPalette.ColorRole.Base,
        QColor(tokens["disabled_bg"]),
    )
    palette.setColor(
        QPalette.ColorGroup.Disabled,
        QPalette.ColorRole.Button,
        QColor(tokens["disabled_bg"]),
    )
    return palette


def set_active_theme(mode: object) -> str:
    """Select the palette used by direct color lookups in the UI."""
    normalized = normalize_mode(mode)
    tokens = PALETTES[normalized]
    globals().update(
        {
            "BG": tokens["bg"],
            "CARD": tokens["card"],
            "BORDER": tokens["border"],
            "TEXT": tokens["text"],
            "MUTED": tokens["muted"],
            "FAINT": tokens["faint"],
            "ACCENT": tokens["accent"],
            "ACCENT_HOVER": tokens["accent_hover"],
            "ACCENT_PRESSED": tokens["accent_pressed"],
            "ACCENT_SOFT": tokens["accent_soft"],
            "READY": tokens["ready"],
            "SUCCESS": tokens["success"],
            "UP_TO_DATE": tokens["up_to_date"],
            "WARNING": tokens["warning"],
            "ERROR": tokens["error"],
            "DUP_SKIPPED": tokens["dup_skipped"],
            "UPLOAD_BG": tokens["upload_bg"],
            "UPLOAD_FG": tokens["upload_fg"],
            "EMPTY_TITLE": tokens["empty_title"],
            "EMPTY_SUBTITLE": tokens["empty_subtitle"],
            "ACTIVE_MODE": normalized,
        }
    )
    return normalized


def apply_to_application(app, mode: object) -> str:
    """Apply palette and stylesheet to the running QApplication."""
    normalized = set_active_theme(mode)
    if app.property("fileConverterTheme") == normalized:
        return normalized
    app.setPalette(palette_for(normalized))
    app.setStyleSheet(stylesheet_for(normalized))
    app.setProperty("fileConverterTheme", normalized)
    return normalized


STYLESHEET = stylesheet_for("light")
DARK_STYLESHEET = stylesheet_for("dark")
LIGHT_STYLESHEET = STYLESHEET
set_active_theme("light")
