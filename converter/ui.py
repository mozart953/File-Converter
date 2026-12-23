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
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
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
    convert_file,
    format_for_path,
)

ACCEPTED_FILTER = "Supported documents (*.txt *.md *.markdown *.docx);;All files (*.*)"
TARGET_LABELS = {
    TargetFormat.TXT: "Plain text · TXT",
    TargetFormat.MD: "Markdown · MD",
    TargetFormat.DOCX: "Word · DOCX",
}


def resource_path(relative: str) -> Path:
    """Locate bundled resources both in development and in a PyInstaller exe."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / relative
    return Path(__file__).resolve().parent.parent / relative


def _upload_pixmap(size: int = 46, dpr: float = 2.0) -> QPixmap:
    px = round(size * dpr)
    pixmap = QPixmap(px, px)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(px / size, px / size)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#EEF2FF"))
    painter.drawEllipse(QRectF(0, 0, size, size))

    pen = QPen(
        QColor("#4F46E5"),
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
        self.setMinimumHeight(108)
        self._drag_active = False
        self.setProperty("dragActive", False)
        self.setToolTip("Drop files here or click to browse (Ctrl+O)")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(22, 14, 22, 14)
        layout.setSpacing(16)

        icon = QLabel()
        icon.setPixmap(_upload_pixmap())
        icon.setFixedSize(46, 46)
        icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        title = QLabel("Drop files here")
        title.setObjectName("dropTitle")
        title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        subtitle = QLabel("or click anywhere here to browse — TXT, Markdown (.md) and Word (.docx)")
        subtitle.setObjectName("dropSubtitle")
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

        layout.addWidget(icon)
        layout.addLayout(text_col, 1)
        layout.addWidget(self.browse_btn)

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
    """File list with a painted empty-state message and Delete-key support."""

    deletePressed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(0, 4, parent)
        self.setObjectName("fileTable")
        self.setHorizontalHeaderLabels(["Name", "Format", "Location", "Status"])

        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.resizeSection(1, 88)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setHighlightSections(False)
        header.setSectionsClickable(False)
        fmt_header = self.horizontalHeaderItem(1)
        if fmt_header is not None:
            fmt_header.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

        vertical = self.verticalHeader()
        vertical.setVisible(False)
        vertical.setDefaultSectionSize(40)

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
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setAcceptDrops(False)
        self.viewport().setAcceptDrops(False)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.deletePressed.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.rowCount() > 0:
            return
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = self.viewport().rect()
        center_y = rect.center().y()

        title_font = QFont(self.font())
        title_font.setPointSize(12)
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        painter.setPen(QColor("#64748B"))
        painter.drawText(
            QRect(rect.left(), center_y - 36, rect.width(), 28),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
            "No files yet",
        )

        sub_font = QFont(self.font())
        sub_font.setPointSize(9)
        painter.setFont(sub_font)
        painter.setPen(QColor("#94A3B8"))
        painter.drawText(
            QRect(rect.left() + 12, center_y - 2, rect.width() - 24, 24),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            "Drop files anywhere in this window, or click Add Files to begin",
        )
        painter.end()


class ConversionWorker(QThread):
    """Runs conversions sequentially off the UI thread."""

    fileStarted = Signal(int, str)
    fileFinished = Signal(int, str, bool, str, str)
    progressChanged = Signal(int, int)

    def __init__(self, paths: list[str], target: str, parent=None) -> None:
        super().__init__(parent)
        self._paths = paths
        self._target = target

    def run(self) -> None:  # noqa: D401 (Qt entry point)
        total = len(self._paths)
        done = 0
        for index, path in enumerate(self._paths):
            if self.isInterruptionRequested():
                break
            self.fileStarted.emit(index, path)
            try:
                result = convert_file(Path(path), self._target)
                detail = ""
                if result.renamed:
                    expected = Path(path).with_suffix(FORMATS[self._target].extension).name
                    detail = f"auto-renamed because {expected} already exists"
                if result.warnings:
                    warning_text = "; ".join(result.warnings)
                    detail = f"{detail}; {warning_text}" if detail else warning_text
                self.fileFinished.emit(index, path, True, str(result.output), detail)
            except ConversionError as exc:
                self.fileFinished.emit(index, path, False, str(exc), "")
            except Exception as exc:  # safety net: never kill the UI thread
                self.fileFinished.emit(index, path, False, f"Unexpected error: {exc}", "")
            done += 1
            self.progressChanged.emit(done, total)


class MainWindow(QMainWindow):
    conversionFinished = Signal(int, int)  # (succeeded, failed)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("File Converter")
        icon_file = resource_path("assets/icon.ico")
        if icon_file.exists():
            self.setWindowIcon(QIcon(str(icon_file)))
        self.setMinimumSize(920, 700)
        self.resize(1040, 790)
        self.setAcceptDrops(True)

        self._paths: list[str] = []
        self._plan: Plan = build_plan([], TargetFormat.MD)
        self._target: TargetFormat = TargetFormat.MD
        self._overrides: dict[str, dict] = {}
        self._row_by_path: dict[str, int] = {}
        self._worker: ConversionWorker | None = None
        self._close_when_done = False
        self._last_output_dir: Path | None = None
        self._last_browse_dir = str(Path.home())
        self._conversion_total = 0
        self._conversion_ok = 0
        self._conversion_fail = 0

        self._build_ui()
        self._setup_shortcuts()
        self._center_on_screen()
        self._refresh_view()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(26, 22, 26, 18)
        outer.setSpacing(14)

        # Header ----------------------------------------------------------
        header = QHBoxLayout()
        header.setSpacing(14)
        logo = QLabel()
        logo.setFixedSize(48, 48)
        logo_file = resource_path("assets/icon.png")
        if logo_file.exists():
            logo.setPixmap(
                QPixmap(str(logo_file)).scaled(
                    48,
                    48,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("File Converter")
        title.setObjectName("appTitle")
        subtitle = QLabel("TXT · Markdown · Word — converted locally, right next to your files.")
        subtitle.setObjectName("appSubtitle")
        title_col.addStretch(1)
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        title_col.addStretch(1)
        pill = QLabel("Desktop · Offline")
        pill.setObjectName("pill")
        header.addWidget(logo)
        header.addLayout(title_col)
        header.addStretch(1)
        header.addWidget(pill, 0, Qt.AlignmentFlag.AlignVCenter)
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
        files_layout.setContentsMargins(18, 14, 18, 8)
        files_layout.setSpacing(6)

        files_header = QHBoxLayout()
        files_header.setSpacing(4)
        files_title = QLabel("Files")
        files_title.setObjectName("sectionTitle")
        self.count_label = QLabel("No files added")
        self.count_label.setObjectName("countLabel")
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
        files_header.addWidget(self.remove_btn)
        files_header.addWidget(self.clear_btn)
        files_layout.addLayout(files_header)

        self.table = FileTable()
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.itemDoubleClicked.connect(self._on_row_double_clicked)
        self.table.deletePressed.connect(self._remove_selected)
        files_layout.addWidget(self.table, 1)
        outer.addWidget(files_card, 1)

        # Convert card ----------------------------------------------------
        convert_card = QFrame()
        convert_card.setObjectName("card")
        convert_layout = QVBoxLayout(convert_card)
        convert_layout.setContentsMargins(18, 15, 18, 13)
        convert_layout.setSpacing(11)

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

        status_row = QHBoxLayout()
        status_row.setSpacing(14)
        self.status_label = QLabel("Add files to get started.")
        self.status_label.setObjectName("statusLabel")
        self.status_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedWidth(220)
        self.progress_bar.setFixedHeight(8)
        status_row.addWidget(self.status_label, 1)
        status_row.addWidget(self.progress_bar, 0, Qt.AlignmentFlag.AlignVCenter)
        convert_layout.addLayout(status_row)

        hint = QLabel(
            "Outputs are saved next to each source file. Existing files are never overwritten — "
            "new files automatically get a “(1)”, “(2)”… suffix."
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        convert_layout.addWidget(hint)
        outer.addWidget(convert_card)

        # Activity --------------------------------------------------------
        activity = QVBoxLayout()
        activity.setContentsMargins(2, 2, 2, 0)
        activity.setSpacing(8)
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
        self.log_view.setMaximumHeight(116)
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

    def _setup_shortcuts(self) -> None:
        self._shortcuts: list[QShortcut] = []
        for sequence, handler in (
            ("Ctrl+O", self._browse_files),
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
        self.move(
            QPoint(
                geometry.center().x() - self.width() // 2,
                max(geometry.top(), geometry.center().y() - self.height() // 2),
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
            item = self.table.item(index.row(), 0)
            if item is not None:
                keys.append(item.data(Qt.ItemDataRole.UserRole))
        return keys

    def _remove_selected(self) -> None:
        if self._worker is not None:
            return
        keys = self._selected_keys()
        if not keys:
            return
        remove = set(keys)
        before = len(self._paths)
        self._paths = [path for path in self._paths if os.path.normcase(path) not in remove]
        removed = before - len(self._paths)
        if removed:
            self._overrides.clear()
            self._refresh_view()
            self._append_log(f"Removed {removed} file{'s' if removed != 1 else ''} from the list.")

    def _clear_files(self) -> None:
        if self._worker is not None or not self._paths:
            return
        self._paths.clear()
        self._overrides.clear()
        self._refresh_view()
        self._append_log("Cleared the file list.")

    # ------------------------------------------------------------ target
    def _set_target(self, target: TargetFormat) -> None:
        if self._worker is not None or target is self._target:
            return
        self._target = target
        self._overrides.clear()
        self._refresh_view()

    # ------------------------------------------------------- status view
    def _planned_status(self, item: PlanItem) -> tuple[str, str, str]:
        info = FORMATS[self._target.value]
        if item.status is ItemStatus.READY:
            return (
                f"Ready — convert to {info.short}",
                theme.READY,
                f"Will be saved as {item.path.stem}{info.extension} next to the source file. "
                "If that name is taken, a (1), (2)… suffix is added.",
            )
        if item.status is ItemStatus.UP_TO_DATE:
            return (
                f"Already {info.label} — kept as is",
                theme.UP_TO_DATE,
                f"{item.path.name} is already in the selected format, so no conversion is needed.",
            )
        if item.status is ItemStatus.DUPLICATE:
            kept = item.kept_path.name if item.kept_path else "?"
            return (
                f"Skipped — duplicate name (kept {kept})",
                theme.DUP_SKIPPED,
                "Files sharing the same base name are reduced to one per name: "
                "DOCX beats MD beats TXT, and ties keep the first file added.",
            )
        if item.status is ItemStatus.UNSUPPORTED:
            return (
                f"Skipped — {item.detail.lower()}" if item.detail else "Skipped — unsupported format",
                theme.ERROR,
                "Only .txt, .md, .markdown and .docx files are supported.",
            )
        return ("Skipped — file not found", theme.ERROR, str(item.path))

    def _apply_row_status(self, row: int, text: str, color: str, tooltip: str = "") -> None:
        item = self.table.item(row, 3)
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
        duplicates = self._plan.count(ItemStatus.DUPLICATE)
        up_to_date = self._plan.count(ItemStatus.UP_TO_DATE)
        bad = self._plan.count(ItemStatus.UNSUPPORTED) + self._plan.count(ItemStatus.MISSING)
        if ready:
            parts.append(f"{ready} ready")
        if duplicates:
            parts.append(f"{duplicates} duplicate{'s' if duplicates != 1 else ''} skipped")
        if up_to_date:
            parts.append(f"{up_to_date} already {FORMATS[self._target.value].short}")
        if bad:
            parts.append(f"{bad} unsupported/missing")
        return "  ·  ".join(parts)

    def _refresh_view(self) -> None:
        plan = build_plan(self._paths, self._target)
        self._plan = plan
        selected_keys = set(self._selected_keys())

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

            self.table.setItem(row, 0, name_item)
            self.table.setItem(row, 1, fmt_item)
            self.table.setItem(row, 2, location_item)
            self.table.setItem(row, 3, status_item)

            override = self._overrides.get(key)
            if override is not None:
                self._apply_row_status(row, override["text"], override["color"], override.get("tooltip", ""))
            else:
                text, color, tooltip = self._planned_status(item)
                self._apply_row_status(row, text, color, tooltip)

        self.table.setUpdatesEnabled(True)
        self.table.blockSignals(False)

        if selected_keys:
            selection = self.table.selectionModel()
            flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
            for row, item in enumerate(plan.items):
                if os.path.normcase(str(item.path)) in selected_keys:
                    selection.select(self.table.model().index(row, 0), flags)

        self._update_controls(update_status=self._worker is None)

    def _update_controls(self, update_status: bool = True) -> None:
        running = self._worker is not None
        ready_count = self._plan.count(ItemStatus.READY)
        has_paths = bool(self._paths)
        selection = self.table.selectionModel()
        selected = bool(selection is not None and selection.selectedRows())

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
            self.status_label.setText(
                f"Ready to convert {ready_count} file{'s' if ready_count != 1 else ''} "
                f"to {FORMATS[self._target.value].label}."
            )
            self._reset_progress()

    def _reset_progress(self) -> None:
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(0)

    def _on_selection_changed(self) -> None:
        self._update_controls(update_status=False)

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
        plan = build_plan(self._paths, self._target)
        self._plan = plan
        ready = plan.ready
        if not ready:
            self._append_log("Nothing to convert for the selected format.")
            self._update_controls(update_status=True)
            return

        target_value = self._target.value
        ready_paths = [str(item.path) for item in ready]
        worker = ConversionWorker(ready_paths, target_value, self)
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
            cell = self.table.item(row, 0)
            if cell is not None:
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
        self.conversionFinished.emit(ok, failed)

    # ----------------------------------------------------------- actions
    def _open_output_folder(self) -> None:
        if self._last_output_dir is None or not Path(self._last_output_dir).is_dir():
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._last_output_dir)))

    def _on_row_double_clicked(self, item: QTableWidgetItem) -> None:
        name_item = self.table.item(item.row(), 0)
        if name_item is None:
            return
        key = name_item.data(Qt.ItemDataRole.UserRole)
        override = self._overrides.get(key)
        if not override:
            return
        output = override.get("output")
        if output and Path(output).is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(output)))

    # ------------------------------------------------------------- close
    def closeEvent(self, event) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._close_when_done = True
            self._worker.requestInterruption()
            self._append_log("Finishing the current file before closing…")
            self.status_label.setText("Finishing the current file before closing…")
            event.ignore()
            return
        super().closeEvent(event)
