"""PySide6 desktop interface for File Converter."""

from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QItemSelectionModel,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSettings,
    Qt,
    QThread,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QFontDatabase,
    QGuiApplication,
    QIcon,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QShortcut,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .core import (
    FORMATS,
    ConversionError,
    ItemStatus,
    Plan,
    PlanItem,
    TargetFormat,
    build_plan,
    coerce_target,
    conversion_order,
    convert_file,
    format_for_path,
    markdown_preview,
    rename_source_file,
    unique_output_path,
    validate_base_name,
)
from .structure import (
    STYLE_SPECS,
    apply_markdown_style,
    classify_markdown_lines,
    suggest_markdown_structure,
)

ACCEPTED_FILTER = "Supported documents (*.txt *.md *.markdown *.docx);;All files (*.*)"
TARGET_LABELS = {
    TargetFormat.TXT: "Plain text · TXT",
    TargetFormat.MD: "Markdown · MD",
    TargetFormat.DOCX: "Word · DOCX",
}
COL_INCLUDE = 0
COL_NAME = 1
COL_FORMAT = 2
COL_LOCATION = 3
COL_STATUS = 4


def resource_path(relative: str) -> Path:
    """Locate bundled resources both in development and in a PyInstaller exe."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / relative
    return Path(__file__).resolve().parent.parent / relative


def _upload_pixmap(size: int = 54, dpr: float = 2.0) -> QPixmap:
    px = round(size * dpr)
    pixmap = QPixmap(px, px)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(px / size, px / size)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(theme.UPLOAD_BG))
    painter.drawEllipse(QRectF(0, 0, size, size))

    pen = QPen(
        QColor(theme.UPLOAD_FG),
        2.6,
        Qt.PenStyle.SolidLine,
        Qt.PenCapStyle.RoundCap,
        Qt.PenJoinStyle.RoundJoin,
    )
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    cx = size / 2.0
    painter.drawLine(QPointF(cx, 12), QPointF(cx, 27))
    painter.drawLine(QPointF(cx - 6, 21), QPointF(cx, 27))
    painter.drawLine(QPointF(cx + 6, 21), QPointF(cx, 27))
    painter.drawLine(QPointF(cx - 9, 28), QPointF(cx - 9, 33))
    painter.drawLine(QPointF(cx - 9, 33), QPointF(cx + 9, 33))
    painter.drawLine(QPointF(cx + 9, 33), QPointF(cx + 9, 28))
    painter.end()
    pixmap.setDevicePixelRatio(dpr)
    return pixmap


class DropZone(QFrame):
    """Dashed card that accepts dropped files and acts as a browse button."""

    filesDropped = Signal(list)
    browseRequested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(128)
        self._drag_active = False
        self.setProperty("dragActive", False)
        self.setToolTip("Drop files here or click to browse (Ctrl+O)")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(26, 16, 26, 16)
        layout.setSpacing(18)

        self.icon_label = QLabel()
        self.icon_label.setPixmap(_upload_pixmap())
        self.icon_label.setFixedSize(54, 54)
        self.icon_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        title = QLabel("Drop files here")
        title.setObjectName("dropTitle")
        title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        subtitle = QLabel("or click anywhere here to browse — TXT, Markdown (.md) and Word (.docx)")
        subtitle.setObjectName("dropSubtitle")
        subtitle.setWordWrap(True)
        subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        subtitle.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        text_col.addStretch(1)
        text_col.addWidget(title)
        text_col.addWidget(subtitle)
        text_col.addStretch(1)

        self.browse_btn = QPushButton("Add Files…")
        self.browse_btn.setObjectName("secondaryButton")
        self.browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browse_btn.setToolTip("Add one or more files (Ctrl+O)")
        self.browse_btn.clicked.connect(self.browseRequested)

        layout.addWidget(self.icon_label)
        layout.addLayout(text_col, 1)
        layout.addWidget(self.browse_btn)

    def refresh_theme(self) -> None:
        self.icon_label.setPixmap(_upload_pixmap())

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.browseRequested.emit()
        super().mouseReleaseEvent(event)

    @staticmethod
    def _local_files(mime) -> list[str]:
        if not mime.hasUrls():
            return []
        return [url.toLocalFile() for url in mime.urls() if url.isLocalFile()]

    def _set_drag_active(self, active: bool) -> None:
        if active == self._drag_active:
            return
        self._drag_active = active
        self.setProperty("dragActive", active)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def dragEnterEvent(self, event) -> None:
        if self._local_files(event.mimeData()):
            self._set_drag_active(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if self._local_files(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._set_drag_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._set_drag_active(False)
        files = self._local_files(event.mimeData())
        if files:
            event.acceptProposedAction()
            self.filesDropped.emit(files)
        else:
            event.ignore()


class FileTable(QTableWidget):
    """File list with a painted empty-state message and Delete/F2 support."""

    deletePressed = Signal()
    renamePressed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(0, 5, parent)
        self.setObjectName("fileTable")
        self.setHorizontalHeaderLabels(["Include", "Name", "Format", "Location", "Status"])

        header = self.horizontalHeader()
        header.setSectionResizeMode(COL_INCLUDE, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_FORMAT, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(COL_LOCATION, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_STATUS, QHeaderView.ResizeMode.Stretch)
        header.resizeSection(COL_INCLUDE, 66)
        header.resizeSection(COL_FORMAT, 88)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setHighlightSections(False)
        header.setSectionsClickable(False)
        include_header = self.horizontalHeaderItem(COL_INCLUDE)
        if include_header is not None:
            include_header.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        fmt_header = self.horizontalHeaderItem(COL_FORMAT)
        if fmt_header is not None:
            fmt_header.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

        vertical = self.verticalHeader()
        vertical.setVisible(False)
        vertical.setDefaultSectionSize(42)

        self.setShowGrid(False)
        self.setAlternatingRowColors(False)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setAcceptDrops(False)
        self.viewport().setAcceptDrops(False)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.deletePressed.emit()
            event.accept()
            return
        if event.key() == Qt.Key.Key_F2:
            self.renamePressed.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        visible = False
        for row in range(self.rowCount()):
            if not self.isRowHidden(row):
                visible = True
                break
        if visible:
            return
        if self.rowCount() == 0:
            title_text = "No files yet"
            subtitle_text = "Drop files anywhere in this window, or click Add Files to begin"
        else:
            title_text = "No files match your search"
            subtitle_text = "Try a different file name or folder, or clear the search."
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = self.viewport().rect()
        center_y = rect.center().y()

        title_font = QFont(self.font())
        title_font.setPointSize(12)
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        painter.setPen(QColor(theme.EMPTY_TITLE))
        painter.drawText(
            QRect(rect.left(), center_y - 36, rect.width(), 28),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
            title_text,
        )

        sub_font = QFont(self.font())
        sub_font.setPointSize(9)
        painter.setFont(sub_font)
        painter.setPen(QColor(theme.EMPTY_SUBTITLE))
        painter.drawText(
            QRect(rect.left() + 12, center_y - 2, rect.width() - 24, 24),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            subtitle_text,
        )
        painter.end()


class ConversionWorker(QThread):
    """Runs conversions sequentially off the UI thread."""

    fileStarted = Signal(int, str)
    fileFinished = Signal(int, str, bool, str, str)
    progressChanged = Signal(int, int)

    def __init__(
        self,
        paths: list[str],
        target: str,
        output_dir: str | None = None,
        edits: dict[str, str] | None = None,
        output_stems: dict[str, str] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._paths = paths
        self._target = target
        self._output_dir = output_dir
        self._edits = edits or {}
        self._output_stems = output_stems or {}

    def run(self) -> None:  # noqa: D401 (Qt entry point)
        total = len(self._paths)
        done = 0
        for index, path in enumerate(self._paths):
            if self.isInterruptionRequested():
                break
            self.fileStarted.emit(index, path)
            try:
                key = os.path.normcase(os.path.abspath(path))
                edited = self._edits.get(key)
                output_stem = self._output_stems.get(key)
                result = convert_file(
                    Path(path),
                    self._target,
                    output_dir=self._output_dir,
                    markdown_text=edited,
                    output_stem=output_stem,
                )
                details: list[str] = []
                if edited is not None:
                    details.append("saved your edits")
                if result.renamed:
                    stem = output_stem or Path(path).stem
                    expected = f"{stem}{FORMATS[self._target].extension}"
                    where = " in the output folder" if self._output_dir else ""
                    details.append(f"auto-renamed because {expected} already exists{where}")
                if result.warnings:
                    details.append("; ".join(result.warnings))
                self.fileFinished.emit(index, path, True, str(result.output), "; ".join(details))
            except ConversionError as exc:
                self.fileFinished.emit(index, path, False, str(exc), "")
            except Exception as exc:  # safety net: never kill the UI thread
                self.fileFinished.emit(index, path, False, f"Unexpected error: {exc}", "")
            done += 1
            self.progressChanged.emit(done, total)


class RenameDialog(QDialog):
    """Modal dialog for renaming an input file and/or customizing its output name."""

    def __init__(
        self,
        source: str | Path,
        target: TargetFormat | str,
        output_stem: str | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("renameDialog")
        self.setWindowTitle("Rename file — File Converter")
        self.setModal(True)
        self.setMinimumWidth(520)
        icon_file = resource_path("assets/icon.ico")
        if icon_file.exists():
            self.setWindowIcon(QIcon(str(icon_file)))

        source_path = Path(source)
        target_fmt = coerce_target(target)
        target_info = FORMATS[target_fmt.value]
        initial_input = source_path.stem
        initial_output = output_stem if output_stem is not None else initial_input
        self._result: tuple[str, str] | None = None
        self._output_follows_input = initial_output == initial_input

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.setSpacing(8)

        title = QLabel("Rename file")
        title.setObjectName("renameTitle")
        hint = QLabel(
            "Edit the input name to rename the actual file on disk, and/or the output name "
            "used when you convert. Extensions are fixed; output names last for this session only."
        )
        hint.setObjectName("renameHint")
        hint.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addSpacing(4)

        input_label = QLabel("Input file name")
        input_label.setObjectName("renameFieldLabel")
        input_row = QHBoxLayout()
        input_row.setSpacing(6)
        self.input_edit = QLineEdit(initial_input)
        self.input_edit.setObjectName("renameInput")
        self.input_edit.setAccessibleName("Input file name")
        self.input_edit.setClearButtonEnabled(True)
        self.input_edit.setToolTip(
            "Changes the real file on disk after confirmation. The extension stays the same."
        )
        self.input_edit.textEdited.connect(self._on_input_edited)
        self.input_suffix = QLabel(source_path.suffix)
        self.input_suffix.setObjectName("renameSuffix")
        self.input_suffix.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.input_suffix.setMinimumWidth(58)
        self.input_suffix.setToolTip("The input extension is kept")
        input_row.addWidget(self.input_edit, 1)
        input_row.addWidget(self.input_suffix)
        layout.addWidget(input_label)
        layout.addLayout(input_row)

        output_label = QLabel(f"Output file name · {target_info.label}")
        output_label.setObjectName("renameFieldLabel")
        output_row = QHBoxLayout()
        output_row.setSpacing(6)
        self.output_edit = QLineEdit(initial_output)
        self.output_edit.setObjectName("renameInput")
        self.output_edit.setAccessibleName("Output file name")
        self.output_edit.setClearButtonEnabled(True)
        self.output_edit.setToolTip(
            "Base name for the converted file. The target format extension is added automatically."
        )
        self.output_edit.textEdited.connect(self._on_output_edited)
        self.output_suffix = QLabel(target_info.extension)
        self.output_suffix.setObjectName("renameSuffix")
        self.output_suffix.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.output_suffix.setMinimumWidth(58)
        self.output_suffix.setToolTip("The output extension follows the selected target format")
        output_row.addWidget(self.output_edit, 1)
        output_row.addWidget(self.output_suffix)
        layout.addWidget(output_label)
        layout.addLayout(output_row)

        note = QLabel(
            "Existing output files are never overwritten — (1), (2)… is added when a name is taken."
        )
        note.setObjectName("renameNote")
        note.setWordWrap(True)
        layout.addWidget(note)

        self.error_label = QLabel("")
        self.error_label.setObjectName("renameError")
        self.error_label.setWordWrap(True)
        self.error_label.setMinimumHeight(18)
        layout.addWidget(self.error_label)
        layout.addSpacing(4)

        button_row = QHBoxLayout()
        button_row.setSpacing(8)
        button_row.addStretch(1)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("secondaryButton")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.clicked.connect(self.reject)
        self.apply_btn = QPushButton("Apply")
        self.apply_btn.setObjectName("primaryButton")
        self.apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_btn.setMinimumWidth(104)
        self.apply_btn.setDefault(True)
        self.apply_btn.setAutoDefault(False)
        self.apply_btn.clicked.connect(self._apply)
        self.cancel_btn.setAutoDefault(False)
        button_row.addWidget(self.cancel_btn)
        button_row.addWidget(self.apply_btn)
        layout.addLayout(button_row)

    def _on_input_edited(self, text: str) -> None:
        self.error_label.setText("")
        if self._output_follows_input:
            self.output_edit.setText(text)

    def _on_output_edited(self, _text: str) -> None:
        self.error_label.setText("")
        self._output_follows_input = False

    def _validate(self) -> tuple[str, str] | None:
        try:
            input_stem = validate_base_name(self.input_edit.text())
            output_stem = validate_base_name(self.output_edit.text())
        except ConversionError as exc:
            self.error_label.setText(str(exc))
            return None
        self.error_label.setText("")
        return input_stem, output_stem

    def _apply(self) -> None:
        values = self._validate()
        if values is None:
            return
        self._result = values
        self.accept()

    def names(self) -> tuple[str, str] | None:
        """Return the validated (input_stem, output_stem) after Apply, else None."""
        return self._result


class MarkdownEditorWindow(QWidget):
    """Large, reusable top-level window for reviewing and editing Markdown."""

    textEdited = Signal(str)
    resetRequested = Signal()
    suggestRequested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.setObjectName("editorWindow")
        self.setWindowTitle("Edit Markdown — File Converter")
        icon_file = resource_path("assets/icon.ico")
        if icon_file.exists():
            self.setWindowIcon(QIcon(str(icon_file)))
        self.setMinimumSize(760, 560)
        self.resize(1060, 780)
        self._loading = False
        self._syncing_panel = False
        self._style_rows = []
        self._build_ui()
        self._update_style_panel_enabled()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 16)
        root.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(12)
        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        self.title_label = QLabel("Edit Markdown")
        self.title_label.setObjectName("editorTitle")
        self.file_label = QLabel("No file selected")
        self.file_label.setObjectName("editorFile")
        self.file_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.path_label = QLabel("")
        self.path_label.setObjectName("editorPath")
        self.path_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_col.addWidget(self.title_label)
        title_col.addWidget(self.file_label)
        title_col.addWidget(self.path_label)
        header.addLayout(title_col, 1)

        self.target_label = QLabel("")
        self.target_label.setObjectName("editorTarget")
        header.addWidget(self.target_label, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(header)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)
        self.suggest_btn = QPushButton("Suggest Structure")
        self.suggest_btn.setObjectName("secondaryButton")
        self.suggest_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.suggest_btn.setToolTip(
            "Locally detect titles, headings and list structure and tidy the Markdown spacing"
        )
        self.suggest_btn.clicked.connect(self.suggestRequested)
        self.reset_btn = QPushButton("Reset Edits")
        self.reset_btn.setObjectName("ghostButton")
        self.reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_btn.setToolTip(
            "Discard edits for this file and restore the generated Markdown preview"
        )
        self.reset_btn.clicked.connect(self.resetRequested)
        self.close_btn = QPushButton("Close")
        self.close_btn.setObjectName("ghostButton")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setToolTip("Close the editor — your edits are kept for Convert (Esc)")
        self.close_btn.clicked.connect(self.close)
        toolbar.addWidget(self.suggest_btn)
        toolbar.addWidget(self.reset_btn)
        toolbar.addStretch(1)
        toolbar.addWidget(self.close_btn)
        root.addLayout(toolbar)

        self.editor = QPlainTextEdit()
        self.editor.setObjectName("markdownEditor")
        self.editor.setAcceptDrops(False)
        self.editor.viewport().setAcceptDrops(False)
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.editor.setPlaceholderText("Markdown preview appears here.")
        families = set(QFontDatabase.families())
        editor_font = None
        for family in ("Cascadia Mono", "Cascadia Code", "Consolas", "Courier New"):
            if family in families:
                editor_font = QFont(family, 11)
                break
        if editor_font is None:
            editor_font = QFont(self.font())
            editor_font.setPointSize(11)
        self.editor.setFont(editor_font)
        self.editor.setTabStopDistance(self.editor.fontMetrics().horizontalAdvance(" ") * 4)
        self.editor.textChanged.connect(self._on_text_changed)
        self.editor.cursorPositionChanged.connect(self._on_editor_cursor_moved)

        self.editor_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.editor_splitter.setObjectName("editorSplitter")
        self.editor_splitter.setChildrenCollapsible(False)
        self.editor_splitter.addWidget(self.editor)
        self.style_panel = self._build_style_panel()
        self.editor_splitter.addWidget(self.style_panel)
        self.editor_splitter.setStretchFactor(0, 1)
        self.editor_splitter.setStretchFactor(1, 0)
        self.editor_splitter.setSizes([760, 280])
        root.addWidget(self.editor_splitter, 1)

        self.info_label = QLabel("")
        self.info_label.setObjectName("editorInfo")
        self.info_label.setWordWrap(True)
        self.info_label.setProperty("tone", "muted")
        root.addWidget(self.info_label)

        self.hint_label = QLabel("Changes are applied when you click Convert in the main window.")
        self.hint_label.setObjectName("hintLabel")
        self.hint_label.setWordWrap(True)
        root.addWidget(self.hint_label)

        self._escape_shortcut = QShortcut(QKeySequence("Esc"), self)
        self._escape_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._escape_shortcut.activated.connect(self.close)

        self.set_actions_enabled(False, False)

    # ------------------------------------------------------- style panel
    def _build_style_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("stylePanel")
        panel.setMinimumWidth(260)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        self.style_title = QLabel("Line-by-line styles")
        self.style_title.setObjectName("stylePanelTitle")
        layout.addWidget(self.style_title)

        self.style_hint = QLabel(
            "Select one or more lines, then apply a Markdown style to them."
        )
        self.style_hint.setObjectName("styleHint")
        self.style_hint.setWordWrap(True)
        layout.addWidget(self.style_hint)

        self.style_info = QLabel("No lines to style.")
        self.style_info.setObjectName("styleInfo")
        self.style_info.setWordWrap(True)
        layout.addWidget(self.style_info)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(5)
        grid.setVerticalSpacing(5)
        self.style_buttons: dict[str, QPushButton] = {}
        for index, (key, label, tooltip) in enumerate(STYLE_SPECS):
            button = QPushButton(label)
            button.setObjectName("styleButton")
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(tooltip)
            button.clicked.connect(
                lambda _checked=False, style_key=key: self.apply_style(style_key)
            )
            grid.addWidget(button, index // 3, index % 3)
            self.style_buttons[key] = button
        for column in range(3):
            grid.setColumnStretch(column, 1)
        layout.addLayout(grid)

        self.line_list = QListWidget()
        self.line_list.setObjectName("lineList")
        self.line_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.line_list.setUniformItemSizes(True)
        self.line_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.line_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.line_list.setMinimumHeight(120)
        self.line_list.itemSelectionChanged.connect(self._on_line_selection_changed)
        layout.addWidget(self.line_list, 1)

        self.style_footer = QLabel("Ctrl+Z in the editor undoes a style change.")
        self.style_footer.setObjectName("styleHint")
        self.style_footer.setWordWrap(True)
        layout.addWidget(self.style_footer)
        return panel

    def _current_editor_line(self) -> int:
        return self.editor.textCursor().blockNumber() + 1

    def _select_panel_line(self, line_number: int, scroll: bool = True) -> None:
        item = None
        for row in range(self.line_list.count()):
            candidate = self.line_list.item(row)
            if candidate.data(Qt.ItemDataRole.UserRole) == line_number:
                item = candidate
                break
        if item is None and self.line_list.count():
            if line_number <= 1:
                item = self.line_list.item(0)
            else:
                item = self.line_list.item(self.line_list.count() - 1)
        self.line_list.clearSelection()
        if item is not None:
            self.line_list.setCurrentItem(
                item, QItemSelectionModel.SelectionFlag.ClearAndSelect
            )
            if scroll:
                self.line_list.scrollToItem(item)

    def _label_for_line(self, number: int) -> str:
        for row in self._style_rows:
            if row.number == number:
                return row.label
        return "Text"

    def _refresh_styles_panel(self, keep_line: int | None = None) -> None:
        previous = self._syncing_panel
        self._syncing_panel = True
        try:
            text = self.editor.toPlainText()
            target = keep_line if keep_line is not None else self._current_editor_line()
            self._style_rows = classify_markdown_lines(text)
            self.line_list.clear()
            for row in self._style_rows:
                preview = row.text.strip()
                if len(preview) > 40:
                    preview = preview[:39].rstrip() + "…"
                item = QListWidgetItem(
                    f"{row.number:>3}  {row.label:<10}  {preview}"
                )
                item.setData(Qt.ItemDataRole.UserRole, row.number)
                if row.text.strip():
                    item.setToolTip(f"Line {row.number} · {row.label}\n{row.text}")
                else:
                    item.setToolTip(f"Line {row.number} · {row.label}")
                self.line_list.addItem(item)
            if self._style_rows:
                self._select_panel_line(target)
            self._update_style_info()
            self._update_style_panel_enabled()
        finally:
            self._syncing_panel = previous

    def _panel_selected_lines(self) -> list[int]:
        numbers: set[int] = set()
        for item in self.line_list.selectedItems():
            data = item.data(Qt.ItemDataRole.UserRole)
            if data is not None:
                numbers.add(int(data))
        if numbers:
            return sorted(numbers)
        return [self._current_editor_line()]

    def _update_style_info(self) -> None:
        if not self._style_rows:
            self.style_info.setText("No lines to style.")
            return
        selected = self._panel_selected_lines()
        if len(selected) == 1:
            self.style_info.setText(
                f"Line {selected[0]} · {self._label_for_line(selected[0])}"
            )
        else:
            self.style_info.setText(
                f"{len(selected)} lines selected · first: "
                f"{self._label_for_line(selected[0])}"
            )

    def _update_style_panel_enabled(self) -> None:
        has_text = bool(self.editor.toPlainText().strip())
        editable = has_text and not self.editor.isReadOnly()
        for button in self.style_buttons.values():
            button.setEnabled(editable)
        self.line_list.setEnabled(has_text and self.line_list.count() > 0)

    def _on_line_selection_changed(self) -> None:
        if self._loading or self._syncing_panel:
            return
        selected = self._panel_selected_lines()
        self._syncing_panel = True
        try:
            document = self.editor.document()
            first_block = document.findBlockByNumber(selected[0] - 1)
            last_block = document.findBlockByNumber(selected[-1] - 1)
            if first_block.isValid():
                if not last_block.isValid():
                    last_block = first_block
                cursor = QTextCursor(first_block)
                end_position = last_block.position() + max(
                    0, last_block.length() - 1
                )
                cursor.setPosition(end_position, QTextCursor.MoveMode.KeepAnchor)
                self.editor.setTextCursor(cursor)
                self.editor.ensureCursorVisible()
        finally:
            self._syncing_panel = False
        self._update_style_info()

    def _on_editor_cursor_moved(self) -> None:
        if self._loading or self._syncing_panel:
            return
        self._syncing_panel = True
        try:
            self._select_panel_line(self._current_editor_line())
        finally:
            self._syncing_panel = False
        self._update_style_info()

    def apply_style(self, style: str) -> None:
        """Apply a Markdown style to the lines selected in the panel/editor."""
        if self.editor.isReadOnly():
            return
        current = self.editor.toPlainText()
        selected = self._panel_selected_lines()
        updated = apply_markdown_style(current, selected, style)
        if updated == current:
            self._refresh_styles_panel(
                keep_line=selected[0] if selected else None
            )
            return
        first_line = min(selected) if selected else 1
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(updated)
        cursor.endEditBlock()
        document = self.editor.document()
        block = document.findBlockByNumber(max(0, first_line - 1))
        if not block.isValid():
            block = document.lastBlock()
        self.editor.setTextCursor(QTextCursor(block))
        self._refresh_styles_panel(keep_line=first_line)
        self.editor.ensureCursorVisible()

    # ----------------------------------------------------------- updates
    @staticmethod
    def _repolish(widget: QWidget) -> None:
        style = widget.style()
        if style is not None:
            style.unpolish(widget)
            style.polish(widget)
        widget.update()

    def _on_text_changed(self) -> None:
        if self._loading:
            return
        if not self._syncing_panel:
            self._refresh_styles_panel()
        self.textEdited.emit(self.editor.toPlainText())

    def set_file_info(self, name: str, path: str = "", target_text: str = "") -> None:
        self.file_label.setText(name)
        self.file_label.setToolTip(path)
        self.path_label.setText(path)
        self.path_label.setToolTip(path)
        self.target_label.setText(target_text)
        title = f"{name} — Edit Markdown" if name else "Edit Markdown"
        self.setWindowTitle(title)

    def set_info(self, text: str, tone: str = "muted", tooltip: str = "") -> None:
        self.info_label.setText(text)
        self.info_label.setToolTip(tooltip)
        if self.info_label.property("tone") != tone:
            self.info_label.setProperty("tone", tone)
            self._repolish(self.info_label)

    def set_actions_enabled(self, suggest_enabled: bool, reset_enabled: bool) -> None:
        self.suggest_btn.setEnabled(suggest_enabled)
        self.reset_btn.setEnabled(reset_enabled)

    def set_editor_read_only(self, read_only: bool) -> None:
        self.editor.setReadOnly(read_only)
        self._update_style_panel_enabled()

    def load_text(self, text: str, read_only: bool = False, placeholder: str = "") -> None:
        """Replace the editor content without emitting textEdited (fresh load)."""
        self._loading = True
        try:
            self.editor.setPlainText(text)
            self.editor.document().setModified(False)
            self.editor.setPlaceholderText(placeholder)
            self.editor.setReadOnly(read_only)
            if text:
                cursor = self.editor.textCursor()
                cursor.movePosition(QTextCursor.MoveOperation.Start)
                self.editor.setTextCursor(cursor)
                self.editor.ensureCursorVisible()
        finally:
            self._loading = False
        self._refresh_styles_panel()

    def replace_text_undoable(self, text: str) -> None:
        """Replace all editor text as one undoable edit (emits textEdited)."""
        if self.editor.toPlainText() == text:
            return
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(text)
        cursor.endEditBlock()
        self.editor.moveCursor(QTextCursor.MoveOperation.Start)


class MainWindow(QMainWindow):
    conversionFinished = Signal(int, int)  # (succeeded, failed)
    DEFAULT_WIDTH = 1280
    DEFAULT_HEIGHT = 900
    MIN_WIDTH = 1040
    MIN_HEIGHT = 720
    # Leaves room for the title bar/frame and screen edges when clamping.
    SCREEN_MARGIN = 64

    def __init__(self, settings: QSettings | None = None) -> None:
        super().__init__()
        self.setWindowTitle("File Converter")
        icon_file = resource_path("assets/icon.ico")
        if icon_file.exists():
            self.setWindowIcon(QIcon(str(icon_file)))
        self.setMinimumSize(self.MIN_WIDTH, self.MIN_HEIGHT)
        self.resize(self.DEFAULT_WIDTH, self.DEFAULT_HEIGHT)
        self.setAcceptDrops(True)

        self._settings = (
            settings if settings is not None else QSettings("FileConverter", "FileConverter")
        )
        self._paths: list[str] = []
        self._excluded: set[str] = set()
        self._plan: Plan = build_plan([], TargetFormat.MD)
        self._target: TargetFormat = TargetFormat.MD
        self._overrides: dict[str, dict] = {}
        self._row_by_path: dict[str, int] = {}
        self._item_by_key: dict[str, PlanItem] = {}
        self._worker: ConversionWorker | None = None
        self._close_when_done = False
        self._last_output_dir: Path | None = None
        self._last_browse_dir = str(Path.home())
        self._conversion_total = 0
        self._conversion_ok = 0
        self._conversion_fail = 0

        # Editable Markdown previews: {} keyed by normcase(absolute path).
        self._previews: dict[str, dict] = {}
        self._edits: dict[str, str] = {}
        self._editor_key: str | None = None
        self._editor_loaded_key: str | None = None
        self._suggestion_meta: dict[str, tuple[str, list[str]]] = {}
        # Session-only custom output base names, keyed like the other per-file maps.
        self._output_names: dict[str, str] = {}
        self._output_dir: Path | None = None
        self._startup_note = self._load_output_folder_setting()
        self._queue_duplicates = self._load_queue_duplicates_setting()
        self._theme = self._load_theme_setting()
        self._apply_application_theme(self._theme)

        self._build_ui()
        self._setup_shortcuts()
        self._center_on_screen()
        self._refresh_view()
        if self._startup_note:
            self._append_log(self._startup_note)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        self.main_scroll = QScrollArea()
        self.main_scroll.setObjectName("mainScroll")
        self.main_scroll.setWidgetResizable(True)
        self.main_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.main_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.main_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.main_scroll.setAcceptDrops(False)
        self.main_scroll.viewport().setObjectName("mainScrollViewport")
        self.main_scroll.viewport().setAcceptDrops(False)
        self.setCentralWidget(self.main_scroll)

        root = QWidget()
        root.setObjectName("root")
        root.setAcceptDrops(False)
        self.main_scroll.setWidget(root)
        outer = QVBoxLayout(root)
        outer.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        outer.setContentsMargins(28, 22, 28, 20)
        outer.setSpacing(16)

        # Header ----------------------------------------------------------
        header = QHBoxLayout()
        header.setSpacing(14)
        logo = QLabel()
        logo.setFixedSize(54, 54)
        logo_file = resource_path("assets/icon.png")
        if logo_file.exists():
            logo.setPixmap(
                QPixmap(str(logo_file)).scaled(
                    54,
                    54,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("File Converter")
        title.setObjectName("appTitle")
        subtitle = QLabel(
            "TXT · Markdown · Word — edit the Markdown in a large editor, save next to the source or in your chosen folder."
        )
        subtitle.setObjectName("appSubtitle")
        subtitle.setWordWrap(True)
        subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_col.addStretch(1)
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        title_col.addStretch(1)
        pill = QLabel("Desktop · Offline")
        pill.setObjectName("pill")
        self.theme_btn = QPushButton()
        self.theme_btn.setObjectName("themeButton")
        self.theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_btn.clicked.connect(self._toggle_theme)
        header.addWidget(logo)
        header.addLayout(title_col, 1)
        header.addWidget(pill, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self.theme_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self._update_theme_button()
        outer.addLayout(header)

        # Drop zone -------------------------------------------------------
        self.drop_zone = DropZone()
        self.drop_zone.browseRequested.connect(self._browse_files)
        self.drop_zone.filesDropped.connect(self._on_files_dropped)
        outer.addWidget(self.drop_zone)

        # Files card ------------------------------------------------------
        files_card = QFrame()
        files_card.setObjectName("card")
        files_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        files_layout = QVBoxLayout(files_card)
        files_layout.setContentsMargins(20, 16, 20, 10)
        files_layout.setSpacing(8)

        files_header = QHBoxLayout()
        files_header.setSpacing(4)
        files_title = QLabel("Files")
        files_title.setObjectName("sectionTitle")
        self.count_label = QLabel("No files added")
        self.count_label.setObjectName("countLabel")
        self.count_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.edit_btn = QPushButton("Edit Markdown…")
        self.edit_btn.setObjectName("secondaryButton")
        self.edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_btn.setToolTip(
            "Open the Markdown editor for the selected file (Ctrl+E, or double-click the file)"
        )
        self.edit_btn.setEnabled(False)
        self.edit_btn.clicked.connect(self._open_editor_for_selected)
        self.rename_btn = QPushButton("Rename…")
        self.rename_btn.setObjectName("secondaryButton")
        self.rename_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rename_btn.setToolTip(
            "Rename the selected input file on disk or set a custom output name (F2)"
        )
        self.rename_btn.setEnabled(False)
        self.rename_btn.clicked.connect(self._rename_selected)
        self.remove_btn = QPushButton("Remove Selected")
        self.remove_btn.setObjectName("ghostButton")
        self.remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_btn.setToolTip("Remove the selected files from the list (Delete)")
        self.remove_btn.clicked.connect(self._remove_selected)
        self.clear_btn = QPushButton("Clear")
        self.clear_btn.setObjectName("ghostButton")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.setToolTip("Remove all files from the list")
        self.clear_btn.clicked.connect(self._clear_files)
        files_header.addWidget(files_title)
        files_header.addSpacing(6)
        files_header.addWidget(self.count_label)
        files_header.addStretch(1)
        files_header.addWidget(self.edit_btn)
        files_header.addWidget(self.rename_btn)
        files_header.addWidget(self.remove_btn)
        files_header.addWidget(self.clear_btn)
        files_layout.addLayout(files_header)

        search_row = QHBoxLayout()
        search_row.setSpacing(6)
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("searchInput")
        self.search_edit.setPlaceholderText("Search by file name or folder…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setToolTip(
            "Filter the visible file list by file name or folder path. "
            "Hidden files stay queued and still convert."
        )
        self.search_edit.textChanged.connect(self._on_search_changed)
        self.skip_selected_btn = QPushButton("Skip Selected")
        self.skip_selected_btn.setObjectName("ghostButton")
        self.skip_selected_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skip_selected_btn.setToolTip("Exclude the selected files from conversion")
        self.skip_selected_btn.setEnabled(False)
        self.skip_selected_btn.clicked.connect(self._skip_selected)
        self.include_selected_btn = QPushButton("Include Selected")
        self.include_selected_btn.setObjectName("ghostButton")
        self.include_selected_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.include_selected_btn.setToolTip(
            "Include the selected excluded files in conversion again"
        )
        self.include_selected_btn.setEnabled(False)
        self.include_selected_btn.clicked.connect(self._include_selected)
        search_row.addWidget(self.search_edit, 1)
        search_row.addWidget(self.skip_selected_btn)
        search_row.addWidget(self.include_selected_btn)
        files_layout.addLayout(search_row)

        self.queue_duplicates_check = QCheckBox("Convert all files with repeated names")
        self.queue_duplicates_check.setObjectName("duplicatesCheck")
        self.queue_duplicates_check.setCursor(Qt.CursorShape.PointingHandCursor)
        self.queue_duplicates_check.setChecked(self._queue_duplicates)
        self.queue_duplicates_check.setToolTip(
            "When checked, files sharing the same base name are all queued and converted. "
            "The highest-priority file (DOCX > MD > TXT; ties keep the first added) keeps "
            "the plain output name and the others get “(1)”, “(2)”… suffixes. When unchecked, "
            "only one file per name is kept."
        )
        self.queue_duplicates_check.toggled.connect(self._on_queue_duplicates_toggled)
        files_layout.addWidget(self.queue_duplicates_check)

        self.table = FileTable()
        self.table.setMinimumWidth(430)
        self.table.setMinimumHeight(190)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.itemDoubleClicked.connect(self._on_row_double_clicked)
        self.table.itemChanged.connect(self._on_table_item_changed)
        self.table.deletePressed.connect(self._remove_selected)
        self.table.renamePressed.connect(self._rename_selected)
        files_layout.addWidget(self.table, 1)
        outer.addWidget(files_card, 1)

        # Convert card ----------------------------------------------------
        convert_card = QFrame()
        convert_card.setObjectName("card")
        convert_layout = QVBoxLayout(convert_card)
        convert_layout.setContentsMargins(20, 16, 20, 14)
        convert_layout.setSpacing(12)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        to_label = QLabel("Convert to")
        to_label.setObjectName("fieldLabel")
        controls.addWidget(to_label)
        controls.addSpacing(2)

        self.target_group = QButtonGroup(self)
        self.target_group.setExclusive(True)
        self.target_buttons: list[QPushButton] = []
        for fmt in (TargetFormat.TXT, TargetFormat.MD, TargetFormat.DOCX):
            button = QPushButton(TARGET_LABELS[fmt])
            button.setObjectName("targetButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setChecked(fmt is self._target)
            button.clicked.connect(lambda checked=False, f=fmt: self._set_target(f))
            self.target_group.addButton(button)
            self.target_buttons.append(button)
            controls.addWidget(button)
        controls.addStretch(1)

        self.convert_btn = QPushButton("Convert")
        self.convert_btn.setObjectName("primaryButton")
        self.convert_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.convert_btn.setMinimumWidth(140)
        self.convert_btn.clicked.connect(self._start_conversion)
        controls.addWidget(self.convert_btn)
        convert_layout.addLayout(controls)

        output_row = QHBoxLayout()
        output_row.setSpacing(8)
        save_label = QLabel("Save to")
        save_label.setObjectName("fieldLabel")
        self.output_path_edit = QLineEdit()
        self.output_path_edit.setObjectName("outputPath")
        self.output_path_edit.setReadOnly(True)
        self.output_path_edit.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.output_path_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.choose_folder_btn = QPushButton("Choose Folder…")
        self.choose_folder_btn.setObjectName("secondaryButton")
        self.choose_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.choose_folder_btn.setToolTip("Choose where converted files are saved")
        self.choose_folder_btn.clicked.connect(self._choose_output_folder)
        self.reset_folder_btn = QPushButton("Use Source Folders")
        self.reset_folder_btn.setObjectName("ghostButton")
        self.reset_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_folder_btn.setToolTip("Save each converted file next to its source file")
        self.reset_folder_btn.clicked.connect(self._reset_output_folder)
        output_row.addWidget(save_label)
        output_row.addWidget(self.output_path_edit, 1)
        output_row.addWidget(self.choose_folder_btn)
        output_row.addWidget(self.reset_folder_btn)
        convert_layout.addLayout(output_row)
        self._update_output_controls()

        status_row = QHBoxLayout()
        status_row.setSpacing(14)
        self.status_label = QLabel("Add files to get started.")
        self.status_label.setObjectName("statusLabel")
        self.status_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.status_label.setMinimumWidth(0)
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedWidth(220)
        self.progress_bar.setFixedHeight(8)
        status_row.addWidget(self.status_label, 1)
        status_row.addWidget(self.progress_bar, 0, Qt.AlignmentFlag.AlignVCenter)
        convert_layout.addLayout(status_row)

        self.hint_box = QPlainTextEdit()
        self.hint_box.setObjectName("hintBox")
        self.hint_box.setReadOnly(True)
        self.hint_box.setFixedHeight(112)
        self.hint_box.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.hint_box.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.hint_box.setAcceptDrops(False)
        self.hint_box.viewport().setAcceptDrops(False)
        self.hint_box.setTabChangesFocus(True)
        self.hint_box.setPlainText(
            "Select a file and click Edit Markdown… (or double-click it) to review and edit its "
            "Markdown in a separate window before converting. Select a row and click Rename… "
            "(or press F2) to rename the input file on disk or set a custom output name before "
            "converting. Outputs are saved next to each source file or in your chosen folder. "
            "Existing files are never overwritten — new files automatically get a “(1)”, “(2)”… "
            "suffix. Use Search to filter the visible list (hidden files still convert); untick "
            "Include or select files and click Skip Selected to leave them out of a conversion."
        )
        convert_layout.addWidget(self.hint_box)
        outer.addWidget(convert_card)

        # Activity --------------------------------------------------------
        activity = QVBoxLayout()
        activity.setContentsMargins(2, 2, 2, 0)
        activity.setSpacing(10)
        activity_header = QHBoxLayout()
        activity_title = QLabel("Activity")
        activity_title.setObjectName("sectionTitle")
        self.open_folder_btn = QPushButton("Open Output Folder")
        self.open_folder_btn.setObjectName("secondaryButton")
        self.open_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_folder_btn.setToolTip("Open the folder containing the most recently converted file")
        self.open_folder_btn.setEnabled(False)
        self.open_folder_btn.clicked.connect(self._open_output_folder)
        activity_header.addWidget(activity_title)
        activity_header.addStretch(1)
        activity_header.addWidget(self.open_folder_btn)
        activity.addLayout(activity_header)

        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("logView")
        self.log_view.setReadOnly(True)
        self.log_view.setFixedHeight(156)
        self.log_view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.log_view.setPlaceholderText("Conversion details will appear here.")
        self.log_view.setAcceptDrops(False)
        self.log_view.viewport().setAcceptDrops(False)
        self.log_view.setTabChangesFocus(True)
        families = set(QFontDatabase.families())
        log_font = None
        for family in ("Cascadia Mono", "Cascadia Code", "Consolas", "Courier New"):
            if family in families:
                log_font = QFont(family, 9)
                break
        if log_font is None:
            log_font = QFont(self.font())
            log_font.setPointSize(9)
        self.log_view.setFont(log_font)
        activity.addWidget(self.log_view)
        outer.addLayout(activity)

        # Separate editor window (hidden until needed) --------------------
        self.editor_window = MarkdownEditorWindow(self)
        self.editor_window.textEdited.connect(self._on_editor_text_edited)
        self.editor_window.resetRequested.connect(self._reset_current_edit)
        self.editor_window.suggestRequested.connect(self._suggest_structure_for_current)

    # --------------------------------------------------------- settings
    def _load_output_folder_setting(self) -> str:
        try:
            raw = self._settings.value("output_folder", "")
        except Exception:
            raw = ""
        if not isinstance(raw, str):
            raw = str(raw) if raw else ""
        raw = raw.strip()
        if not raw:
            return ""
        candidate = Path(raw)
        if candidate.is_dir():
            self._output_dir = candidate
            return ""
        try:
            self._settings.setValue("output_folder", "")
            self._settings.sync()
        except Exception:
            pass
        return (
            "The saved output folder was not found, so files will be saved next to "
            f"their source files: {candidate}"
        )

    def _save_output_folder_setting(self) -> None:
        try:
            self._settings.setValue(
                "output_folder", str(self._output_dir) if self._output_dir is not None else ""
            )
            self._settings.sync()
        except Exception:
            pass

    def _load_queue_duplicates_setting(self) -> bool:
        try:
            raw = self._settings.value("queue_duplicates", False)
        except Exception:
            raw = False
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, (int, float)):
            return raw != 0
        if isinstance(raw, str):
            return raw.strip().lower() in {"1", "true", "yes", "on"}
        return False

    def _save_queue_duplicates_setting(self) -> None:
        try:
            self._settings.setValue("queue_duplicates", bool(self._queue_duplicates))
            self._settings.sync()
        except Exception:
            pass

    def _load_theme_setting(self) -> str:
        try:
            raw = self._settings.value("theme", "light")
        except Exception:
            raw = "light"
        return theme.normalize_mode(raw)

    def _save_theme_setting(self) -> None:
        try:
            self._settings.setValue("theme", self._theme)
            self._settings.sync()
        except Exception:
            pass

    def _apply_application_theme(self, mode: str) -> str:
        app = QApplication.instance()
        if app is not None:
            return theme.apply_to_application(app, mode)
        return theme.set_active_theme(mode)

    def _update_theme_button(self) -> None:
        if self._theme == "dark":
            self.theme_btn.setText("Light mode")
            self.theme_btn.setToolTip("Switch to white mode. Your choice is saved for next launch.")
        else:
            self.theme_btn.setText("Dark mode")
            self.theme_btn.setToolTip("Switch to dark mode. Your choice is saved for next launch.")
        self.theme_btn.setAccessibleName(self.theme_btn.text())

    def _toggle_theme(self) -> None:
        self._set_theme("light" if self._theme == "dark" else "dark", persist=True)

    def _set_theme(self, mode: str, persist: bool = False) -> None:
        normalized = theme.normalize_mode(mode)
        old_mode = self._theme
        old_tokens = theme.tokens_for(old_mode)
        new_tokens = theme.tokens_for(normalized)
        color_roles = (
            "ready",
            "success",
            "up_to_date",
            "warning",
            "error",
            "dup_skipped",
            "muted",
        )
        role_by_color = {old_tokens[role]: role for role in color_roles}
        for override in self._overrides.values():
            role = role_by_color.get(override.get("color", ""))
            if role is not None:
                override["color"] = new_tokens[role]
        self._theme = self._apply_application_theme(normalized)
        self.drop_zone.refresh_theme()
        self._update_theme_button()
        if persist:
            self._save_theme_setting()
        self._refresh_view()

    def _on_queue_duplicates_toggled(self, checked: bool) -> None:
        if self._worker is not None:
            # The checkbox is disabled while converting; restore the real state.
            self.queue_duplicates_check.blockSignals(True)
            self.queue_duplicates_check.setChecked(self._queue_duplicates)
            self.queue_duplicates_check.blockSignals(False)
            return
        checked = bool(checked)
        if checked == self._queue_duplicates:
            return
        self._queue_duplicates = checked
        self._save_queue_duplicates_setting()
        self._overrides.clear()
        self._refresh_view()
        if checked:
            self._append_log(
                "Repeated names enabled: all files with the same name will be queued; "
                "outputs are auto-numbered."
            )
        else:
            self._append_log(
                "Repeated names disabled: only one file per name will be converted."
            )

    def _update_output_controls(self) -> None:
        running = self._worker is not None
        if self._output_dir is not None:
            text = str(self._output_dir)
            tip = (
                "Converted files are saved in this folder:\n"
                f"{self._output_dir}\nExisting files are never overwritten."
            )
        else:
            text = "Next to each source file"
            tip = "Converted files are saved in the same folder as their source file."
        self.output_path_edit.setText(text)
        self.output_path_edit.setCursorPosition(0)
        self.output_path_edit.setToolTip(tip)
        self.choose_folder_btn.setEnabled(not running)
        self.reset_folder_btn.setEnabled((not running) and self._output_dir is not None)
        self.output_path_edit.setEnabled(not running)

    def _setup_shortcuts(self) -> None:
        self._shortcuts: list[QShortcut] = []
        for sequence, handler in (
            ("Ctrl+O", self._browse_files),
            ("Ctrl+E", self._open_editor_for_selected),
            ("F2", self._rename_selected),
            ("Ctrl+Return", self._start_conversion),
            ("Ctrl+Enter", self._start_conversion),
        ):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(handler)
            self._shortcuts.append(shortcut)

    def _center_on_screen(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geometry = screen.availableGeometry()
        max_width = max(640, geometry.width() - self.SCREEN_MARGIN)
        max_height = max(480, geometry.height() - self.SCREEN_MARGIN)
        width = min(self.DEFAULT_WIDTH, max_width)
        height = min(self.DEFAULT_HEIGHT, max_height)
        self.setMinimumSize(min(self.MIN_WIDTH, max_width), min(self.MIN_HEIGHT, max_height))
        self.resize(width, height)
        self.move(
            QPoint(
                geometry.center().x() - width // 2,
                max(geometry.top(), geometry.center().y() - height // 2),
            )
        )

    # ------------------------------------------------------- drag & drop
    @staticmethod
    def _mime_files(mime) -> list[str]:
        if not mime.hasUrls():
            return []
        return [url.toLocalFile() for url in mime.urls() if url.isLocalFile()]

    def dragEnterEvent(self, event) -> None:
        if self._worker is None and self._mime_files(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if self._worker is None and self._mime_files(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        files = self._mime_files(event.mimeData())
        if files and self._worker is None:
            event.acceptProposedAction()
            self._on_files_dropped(files)
        else:
            event.ignore()

    # ------------------------------------------------------------- files
    def _on_files_dropped(self, files: list[str]) -> None:
        self._add_paths(files, source="drop")

    def _browse_files(self) -> None:
        if self._worker is not None:
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, "Add files to convert", self._last_browse_dir, ACCEPTED_FILTER
        )
        if files:
            self._last_browse_dir = str(Path(files[0]).parent)
            self._add_paths(files, source="picker")

    def _add_paths(self, raw_paths: list[str], source: str = "drop") -> None:
        if self._worker is not None:
            return
        existing = {os.path.normcase(path) for path in self._paths}
        added = 0
        already_listed = 0
        unsupported: list[str] = []
        folders: list[str] = []
        missing: list[str] = []

        for raw in raw_paths:
            if not raw:
                continue
            path = os.path.abspath(raw)
            if not os.path.exists(path):
                missing.append(os.path.basename(raw) or raw)
                continue
            if os.path.isdir(path):
                folders.append(os.path.basename(path) or path)
                continue
            if format_for_path(path) is None:
                unsupported.append(os.path.basename(path))
                continue
            key = os.path.normcase(path)
            if key in existing:
                already_listed += 1
                continue
            existing.add(key)
            self._paths.append(path)
            added += 1

        if added:
            self._overrides.clear()
            self._refresh_view()
            self.table.scrollToBottom()
            names = ", ".join(Path(p).name for p in self._paths[-added:][:3])
            more = f" (+{added - 3} more)" if added > 3 else ""
            self._append_log(f"Added {added} file{'s' if added != 1 else ''}: {names}{more}.")
        if already_listed:
            self._append_log(f"Ignored {already_listed} file(s) already in the list.")
        if folders:
            preview = ", ".join(folders[:3]) + ("…" if len(folders) > 3 else "")
            self._append_log(f"Folders aren't supported — drop the files inside instead: {preview}")
        if unsupported:
            preview = ", ".join(unsupported[:4]) + ("…" if len(unsupported) > 4 else "")
            self._append_log(
                f"Ignored {len(unsupported)} unsupported file(s) "
                f"(only TXT, MD and DOCX are supported): {preview}"
            )
        if missing:
            preview = ", ".join(missing[:3]) + ("…" if len(missing) > 3 else "")
            self._append_log(f"Skipped {len(missing)} missing path(s): {preview}")

    def _selected_keys(self) -> list[str]:
        selection = self.table.selectionModel()
        if selection is None:
            return []
        keys: list[str] = []
        for index in selection.selectedRows():
            if self.table.isRowHidden(index.row()):
                continue
            item = self.table.item(index.row(), COL_NAME)
            if item is not None:
                keys.append(item.data(Qt.ItemDataRole.UserRole))
        return keys

    # ------------------------------------------------- search & exclusion
    def _on_search_changed(self, _text: str = "") -> None:
        self._apply_filter()
        self._update_controls(update_status=False)
        self._refresh_editor_view()

    def _apply_filter(self) -> None:
        query = self.search_edit.text().strip().casefold()
        selection = self.table.selectionModel()
        model = self.table.model()
        if selection is not None:
            selection.blockSignals(True)
        try:
            for row in range(self.table.rowCount()):
                name_item = self.table.item(row, COL_NAME)
                location_item = self.table.item(row, COL_LOCATION)
                name = name_item.text().casefold() if name_item is not None else ""
                location = (
                    location_item.text().casefold() if location_item is not None else ""
                )
                matches = (not query) or (query in name) or (query in location)
                self.table.setRowHidden(row, not matches)
                if (
                    not matches
                    and selection is not None
                    and model is not None
                    and selection.isSelected(model.index(row, 0))
                ):
                    selection.select(
                        model.index(row, 0),
                        QItemSelectionModel.SelectionFlag.Deselect
                        | QItemSelectionModel.SelectionFlag.Rows,
                    )
        finally:
            if selection is not None:
                selection.blockSignals(False)
        self.table.viewport().update()

    def _on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() != COL_INCLUDE:
            return
        name_item = self.table.item(item.row(), COL_NAME)
        if name_item is None:
            return
        key = name_item.data(Qt.ItemDataRole.UserRole)
        if not key:
            return
        if self._worker is not None:
            self.table.blockSignals(True)
            item.setCheckState(
                Qt.CheckState.Unchecked if key in self._excluded else Qt.CheckState.Checked
            )
            self.table.blockSignals(False)
            return
        excluded = item.checkState() != Qt.CheckState.Checked
        self._set_excluded([key], excluded)

    def _set_excluded(self, keys: list[str], excluded: bool) -> None:
        if self._worker is not None:
            return
        changed: list[str] = []
        for key in keys:
            if excluded:
                if key not in self._excluded:
                    self._excluded.add(key)
                    changed.append(key)
            elif key in self._excluded:
                self._excluded.discard(key)
                changed.append(key)
        if not changed:
            return
        for key in changed:
            self._overrides.pop(key, None)
        self._replan()
        count = len(changed)
        if excluded:
            self._append_log(
                f"Excluded {count} file{'s' if count != 1 else ''} from conversion."
            )
        else:
            self._append_log(
                f"Included {count} file{'s' if count != 1 else ''} in conversion."
            )

    def _skip_selected(self) -> None:
        if self._worker is not None:
            return
        self._set_excluded(self._selected_keys(), True)

    def _include_selected(self) -> None:
        if self._worker is not None:
            return
        self._set_excluded(self._selected_keys(), False)

    def _replan(self) -> None:
        plan = build_plan(
            self._paths,
            self._target,
            queue_duplicates=self._queue_duplicates,
            excluded_keys=self._excluded,
        )
        self._plan = plan
        self._item_by_key = {
            os.path.normcase(str(item.path)): item for item in plan.items
        }
        self.table.blockSignals(True)
        try:
            for row, item in enumerate(plan.items):
                key = os.path.normcase(str(item.path))
                include_item = self.table.item(row, COL_INCLUDE)
                if include_item is not None:
                    desired = (
                        Qt.CheckState.Unchecked
                        if key in self._excluded
                        else Qt.CheckState.Checked
                    )
                    if include_item.checkState() != desired:
                        include_item.setCheckState(desired)
                override = self._overrides.get(key)
                if override is not None:
                    self._apply_row_status(
                        row,
                        override["text"],
                        override["color"],
                        override.get("tooltip", ""),
                    )
                else:
                    text, color, tooltip = self._status_for_item(item)
                    self._apply_row_status(row, text, color, tooltip)
        finally:
            self.table.blockSignals(False)
        self._update_controls(update_status=self._worker is None)
        self._refresh_editor_view()

    def _confirm_discard(self, action: str, count: int | None = None) -> bool:
        edits = count if count is not None else len(self._edits)
        if edits <= 0:
            return True
        noun = "file has" if edits == 1 else "files have"
        text = (
            f"{edits} {noun} edited Markdown that has not been saved yet.\n\n"
            f"Discard those edits and {action}?"
        )
        answer = QMessageBox.question(
            self,
            "Discard unsaved edits?",
            text,
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Discard

    def _remove_selected(self) -> None:
        if self._worker is not None:
            return
        keys = self._selected_keys()
        if not keys:
            return
        remove = set(keys)
        edited_selected = [key for key in keys if key in self._edits]
        if edited_selected and not self._confirm_discard(
            "remove the selected files", len(edited_selected)
        ):
            return
        before = len(self._paths)
        self._paths = [path for path in self._paths if os.path.normcase(path) not in remove]
        removed = before - len(self._paths)
        if removed:
            for key in remove:
                self._excluded.discard(key)
                self._edits.pop(key, None)
                self._previews.pop(key, None)
                self._suggestion_meta.pop(key, None)
                self._output_names.pop(key, None)
            if self._editor_key in remove or self._editor_loaded_key in remove:
                self._hide_editor_after_removal()
            self._overrides.clear()
            self._refresh_view()
            self._append_log(f"Removed {removed} file{'s' if removed != 1 else ''} from the list.")

    def _clear_files(self) -> None:
        if self._worker is not None or not self._paths:
            return
        if self._edits and not self._confirm_discard("clear the file list", len(self._edits)):
            return
        self._paths.clear()
        self._excluded.clear()
        self._overrides.clear()
        self._edits.clear()
        self._previews.clear()
        self._suggestion_meta.clear()
        self._output_names.clear()
        self._hide_editor_after_removal()
        self._refresh_view()
        self._append_log("Cleared the file list.")

    def _hide_editor_after_removal(self) -> None:
        self._editor_key = None
        self._editor_loaded_key = None
        self.editor_window.set_actions_enabled(False, False)
        self.editor_window.set_editor_read_only(True)
        self.editor_window.hide()

    # ----------------------------------------------------------- rename
    def _rename_selected_key(self) -> str | None:
        if self._worker is not None:
            return None
        keys = self._selected_keys()
        if len(keys) != 1:
            return None
        key = keys[0]
        item = self._item_by_key.get(key)
        if item is None or item.status in (ItemStatus.MISSING, ItemStatus.UNSUPPORTED):
            return None
        if not item.path.is_file():
            return None
        return key

    def _remap_after_input_rename(
        self, old_key: str, new_key: str, new_path: Path
    ) -> None:
        self._paths = [
            str(new_path)
            if os.path.normcase(os.path.abspath(path)) == old_key
            else path
            for path in self._paths
        ]
        if old_key in self._excluded:
            self._excluded.discard(old_key)
            self._excluded.add(new_key)
        for mapping in (
            self._edits,
            self._previews,
            self._suggestion_meta,
            self._output_names,
        ):
            if old_key in mapping:
                mapping[new_key] = mapping.pop(old_key)
        self._overrides.pop(old_key, None)
        if self._editor_key == old_key:
            self._editor_key = new_key
        if self._editor_loaded_key == old_key:
            self._editor_loaded_key = new_key

    def _rename_selected(self) -> None:
        if self._worker is not None:
            return
        key = self._rename_selected_key()
        if key is None:
            return
        item = self._item_by_key[key]
        target = self._target
        dialog = RenameDialog(
            item.path, target, self._output_names.get(key), parent=self
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.names()
        if values is None:
            return
        new_input_stem, new_output_stem = values
        old_path = item.path
        old_name = old_path.name
        new_input_name = f"{new_input_stem}{old_path.suffix}"
        input_changed = new_input_name != old_name
        final_path = old_path
        final_key = key

        if input_changed:
            confirmed = QMessageBox.question(
                self,
                "Rename input file?",
                f"Rename “{old_name}” to “{new_input_name}”?\n\n"
                f"This renames the actual file on disk in:\n{old_path.parent}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if confirmed != QMessageBox.StandardButton.Yes:
                return
            try:
                final_path = rename_source_file(old_path, new_input_stem)
            except ConversionError as exc:
                QMessageBox.warning(self, "Rename failed", str(exc))
                self._append_log(f"Could not rename {old_name}: {exc}")
                return
            final_key = os.path.normcase(os.path.abspath(str(final_path)))
            self._remap_after_input_rename(key, final_key, final_path)

        previous_output = self._output_names.get(final_key)
        extension = FORMATS[target.value].extension
        if new_output_stem == final_path.stem:
            self._output_names.pop(final_key, None)
            output_reset = previous_output is not None
            output_is_custom = False
        else:
            self._output_names[final_key] = new_output_stem
            output_reset = False
            output_is_custom = True

        self._overrides.pop(final_key, None)
        self._refresh_view(selected_keys_override=[final_key])
        if input_changed:
            self._append_log(f"Renamed input {old_name} → {final_path.name}.")
        if output_is_custom:
            self._append_log(
                f"Output name for {final_path.name} set to {new_output_stem}{extension}."
            )
        elif output_reset:
            self._append_log(f"Output name for {final_path.name} reset to default.")

    # ------------------------------------------------------ output folder
    def _choose_output_folder(self) -> None:
        if self._worker is not None:
            return
        if self._output_dir is not None and self._output_dir.is_dir():
            start_dir = str(self._output_dir)
        elif self._paths:
            start_dir = str(Path(self._paths[0]).parent)
        else:
            start_dir = str(Path.home())
        selected = QFileDialog.getExistingDirectory(
            self, "Choose output folder", start_dir, QFileDialog.Option.ShowDirsOnly
        )
        if not selected:
            return
        self._set_output_folder(Path(selected))

    def _set_output_folder(self, folder: str | Path | None) -> None:
        if self._worker is not None:
            return
        new_dir = Path(folder).expanduser() if folder is not None else None
        if new_dir is not None and not new_dir.is_dir():
            self._append_log(f"Output folder is not available: {new_dir}")
            return
        if new_dir == self._output_dir:
            self._update_output_controls()
            return
        self._output_dir = new_dir
        self._save_output_folder_setting()
        self._update_output_controls()
        self._refresh_view()
        if new_dir is None:
            self._append_log("Output folder reset: files will be saved next to their source files.")
        else:
            self._append_log(f"Output folder set to: {new_dir}")

    def _reset_output_folder(self) -> None:
        if self._worker is not None or self._output_dir is None:
            return
        self._set_output_folder(None)

    # ------------------------------------------------------------ target
    def _set_target(self, target: TargetFormat) -> None:
        if self._worker is not None or target is self._target:
            return
        self._target = target
        self._overrides.clear()
        self._refresh_view()

    # ------------------------------------------------------- status view
    def _destination_for(self, source: Path) -> Path:
        return self._output_dir if self._output_dir is not None else source.parent

    def _custom_output_stem(self, item: PlanItem) -> str | None:
        key = os.path.normcase(str(item.path))
        return self._output_names.get(key)

    def _planned_status(self, item: PlanItem) -> tuple[str, str, str]:
        info = FORMATS[self._target.value]
        custom = self._custom_output_stem(item)
        if item.status is ItemStatus.READY:
            destination = self._destination_for(item.path)
            where = (
                f"in the output folder {destination}"
                if self._output_dir is not None
                else "next to the source file"
            )
            expected = f"{custom or item.path.stem}{info.extension}"
            text = (
                f"Ready — convert to {info.short} · {expected}"
                if custom is not None
                else f"Ready — convert to {info.short}"
            )
            return (
                text,
                theme.READY,
                f"Will be saved as {expected} {where}. "
                "If that name is taken, a (1), (2)… suffix is added.",
            )
        if item.status is ItemStatus.UP_TO_DATE:
            tip = (
                f"{item.path.name} is already in the selected format, so no conversion is needed. "
                "Edit its Markdown preview to save a changed copy."
            )
            if custom is not None:
                tip += f" If you edit it, the saved copy will be named {custom}{info.extension}."
            return (
                f"Already {info.label} — kept as is",
                theme.UP_TO_DATE,
                tip,
            )
        if item.status is ItemStatus.DUPLICATE:
            kept = item.kept_path.name if item.kept_path else "?"
            return (
                f"Skipped — duplicate name (kept {kept})",
                theme.DUP_SKIPPED,
                "Files sharing the same base name are reduced to one per name: "
                "DOCX beats MD beats TXT, and ties keep the first file added. "
                "Check “Convert all files with repeated names” to queue every copy instead.",
            )
        if item.status is ItemStatus.EXCLUDED:
            return (
                "Skipped — excluded by you",
                theme.DUP_SKIPPED,
                "This file is excluded from conversion. Tick its Include checkbox, or "
                "select it and click Include Selected, to queue it again.",
            )
        if item.status is ItemStatus.UNSUPPORTED:
            return (
                f"Skipped — {item.detail.lower()}" if item.detail else "Skipped — unsupported format",
                theme.ERROR,
                "Only .txt, .md, .markdown and .docx files are supported.",
            )
        return ("Skipped — file not found", theme.ERROR, str(item.path))

    def _status_for_item(self, item: PlanItem) -> tuple[str, str, str]:
        key = os.path.normcase(str(item.path))
        info = FORMATS[self._target.value]
        custom = self._output_names.get(key)
        if key in self._edits and item.status in (ItemStatus.READY, ItemStatus.UP_TO_DATE):
            destination = self._destination_for(item.path)
            try:
                output_path, _renamed = unique_output_path(
                    item.path,
                    self._target,
                    output_dir=self._output_dir,
                    output_stem=custom,
                )
                output_name = output_path.name
            except Exception:
                output_name = f"{custom or item.path.stem}{info.extension}"
            tip = (
                f"Your edited Markdown will be saved as {output_name} in {destination}. "
                "The original file is never modified or overwritten."
            )
            text = (
                f"Edited — save as {output_name}"
                if custom is not None
                else f"Edited — save as {info.short}"
            )
            return text, theme.WARNING, tip
        return self._planned_status(item)

    def _ready_like_items(self) -> list[PlanItem]:
        ready: list[PlanItem] = []
        for item in self._plan.items:
            key = os.path.normcase(str(item.path))
            if item.status is ItemStatus.READY or (
                item.status is ItemStatus.UP_TO_DATE and key in self._edits
            ):
                ready.append(item)
        if self._queue_duplicates:
            return conversion_order(ready)
        return ready

    def _edited_items(self) -> list[PlanItem]:
        return [
            item
            for item in self._plan.items
            if os.path.normcase(str(item.path)) in self._edits
            and item.status in (ItemStatus.READY, ItemStatus.UP_TO_DATE)
        ]

    def _apply_row_status(self, row: int, text: str, color: str, tooltip: str = "") -> None:
        item = self.table.item(row, COL_STATUS)
        if item is None:
            return
        item.setText(text)
        item.setForeground(QColor(color))
        item.setToolTip(tooltip or text)

    def _summary_text(self) -> str:
        items = self._plan.items
        if not items:
            return "No files added"
        parts = [f"{len(items)} file{'s' if len(items) != 1 else ''}"]
        ready = self._plan.count(ItemStatus.READY)
        edited_count = len(self._edited_items())
        edited_ready = sum(
            1
            for item in items
            if item.status is ItemStatus.READY and os.path.normcase(str(item.path)) in self._edits
        )
        edited_up_to_date = edited_count - edited_ready
        plain_ready = ready - edited_ready
        duplicates = self._plan.count(ItemStatus.DUPLICATE)
        excluded = self._plan.count(ItemStatus.EXCLUDED)
        up_to_date = self._plan.count(ItemStatus.UP_TO_DATE) - edited_up_to_date
        bad = self._plan.count(ItemStatus.UNSUPPORTED) + self._plan.count(ItemStatus.MISSING)
        if plain_ready:
            parts.append(f"{plain_ready} ready")
        if edited_count:
            parts.append(f"{edited_count} edited")
        if duplicates:
            parts.append(f"{duplicates} duplicate{'s' if duplicates != 1 else ''} skipped")
        if excluded:
            parts.append(f"{excluded} excluded")
        if up_to_date:
            parts.append(f"{up_to_date} already {FORMATS[self._target.value].short}")
        if bad:
            parts.append(f"{bad} unsupported/missing")
        return "  ·  ".join(parts)

    def _refresh_view(self, selected_keys_override: list[str] | None = None) -> None:
        plan = build_plan(
            self._paths,
            self._target,
            queue_duplicates=self._queue_duplicates,
            excluded_keys=self._excluded,
        )
        self._plan = plan
        self._item_by_key = {
            os.path.normcase(str(item.path)): item for item in plan.items
        }
        selected_keys = set(
            self._selected_keys()
            if selected_keys_override is None
            else selected_keys_override
        )

        name_font = QFont(self.font())
        name_font.setWeight(QFont.Weight.DemiBold)
        status_font = QFont(self.font())
        status_font.setWeight(QFont.Weight.Medium)
        format_font = QFont(self.font())
        format_font.setPointSize(9)
        format_font.setWeight(QFont.Weight.DemiBold)

        self.table.blockSignals(True)
        self.table.setUpdatesEnabled(False)
        self.table.clearContents()
        self.table.setRowCount(len(plan.items))
        self._row_by_path.clear()

        for row, item in enumerate(plan.items):
            key = os.path.normcase(str(item.path))
            self._row_by_path[key] = row

            include_item = QTableWidgetItem("")
            include_item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            include_item.setCheckState(
                Qt.CheckState.Unchecked
                if key in self._excluded
                else Qt.CheckState.Checked
            )
            include_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            include_item.setToolTip(
                "Tick to include this file in conversion; untick to skip it."
            )

            name_item = QTableWidgetItem(item.path.name)
            name_item.setData(Qt.ItemDataRole.UserRole, key)
            name_item.setFont(name_font)
            name_item.setForeground(QColor(theme.TEXT))
            name_item.setToolTip(str(item.path))

            if item.fmt is not None:
                fmt_text = FORMATS[item.fmt].short
                fmt_tip = FORMATS[item.fmt].label
            else:
                fmt_text = "—"
                fmt_tip = "Unsupported file type"
            fmt_item = QTableWidgetItem(fmt_text)
            fmt_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            fmt_item.setFont(format_font)
            fmt_item.setForeground(QColor(theme.MUTED))
            fmt_item.setToolTip(fmt_tip)

            location_item = QTableWidgetItem(str(item.path.parent))
            location_item.setForeground(QColor(theme.FAINT))
            location_item.setToolTip(str(item.path.parent))

            status_item = QTableWidgetItem()
            status_item.setFont(status_font)

            self.table.setItem(row, COL_INCLUDE, include_item)
            self.table.setItem(row, COL_NAME, name_item)
            self.table.setItem(row, COL_FORMAT, fmt_item)
            self.table.setItem(row, COL_LOCATION, location_item)
            self.table.setItem(row, COL_STATUS, status_item)

            override = self._overrides.get(key)
            if override is not None:
                self._apply_row_status(row, override["text"], override["color"], override.get("tooltip", ""))
            else:
                text, color, tooltip = self._status_for_item(item)
                self._apply_row_status(row, text, color, tooltip)

        self.table.setUpdatesEnabled(True)
        self.table.blockSignals(False)

        if selected_keys:
            selection = self.table.selectionModel()
            flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
            for row, item in enumerate(plan.items):
                if os.path.normcase(str(item.path)) in selected_keys:
                    selection.select(self.table.model().index(row, 0), flags)

        self._apply_filter()
        self._update_controls(update_status=self._worker is None)
        self._refresh_editor_view()

    def _editable_selected_key(self) -> str | None:
        if self._worker is not None:
            return None
        keys = self._selected_keys()
        if len(keys) != 1:
            return None
        item = self._item_by_key.get(keys[0])
        if item is None or item.status not in (ItemStatus.READY, ItemStatus.UP_TO_DATE):
            return None
        return keys[0]

    def _update_controls(self, update_status: bool = True) -> None:
        running = self._worker is not None
        ready_items = self._ready_like_items()
        ready_count = len(ready_items)
        edited_count = sum(
            1 for item in ready_items if os.path.normcase(str(item.path)) in self._edits
        )
        has_paths = bool(self._paths)
        selected_keys = self._selected_keys()
        selected = bool(selected_keys)
        any_selected_included = any(key not in self._excluded for key in selected_keys)
        any_selected_excluded = any(key in self._excluded for key in selected_keys)

        self._update_output_controls()
        self.queue_duplicates_check.setEnabled(not running)
        self.skip_selected_btn.setEnabled((not running) and any_selected_included)
        self.include_selected_btn.setEnabled((not running) and any_selected_excluded)
        self.convert_btn.setEnabled((not running) and ready_count > 0)
        if not running:
            if ready_count > 0:
                self.convert_btn.setToolTip(
                    f"Convert {ready_count} file{'s' if ready_count != 1 else ''} to "
                    f"{FORMATS[self._target.value].label} (Ctrl+Enter)"
                )
            elif has_paths:
                self.convert_btn.setToolTip("Nothing to convert for this format — check the status column.")
            else:
                self.convert_btn.setToolTip("Add files first")
        self.edit_btn.setEnabled(self._editable_selected_key() is not None)
        self.rename_btn.setEnabled(self._rename_selected_key() is not None)
        self.remove_btn.setEnabled((not running) and selected)
        self.clear_btn.setEnabled((not running) and has_paths)
        self.drop_zone.setEnabled(not running)
        for button in self.target_buttons:
            button.setEnabled(not running)
        self.open_folder_btn.setEnabled(
            self._last_output_dir is not None and Path(self._last_output_dir).is_dir()
        )
        self.count_label.setText(self._summary_text())

        if running or not update_status:
            return

        if not has_paths:
            self.status_label.setText("Add files to get started.")
            self._reset_progress()
        elif ready_count == 0:
            up_to_date = self._plan.count(ItemStatus.UP_TO_DATE)
            others = len(self._plan.items) - up_to_date
            if up_to_date and others == 0:
                self.status_label.setText(
                    f"Nothing to convert — already {FORMATS[self._target.value].label}."
                )
            else:
                self.status_label.setText(
                    "Nothing to convert for this format — check the status column above."
                )
            self._reset_progress()
        else:
            status = (
                f"Ready to convert {ready_count} file{'s' if ready_count != 1 else ''} "
                f"to {FORMATS[self._target.value].label}."
            )
            if edited_count:
                status = status[:-1] + f" ({edited_count} edited)."
            self.status_label.setText(status)
            self._reset_progress()

    def _reset_progress(self) -> None:
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(0)

    def _on_selection_changed(self) -> None:
        self._update_controls(update_status=False)
        self._refresh_editor_view()

    # ------------------------------------------------------------- editor
    @staticmethod
    def _source_format_for(item: PlanItem) -> str:
        return item.fmt or format_for_path(item.path) or "txt"

    def _target_editor_text(self) -> str:
        info = FORMATS[self._target.value]
        return f"Saving as {info.label} · {info.short}"

    def _ensure_preview(self, item: PlanItem) -> tuple[dict, bool]:
        key = os.path.normcase(str(item.path))
        try:
            stat = item.path.stat()
            signature = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            signature = None
        existing = self._previews.get(key)
        if existing is not None and (
            key in self._edits or existing.get("signature") == signature
        ):
            return existing, False
        try:
            markdown, warnings = markdown_preview(item.path)
            entry = {
                "original": markdown,
                "warnings": list(warnings),
                "error": None,
                "signature": signature,
            }
        except ConversionError as exc:
            entry = {
                "original": "",
                "warnings": [],
                "error": str(exc),
                "signature": signature,
            }
        self._previews[key] = entry
        return entry, True

    def _update_editor_meta(self, key: str) -> None:
        if key != self._editor_key:
            return
        item = self._item_by_key.get(key)
        entry = self._previews.get(key)
        if item is None or entry is None or entry.get("error"):
            return
        info = FORMATS[self._target.value]
        edited = key in self._edits
        parts: list[str] = []
        if self._worker is not None:
            parts.append("Conversion in progress — editing is paused.")
        elif edited:
            parts.append(f"Edited — Convert will save your changes as {info.label}.")
        else:
            parts.append(f"Editable Markdown — edit freely, then Convert saves it as {info.label}.")
        suggestion = self._suggestion_meta.get(key)
        if suggestion is not None and self.editor_window.editor.toPlainText() == suggestion[0]:
            notes = suggestion[1]
            if notes:
                parts.append(
                    "Structure suggested: "
                    + ", ".join(notes)
                    + ". Ctrl+Z undoes it; Reset Edits restores the original."
                )
            else:
                parts.append(
                    "No further structural changes suggested — the Markdown already looks structured."
                )
        warnings = entry.get("warnings") or []
        if warnings:
            preview = "; ".join(warnings)
            if len(preview) > 120:
                preview = preview[:117].rstrip() + "…"
            count = len(warnings)
            parts.append(f"{count} warning{'s' if count != 1 else ''}: {preview}")
        self.editor_window.set_info(
            "  ".join(parts), "warning" if edited else "muted", "\n".join(warnings)
        )
        running = self._worker is not None
        self.editor_window.set_actions_enabled(not running, (not running) and edited)

    def _open_editor_for_selected(self) -> None:
        key = self._editable_selected_key()
        if key is None:
            return
        self._open_editor_for_key(key)

    def _open_editor_for_key(self, key: str) -> None:
        if self._worker is not None:
            return
        item = self._item_by_key.get(key)
        if item is None or item.status not in (ItemStatus.READY, ItemStatus.UP_TO_DATE):
            return
        if self._selected_keys() != [key]:
            row = self._row_by_path.get(key)
            if row is not None:
                self.table.selectRow(row)
        already_visible = self.editor_window.isVisible()
        self._editor_key = key
        self.editor_window.show()
        self.editor_window.raise_()
        self.editor_window.activateWindow()
        self._refresh_editor_view(auto_suggest=not already_visible)

    def _show_editor_blocked(
        self,
        name: str,
        path: str,
        message: str,
        placeholder: str,
        target_text: str,
        tone: str = "muted",
    ) -> None:
        self._editor_loaded_key = None
        self.editor_window.set_file_info(name, path, target_text)
        self.editor_window.load_text("", read_only=True, placeholder=placeholder)
        self.editor_window.set_info(message, tone, message)
        self.editor_window.set_actions_enabled(False, False)

    def _refresh_editor_view(self, auto_suggest: bool = False) -> None:
        if not self.editor_window.isVisible():
            return
        target_text = self._target_editor_text()
        keys = self._selected_keys()
        if len(keys) != 1:
            self._editor_key = None
            self._editor_loaded_key = None
            if len(keys) > 1:
                message = "Select a single file to preview and edit its Markdown."
                placeholder = "Select a single file to edit its Markdown."
                self._show_editor_blocked(
                    f"{len(keys)} files selected", "", message, placeholder, target_text
                )
            elif self._paths:
                message = "Select a file to preview and edit its Markdown."
                self._show_editor_blocked("No file selected", "", message, message, target_text)
            else:
                message = "Markdown preview appears here once a file is added and selected."
                placeholder = "Select a file to preview and edit its Markdown."
                self._show_editor_blocked("No file selected", "", message, placeholder, target_text)
            return

        key = keys[0]
        item = self._item_by_key.get(key)
        if item is None:
            return
        self._editor_key = key
        name = item.path.name
        path = str(item.path)

        if item.status in (
            ItemStatus.EXCLUDED,
            ItemStatus.DUPLICATE,
            ItemStatus.UNSUPPORTED,
            ItemStatus.MISSING,
        ):
            if item.status is ItemStatus.EXCLUDED:
                message = (
                    "Skipped — excluded by you. Tick its Include checkbox or click "
                    "Include Selected to convert it again."
                )
                placeholder = "This file is excluded from conversion."
            elif item.status is ItemStatus.DUPLICATE:
                kept = item.kept_path.name if item.kept_path else "another file"
                message = (
                    f"Skipped — duplicate name (kept {kept}). Select the kept file to edit its Markdown."
                )
                placeholder = "This duplicate is skipped and has no editable preview."
            elif item.status is ItemStatus.MISSING:
                message = "This file is no longer available."
                placeholder = "File not found — no preview available."
            else:
                message = "Unsupported file type — no Markdown preview is available."
                placeholder = "No preview available for this file type."
            self._show_editor_blocked(name, path, message, placeholder, target_text)
            return

        entry, regenerated = self._ensure_preview(item)
        if entry.get("error"):
            message = f"Cannot preview: {entry['error']}"
            self._show_editor_blocked(
                name,
                path,
                message,
                "Preview unavailable — this file could not be read as a document.",
                target_text,
                tone="error",
            )
            return

        fresh = regenerated or self._editor_loaded_key != key
        running = self._worker is not None
        if fresh:
            text = self._edits.get(key, entry["original"])
            self.editor_window.set_file_info(name, path, target_text)
            self.editor_window.load_text(text, read_only=running, placeholder="")
            self._editor_loaded_key = key
            if regenerated and key not in self._edits:
                self._suggestion_meta.pop(key, None)
        else:
            self.editor_window.set_file_info(name, path, target_text)
            self.editor_window.set_editor_read_only(running)

        if key not in self._edits and (fresh or auto_suggest) and not running:
            self._apply_auto_suggestion(key)
        else:
            self._update_editor_meta(key)

    def _apply_auto_suggestion(self, key: str) -> None:
        if self._worker is not None or key in self._edits:
            self._update_editor_meta(key)
            return
        item = self._item_by_key.get(key)
        entry = self._previews.get(key)
        if item is None or entry is None or entry.get("error"):
            return
        current = self.editor_window.editor.toPlainText()
        suggested, notes = suggest_markdown_structure(
            current, source_format=self._source_format_for(item)
        )
        if suggested == current:
            self._suggestion_meta.pop(key, None)
            self._update_editor_meta(key)
            return
        self._suggestion_meta[key] = (suggested, list(notes))
        self.editor_window.replace_text_undoable(suggested)
        self._update_editor_meta(key)

    def _suggest_structure_for_current(self) -> None:
        if self._worker is not None:
            return
        key = self._editor_key
        if key is None:
            return
        item = self._item_by_key.get(key)
        entry = self._previews.get(key)
        if item is None or entry is None or entry.get("error"):
            return
        if item.status not in (ItemStatus.READY, ItemStatus.UP_TO_DATE):
            return
        current = self.editor_window.editor.toPlainText()
        suggested, notes = suggest_markdown_structure(
            current, source_format=self._source_format_for(item)
        )
        if suggested == current:
            self._suggestion_meta[key] = (current, [])
            self._update_editor_meta(key)
            return
        self._suggestion_meta[key] = (suggested, list(notes))
        self.editor_window.replace_text_undoable(suggested)
        self._update_editor_meta(key)

    def _after_edit_state_changed(self, key: str) -> None:
        item = self._item_by_key.get(key)
        if item is None:
            return
        self._overrides.pop(key, None)
        row = self._row_by_path.get(key)
        if row is not None:
            text, color, tooltip = self._status_for_item(item)
            self._apply_row_status(row, text, color, tooltip)
        self._update_editor_meta(key)
        self._update_controls(update_status=True)

    def _on_editor_text_edited(self, text: str) -> None:
        if self._worker is not None:
            return
        key = self._editor_key
        if key is None:
            return
        item = self._item_by_key.get(key)
        entry = self._previews.get(key)
        if item is None or entry is None or entry.get("error"):
            return
        if item.status not in (ItemStatus.READY, ItemStatus.UP_TO_DATE):
            return
        if text == entry["original"]:
            self._edits.pop(key, None)
            self._suggestion_meta.pop(key, None)
        else:
            self._edits[key] = text
        self._after_edit_state_changed(key)

    def _reset_current_edit(self) -> None:
        key = self._editor_key
        if self._worker is not None or key is None or key not in self._edits:
            return
        item = self._item_by_key.get(key)
        entry = self._previews.get(key)
        if item is None or entry is None or entry.get("error"):
            return
        if item.status not in (ItemStatus.READY, ItemStatus.UP_TO_DATE):
            return
        self._edits.pop(key, None)
        self._suggestion_meta.pop(key, None)
        self.editor_window.load_text(entry["original"], read_only=False, placeholder="")
        self._editor_loaded_key = key
        self._after_edit_state_changed(key)

    # ------------------------------------------------------------ log
    def _append_log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log_view.appendPlainText(f"[{stamp}] {message}")
        scrollbar = self.log_view.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    # -------------------------------------------------------- conversion
    def _start_conversion(self) -> None:
        if self._worker is not None:
            return
        plan = build_plan(
            self._paths,
            self._target,
            queue_duplicates=self._queue_duplicates,
            excluded_keys=self._excluded,
        )
        self._plan = plan
        self._item_by_key = {
            os.path.normcase(str(item.path)): item for item in plan.items
        }
        ready = self._ready_like_items()
        if not ready:
            self._append_log("Nothing to convert for the selected format.")
            self._update_controls(update_status=True)
            self._refresh_editor_view()
            return

        target_value = self._target.value
        ready_paths = [str(item.path) for item in ready]
        edits_snapshot = {
            os.path.normcase(str(item.path)): self._edits[os.path.normcase(str(item.path))]
            for item in ready
            if os.path.normcase(str(item.path)) in self._edits
        }
        output_stems_snapshot = {
            os.path.normcase(str(item.path)): self._output_names[os.path.normcase(str(item.path))]
            for item in ready
            if os.path.normcase(str(item.path)) in self._output_names
        }
        output_dir = str(self._output_dir) if self._output_dir is not None else None
        worker = ConversionWorker(
            ready_paths,
            target_value,
            output_dir=output_dir,
            edits=edits_snapshot,
            output_stems=output_stems_snapshot,
            parent=self,
        )
        worker.fileStarted.connect(self._on_file_started)
        worker.fileFinished.connect(self._on_file_finished)
        worker.progressChanged.connect(self._on_progress)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker

        self._conversion_total = len(ready)
        self._conversion_ok = 0
        self._conversion_fail = 0
        self._overrides = {
            os.path.normcase(str(item.path)): {
                "text": "Queued",
                "color": theme.MUTED,
                "tooltip": "Waiting for its turn…",
            }
            for item in ready
        }
        self._refresh_view()
        self.progress_bar.setRange(0, len(ready))
        self.progress_bar.setValue(0)
        self.status_label.setText(
            f"Starting conversion of {len(ready)} file{'s' if len(ready) != 1 else ''}…"
        )
        self._append_log(
            f"Converting {len(ready)} file{'s' if len(ready) != 1 else ''} to "
            f"{FORMATS[target_value].label}…"
        )
        worker.start()

    def _on_file_started(self, index: int, path: str) -> None:
        key = os.path.normcase(os.path.abspath(path))
        row = self._row_by_path.get(key)
        override = {"text": "Converting…", "color": theme.WARNING, "tooltip": "Conversion in progress…"}
        self._overrides[key] = override
        if row is not None:
            self._apply_row_status(row, override["text"], override["color"], override["tooltip"])
            cell = self.table.item(row, COL_NAME)
            if cell is not None and not self.table.isRowHidden(row):
                self.table.scrollToItem(cell, QAbstractItemView.ScrollHint.EnsureVisible)
        self.status_label.setText(
            f"Converting {index + 1} of {self._conversion_total} — {Path(path).name}"
        )

    def _on_file_finished(
        self, index: int, path: str, ok: bool, info: str, detail: str
    ) -> None:
        key = os.path.normcase(os.path.abspath(path))
        row = self._row_by_path.get(key)
        source_name = Path(path).name

        if ok:
            output = Path(info)
            self._conversion_ok += 1
            self._last_output_dir = output.parent
            saved_edit = self._edits.pop(key, None)
            self._suggestion_meta.pop(key, None)
            entry = self._previews.get(key)
            if saved_edit is not None and entry is not None and not entry.get("error"):
                entry["original"] = saved_edit
            tooltip = f"Saved to:\n{output}"
            if detail:
                tooltip += f"\n({detail})"
            override = {
                "text": f"Done → {output.name}",
                "color": theme.SUCCESS,
                "tooltip": tooltip,
                "output": str(output),
            }
            if row is not None:
                self._apply_row_status(row, override["text"], override["color"], tooltip)
            message = f"Converted {source_name} → {output.name}"
            if detail:
                message += f" ({detail})"
            self._append_log(message)
            self.open_folder_btn.setEnabled(True)
        else:
            self._conversion_fail += 1
            short = info if len(info) <= 90 else info[:87].rstrip() + "…"
            override = {
                "text": f"Failed — {short}",
                "color": theme.ERROR,
                "tooltip": f"{source_name}: {info}",
            }
            if row is not None:
                self._apply_row_status(row, override["text"], override["color"], override["tooltip"])
            self._append_log(f"Failed {source_name}: {info}")
        self._overrides[key] = override

    def _on_progress(self, done: int, total: int) -> None:
        self.progress_bar.setRange(0, max(total, 1))
        self.progress_bar.setValue(done)

    def _on_worker_finished(self) -> None:
        worker = self._worker
        self._worker = None
        interrupted = bool(worker is not None and worker.isInterruptionRequested())
        if worker is not None:
            try:
                worker.wait(1000)
            except Exception:
                pass
            worker.deleteLater()

        if self._close_when_done:
            self._close_when_done = False
            # The user already confirmed discarding unsaved edits when closing
            # during a conversion; do not ask a second time.
            self._edits.clear()
            self._suggestion_meta.clear()
            self._editor_key = None
            self._editor_loaded_key = None
            self.editor_window.hide()
            self.close()
            return

        ok = self._conversion_ok
        failed = self._conversion_fail
        total = self._conversion_total
        if failed:
            self.status_label.setText(
                f"Converted {ok} of {total} file{'s' if total != 1 else ''} — "
                f"{failed} failed. See the details below."
            )
        else:
            self.status_label.setText(
                f"Converted {ok} of {total} file{'s' if total != 1 else ''} successfully."
            )
        summary = f"Finished: {ok} converted, {failed} failed"
        summary += ", stopped early." if interrupted else "."
        self._append_log(summary)
        self._update_controls(update_status=False)
        self._refresh_editor_view()
        self.conversionFinished.emit(ok, failed)

    # ----------------------------------------------------------- actions
    def _open_output_folder(self) -> None:
        if self._last_output_dir is None or not Path(self._last_output_dir).is_dir():
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._last_output_dir)))

    def _on_row_double_clicked(self, item: QTableWidgetItem) -> None:
        name_item = self.table.item(item.row(), COL_NAME)
        if name_item is None:
            return
        key = name_item.data(Qt.ItemDataRole.UserRole)
        override = self._overrides.get(key)
        if override:
            output = override.get("output")
            if output and Path(output).is_file():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(output)))
                return
        if self._worker is not None:
            return
        plan_item = self._item_by_key.get(key)
        if plan_item is None or plan_item.status not in (
            ItemStatus.READY,
            ItemStatus.UP_TO_DATE,
        ):
            return
        self._open_editor_for_key(key)

    # ------------------------------------------------------------- close
    def closeEvent(self, event) -> None:
        if self._worker is not None and self._worker.isRunning():
            if self._edits and not self._confirm_discard(
                "stop after the current file and close", len(self._edits)
            ):
                event.ignore()
                return
            self._close_when_done = True
            self._worker.requestInterruption()
            self._append_log("Finishing the current file before closing…")
            self.status_label.setText("Finishing the current file before closing…")
            event.ignore()
            return
        if self._edits and not self._confirm_discard("close the app", len(self._edits)):
            event.ignore()
            return
        self._editor_key = None
        self._editor_loaded_key = None
        self.editor_window.hide()
        super().closeEvent(event)
