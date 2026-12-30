"""Offscreen UI tests for the PySide6 File Converter window."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import (
    QEventLoop,
    QItemSelectionModel,
    QMimeData,
    QPointF,
    QRect,
    QSettings,
    QTimer,
    Qt,
    QUrl,
)
from PySide6.QtGui import QColor, QDropEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFrame, QMessageBox, QScrollArea

from converter import theme
from converter.core import TargetFormat
from converter.structure import STYLE_SPECS
from converter.theme import STYLESHEET
from converter.ui import DropZone, MainWindow, RenameDialog


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


class UiTestBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = _app()

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.settings_path = self.root / "settings.ini"
        self.window = MainWindow(settings=self._new_settings())
        self.window.show()
        self.app.processEvents()

    def _new_settings(self) -> QSettings:
        return QSettings(str(self.settings_path), QSettings.Format.IniFormat)

    def tearDown(self) -> None:
        # Tests that intentionally leave edits behind should never block teardown.
        self.window._edits.clear()
        self.window._suggestion_meta.clear()
        self.window.editor_window.hide()
        self.window.close()
        self.app.processEvents()
        self._tmp.cleanup()

    # ----------------------------------------------------------- helpers
    def write(self, name: str, content: str = "") -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8"))
        return path

    def rows(self) -> list[tuple[str, str, str, str]]:
        table = self.window.table
        result = []
        for row in range(table.rowCount()):
            result.append(
                (
                    table.item(row, 1).text(),
                    table.item(row, 2).text(),
                    table.item(row, 3).text(),
                    table.item(row, 4).text(),
                )
            )
        return result

    def row_for(self, name: str) -> tuple[str, str, str]:
        for row_name, fmt, _location, status in self.rows():
            if row_name == name:
                return fmt, _location, status
        self.fail(f"row {name!r} not found in {self.rows()!r}")

    def search_log(self, needle: str) -> bool:
        return needle in self.window.log_view.toPlainText()

    def select_row(self, index: int) -> None:
        self.window.table.selectRow(index)
        self.app.processEvents()

    def editor_window(self):
        return self.window.editor_window

    def editor(self):
        return self.window.editor_window.editor

    def open_editor(self, name: str) -> None:
        self.select_row(self.row_index(name))
        self.open_selected_editor()

    def open_selected_editor(self) -> None:
        self.assertTrue(
            self.window.edit_btn.isEnabled(), "Edit Markdown button is disabled"
        )
        self.window.edit_btn.click()
        self.app.processEvents()
        self.assertTrue(self.window.editor_window.isVisible())

    def edit_selected(self, text: str) -> None:
        if not self.window.editor_window.isVisible():
            self.open_selected_editor()
        self.window.editor_window.editor.setPlainText(text)
        self.app.processEvents()

    def row_index(self, name: str) -> int:
        for row, (row_name, _fmt, _location, _status) in enumerate(self.rows()):
            if row_name == name:
                return row
        self.fail(f"row {name!r} not found in {self.rows()!r}")

    def convert_and_wait(self) -> tuple[int, int]:
        loop = QEventLoop()
        result: dict[str, int] = {}

        def on_finished(ok: int, failed: int) -> None:
            result["ok"] = ok
            result["failed"] = failed
            loop.quit()

        self.window.conversionFinished.connect(on_finished)
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(20000)

        self.window._start_conversion()
        if self.window._worker is not None:
            loop.exec()
        timer.stop()
        try:
            self.window.conversionFinished.disconnect(on_finished)
        except (RuntimeError, TypeError):
            pass
        self.assertIn("ok", result, "conversion did not finish before timeout")
        self.app.processEvents()
        return result["ok"], result["failed"]


class UiTestCase(UiTestBase):
    # ------------------------------------------------------- adding files
    def test_add_files_dedupe_and_priorities(self) -> None:
        txt = self.write("Report.txt", "plain report")
        md = self.write("Report.md", "# Report")
        docx = self.write("Report.docx", "placeholder")
        other = self.write("notes.txt", "notes")

        self.window._on_files_dropped([str(txt), str(md), str(docx), str(other)])

        self.assertEqual(self.window.table.rowCount(), 4)
        self.assertEqual(self.window._target, TargetFormat.MD)

        # DOCX > MD > TXT for the shared name "Report".
        self.assertIn("Skipped — duplicate name (kept Report.docx)", self.row_for("Report.txt")[2])
        self.assertIn("Skipped — duplicate name (kept Report.docx)", self.row_for("Report.md")[2])
        self.assertEqual(self.row_for("Report.docx")[2], "Ready — convert to MD")
        self.assertEqual(self.row_for("notes.txt")[2], "Ready — convert to MD")

        self.assertTrue(self.window.convert_btn.isEnabled())
        self.assertEqual(self.window.table.rowCount(), 4)
        self.assertIn("4 files", self.window.count_label.text())
        self.assertIn("2 ready", self.window.count_label.text())
        self.assertIn("2 duplicates skipped", self.window.count_label.text())
        self.assertIn("Ready to convert 2 files to Markdown.", self.window.status_label.text())
        self.assertTrue(self.search_log("Added 4 files"))
        self.assertTrue(self.search_log("Report.docx"))

    def test_target_switch_changes_statuses_and_buttons(self) -> None:
        txt = self.write("Report.txt", "plain report")
        md = self.write("Report.md", "# Report")
        docx = self.write("Report.docx", "placeholder")
        self.window._on_files_dropped([str(txt), str(md), str(docx)])

        # Switch to TXT through the real button click.
        txt_button = next(b for b in self.window.target_buttons if "TXT" in b.text())
        txt_button.click()
        self.assertEqual(self.window._target, TargetFormat.TXT)
        self.assertEqual(self.row_for("Report.docx")[2], "Ready — convert to TXT")
        self.assertEqual(
            self.row_for("Report.txt")[2],
            "Skipped — duplicate name (kept Report.docx)",
        )
        self.assertTrue(self.window.convert_btn.isEnabled())

        # Switch to DOCX: winner is already DOCX -> nothing to convert.
        docx_button = next(b for b in self.window.target_buttons if "DOCX" in b.text())
        docx_button.click()
        self.assertEqual(self.window._target, TargetFormat.DOCX)
        self.assertEqual(self.row_for("Report.docx")[2], "Already Word document — kept as is")
        self.assertFalse(self.window.convert_btn.isEnabled())
        self.assertIn("Nothing to convert", self.window.status_label.text())
        self.assertFalse(self.window.remove_btn.isEnabled())  # nothing selected yet

        # Selecting a row enables "Remove Selected".
        self.window.table.selectRow(0)
        self.app.processEvents()
        self.assertTrue(self.window.remove_btn.isEnabled())

    def test_ignores_duplicate_paths_unsupported_folders_and_missing(self) -> None:
        good = self.write("good.txt", "hello")
        pdf = self.write("paper.pdf", "%PDF")
        folder = self.root / "subfolder"
        folder.mkdir()
        missing = self.root / "gone.txt"

        self.window._on_files_dropped([str(good), str(good), str(pdf), str(folder), str(missing)])

        self.assertEqual(self.window.table.rowCount(), 1)
        self.assertEqual(self.window._paths, [str(good)])
        self.assertTrue(self.search_log("Ignored 1 file(s) already in the list."))
        self.assertTrue(self.search_log("Folders aren't supported"))
        self.assertTrue(self.search_log("unsupported file(s)"))
        self.assertTrue(self.search_log("paper.pdf"))
        self.assertTrue(self.search_log("missing path(s)"))

    def test_drop_zone_accepts_dropped_files(self) -> None:
        path = self.write("dropped.txt", "from a drop")
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path))])
        drop = QDropEvent(
            QPointF(10, 10),
            Qt.DropAction.CopyAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.window.drop_zone.dropEvent(drop)
        self.app.processEvents()

        self.assertEqual(self.window.table.rowCount(), 1)
        self.assertEqual(self.row_for("dropped.txt")[2], "Ready — convert to MD")
        self.assertTrue(self.search_log("Added 1 file: dropped.txt."))

    def test_drop_zone_rejects_non_local_drag(self) -> None:
        zone = DropZone()
        mime = QMimeData()
        mime.setUrls([QUrl("https://example.com/file.txt")])
        self.assertEqual(zone._local_files(mime), [])
        self.assertEqual(MainWindow._mime_files(mime), [])

    # -------------------------------------------------------- file removal
    def test_remove_selected_and_clear(self) -> None:
        first = self.write("one.txt", "1")
        second = self.write("two.md", "# two")
        self.window._on_files_dropped([str(first), str(second)])
        self.assertEqual(self.window.table.rowCount(), 2)

        self.assertFalse(self.window.remove_btn.isEnabled())
        self.window.table.selectRow(0)
        self.app.processEvents()
        self.assertTrue(self.window.remove_btn.isEnabled())
        self.window.remove_btn.click()
        self.app.processEvents()

        self.assertEqual(self.window.table.rowCount(), 1)
        self.assertEqual(self.rows()[0][0], "two.md")
        self.assertEqual(self.window._paths, [str(second)])
        self.assertTrue(self.search_log("Removed 1 file from the list."))

        self.window.clear_btn.click()
        self.app.processEvents()
        self.assertEqual(self.window.table.rowCount(), 0)
        self.assertEqual(self.window._paths, [])
        self.assertFalse(self.window.clear_btn.isEnabled())
        self.assertFalse(self.window.convert_btn.isEnabled())
        self.assertEqual(self.window.status_label.text(), "Add files to get started.")
        self.assertEqual(self.window.count_label.text(), "No files added")
        self.assertTrue(self.search_log("Cleared the file list."))

    def test_missing_after_adding_blocks_conversion(self) -> None:
        path = self.write("vanishing.txt", "soon gone")
        self.window._on_files_dropped([str(path)])
        path.unlink()
        self.window._set_target(TargetFormat.TXT)  # triggers refresh (target differs)
        # Even if the target did not change, conversion re-plans and refuses.
        self.window._set_target(TargetFormat.MD)
        self.assertIn("Skipped", self.row_for("vanishing.txt")[2])
        self.assertFalse(self.window.convert_btn.isEnabled())
        self.window._start_conversion()
        self.assertIsNone(self.window._worker)
        self.assertTrue(self.search_log("Nothing to convert for the selected format."))

    # ------------------------------------------------------- conversion
    def test_convert_txt_to_md(self) -> None:
        source = self.write("hello.txt", "Hello world\nSecond line\n")
        self.window._on_files_dropped([str(source)])
        ok, failed = self.convert_and_wait()

        self.assertEqual((ok, failed), (1, 0))
        output = self.root / "hello.md"
        self.assertTrue(output.is_file())
        self.assertEqual(output.read_text(encoding="utf-8"), "Hello world\nSecond line\n")
        self.assertEqual(self.row_for("hello.txt")[2], "Done → hello.md")
        self.assertIn("Converted 1 of 1 file successfully.", self.window.status_label.text())
        self.assertIn("Converted hello.txt → hello.md", self.window.log_view.toPlainText())
        self.assertTrue(self.window.open_folder_btn.isEnabled())
        self.window.drop_zone.isEnabled()

    def test_convert_never_overwrites_existing_output(self) -> None:
        source = self.write("notes.txt", "new content")
        existing = self.write("notes.md", "KEEP ME")
        (self.root / "notes (1).md").write_text("KEEP ME TOO", encoding="utf-8")

        self.window._on_files_dropped([str(source)])
        ok, failed = self.convert_and_wait()

        self.assertEqual((ok, failed), (1, 0))
        self.assertEqual(existing.read_text(encoding="utf-8"), "KEEP ME")
        self.assertEqual((self.root / "notes (1).md").read_text(encoding="utf-8"), "KEEP ME TOO")
        auto = self.root / "notes (2).md"
        self.assertTrue(auto.is_file())
        self.assertEqual(auto.read_text(encoding="utf-8"), "new content\n")
        self.assertEqual(self.row_for("notes.txt")[2], "Done → notes (2).md")
        self.assertTrue(self.search_log("auto-renamed because notes.md already exists"))

    def test_convert_md_to_docx(self) -> None:
        source = self.write("guide.md", "# Guide\n\nSome **bold** text.\n\n- one\n- two\n")
        self.window._on_files_dropped([str(source)])
        self.window._set_target(TargetFormat.DOCX)
        ok, failed = self.convert_and_wait()

        self.assertEqual((ok, failed), (1, 0))
        output = self.root / "guide.docx"
        self.assertTrue(output.is_file())
        self.assertGreater(output.stat().st_size, 1000)
        self.assertEqual(self.row_for("guide.md")[2], "Done → guide.docx")

        from docx import Document

        document = Document(str(output))
        paragraphs = [p.text for p in document.paragraphs if p.text]
        self.assertIn("Guide", paragraphs)
        self.assertIn("bold", " ".join(paragraphs))
        self.assertIn("one", paragraphs)
        self.assertIn("two", paragraphs)

    def test_convert_docx_to_txt(self) -> None:
        from docx import Document

        docx_path = self.root / "letter.docx"
        document = Document()
        document.add_heading("Hello", level=1)
        document.add_paragraph("Body paragraph.")
        document.save(str(docx_path))

        self.window._on_files_dropped([str(docx_path)])
        self.window._set_target(TargetFormat.TXT)
        ok, failed = self.convert_and_wait()

        self.assertEqual((ok, failed), (1, 0))
        output = self.root / "letter.txt"
        self.assertTrue(output.is_file())
        text = output.read_text(encoding="utf-8")
        self.assertIn("Hello", text)
        self.assertIn("Body paragraph.", text)
        self.assertEqual(self.row_for("letter.docx")[2], "Done → letter.txt")

    def test_corrupt_docx_fails_gracefully(self) -> None:
        bad = self.write("broken.docx", "this is not a zip file")
        self.window._on_files_dropped([str(bad)])
        ok, failed = self.convert_and_wait()

        self.assertEqual((ok, failed), (0, 1))
        status = self.row_for("broken.docx")[2]
        self.assertTrue(status.startswith("Failed —"), status)
        self.assertFalse((self.root / "broken.md").exists())
        self.assertIn("1 failed", self.window.status_label.text())
        self.assertIn("Failed broken.docx:", self.window.log_view.toPlainText())
        self.assertFalse(self.window.open_folder_btn.isEnabled())
        # The source row is still available and retryable.
        self.window._set_target(TargetFormat.TXT)
        self.window._set_target(TargetFormat.MD)
        self.assertEqual(self.row_for("broken.docx")[2], "Ready — convert to MD")
        self.assertTrue(self.window.convert_btn.isEnabled())

    def test_mixed_batch_reports_partial_failure(self) -> None:
        good = self.write("good.txt", "fine")
        bad = self.write("bad.docx", "not a docx")
        self.window._on_files_dropped([str(good), str(bad)])
        ok, failed = self.convert_and_wait()

        self.assertEqual((ok, failed), (1, 1))
        self.assertEqual(self.row_for("good.txt")[2], "Done → good.md")
        self.assertTrue(self.row_for("bad.docx")[2].startswith("Failed —"))
        self.assertIn("Converted 1 of 2 files — 1 failed.", self.window.status_label.text())
        self.assertTrue(self.window.open_folder_btn.isEnabled())
        self.assertTrue(self.window.convert_btn.isEnabled())  # retrying creates (1) copies
        self.assertEqual(self.window.table.item(1, 2).text(), "DOCX")

    def test_worker_rejects_already_target_file(self) -> None:
        # Defensive: if a file slips past planning, the worker reports a failed row.
        from converter.ui import ConversionWorker

        source = self.write("done.md", "# already markdown")
        worker = ConversionWorker([str(source)], "md")
        results: list[tuple] = []
        worker.fileFinished.connect(lambda *args: results.append(args))
        worker.start()
        self.assertTrue(worker.wait(5000))
        self.app.processEvents()

        self.assertEqual(len(results), 1)
        self.assertFalse(results[0][2])
        self.assertIn("Already a Markdown file.", results[0][3])

    def test_shortcuts_are_wired_to_editor_and_conversion(self) -> None:
        source = self.write("short.txt", "keyboard")
        self.window._on_files_dropped([str(source)])
        self.assertTrue(self.window.convert_btn.isEnabled())

        shortcuts = {s.key().toString(): s for s in self.window._shortcuts}
        self.assertEqual(
            set(shortcuts), {"Ctrl+O", "Ctrl+E", "F2", "Ctrl+Return", "Ctrl+Enter"}
        )

        self.select_row(0)
        self.assertTrue(self.window.edit_btn.isEnabled())
        shortcuts["Ctrl+E"].activated.emit()
        self.app.processEvents()
        self.assertTrue(self.window.editor_window.isVisible())
        self.assertEqual(self.editor_window().file_label.text(), "short.txt")
        self.editor_window().close_btn.click()
        self.app.processEvents()
        self.assertFalse(self.window.editor_window.isVisible())

        loop = QEventLoop()
        self.window.conversionFinished.connect(lambda *_: loop.quit())
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(20000)
        QTimer.singleShot(0, shortcuts["Ctrl+Return"].activated.emit)
        loop.exec()
        timer.stop()
        self.app.processEvents()

        self.assertTrue((self.root / "short.md").is_file())
        self.assertEqual(self.row_for("short.txt")[2], "Done → short.md")


class QueueDuplicatesUiTests(UiTestBase):
    def _toggle_queue(self) -> None:
        self.window.queue_duplicates_check.click()
        self.app.processEvents()

    def _make_docx(self, relative: str, heading: str = "Docx") -> Path:
        from docx import Document

        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        document = Document()
        document.add_heading(heading, level=1)
        document.add_paragraph("From Word.")
        document.save(str(path))
        return path

    def _setting_text(self) -> str:
        value = self.window._settings.value("queue_duplicates")
        return str(value).strip().lower()

    def test_checkbox_default_off_and_toggle_queues_repeated_names(self) -> None:
        txt = self.write("Report.txt", "plain report")
        md = self.write("Report.md", "# Report\n")
        docx = self._make_docx("Report.docx", "Report")
        self.window._on_files_dropped([str(txt), str(md), str(docx)])

        check = self.window.queue_duplicates_check
        self.assertFalse(check.isChecked())
        self.assertFalse(self.window._queue_duplicates)
        self.assertIn(
            "Skipped — duplicate name (kept Report.docx)", self.row_for("Report.txt")[2]
        )
        self.assertIn(
            "Skipped — duplicate name (kept Report.docx)", self.row_for("Report.md")[2]
        )
        self.assertIn("2 duplicates skipped", self.window.count_label.text())
        self.select_row(self.row_index("Report.txt"))
        self.assertFalse(self.window.edit_btn.isEnabled())

        self._toggle_queue()
        self.assertTrue(check.isChecked())
        self.assertTrue(self.window._queue_duplicates)
        self.assertEqual(self.row_for("Report.txt")[2], "Ready — convert to MD")
        self.assertEqual(self.row_for("Report.md")[2], "Already Markdown — kept as is")
        self.assertEqual(self.row_for("Report.docx")[2], "Ready — convert to MD")
        self.assertIn("3 files", self.window.count_label.text())
        self.assertIn("2 ready", self.window.count_label.text())
        self.assertNotIn("duplicate", self.window.count_label.text().lower())
        self.assertIn(
            "Ready to convert 2 files to Markdown.", self.window.status_label.text()
        )
        self.assertTrue(self.window.edit_btn.isEnabled())
        self.open_selected_editor()
        self.assertEqual(self.editor().toPlainText(), "plain report\n")
        self.assertTrue(self.search_log("Repeated names enabled"))
        self.assertIn(self._setting_text(), ("true", "1"))

        # Toggling off restores the one-per-name behaviour.
        self._toggle_queue()
        self.assertFalse(check.isChecked())
        self.assertFalse(self.window._queue_duplicates)
        self.assertIn(
            "Skipped — duplicate name (kept Report.docx)", self.row_for("Report.txt")[2]
        )
        self.assertEqual(self.row_for("Report.md")[2], "Skipped — duplicate name (kept Report.docx)")
        self.assertTrue(self.search_log("Repeated names disabled"))
        self.assertIn(self._setting_text(), ("false", "0", ""))

    def test_checkbox_choice_is_remembered_across_windows(self) -> None:
        self._toggle_queue()
        restored = MainWindow(settings=self._new_settings())
        try:
            self.assertTrue(restored._queue_duplicates)
            self.assertTrue(restored.queue_duplicates_check.isChecked())
            restored.queue_duplicates_check.click()
            self.app.processEvents()
            self.assertFalse(restored._queue_duplicates)
        finally:
            restored._edits.clear()
            restored.editor_window.hide()
            restored.close()

        again = MainWindow(settings=self._new_settings())
        try:
            self.assertFalse(again._queue_duplicates)
            self.assertFalse(again.queue_duplicates_check.isChecked())
        finally:
            again.close()

        # String values written by older/INI settings are parsed too.
        settings = self._new_settings()
        settings.setValue("queue_duplicates", "true")
        settings.sync()
        string_true = MainWindow(settings=settings)
        try:
            self.assertTrue(string_true._queue_duplicates)
            self.assertTrue(string_true.queue_duplicates_check.isChecked())
        finally:
            string_true.close()

        settings.setValue("queue_duplicates", "false")
        settings.sync()
        string_false = MainWindow(settings=settings)
        try:
            self.assertFalse(string_false._queue_duplicates)
            self.assertFalse(string_false.queue_duplicates_check.isChecked())
        finally:
            string_false.close()
        self.app.processEvents()

    def test_queue_duplicates_conversion_auto_numbers_in_priority_order(self) -> None:
        shared = self.root / "shared"
        txt = self.write("shared/Report.txt", "text version")
        md = self.write("other/Report.md", "# already markdown\n")
        docx = self._make_docx("shared/Report.docx", "Word Version")
        self.window._on_files_dropped([str(txt), str(md), str(docx)])
        self._toggle_queue()

        ok, failed = self.convert_and_wait()

        self.assertEqual((ok, failed), (2, 0))
        self.assertEqual(
            (shared / "Report.md").read_text(encoding="utf-8").count("Word Version"), 1
        )
        self.assertIn("Word Version", (shared / "Report.md").read_text(encoding="utf-8"))
        self.assertEqual(
            (shared / "Report (1).md").read_text(encoding="utf-8"), "text version\n"
        )
        self.assertEqual(
            (self.root / "other" / "Report.md").read_text(encoding="utf-8"),
            "# already markdown\n",
        )
        self.assertEqual(self.row_for("Report.docx")[2], "Done → Report.md")
        self.assertEqual(self.row_for("Report.txt")[2], "Done → Report (1).md")
        self.assertEqual(self.row_for("Report.md")[2], "Already Markdown — kept as is")
        log = self.window.log_view.toPlainText()
        self.assertLess(
            log.index("Converted Report.docx → Report.md"),
            log.index("Converted Report.txt → Report (1).md"),
        )

    def test_queue_duplicates_into_output_folder_auto_numbers(self) -> None:
        out = self.root / "out"
        out.mkdir()
        txt = self.write("one/Report.txt", "txt body")
        docx = self._make_docx("two/Report.docx", "Docx Body")
        self.window._on_files_dropped([str(txt), str(docx)])
        self.window._set_output_folder(out)
        self._toggle_queue()

        ok, failed = self.convert_and_wait()

        self.assertEqual((ok, failed), (2, 0))
        self.assertIn("Docx Body", (out / "Report.md").read_text(encoding="utf-8"))
        self.assertEqual((out / "Report (1).md").read_text(encoding="utf-8"), "txt body\n")
        self.assertEqual(self.row_for("Report.docx")[2], "Done → Report.md")
        self.assertEqual(self.row_for("Report.txt")[2], "Done → Report (1).md")

    def test_toggling_off_preserves_edits_for_queued_duplicate(self) -> None:
        txt = self.write("Report.txt", "plain")
        md = self.write("Report.md", "# Original\n")
        self.window._on_files_dropped([str(txt), str(md)])
        self._toggle_queue()
        self.open_editor("Report.txt")
        self.editor().setPlainText("# Custom report\n")
        self.app.processEvents()
        key = self.window._selected_keys()[0]
        self.assertEqual(self.row_for("Report.txt")[2], "Edited — save as MD")
        self.assertIn(key, self.window._edits)

        self._toggle_queue()
        self.assertEqual(
            self.row_for("Report.txt")[2], "Skipped — duplicate name (kept Report.md)"
        )
        self.assertIn(key, self.window._edits)
        self.assertNotIn("edited", self.window.count_label.text().lower())
        self.assertTrue(self.window.editor_window.isVisible())
        self.assertTrue(self.editor().isReadOnly())
        self.assertIn("duplicate", self.editor_window().info_label.text().lower())

        self._toggle_queue()
        self.assertEqual(self.row_for("Report.txt")[2], "Edited — save as MD")
        self.assertFalse(self.editor().isReadOnly())
        self.assertEqual(self.editor().toPlainText(), "# Custom report\n")
        self.assertIn(key, self.window._edits)

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        self.assertEqual(self.row_for("Report.txt")[2], "Done → Report (1).md")
        self.assertEqual(
            (self.root / "Report (1).md").read_text(encoding="utf-8"), "# Custom report\n"
        )

    def test_checkbox_disabled_while_conversion_is_running(self) -> None:
        source = self.write("a.txt", "alpha")
        self.window._on_files_dropped([str(source)])
        self.assertTrue(self.window.queue_duplicates_check.isEnabled())

        self.window._worker = mock.Mock()
        self.window._refresh_view()
        self.app.processEvents()
        self.assertFalse(self.window.queue_duplicates_check.isEnabled())
        self.window.queue_duplicates_check.click()
        self.app.processEvents()
        self.assertFalse(self.window._queue_duplicates)
        self.assertFalse(self.window.queue_duplicates_check.isChecked())
        self.window._on_queue_duplicates_toggled(True)
        self.assertFalse(self.window._queue_duplicates)
        self.assertFalse(self.window.queue_duplicates_check.isChecked())

        self.window._worker = None
        self.window._refresh_view()
        self.app.processEvents()
        self.assertTrue(self.window.queue_duplicates_check.isEnabled())


class OutputFolderUiTests(UiTestBase):
    def _out_dir(self) -> Path:
        out = self.root / "out"
        out.mkdir(exist_ok=True)
        return out

    def test_default_output_controls(self) -> None:
        self.assertIsNone(self.window._output_dir)
        self.assertEqual(self.window.output_path_edit.text(), "Next to each source file")
        self.assertFalse(self.window.reset_folder_btn.isEnabled())
        self.assertTrue(self.window.choose_folder_btn.isEnabled())

    def test_choose_folder_persists_and_reset(self) -> None:
        out = self._out_dir()
        with mock.patch(
            "converter.ui.QFileDialog.getExistingDirectory", return_value=str(out)
        ):
            self.window.choose_folder_btn.click()
        self.app.processEvents()

        self.assertEqual(self.window._output_dir, out)
        self.assertEqual(self.window.output_path_edit.text(), str(out))
        self.assertTrue(self.window.reset_folder_btn.isEnabled())
        self.assertTrue(self.search_log(f"Output folder set to: {out}"))
        self.assertEqual(self.window._settings.value("output_folder"), str(out))

        # A fresh window using the same settings restores the folder.
        restored = MainWindow(settings=self._new_settings())
        try:
            self.assertEqual(restored._output_dir, out)
            self.assertEqual(restored.output_path_edit.text(), str(out))
            self.assertTrue(restored.reset_folder_btn.isEnabled())
        finally:
            restored.close()
        self.app.processEvents()

        self.window.reset_folder_btn.click()
        self.app.processEvents()
        self.assertIsNone(self.window._output_dir)
        self.assertEqual(self.window.output_path_edit.text(), "Next to each source file")
        self.assertFalse(self.window.reset_folder_btn.isEnabled())
        self.assertTrue(self.search_log("Output folder reset"))
        self.assertEqual(self.window._settings.value("output_folder"), "")

    def test_cancel_folder_choice_keeps_setting(self) -> None:
        with mock.patch("converter.ui.QFileDialog.getExistingDirectory", return_value=""):
            self.window.choose_folder_btn.click()
        self.assertIsNone(self.window._output_dir)
        self.assertEqual(self.window.output_path_edit.text(), "Next to each source file")

    def test_missing_output_folder_is_rejected(self) -> None:
        self.window._set_output_folder(self.root / "does-not-exist")
        self.assertIsNone(self.window._output_dir)
        self.assertIn("Output folder is not available", self.window.log_view.toPlainText())

    def test_saved_folder_restored_and_missing_folder_falls_back(self) -> None:
        out = self._out_dir()
        settings = self._new_settings()
        settings.setValue("output_folder", str(out))
        settings.sync()

        restored = MainWindow(settings=settings)
        try:
            self.assertEqual(restored._output_dir, out)
            self.assertEqual(restored.output_path_edit.text(), str(out))
        finally:
            restored.close()

        gone = self.root / "gone-folder"
        settings.setValue("output_folder", str(gone))
        settings.sync()
        fallback = MainWindow(settings=settings)
        try:
            self.assertIsNone(fallback._output_dir)
            self.assertEqual(fallback.output_path_edit.text(), "Next to each source file")
            log = fallback.log_view.toPlainText().lower()
            self.assertIn("saved output folder was not found", log)
            self.assertIn("gone-folder", log)
            self.assertEqual(settings.value("output_folder"), "")
        finally:
            fallback.close()

    def test_conversion_writes_to_chosen_folder_with_auto_rename(self) -> None:
        source_dir = self.root / "src"
        source_dir.mkdir()
        source = source_dir / "notes.txt"
        source.write_text("hello folder", encoding="utf-8")
        out = self._out_dir()
        (out / "notes.md").write_text("KEEP", encoding="utf-8")

        self.window._on_files_dropped([str(source)])
        self.window._set_output_folder(out)
        self.assertEqual(self.row_for("notes.txt")[2], "Ready — convert to MD")
        self.assertIn("in the output folder", self.window.table.item(0, 4).toolTip())

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        self.assertEqual((out / "notes.md").read_text(encoding="utf-8"), "KEEP")
        self.assertEqual((out / "notes (1).md").read_text(encoding="utf-8"), "hello folder\n")
        self.assertFalse((source_dir / "notes.md").exists())
        self.assertEqual(self.row_for("notes.txt")[2], "Done → notes (1).md")
        self.assertIn("Converted notes.txt → notes (1).md", self.window.log_view.toPlainText())
        self.assertIn("in the output folder", self.window.log_view.toPlainText())
        self.assertEqual(self.window._last_output_dir, out)
        self.assertTrue(self.window.open_folder_btn.isEnabled())

    def test_edited_markdown_saved_into_chosen_folder(self) -> None:
        out = self._out_dir()
        source_dir = self.root / "src"
        source_dir.mkdir()
        source = source_dir / "note.md"
        source.write_text("# Original\n", encoding="utf-8")

        self.window._on_files_dropped([str(source)])
        self.window._set_output_folder(out)
        self.select_row(0)
        self.edit_selected("# Edited copy\n")
        self.assertEqual(self.row_for("note.md")[2], "Edited — save as MD")

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        self.assertEqual((out / "note.md").read_text(encoding="utf-8"), "# Edited copy\n")
        self.assertEqual(source.read_text(encoding="utf-8"), "# Original\n")
        self.assertFalse((source_dir / "note (1).md").exists())
        self.assertEqual(self.row_for("note.md")[2], "Done → note.md")
        self.assertNotIn("auto-renamed", self.window.log_view.toPlainText())

    def test_output_folder_change_refreshes_editor_without_clobbering_edits(self) -> None:
        source = self.write("note.txt", "plain")
        self.window._on_files_dropped([str(source)])
        self.open_editor("note.txt")
        self.editor().setPlainText("# Custom heading\n\nEdited body.\n")
        self.app.processEvents()
        self.assertEqual(self.row_for("note.txt")[2], "Edited — save as MD")

        out = self._out_dir()
        self.window._set_output_folder(out)
        self.assertTrue(self.window.editor_window.isVisible())
        self.assertEqual(self.editor().toPlainText(), "# Custom heading\n\nEdited body.\n")
        self.assertEqual(self.row_for("note.txt")[2], "Edited — save as MD")


class EditorUiTests(UiTestBase):
    def _select_panel_lines(self, win, numbers: list[int]) -> None:
        win.line_list.clearSelection()
        items = []
        for number in numbers:
            for row in range(win.line_list.count()):
                item = win.line_list.item(row)
                if item.data(Qt.ItemDataRole.UserRole) == number:
                    items.append(item)
                    break
        for item in items:
            item.setSelected(True)
        self.app.processEvents()

    def _panel_selected_numbers(self, win) -> list[int]:
        return sorted(
            int(item.data(Qt.ItemDataRole.UserRole))
            for item in win.line_list.selectedItems()
        )

    def test_edit_button_state_follows_selection(self) -> None:
        first = self.write("one.txt", "one")
        second = self.write("two.md", "# Two\n")
        dup_txt = self.write("Report.txt", "plain report")
        dup_md = self.write("Report.md", "# Report\n")
        self.window._on_files_dropped([str(first), str(second), str(dup_txt), str(dup_md)])

        self.assertFalse(self.window.edit_btn.isEnabled())
        self.assertFalse(self.window.editor_window.isVisible())

        self.select_row(self.row_index("one.txt"))
        self.assertTrue(self.window.edit_btn.isEnabled())
        # Selecting a row no longer opens the inline editor by itself.
        self.assertFalse(self.window.editor_window.isVisible())
        self.assertFalse(hasattr(self.window, "editor_panel"))
        self.assertFalse(hasattr(self.window, "editor"))

        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        self.window.table.selectionModel().select(
            self.window.table.model().index(self.row_index("two.md"), 0), flags
        )
        self.app.processEvents()
        self.assertEqual(len(self.window._selected_keys()), 2)
        self.assertFalse(self.window.edit_btn.isEnabled())

        # A skipped duplicate is never editable; the kept winner is.
        self.select_row(self.row_index("Report.txt"))
        self.assertFalse(self.window.edit_btn.isEnabled())
        self.select_row(self.row_index("Report.md"))
        self.assertTrue(self.window.edit_btn.isEnabled())

    def test_editor_opens_in_large_resizable_window_and_switches_files(self) -> None:
        from docx import Document

        txt = self.write("hello.txt", "Hello\nworld")
        md = self.write("note.md", "# Note\n\nBody text.")
        docx_path = self.root / "guide.docx"
        doc = Document()
        doc.add_heading("Guide", level=1)
        doc.add_paragraph("From Word.")
        doc.save(str(docx_path))

        self.window._on_files_dropped([str(txt), str(md), str(docx_path)])
        self.assertFalse(self.window.editor_window.isVisible())

        self.open_editor("hello.txt")
        win = self.editor_window()
        self.assertTrue(win.isWindow())
        self.assertTrue(bool(win.windowFlags() & Qt.WindowType.Window))
        self.assertGreaterEqual(win.minimumWidth(), 760)
        self.assertGreaterEqual(win.minimumHeight(), 560)
        self.assertGreaterEqual(win.width(), 1000)
        self.assertGreaterEqual(win.height(), 740)
        self.assertFalse(win.editor.isReadOnly())
        self.assertEqual(win.editor.toPlainText(), "Hello\nworld\n")
        self.assertEqual(win.file_label.text(), "hello.txt")
        self.assertIn("hello.txt", win.windowTitle())
        self.assertIn(str(txt), win.path_label.text())
        self.assertIn("Markdown", win.target_label.text())
        self.assertIn("Editable Markdown", win.info_label.text())
        self.assertIn("Markdown", win.info_label.text())
        self.assertFalse(win.reset_btn.isEnabled())
        self.assertTrue(win.suggest_btn.isEnabled())
        self.assertEqual(
            win.hint_label.text(),
            "Changes are applied when you click Convert in the main window.",
        )

        # Selecting another file refreshes the open editor window in place.
        self.select_row(self.row_index("note.md"))
        self.assertTrue(win.isVisible())
        self.assertEqual(win.editor.toPlainText(), "# Note\n\nBody text.")
        self.assertEqual(win.file_label.text(), "note.md")
        self.assertFalse(win.editor.isReadOnly())

        self.select_row(self.row_index("guide.docx"))
        text = win.editor.toPlainText()
        self.assertIn("# Guide", text)
        self.assertIn("From Word.", text)
        self.assertEqual(win.file_label.text(), "guide.docx")
        self.assertFalse(win.editor.isReadOnly())

        # Closing the window hides it; the main window stays open.
        win.close_btn.click()
        self.app.processEvents()
        self.assertFalse(win.isVisible())
        self.assertTrue(self.window.isVisible())

    def test_auto_suggest_on_open_marks_edited_and_undo_reset_restore(self) -> None:
        source = self.write(
            "plan.txt",
            "PROJECT PLAN\n\n"
            "Goals\n\n"
            "* one\n* two\n\n"
            "1) First\n2) Second\n",
        )
        original = "PROJECT PLAN\n\nGoals\n\n* one\n* two\n\n1) First\n2) Second\n"
        suggested = (
            "# PROJECT PLAN\n\n"
            "## Goals\n\n"
            "- one\n- two\n\n"
            "1. First\n2. Second\n"
        )
        self.window._on_files_dropped([str(source)])
        self.open_editor("plan.txt")

        win = self.editor_window()
        key = self.window._selected_keys()[0]
        self.assertEqual(win.editor.toPlainText(), suggested)
        self.assertEqual(self.window._edits[key], suggested)
        self.assertEqual(self.row_for("plan.txt")[2], "Edited — save as MD")
        self.assertIn("1 edited", self.window.count_label.text())
        self.assertIn(
            "Ready to convert 1 file to Markdown (1 edited).",
            self.window.status_label.text(),
        )
        info = win.info_label.text()
        self.assertIn("Structure suggested:", info)
        self.assertIn("detected 2 headings", info)
        self.assertIn("formatted 4 list items", info)
        self.assertIn("Ctrl+Z", info)
        self.assertTrue(win.reset_btn.isEnabled())
        self.assertTrue(win.suggest_btn.isEnabled())
        self.assertFalse(win.editor.isReadOnly())

        # Ctrl+Z undoes the automatic suggestion as one edit.
        win.editor.undo()
        self.app.processEvents()
        self.assertEqual(win.editor.toPlainText(), original)
        self.assertNotIn(key, self.window._edits)
        self.assertNotIn(key, self.window._suggestion_meta)
        self.assertEqual(self.row_for("plan.txt")[2], "Ready — convert to MD")
        self.assertNotIn("edited", self.window.count_label.text().lower())
        self.assertFalse(win.reset_btn.isEnabled())
        info = win.info_label.text()
        self.assertIn("Editable Markdown", info)
        self.assertNotIn("Structure suggested:", info)

        # "Suggest Structure" re-runs on the current editor text; Reset restores original.
        win.suggest_btn.click()
        self.app.processEvents()
        self.assertEqual(win.editor.toPlainText(), suggested)
        self.assertEqual(self.row_for("plan.txt")[2], "Edited — save as MD")
        self.assertIn("Structure suggested:", win.info_label.text())
        self.assertTrue(win.reset_btn.isEnabled())

        win.reset_btn.click()
        self.app.processEvents()
        self.assertEqual(win.editor.toPlainText(), original)
        self.assertNotIn(key, self.window._edits)
        self.assertNotIn(key, self.window._suggestion_meta)
        self.assertEqual(self.row_for("plan.txt")[2], "Ready — convert to MD")
        self.assertFalse(win.reset_btn.isEnabled())
        self.assertIn("Editable Markdown", win.info_label.text())
        self.assertNotIn("Structure suggested:", win.info_label.text())

    def test_suggest_structure_button_on_manual_edit_and_noop_notice(self) -> None:
        source = self.write("notes.md", "# Notes\n\nA body paragraph.\n")
        self.window._on_files_dropped([str(source)])
        self.open_editor("notes.md")
        win = self.editor_window()
        key = self.window._selected_keys()[0]
        # Already-clean Markdown is left untouched by the automatic suggestion.
        self.assertEqual(win.editor.toPlainText(), "# Notes\n\nA body paragraph.\n")
        self.assertNotIn(key, self.window._edits)
        self.assertEqual(self.row_for("notes.md")[2], "Already Markdown — kept as is")
        self.assertFalse(win.reset_btn.isEnabled())

        win.editor.setPlainText("# Notes\n\n* first\n* second\n")
        self.app.processEvents()
        self.assertEqual(self.row_for("notes.md")[2], "Edited — save as MD")
        self.assertTrue(win.reset_btn.isEnabled())

        win.suggest_btn.click()
        self.app.processEvents()
        self.assertEqual(win.editor.toPlainText(), "# Notes\n\n- first\n- second\n")
        self.assertEqual(self.row_for("notes.md")[2], "Edited — save as MD")
        info = win.info_label.text()
        self.assertIn("Edited — Convert will save your changes as Markdown.", info)
        self.assertIn("Structure suggested: formatted 2 list items", info)
        self.assertTrue(win.reset_btn.isEnabled())

        # Running it again with nothing further to tidy shows a no-op notice.
        win.suggest_btn.click()
        self.app.processEvents()
        self.assertEqual(win.editor.toPlainText(), "# Notes\n\n- first\n- second\n")
        self.assertEqual(self.row_for("notes.md")[2], "Edited — save as MD")
        info = win.info_label.text()
        self.assertIn(
            "No further structural changes suggested — the Markdown already looks structured.",
            info,
        )
        self.assertIn("Edited —", info)
        self.assertTrue(win.reset_btn.isEnabled())

        win.reset_btn.click()
        self.app.processEvents()
        self.assertEqual(win.editor.toPlainText(), "# Notes\n\nA body paragraph.\n")
        self.assertEqual(self.row_for("notes.md")[2], "Already Markdown — kept as is")
        self.assertFalse(win.reset_btn.isEnabled())
        self.assertNotIn("No further structural", win.info_label.text())
        self.assertIn("Editable Markdown", win.info_label.text())

    def test_reset_edits_and_typing_original_clears_dirty_state(self) -> None:
        source = self.write("plain.txt", "hello")
        self.window._on_files_dropped([str(source)])
        self.open_editor("plain.txt")
        win = self.editor_window()

        win.editor.setPlainText("# Changed")
        self.app.processEvents()
        self.assertTrue(win.reset_btn.isEnabled())
        self.assertEqual(self.row_for("plain.txt")[2], "Edited — save as MD")
        self.assertIn("1 edited", self.window.count_label.text())

        win.reset_btn.click()
        self.app.processEvents()
        self.assertEqual(win.editor.toPlainText(), "hello\n")
        self.assertEqual(self.row_for("plain.txt")[2], "Ready — convert to MD")
        self.assertFalse(win.reset_btn.isEnabled())
        self.assertNotIn("edited", self.window.count_label.text().lower())

        key = self.window._selected_keys()[0]
        win.editor.setPlainText("# Changed again")
        self.app.processEvents()
        self.assertIn(key, self.window._edits)
        win.editor.setPlainText("hello\n")  # typing back the original text is not an edit
        self.app.processEvents()
        self.assertNotIn(key, self.window._edits)
        self.assertFalse(win.reset_btn.isEnabled())
        self.assertEqual(self.row_for("plain.txt")[2], "Ready — convert to MD")

    def test_closing_editor_keeps_edits_and_reopen_does_not_re_suggest(self) -> None:
        source = self.write("draft.txt", "plain original")
        self.window._on_files_dropped([str(source)])
        self.open_editor("draft.txt")
        win = self.editor_window()
        key = self.window._selected_keys()[0]
        win.editor.setPlainText("# Draft\n\n* item one\n* item two\n")
        self.app.processEvents()
        edited = "# Draft\n\n* item one\n* item two\n"
        self.assertEqual(self.window._edits[key], edited)

        # Close button hides the editor without discarding edits.
        win.close_btn.click()
        self.app.processEvents()
        self.assertFalse(win.isVisible())
        self.assertEqual(self.window._edits[key], edited)
        self.assertEqual(self.row_for("draft.txt")[2], "Edited — save as MD")

        # Reopening keeps the existing edit and does not overwrite it with a suggestion.
        self.open_selected_editor()
        self.assertEqual(win.editor.toPlainText(), edited)
        self.assertEqual(self.row_for("draft.txt")[2], "Edited — save as MD")
        self.assertIn("Edited — Convert will save your changes as Markdown.", win.info_label.text())
        self.assertNotIn("Structure suggested:", win.info_label.text())

        # Escape closes the window too and still keeps the edits.
        win._escape_shortcut.activated.emit()
        self.app.processEvents()
        self.assertFalse(win.isVisible())
        self.assertEqual(self.window._edits[key], edited)

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        output = self.root / "draft.md"
        self.assertEqual(output.read_text(encoding="utf-8"), edited)
        self.assertEqual(self.row_for("draft.txt")[2], "Done → draft.md")
        self.assertNotIn(key, self.window._edits)
        self.assertIn("saved your edits", self.window.log_view.toPlainText())

    def test_editing_up_to_date_md_saves_renamed_copy(self) -> None:
        source = self.write("note.md", "# Note\n\nOriginal body.\n")
        self.window._on_files_dropped([str(source)])
        self.assertEqual(self.row_for("note.md")[2], "Already Markdown — kept as is")
        self.assertFalse(self.window.convert_btn.isEnabled())

        self.open_editor("note.md")
        win = self.editor_window()
        self.assertEqual(win.editor.toPlainText(), "# Note\n\nOriginal body.\n")
        win.editor.setPlainText("# Note\n\nEdited before saving.\n")
        self.app.processEvents()

        self.assertEqual(self.row_for("note.md")[2], "Edited — save as MD")
        self.assertTrue(self.window.convert_btn.isEnabled())
        self.assertTrue(win.reset_btn.isEnabled())
        self.assertIn("1 edited", self.window.count_label.text())
        self.assertIn(
            "Ready to convert 1 file to Markdown (1 edited).", self.window.status_label.text()
        )
        self.assertIn(
            "Edited — Convert will save your changes as Markdown.",
            win.info_label.text(),
        )

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        self.assertEqual(source.read_text(encoding="utf-8"), "# Note\n\nOriginal body.\n")
        created = self.root / "note (1).md"
        self.assertTrue(created.is_file())
        self.assertEqual(created.read_text(encoding="utf-8"), "# Note\n\nEdited before saving.\n")
        self.assertEqual(self.row_for("note.md")[2], "Done → note (1).md")
        self.assertFalse(self.window.convert_btn.isEnabled())
        self.assertFalse(win.reset_btn.isEnabled())
        log = self.window.log_view.toPlainText()
        self.assertIn("saved your edits", log)
        self.assertIn("auto-renamed because note.md already exists", log)
        self.assertIn("Editable Markdown", win.info_label.text())

    def test_edit_applies_when_converting_to_docx(self) -> None:
        from docx import Document

        source = self.write("draft.txt", "plain original")
        self.window._on_files_dropped([str(source)])
        docx_button = next(b for b in self.window.target_buttons if "DOCX" in b.text())
        docx_button.click()
        self.app.processEvents()

        self.open_editor("draft.txt")
        win = self.editor_window()
        self.assertFalse(win.editor.isReadOnly())
        self.assertEqual(win.editor.toPlainText(), "plain original\n")
        win.editor.setPlainText("# Draft title\n\nIntro with **bold** text.\n\n- first\n- second\n")
        self.app.processEvents()
        self.assertEqual(self.row_for("draft.txt")[2], "Edited — save as DOCX")
        self.assertIn("Word document", win.info_label.text())

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        out = self.root / "draft.docx"
        self.assertTrue(out.is_file())
        doc = Document(str(out))
        styles = [(p.style.name, p.text) for p in doc.paragraphs if p.text.strip()]
        self.assertIn(("Heading 1", "Draft title"), styles)
        self.assertIn(("List Bullet", "first"), styles)
        self.assertIn(("List Bullet", "second"), styles)
        full = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("Intro with bold text.", full)
        self.assertNotIn("plain original", full)
        self.assertEqual(self.row_for("draft.txt")[2], "Done → draft.docx")
        self.assertEqual(source.read_text(encoding="utf-8"), "plain original")
        self.assertFalse(win.reset_btn.isEnabled())

    def test_edit_applies_when_converting_to_txt(self) -> None:
        source = self.write("notes.md", "# Original\n\nOriginal body.\n")
        self.window._on_files_dropped([str(source)])
        self.window._set_target(TargetFormat.TXT)
        self.open_editor("notes.md")
        win = self.editor_window()
        self.assertEqual(win.editor.toPlainText(), "# Original\n\nOriginal body.\n")

        win.editor.setPlainText(
            "# Changed\n\nSome **bold** words and [link](https://example.com).\n"
        )
        self.app.processEvents()
        self.assertEqual(self.row_for("notes.md")[2], "Edited — save as TXT")
        self.assertIn("Plain text", win.info_label.text())

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        out = self.root / "notes.txt"
        self.assertTrue(out.is_file())
        text = out.read_text(encoding="utf-8")
        self.assertIn("Changed", text)
        self.assertIn("Some bold words and link (https://example.com).", text)
        self.assertNotIn("Original", text)
        self.assertNotIn("**", text)

    def test_edits_persist_across_target_switch(self) -> None:
        source = self.write("swap.txt", "plain")
        self.window._on_files_dropped([str(source)])
        self.open_editor("swap.txt")
        win = self.editor_window()
        win.editor.setPlainText("# Swapped\n\nBody.\n")
        self.app.processEvents()
        key = self.window._selected_keys()[0]

        self.window._set_target(TargetFormat.TXT)
        self.app.processEvents()
        self.assertIn(key, self.window._edits)
        self.assertEqual(self.row_for("swap.txt")[2], "Edited — save as TXT")
        self.assertTrue(self.window.convert_btn.isEnabled())
        self.assertIn("Plain text", win.target_label.text())
        self.assertIn("Plain text", win.info_label.text())
        self.assertEqual(win.editor.toPlainText(), "# Swapped\n\nBody.\n")
        self.assertTrue(win.isVisible())
        self.assertTrue(win.reset_btn.isEnabled())

        self.window._set_target(TargetFormat.MD)
        self.app.processEvents()
        self.assertIn(key, self.window._edits)
        self.assertEqual(self.row_for("swap.txt")[2], "Edited — save as MD")
        self.assertIn("Markdown", win.target_label.text())
        self.assertEqual(win.editor.toPlainText(), "# Swapped\n\nBody.\n")

    def test_remove_and_clear_confirm_before_discarding_edits(self) -> None:
        first = self.write("first.txt", "one")
        second = self.write("second.txt", "two")
        self.window._on_files_dropped([str(first), str(second)])

        self.select_row(self.row_index("first.txt"))
        self.edit_selected("# Edited one\n")
        key = self.window._selected_keys()[0]
        self.assertIn(key, self.window._edits)
        self.assertTrue(self.window.editor_window.isVisible())

        with mock.patch.object(self.window, "_confirm_discard", return_value=False) as confirm:
            self.window.remove_btn.click()
            self.app.processEvents()
            confirm.assert_called_once_with("remove the selected files", 1)
        self.assertIn("first.txt", [row[0] for row in self.rows()])
        self.assertIn(key, self.window._edits)
        self.assertTrue(self.window.editor_window.isVisible())

        with mock.patch.object(self.window, "_confirm_discard", return_value=True):
            self.window.remove_btn.click()
            self.app.processEvents()
        self.assertNotIn("first.txt", [row[0] for row in self.rows()])
        self.assertNotIn(key, self.window._edits)
        self.assertNotIn(key, self.window._previews)
        self.assertFalse(self.window.editor_window.isVisible())
        self.assertFalse(self.editor_window().reset_btn.isEnabled())

        # Clearing with an edited file asks first.
        self.select_row(0)
        self.edit_selected("# Edited two\n")
        second_key = self.window._selected_keys()[0]
        self.assertIn(second_key, self.window._edits)
        with mock.patch.object(self.window, "_confirm_discard", return_value=False) as confirm:
            self.window.clear_btn.click()
            self.app.processEvents()
            confirm.assert_called_once_with("clear the file list", 1)
        self.assertEqual(len(self.window._paths), 1)
        self.assertIn(second_key, self.window._edits)
        self.assertTrue(self.window.editor_window.isVisible())

        with mock.patch.object(self.window, "_confirm_discard", return_value=True):
            self.window.clear_btn.click()
            self.app.processEvents()
        self.assertEqual(self.window._paths, [])
        self.assertEqual(self.window._edits, {})
        self.assertEqual(self.window._previews, {})
        self.assertFalse(self.window.editor_window.isVisible())
        self.assertFalse(self.editor_window().reset_btn.isEnabled())

    def test_editor_disabled_for_duplicate_multi_selection_and_missing(self) -> None:
        txt = self.write("Report.txt", "plain")
        md = self.write("Report.md", "# Report\n")
        vanish = self.write("vanish.txt", "still here")
        self.window._on_files_dropped([str(txt), str(md), str(vanish)])

        # Skipped duplicate cannot be opened; the kept winner can.
        self.select_row(self.row_index("Report.txt"))
        self.assertFalse(self.window.edit_btn.isEnabled())
        self.open_editor("Report.md")
        win = self.editor_window()
        self.assertTrue(win.isVisible())
        self.assertEqual(win.file_label.text(), "Report.md")

        self.select_row(self.row_index("Report.txt"))
        self.assertTrue(win.isVisible())
        self.assertTrue(win.editor.isReadOnly())
        self.assertEqual(win.editor.toPlainText(), "")
        info = win.info_label.text()
        self.assertIn("duplicate", info.lower())
        self.assertIn("Report.md", info)
        self.assertFalse(win.reset_btn.isEnabled())
        self.assertFalse(win.suggest_btn.isEnabled())
        self.assertFalse(self.window.edit_btn.isEnabled())

        # Multi-selection shows a read-only message in the open editor window.
        self.select_row(self.row_index("Report.md"))
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        self.window.table.selectionModel().select(
            self.window.table.model().index(self.row_index("Report.txt"), 0), flags
        )
        self.app.processEvents()
        self.assertEqual(len(self.window._selected_keys()), 2)
        self.assertTrue(win.editor.isReadOnly())
        self.assertIn("single file", win.info_label.text().lower())
        self.assertEqual(win.file_label.text(), "2 files selected")
        self.assertFalse(win.suggest_btn.isEnabled())
        self.assertFalse(win.reset_btn.isEnabled())

        # A file that disappears after being opened shows a missing-file notice.
        self.open_editor("vanish.txt")
        self.assertFalse(win.editor.isReadOnly())
        self.assertEqual(win.editor.toPlainText(), "still here\n")
        vanish.unlink()
        self.window._refresh_view()
        self.app.processEvents()
        self.assertTrue(win.isVisible())
        self.assertTrue(win.editor.isReadOnly())
        self.assertEqual(win.editor.toPlainText(), "")
        self.assertIn("no longer available", win.info_label.text())
        self.assertEqual(win.file_label.text(), "vanish.txt")
        self.assertFalse(win.suggest_btn.isEnabled())
        self.assertFalse(win.reset_btn.isEnabled())
        self.assertFalse(self.window.edit_btn.isEnabled())

    def test_editor_preview_error_for_corrupt_docx(self) -> None:
        bad = self.write("broken.docx", "not a zip file")
        self.window._on_files_dropped([str(bad)])
        self.select_row(0)
        self.assertTrue(self.window.edit_btn.isEnabled())
        self.open_selected_editor()
        win = self.editor_window()

        self.assertTrue(win.editor.isReadOnly())
        self.assertEqual(win.editor.toPlainText(), "")
        self.assertIn("Cannot preview:", win.info_label.text())
        self.assertEqual(win.file_label.text(), "broken.docx")
        self.assertFalse(win.reset_btn.isEnabled())
        self.assertFalse(win.suggest_btn.isEnabled())

        # Conversion is still attempted and reported as a failed row.
        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (0, 1))
        self.assertTrue(self.row_for("broken.docx")[2].startswith("Failed —"))

    def test_preview_regenerates_when_source_changes_on_disk(self) -> None:
        source = self.write("live.md", "# v1\n")
        self.window._on_files_dropped([str(source)])
        self.open_editor("live.md")
        win = self.editor_window()
        self.assertEqual(win.editor.toPlainText(), "# v1\n")

        source.write_text("# version 2\n", encoding="utf-8")
        self.window._refresh_editor_view()
        self.app.processEvents()
        self.assertEqual(win.editor.toPlainText(), "# version 2\n")

        # Once the file has local edits, an on-disk change does not overwrite them.
        win.editor.setPlainText("# local edit\n")
        self.app.processEvents()
        source.write_text("# version 3\n", encoding="utf-8")
        self.window._refresh_editor_view()
        self.app.processEvents()
        self.assertEqual(win.editor.toPlainText(), "# local edit\n")
        self.assertEqual(self.row_for("live.md")[2], "Edited — save as MD")

    def test_editor_locked_while_conversion_is_running(self) -> None:
        source = self.write("a.txt", "alpha")
        self.window._on_files_dropped([str(source)])
        self.open_editor("a.txt")
        win = self.editor_window()
        win.editor.setPlainText("# Edited alpha\n")
        self.app.processEvents()
        self.assertTrue(win.reset_btn.isEnabled())

        # Simulate a running worker so the paused state can be inspected deterministically.
        self.window._worker = mock.Mock()
        self.window._refresh_view()
        self.app.processEvents()
        self.assertTrue(win.editor.isReadOnly())
        self.assertFalse(win.suggest_btn.isEnabled())
        self.assertFalse(win.reset_btn.isEnabled())
        self.assertFalse(self.window.edit_btn.isEnabled())
        self.assertIn("Conversion in progress — editing is paused.", win.info_label.text())

        self.window._worker = None
        self.window._refresh_view()
        self.app.processEvents()
        self.assertFalse(win.editor.isReadOnly())
        self.assertTrue(win.suggest_btn.isEnabled())
        self.assertTrue(win.reset_btn.isEnabled())
        self.assertTrue(self.window.edit_btn.isEnabled())
        self.assertIn("Edited — Convert will save your changes as Markdown.", win.info_label.text())

    def test_double_click_editable_row_opens_editor_and_duplicate_does_not(self) -> None:
        good = self.write("good.txt", "hello")
        dup_txt = self.write("Report.txt", "plain")
        dup_md = self.write("Report.md", "# Report\n")
        self.window._on_files_dropped([str(good), str(dup_txt), str(dup_md)])

        # No selection beforehand: double-clicking the editable row opens the editor.
        self.window._on_row_double_clicked(
            self.window.table.item(self.row_index("good.txt"), 1)
        )
        self.app.processEvents()
        self.assertTrue(self.window.editor_window.isVisible())
        self.assertEqual(self.editor_window().file_label.text(), "good.txt")
        self.editor_window().close_btn.click()
        self.app.processEvents()
        self.assertFalse(self.window.editor_window.isVisible())

        # Double-clicking a skipped duplicate does nothing.
        self.window._on_row_double_clicked(
            self.window.table.item(self.row_index("Report.txt"), 1)
        )
        self.app.processEvents()
        self.assertFalse(self.window.editor_window.isVisible())

    def test_double_click_done_row_opens_output(self) -> None:
        source = self.write("done.txt", "hello")
        self.window._on_files_dropped([str(source)])
        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        output = self.root / "done.md"
        self.assertEqual(self.row_for("done.txt")[2], "Done → done.md")

        with mock.patch("converter.ui.QDesktopServices.openUrl") as open_url:
            self.window._on_row_double_clicked(self.window.table.item(0, 1))
            self.app.processEvents()
            open_url.assert_called_once_with(QUrl.fromLocalFile(str(output)))
        self.assertFalse(self.window.editor_window.isVisible())

    def test_successful_conversion_clears_suggestion_notice(self) -> None:
        source = self.write("plan.txt", "PROJECT PLAN\n\nGoals\n\n* one\n")
        self.window._on_files_dropped([str(source)])
        self.open_editor("plan.txt")
        win = self.editor_window()
        key = self.window._selected_keys()[0]
        self.assertIn("Structure suggested:", win.info_label.text())

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        output = self.root / "plan.md"
        self.assertEqual(output.read_text(encoding="utf-8"), "# PROJECT PLAN\n\n## Goals\n\n- one\n")
        self.assertEqual(self.row_for("plan.txt")[2], "Done → plan.md")
        self.assertNotIn(key, self.window._edits)
        self.assertNotIn(key, self.window._suggestion_meta)
        self.assertFalse(win.reset_btn.isEnabled())
        self.assertIn("Editable Markdown", win.info_label.text())
        self.assertNotIn("Structure suggested:", win.info_label.text())

    def test_confirm_discard_dialog_maps_buttons(self) -> None:
        source = self.write("a.txt", "a")
        self.window._on_files_dropped([str(source)])
        self.select_row(0)
        self.edit_selected("changed")

        with mock.patch(
            "converter.ui.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Cancel,
        ) as ask:
            self.assertFalse(self.window._confirm_discard("close"))
            self.assertTrue(ask.called)
            text = ask.call_args[0][2]
            self.assertIn("1 file has edited Markdown", text)
            self.assertIn("close", text)
        with mock.patch(
            "converter.ui.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Discard,
        ):
            self.assertTrue(self.window._confirm_discard("close"))

        self.window._edits.clear()
        with mock.patch("converter.ui.QMessageBox.question") as ask:
            self.assertTrue(self.window._confirm_discard("close"))
            ask.assert_not_called()

    def test_close_after_confirming_stop_does_not_prompt_again(self) -> None:
        source = self.write("a.txt", "a")
        self.window._on_files_dropped([str(source)])
        self.select_row(0)
        self.edit_selected("changed")
        # Simulate a running conversion the user chose to close after.
        self.window._close_when_done = True
        with mock.patch.object(self.window, "_confirm_discard") as confirm:
            self.window._on_worker_finished()
            self.app.processEvents()
            confirm.assert_not_called()
        self.assertEqual(self.window._edits, {})
        self.assertFalse(self.window.isVisible())
        self.assertFalse(self.window.editor_window.isVisible())

    def test_close_with_unsaved_edits_requires_confirmation(self) -> None:
        source = self.write("a.txt", "a")
        self.window._on_files_dropped([str(source)])
        self.select_row(0)
        self.edit_selected("# Changed")

        with mock.patch.object(self.window, "_confirm_discard", return_value=False) as confirm:
            self.window.close()
            self.app.processEvents()
            confirm.assert_called_once_with("close the app", 1)
        self.assertTrue(self.window.isVisible())
        self.assertTrue(self.window.editor_window.isVisible())
        self.assertIn(self.window._selected_keys()[0], self.window._edits)

        with mock.patch.object(self.window, "_confirm_discard", return_value=True):
            self.window.close()
            self.app.processEvents()
        self.assertFalse(self.window.isVisible())
        self.assertFalse(self.window.editor_window.isVisible())

    def test_style_panel_shows_suggested_structure_and_syncs_selection(self) -> None:
        source = self.write(
            "dense.txt",
            "Project Plan\n"
            "This document explains the plan.\n"
            "Goals\n"
            "* first goal\n"
            "* second goal\n"
            "Action Items\n"
            "1) Call Bob\n"
            "2) Send email\n",
        )
        suggested = (
            "# Project Plan\n\n"
            "This document explains the plan.\n\n"
            "## Goals\n\n"
            "- first goal\n- second goal\n\n"
            "## Action Items\n\n"
            "1. Call Bob\n2. Send email\n"
        )
        self.window._on_files_dropped([str(source)])
        self.open_editor("dense.txt")
        win = self.editor_window()
        self.assertEqual(win.editor.toPlainText(), suggested)
        self.assertEqual(win.editor_splitter.widget(0), win.editor)
        self.assertEqual(win.editor_splitter.widget(1), win.style_panel)
        self.assertEqual(
            set(win.style_buttons), {key for key, _label, _tip in STYLE_SPECS}
        )
        self.assertTrue(all(win.style_buttons[key].isEnabled() for key in win.style_buttons))
        self.assertTrue(win.line_list.isEnabled())
        self.assertEqual(
            win.line_list.count(), len(suggested.split("\n"))
        )
        self.assertEqual(
            [
                win.line_list.item(row).data(Qt.ItemDataRole.UserRole)
                for row in range(win.line_list.count())
            ],
            list(range(1, len(suggested.split("\n")) + 1)),
        )
        expected_roles = {1: "Title", 5: "Heading", 7: "Bullet", 12: "Numbered"}
        for number, label in expected_roles.items():
            with self.subTest(line=number):
                item = win.line_list.item(number - 1)
                self.assertIn(label, item.text())
                self.assertIn(f"Line {number} · {label}", item.toolTip())
        self.assertIn("# Project Plan", win.line_list.item(0).toolTip())
        self.assertEqual(win.style_info.text(), "Line 1 · Title")

        # Selecting a panel line moves the editor cursor and selects its text.
        self._select_panel_lines(win, [5])
        cursor = win.editor.textCursor()
        self.assertEqual(cursor.blockNumber(), 4)
        self.assertEqual(cursor.selectedText(), "## Goals")
        self.assertEqual(win.style_info.text(), "Line 5 · Heading")

        # Multi-line panel selection selects both lines in the editor.
        self._select_panel_lines(win, [7, 8])
        cursor = win.editor.textCursor()
        self.assertEqual(cursor.blockNumber(), 7)
        self.assertIn("- first goal", cursor.selectedText())
        self.assertIn("- second goal", cursor.selectedText())
        self.assertEqual(win.style_info.text(), "2 lines selected · first: Bullet")

        # Moving the editor cursor selects the matching row in the panel.
        document = win.editor.document()
        win.editor.setTextCursor(QTextCursor(document.findBlockByNumber(11)))
        self.app.processEvents()
        self.assertEqual(self._panel_selected_numbers(win), [12])
        self.assertEqual(win.style_info.text(), "Line 12 · Numbered")

    def test_style_panel_applies_style_marks_edited_and_undo(self) -> None:
        source = self.write(
            "styles.md", "# Notes\n\nA body paragraph.\n\n- first\n- second\n"
        )
        self.window._on_files_dropped([str(source)])
        self.assertEqual(self.row_for("styles.md")[2], "Already Markdown — kept as is")
        self.open_editor("styles.md")
        win = self.editor_window()
        key = self.window._selected_keys()[0]
        self.assertNotIn(key, self.window._edits)
        self.assertEqual(win.line_list.count(), 7)
        self.assertIn("Title", win.line_list.item(0).text())
        self.assertIn("Text", win.line_list.item(2).text())
        self.assertIn("Bullet", win.line_list.item(4).text())
        self.assertIn("Bullet", win.line_list.item(5).text())
        self.assertTrue(win.style_buttons["heading"].isEnabled())
        self.assertTrue(win.line_list.isEnabled())

        self._select_panel_lines(win, [3])
        win.style_buttons["heading"].click()
        self.app.processEvents()
        styled = "# Notes\n\n## A body paragraph.\n\n- first\n- second\n"
        self.assertEqual(win.editor.toPlainText(), styled)
        self.assertEqual(self.window._edits[key], styled)
        self.assertEqual(self.row_for("styles.md")[2], "Edited — save as MD")
        self.assertIn("Edited —", win.info_label.text())
        self.assertTrue(win.reset_btn.isEnabled())
        self.assertIn("Heading", win.line_list.item(2).text())
        self.assertEqual(win.style_info.text(), "Line 3 · Heading")
        self.assertEqual(win.editor.textCursor().blockNumber(), 2)

        # Undo restores the original text and clears the dirty state.
        win.editor.undo()
        self.app.processEvents()
        original = "# Notes\n\nA body paragraph.\n\n- first\n- second\n"
        self.assertEqual(win.editor.toPlainText(), original)
        self.assertNotIn(key, self.window._edits)
        self.assertEqual(self.row_for("styles.md")[2], "Already Markdown — kept as is")
        self.assertIn("Text", win.line_list.item(2).text())

        # Numbered applies to a multi-line selection and renumbers from 1.
        self._select_panel_lines(win, [5, 6])
        win.style_buttons["numbered"].click()
        self.app.processEvents()
        numbered = "# Notes\n\nA body paragraph.\n\n1. first\n2. second\n"
        self.assertEqual(win.editor.toPlainText(), numbered)
        self.assertEqual(self.window._edits[key], numbered)
        self.assertIn("Numbered", win.line_list.item(4).text())
        self.assertEqual(win.style_info.text(), "Line 5 · Numbered")
        self.assertEqual(self._panel_selected_numbers(win), [5])

        # Plain strips the heading marker and updates the row role.
        self._select_panel_lines(win, [1])
        win.style_buttons["plain"].click()
        self.app.processEvents()
        self.assertEqual(
            win.editor.toPlainText(),
            "Notes\n\nA body paragraph.\n\n1. first\n2. second\n",
        )
        self.assertEqual(win.style_info.text(), "Line 1 · Text")
        self.assertIn("Text", win.line_list.item(0).text())

    def test_style_panel_blocked_read_only_reset_and_empty_states(self) -> None:
        txt = self.write("Report.txt", "plain report")
        md = self.write("Report.md", "# Report\n\nSome body.\n")
        self.window._on_files_dropped([str(txt), str(md)])
        self.open_editor("Report.md")
        win = self.editor_window()
        key = self.window._selected_keys()[0]
        self.assertTrue(
            all(button.isEnabled() for button in win.style_buttons.values())
        )
        self.assertTrue(win.line_list.isEnabled())

        # Selecting the skipped duplicate empties and disables the panel.
        self.select_row(self.row_index("Report.txt"))
        self.app.processEvents()
        self.assertTrue(win.editor.isReadOnly())
        self.assertEqual(win.line_list.count(), 0)
        self.assertFalse(win.line_list.isEnabled())
        self.assertFalse(any(b.isEnabled() for b in win.style_buttons.values()))
        self.assertEqual(win.style_info.text(), "No lines to style.")

        # Selecting the editable Markdown file again repopulates the panel.
        self.select_row(self.row_index("Report.md"))
        self.app.processEvents()
        self.assertEqual(win.editor.toPlainText(), "# Report\n\nSome body.\n")
        self.assertGreater(win.line_list.count(), 0)
        self.assertTrue(win.line_list.isEnabled())
        self.assertTrue(
            all(button.isEnabled() for button in win.style_buttons.values())
        )
        self.assertIn("Title", win.line_list.item(0).text())

        # While a conversion is running the editor is read-only: style buttons
        # are disabled but the line list still shows the structure.
        self.window._worker = mock.Mock()
        self.window._refresh_view()
        self.app.processEvents()
        self.assertTrue(win.editor.isReadOnly())
        self.assertFalse(any(b.isEnabled() for b in win.style_buttons.values()))
        self.assertTrue(win.line_list.isEnabled())
        win.apply_style("heading")  # read-only: must not change anything
        self.app.processEvents()
        self.assertEqual(win.editor.toPlainText(), "# Report\n\nSome body.\n")
        self.window._worker = None
        self.window._refresh_view()
        self.app.processEvents()
        self.assertFalse(win.editor.isReadOnly())
        self.assertTrue(
            all(button.isEnabled() for button in win.style_buttons.values())
        )

        # Reset restores the generated preview and refreshes the line list.
        self._select_panel_lines(win, [3])
        win.style_buttons["heading"].click()
        self.app.processEvents()
        self.assertEqual(win.editor.toPlainText(), "# Report\n\n## Some body.\n")
        self.assertEqual(self.window._edits[key], "# Report\n\n## Some body.\n")
        win.reset_btn.click()
        self.app.processEvents()
        self.assertEqual(win.editor.toPlainText(), "# Report\n\nSome body.\n")
        self.assertNotIn(key, self.window._edits)
        self.assertIn("Text", win.line_list.item(2).text())
        self.assertEqual(win.style_info.text(), "Line 1 · Title")
        self.assertTrue(
            all(button.isEnabled() for button in win.style_buttons.values())
        )

        # Clearing all editor text clears and disables the line list too.
        win.editor.setPlainText("")
        self.app.processEvents()
        self.assertEqual(win.line_list.count(), 0)
        self.assertFalse(win.line_list.isEnabled())
        self.assertFalse(any(b.isEnabled() for b in win.style_buttons.values()))
        self.assertEqual(win.style_info.text(), "No lines to style.")


class SearchExclusionUiTests(UiTestBase):
    def visible_names(self) -> list[str]:
        table = self.window.table
        return [
            table.item(row, 1).text()
            for row in range(table.rowCount())
            if not table.isRowHidden(row)
        ]

    def hidden_names(self) -> list[str]:
        table = self.window.table
        return [
            table.item(row, 1).text()
            for row in range(table.rowCount())
            if table.isRowHidden(row)
        ]

    def set_search(self, text: str) -> None:
        self.window.search_edit.setText(text)
        self.app.processEvents()

    def include_check(self, name: str):
        return self.window.table.item(self.row_index(name), 0)

    def set_included(self, name: str, included: bool) -> None:
        self.include_check(name).setCheckState(
            Qt.CheckState.Checked if included else Qt.CheckState.Unchecked
        )
        self.app.processEvents()

    def select_rows(self, names: list[str]) -> None:
        table = self.window.table
        table.clearSelection()
        selection = table.selectionModel()
        model = table.model()
        for name in names:
            selection.select(
                model.index(self.row_index(name), 0),
                QItemSelectionModel.SelectionFlag.Select
                | QItemSelectionModel.SelectionFlag.Rows,
            )
        self.app.processEvents()

    def test_search_filters_by_name_and_folder_case_insensitive_and_clears(self) -> None:
        a = self.write("alpha/report.txt", "a")
        b = self.write("beta/summary.md", "# b")
        c = self.write("gamma/notes.txt", "c")
        self.window._on_files_dropped([str(a), str(b), str(c)])

        search = self.window.search_edit
        self.assertEqual(search.placeholderText(), "Search by file name or folder…")
        self.assertTrue(search.isClearButtonEnabled())
        self.assertEqual(self.visible_names(), ["report.txt", "summary.md", "notes.txt"])
        self.assertEqual(self.hidden_names(), [])

        self.set_search("REPORT")
        self.assertEqual(self.visible_names(), ["report.txt"])
        self.assertEqual(self.hidden_names(), ["summary.md", "notes.txt"])
        self.set_search("BETA")
        self.assertEqual(self.visible_names(), ["summary.md"])
        self.set_search("gamma")
        self.assertEqual(self.visible_names(), ["notes.txt"])
        self.set_search("  report  ")
        self.assertEqual(self.visible_names(), ["report.txt"])
        self.set_search("does-not-exist")
        self.assertEqual(self.visible_names(), [])
        self.assertEqual(len(self.hidden_names()), 3)

        # Filtering is view-only: counts, plan and Convert stay untouched.
        self.assertIn("3 files", self.window.count_label.text())
        self.assertIn("2 ready", self.window.count_label.text())
        self.assertTrue(self.window.convert_btn.isEnabled())
        self.assertTrue(self.window.queue_duplicates_check.isEnabled())

        self.set_search("")
        self.assertEqual(self.visible_names(), ["report.txt", "summary.md", "notes.txt"])
        self.assertEqual(self.hidden_names(), [])

    def test_hidden_files_stay_queued_and_still_convert(self) -> None:
        a = self.write("keep/alpha.txt", "alpha")
        b = self.write("hide/beta.txt", "beta")
        self.window._on_files_dropped([str(a), str(b)])
        self.set_search("alpha")
        self.assertEqual(self.visible_names(), ["alpha.txt"])

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (2, 0))
        self.assertEqual(
            (self.root / "keep" / "alpha.md").read_text(encoding="utf-8"), "alpha\n"
        )
        self.assertEqual(
            (self.root / "hide" / "beta.md").read_text(encoding="utf-8"), "beta\n"
        )
        self.assertEqual(self.visible_names(), ["alpha.txt"])
        self.assertEqual(self.hidden_names(), ["beta.txt"])
        self.assertEqual(self.row_for("beta.txt")[2], "Done → beta.md")

        self.set_search("")
        self.assertEqual(self.visible_names(), ["alpha.txt", "beta.txt"])
        self.assertEqual(self.row_for("beta.txt")[2], "Done → beta.md")

    def test_search_clears_hidden_selection_and_reapplies_to_new_files(self) -> None:
        a = self.write("docs/alpha.txt", "a")
        b = self.write("docs/beta.txt", "b")
        self.window._on_files_dropped([str(a), str(b)])
        self.select_row(self.row_index("alpha.txt"))
        self.assertTrue(self.window.edit_btn.isEnabled())
        self.assertTrue(self.window.skip_selected_btn.isEnabled())
        self.open_selected_editor()
        self.assertEqual(self.editor_window().file_label.text(), "alpha.txt")

        self.set_search("beta")
        self.assertEqual(self.visible_names(), ["beta.txt"])
        self.assertEqual(self.window._selected_keys(), [])
        self.assertFalse(self.window.edit_btn.isEnabled())
        self.assertFalse(self.window.skip_selected_btn.isEnabled())
        self.assertFalse(self.window.remove_btn.isEnabled())
        self.assertTrue(self.editor().isReadOnly())
        self.assertEqual(self.editor_window().file_label.text(), "No file selected")
        self.window.editor_window.close_btn.click()
        self.app.processEvents()

        c = self.write("more/gamma.txt", "c")
        d = self.write("more/beta2.txt", "d")
        self.window._on_files_dropped([str(c), str(d)])
        self.assertEqual(self.visible_names(), ["beta.txt", "beta2.txt"])
        self.assertEqual(self.hidden_names(), ["alpha.txt", "gamma.txt"])

        self.set_search("")
        self.assertEqual(
            self.visible_names(),
            ["alpha.txt", "beta.txt", "gamma.txt", "beta2.txt"],
        )

    def test_unchecking_include_excludes_locks_editor_and_preserves_edits(self) -> None:
        a = self.write("alpha.txt", "alpha body")
        b = self.write("beta.txt", "beta body")
        self.window._on_files_dropped([str(a), str(b)])
        table = self.window.table
        self.assertEqual(table.columnCount(), 5)
        self.assertEqual(table.horizontalHeaderItem(0).text(), "Include")
        self.assertEqual(
            self.include_check("alpha.txt").checkState(), Qt.CheckState.Checked
        )

        self.open_editor("alpha.txt")
        self.editor().setPlainText("# Alpha edited\n")
        self.app.processEvents()
        key = self.window._selected_keys()[0]
        self.assertIn(key, self.window._edits)
        self.assertEqual(self.row_for("alpha.txt")[2], "Edited — save as MD")

        self.set_included("alpha.txt", False)
        self.assertEqual(
            self.include_check("alpha.txt").checkState(), Qt.CheckState.Unchecked
        )
        self.assertEqual(self.row_for("alpha.txt")[2], "Skipped — excluded by you")
        self.assertIn("1 excluded", self.window.count_label.text())
        self.assertNotIn("edited", self.window.count_label.text().lower())
        self.assertIn(
            "Excluded 1 file from conversion.", self.window.log_view.toPlainText()
        )
        self.assertIn(key, self.window._edits)
        self.assertIn(key, self.window._excluded)
        self.assertTrue(self.window.editor_window.isVisible())
        self.assertTrue(self.editor().isReadOnly())
        self.assertIn(
            "excluded", self.editor_window().info_label.text().lower()
        )
        self.assertFalse(self.window.edit_btn.isEnabled())

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        self.assertFalse((self.root / "alpha.md").exists())
        self.assertEqual(
            (self.root / "beta.md").read_text(encoding="utf-8"), "beta body\n"
        )
        self.assertEqual(self.row_for("alpha.txt")[2], "Skipped — excluded by you")
        self.assertEqual(self.row_for("beta.txt")[2], "Done → beta.md")
        self.assertIn(key, self.window._edits)

        # Remove the already-converted beta file so the next conversion only
        # checks that the re-included edit is saved for alpha.
        self.select_row(self.row_index("beta.txt"))
        self.window.remove_btn.click()
        self.app.processEvents()
        self.assertNotIn("beta.txt", [row[0] for row in self.rows()])
        self.assertIn(key, self.window._edits)

        self.set_included("alpha.txt", True)
        self.assertEqual(
            self.include_check("alpha.txt").checkState(), Qt.CheckState.Checked
        )
        self.assertEqual(self.row_for("alpha.txt")[2], "Edited — save as MD")
        self.assertIn(
            "Included 1 file in conversion.", self.window.log_view.toPlainText()
        )
        self.select_row(self.row_index("alpha.txt"))
        self.window.edit_btn.click()
        self.app.processEvents()
        self.assertTrue(self.window.editor_window.isVisible())
        self.assertFalse(self.editor().isReadOnly())
        self.assertEqual(self.editor().toPlainText(), "# Alpha edited\n")
        self.assertIn(key, self.window._edits)
        self.assertIn("1 edited", self.window.count_label.text())

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        self.assertEqual(
            (self.root / "alpha.md").read_text(encoding="utf-8"), "# Alpha edited\n"
        )
        self.assertEqual(self.row_for("alpha.txt")[2], "Done → alpha.md")

    def test_excluding_priority_winner_promotes_next_file(self) -> None:
        from docx import Document

        txt = self.write("Report.txt", "plain")
        md = self.write("Report.md", "# markdown")
        docx = self.write("Report.docx")
        Document().save(str(docx))
        self.window._on_files_dropped([str(txt), str(md), str(docx)])
        self.assertIn(
            "Skipped — duplicate name (kept Report.docx)",
            self.row_for("Report.txt")[2],
        )
        self.assertIn(
            "Skipped — duplicate name (kept Report.docx)",
            self.row_for("Report.md")[2],
        )

        self.set_included("Report.docx", False)
        self.assertEqual(self.row_for("Report.docx")[2], "Skipped — excluded by you")
        self.assertEqual(
            self.row_for("Report.txt")[2],
            "Skipped — duplicate name (kept Report.md)",
        )
        self.assertEqual(self.row_for("Report.md")[2], "Already Markdown — kept as is")
        self.assertIn("1 excluded", self.window.count_label.text())

        self.set_included("Report.md", False)
        self.assertEqual(self.row_for("Report.md")[2], "Skipped — excluded by you")
        self.assertEqual(self.row_for("Report.txt")[2], "Ready — convert to MD")
        self.assertIn("2 excluded", self.window.count_label.text())

        self.set_included("Report.docx", True)
        self.assertEqual(self.row_for("Report.docx")[2], "Ready — convert to MD")
        self.assertEqual(
            self.row_for("Report.txt")[2],
            "Skipped — duplicate name (kept Report.docx)",
        )
        self.assertEqual(self.row_for("Report.md")[2], "Skipped — excluded by you")

        self.set_included("Report.md", True)
        self.assertEqual(self.row_for("Report.docx")[2], "Ready — convert to MD")
        self.assertEqual(
            self.row_for("Report.md")[2],
            "Skipped — duplicate name (kept Report.docx)",
        )
        self.assertEqual(
            self.row_for("Report.txt")[2],
            "Skipped — duplicate name (kept Report.docx)",
        )

    def test_skip_and_include_selected_bulk_buttons(self) -> None:
        a = self.write("a.txt", "a")
        b = self.write("b.txt", "b")
        c = self.write("c.txt", "c")
        self.window._on_files_dropped([str(a), str(b), str(c)])
        self.assertFalse(self.window.skip_selected_btn.isEnabled())
        self.assertFalse(self.window.include_selected_btn.isEnabled())

        self.select_rows(["a.txt", "b.txt"])
        self.assertTrue(self.window.skip_selected_btn.isEnabled())
        self.assertFalse(self.window.include_selected_btn.isEnabled())
        self.window.skip_selected_btn.click()
        self.app.processEvents()
        self.assertEqual(
            self.window._excluded,
            {os.path.normcase(str(a)), os.path.normcase(str(b))},
        )
        self.assertEqual(self.row_for("a.txt")[2], "Skipped — excluded by you")
        self.assertEqual(self.row_for("b.txt")[2], "Skipped — excluded by you")
        self.assertEqual(self.row_for("c.txt")[2], "Ready — convert to MD")
        self.assertEqual(
            self.include_check("a.txt").checkState(), Qt.CheckState.Unchecked
        )
        self.assertEqual(
            self.include_check("c.txt").checkState(), Qt.CheckState.Checked
        )
        self.assertIn(
            "Excluded 2 files from conversion.", self.window.log_view.toPlainText()
        )
        self.assertFalse(self.window.skip_selected_btn.isEnabled())
        self.assertTrue(self.window.include_selected_btn.isEnabled())

        self.window.include_selected_btn.click()
        self.app.processEvents()
        self.assertEqual(self.window._excluded, set())
        self.assertEqual(self.row_for("a.txt")[2], "Ready — convert to MD")
        self.assertEqual(self.row_for("b.txt")[2], "Ready — convert to MD")
        self.assertEqual(
            self.include_check("a.txt").checkState(), Qt.CheckState.Checked
        )
        self.assertIn(
            "Included 2 files in conversion.", self.window.log_view.toPlainText()
        )
        self.assertTrue(self.window.skip_selected_btn.isEnabled())
        self.assertFalse(self.window.include_selected_btn.isEnabled())

        # A mixed selection enables both bulk actions.
        self.set_included("a.txt", False)
        self.select_rows(["a.txt", "b.txt"])
        self.assertTrue(self.window.skip_selected_btn.isEnabled())
        self.assertTrue(self.window.include_selected_btn.isEnabled())

    def test_include_controls_locked_while_converting(self) -> None:
        a = self.write("a.txt", "a")
        self.window._on_files_dropped([str(a)])
        self.select_row(0)
        self.window._worker = mock.Mock()
        self.window._refresh_view()
        self.app.processEvents()
        self.assertFalse(self.window.skip_selected_btn.isEnabled())
        self.assertFalse(self.window.include_selected_btn.isEnabled())

        self.include_check("a.txt").setCheckState(Qt.CheckState.Unchecked)
        self.app.processEvents()
        self.assertEqual(
            self.include_check("a.txt").checkState(), Qt.CheckState.Checked
        )
        self.assertEqual(self.window._excluded, set())
        self.window._skip_selected()
        self.assertEqual(self.window._excluded, set())

        self.window._worker = None
        self.set_included("a.txt", False)
        self.assertIn(os.path.normcase(str(a)), self.window._excluded)
        self.assertTrue(self.window.include_selected_btn.isEnabled())

        self.window._worker = mock.Mock()
        self.window._refresh_view()
        self.app.processEvents()
        self.include_check("a.txt").setCheckState(Qt.CheckState.Checked)
        self.app.processEvents()
        self.assertEqual(
            self.include_check("a.txt").checkState(), Qt.CheckState.Unchecked
        )
        self.assertIn(os.path.normcase(str(a)), self.window._excluded)
        self.assertFalse(self.window.include_selected_btn.isEnabled())
        self.assertFalse(self.window.skip_selected_btn.isEnabled())

        self.window._worker = None
        self.window._refresh_view()
        self.app.processEvents()
        self.assertFalse(self.window.skip_selected_btn.isEnabled())
        self.assertTrue(self.window.include_selected_btn.isEnabled())

    def test_exclusions_reset_on_remove_clear_and_new_window(self) -> None:
        a = self.write("a.txt", "a")
        b = self.write("b.txt", "b")
        self.window._on_files_dropped([str(a), str(b)])
        self.set_included("a.txt", False)
        self.assertIn(os.path.normcase(str(a)), self.window._excluded)

        # Not persisted: a fresh window starts with every file included.
        restored = MainWindow(settings=self._new_settings())
        try:
            restored._on_files_dropped([str(a), str(b)])
            self.assertEqual(restored._excluded, set())
            row = restored._row_by_path[os.path.normcase(str(a))]
            self.assertEqual(
                restored.table.item(row, 0).checkState(), Qt.CheckState.Checked
            )
            self.assertEqual(restored.table.item(row, 4).text(), "Ready — convert to MD")
        finally:
            restored._edits.clear()
            restored.editor_window.hide()
            restored.close()
        self.assertFalse(
            any("excl" in str(key).lower() for key in self.window._settings.allKeys())
        )

        # Removing an excluded file and adding it again starts included.
        self.select_row(self.row_index("a.txt"))
        self.window.remove_btn.click()
        self.app.processEvents()
        self.assertNotIn("a.txt", [row[0] for row in self.rows()])
        self.assertIn("b.txt", [row[0] for row in self.rows()])
        self.assertNotIn(os.path.normcase(str(a)), self.window._excluded)
        self.window._on_files_dropped([str(a)])
        self.assertEqual(self.row_for("a.txt")[2], "Ready — convert to MD")
        self.assertEqual(
            self.include_check("a.txt").checkState(), Qt.CheckState.Checked
        )

        # Clearing the list discards exclusions too.
        self.set_included("a.txt", False)
        self.assertIn(os.path.normcase(str(a)), self.window._excluded)
        self.window.clear_btn.click()
        self.app.processEvents()
        self.assertEqual(self.window._excluded, set())
        self.assertEqual(self.window.table.rowCount(), 0)
        self.window._on_files_dropped([str(a)])
        self.assertEqual(self.row_for("a.txt")[2], "Ready — convert to MD")
        self.assertEqual(
            self.include_check("a.txt").checkState(), Qt.CheckState.Checked
        )

    def test_hint_box_is_read_only_tall_scrollable_and_updated(self) -> None:
        self.window.resize(1040, 900)
        self.app.processEvents()
        hint = self.window.hint_box
        self.assertTrue(hint.isReadOnly())
        self.assertEqual(
            hint.verticalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.assertEqual(hint.minimumHeight(), 112)
        self.assertEqual(hint.maximumHeight(), 112)
        self.assertFalse(
            hint.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        )
        self.assertFalse(hint.acceptDrops())
        self.assertTrue(hint.tabChangesFocus())
        text = hint.toPlainText()
        self.assertIn("Select a file and click Edit Markdown", text)
        self.assertIn("Search", text)
        self.assertIn("Include", text)
        self.assertIn("Skip Selected", text)
        self.assertIn("Rename…", text)
        self.assertIn("F2", text)
        self.assertIn("never overwritten", text)
        # Force overflow so scrollability is tested regardless of screen font metrics.
        hint.setPlainText("\n".join(f"Instruction line {number}" for number in range(30)))
        self.app.processEvents()
        self.assertGreater(hint.verticalScrollBar().maximum(), 0)


class LayoutAndScrollUiTests(UiTestBase):
    def test_main_window_uses_whole_window_scroll_area_and_roomier_sections(self) -> None:
        window = self.window
        scroll = window.centralWidget()
        self.assertIsInstance(scroll, QScrollArea)
        self.assertEqual(scroll.objectName(), "mainScroll")
        self.assertTrue(scroll.widgetResizable())
        self.assertEqual(scroll.frameShape(), QFrame.Shape.NoFrame)
        self.assertEqual(
            scroll.verticalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.assertEqual(
            scroll.horizontalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        root = scroll.widget()
        self.assertIsNotNone(root)
        self.assertEqual(root.objectName(), "root")

        # The scroll area must not swallow drops meant for the window/drop zone.
        self.assertFalse(scroll.acceptDrops())
        self.assertFalse(scroll.viewport().acceptDrops())
        self.assertFalse(root.acceptDrops())
        self.assertTrue(window.acceptDrops())
        self.assertTrue(window.drop_zone.acceptDrops())

        self.assertEqual(MainWindow.DEFAULT_WIDTH, 1280)
        self.assertEqual(MainWindow.DEFAULT_HEIGHT, 900)
        self.assertEqual(MainWindow.MIN_WIDTH, 1040)
        self.assertEqual(MainWindow.MIN_HEIGHT, 720)
        self.assertGreaterEqual(window.drop_zone.minimumHeight(), 128)
        self.assertGreaterEqual(window.table.minimumHeight(), 190)
        self.assertGreaterEqual(window.table.verticalHeader().defaultSectionSize(), 42)
        self.assertEqual(window.hint_box.minimumHeight(), 112)
        self.assertEqual(window.hint_box.maximumHeight(), 112)
        self.assertEqual(window.log_view.minimumHeight(), 156)
        self.assertEqual(window.log_view.maximumHeight(), 156)
        self.assertEqual(
            window.table.verticalScrollBarPolicy(),
            Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.assertEqual(
            window.hint_box.verticalScrollBarPolicy(),
            Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.assertEqual(
            window.log_view.verticalScrollBarPolicy(),
            Qt.ScrollBarPolicy.ScrollBarAsNeeded,
        )
        self.assertIn("QScrollArea#mainScroll", STYLESHEET)
        self.assertIn("QWidget#mainScrollViewport", STYLESHEET)

    def test_main_scroll_and_content_areas_scroll_when_content_overflows(self) -> None:
        self.window.resize(1280, 900)
        self.app.processEvents()
        scroll = self.window.main_scroll
        self.assertGreater(scroll.verticalScrollBar().maximum(), 0)

        # Scrolling the outer area brings the Activity log fully into view.
        scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
        self.app.processEvents()
        self.assertEqual(
            scroll.verticalScrollBar().value(), scroll.verticalScrollBar().maximum()
        )
        self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)

        # The file list scrolls vertically when it has more rows than fit.
        files = [self.write(f"file_{number:02d}.txt", f"body {number}") for number in range(12)]
        self.window._on_files_dropped([str(path) for path in files])
        self.app.processEvents()
        self.assertEqual(self.window.table.rowCount(), 12)
        self.assertGreater(self.window.table.verticalScrollBar().maximum(), 0)

        # Hint box and Activity log scroll internally on overflow.
        self.window.hint_box.setPlainText("\n".join(f"Hint {n}" for n in range(40)))
        self.window._append_log("\n".join(f"Log line {n}" for n in range(40)))
        self.app.processEvents()
        self.assertGreater(self.window.hint_box.verticalScrollBar().maximum(), 0)
        self.assertGreater(self.window.log_view.verticalScrollBar().maximum(), 0)

    def test_center_on_screen_uses_large_default_and_clamps_to_small_screens(self) -> None:
        window = self.window
        desktop = mock.Mock()
        desktop.availableGeometry.return_value = QRect(0, 0, 1920, 1040)
        with mock.patch("converter.ui.QGuiApplication.primaryScreen", return_value=desktop):
            window._center_on_screen()
        self.assertEqual((window.width(), window.height()), (1280, 900))
        self.assertEqual(
            (window.minimumWidth(), window.minimumHeight()),
            (MainWindow.MIN_WIDTH, MainWindow.MIN_HEIGHT),
        )
        self.assertTrue(QRect(0, 0, 1920, 1040).contains(window.geometry()))

        offline = mock.Mock()
        offline.availableGeometry.return_value = QRect(0, 0, 800, 600)
        with mock.patch("converter.ui.QGuiApplication.primaryScreen", return_value=offline):
            window._center_on_screen()
        self.assertLessEqual(window.width(), 800 - MainWindow.SCREEN_MARGIN)
        self.assertLessEqual(window.height(), 600 - MainWindow.SCREEN_MARGIN)
        self.assertLessEqual(window.minimumWidth(), 800 - MainWindow.SCREEN_MARGIN)
        self.assertLessEqual(window.minimumHeight(), 600 - MainWindow.SCREEN_MARGIN)
        self.assertTrue(QRect(0, 0, 800, 600).contains(window.geometry()))

        tiny = mock.Mock()
        tiny.availableGeometry.return_value = QRect(0, 0, 500, 400)
        with mock.patch("converter.ui.QGuiApplication.primaryScreen", return_value=tiny):
            window._center_on_screen()
        self.assertEqual((window.minimumWidth(), window.minimumHeight()), (640, 480))


class RenameUiTests(UiTestBase):
    def _accepted_dialog(self, input_stem: str, output_stem: str) -> mock.MagicMock:
        dialog = mock.MagicMock()
        dialog.exec.return_value = QDialog.DialogCode.Accepted
        dialog.names.return_value = (input_stem, output_stem)
        return dialog

    def test_rename_dialog_validation_auto_follow_and_locked_extensions(self) -> None:
        source = self.write("notes.txt", "hello")
        dialog = RenameDialog(source, TargetFormat.MD)
        try:
            self.assertEqual(dialog.objectName(), "renameDialog")
            self.assertEqual(dialog.input_edit.text(), "notes")
            self.assertEqual(dialog.output_edit.text(), "notes")
            self.assertEqual(dialog.input_suffix.text(), ".txt")
            self.assertEqual(dialog.output_suffix.text(), ".md")
            dialog.show()
            self.app.processEvents()

            # Output follows input until the user edits the output field directly.
            dialog.input_edit.selectAll()
            QTest.keyClicks(dialog.input_edit, "fresh")
            self.assertEqual(dialog.input_edit.text(), "fresh")
            self.assertEqual(dialog.output_edit.text(), "fresh")
            dialog.output_edit.selectAll()
            QTest.keyClicks(dialog.output_edit, "custom")
            self.assertEqual(dialog.output_edit.text(), "custom")
            dialog.input_edit.selectAll()
            QTest.keyClicks(dialog.input_edit, "renamed")
            self.assertEqual(dialog.input_edit.text(), "renamed")
            self.assertEqual(dialog.output_edit.text(), "custom")

            dialog.input_edit.setText("bad:name")
            dialog.apply_btn.click()
            self.app.processEvents()
            self.assertIsNone(dialog.names())
            self.assertIn("cannot contain", dialog.error_label.text())
            self.assertTrue(dialog.isVisible())
            self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)

            dialog.input_edit.setText("renamed")
            dialog.output_edit.setText("CON")
            dialog.apply_btn.click()
            self.app.processEvents()
            self.assertIsNone(dialog.names())
            self.assertIn("reserved", dialog.error_label.text())

            dialog.output_edit.setText("final report")
            dialog.apply_btn.click()
            self.app.processEvents()
            self.assertEqual(dialog.names(), ("renamed", "final report"))
            self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        finally:
            dialog.close()

    def test_rename_dialog_custom_output_initial_and_cancel(self) -> None:
        source = self.write("Report.docx", "not read by dialog")
        dialog = RenameDialog(source, "txt", output_stem="Custom")
        try:
            self.assertEqual(dialog.input_edit.text(), "Report")
            self.assertEqual(dialog.output_edit.text(), "Custom")
            self.assertEqual(dialog.input_suffix.text(), ".docx")
            self.assertEqual(dialog.output_suffix.text(), ".txt")
            dialog.show()
            self.app.processEvents()
            dialog.input_edit.selectAll()
            QTest.keyClicks(dialog.input_edit, "New")
            self.assertEqual(dialog.input_edit.text(), "New")
            # An existing custom output name does not get overwritten by input edits.
            self.assertEqual(dialog.output_edit.text(), "Custom")
            dialog.cancel_btn.click()
            self.app.processEvents()
            self.assertIsNone(dialog.names())
            self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
        finally:
            dialog.close()

    def test_rename_controls_selection_f2_and_lock_while_running(self) -> None:
        first = self.write("one.txt", "one")
        second = self.write("two.txt", "two")
        self.window._on_files_dropped([str(first), str(second)])
        self.assertFalse(self.window.rename_btn.isEnabled())

        self.select_row(0)
        self.assertTrue(self.window.rename_btn.isEnabled())
        self.window.table.selectAll()
        self.app.processEvents()
        self.assertFalse(self.window.rename_btn.isEnabled())
        self.select_row(0)
        self.assertTrue(self.window.rename_btn.isEnabled())

        dialog = mock.MagicMock()
        dialog.exec.return_value = QDialog.DialogCode.Rejected
        with mock.patch("converter.ui.RenameDialog", return_value=dialog) as cls:
            QTest.keyClick(self.window.table, Qt.Key.Key_F2)
            self.app.processEvents()
            self.assertEqual(cls.call_count, 1)
            args = cls.call_args[0]
            self.assertEqual(args[0], first)
            self.assertIs(args[1], TargetFormat.MD)
            self.assertIsNone(args[2])

        self.window._worker = mock.Mock()
        self.window._refresh_view()
        self.app.processEvents()
        self.assertFalse(self.window.rename_btn.isEnabled())
        with mock.patch("converter.ui.RenameDialog") as cls:
            self.window._rename_selected()
            QTest.keyClick(self.window.table, Qt.Key.Key_F2)
            self.app.processEvents()
            self.assertFalse(cls.called)
        self.window._worker = None
        self.window._refresh_view()
        self.app.processEvents()
        self.assertTrue(self.window.rename_btn.isEnabled())

        first.unlink()
        self.window._refresh_view()
        self.select_row(self.row_index("one.txt"))
        self.assertFalse(self.window.rename_btn.isEnabled())

    def test_custom_output_name_before_convert_and_extension_follows_target(self) -> None:
        source = self.write("notes.txt", "hello")
        self.window._on_files_dropped([str(source)])
        self.select_row(0)
        key = os.path.normcase(str(source))

        dialog = self._accepted_dialog("notes", "Final Report")
        with mock.patch("converter.ui.RenameDialog", return_value=dialog), mock.patch(
            "converter.ui.QMessageBox.question"
        ) as ask:
            self.window.rename_btn.click()
            self.app.processEvents()
        self.assertFalse(ask.called)
        self.assertTrue(source.is_file())
        self.assertEqual(self.window._output_names[key], "Final Report")
        self.assertEqual(
            self.row_for("notes.txt")[2], "Ready — convert to MD · Final Report.md"
        )
        self.assertIn(
            "Will be saved as Final Report.md", self.window.table.item(0, 4).toolTip()
        )
        self.assertIn(
            "Output name for notes.txt set to Final Report.md.",
            self.window.log_view.toPlainText(),
        )

        # Switching target keeps the custom base name and changes the extension.
        self.window._set_target(TargetFormat.DOCX)
        self.assertEqual(
            self.row_for("notes.txt")[2], "Ready — convert to DOCX · Final Report.docx"
        )
        self.window._set_target(TargetFormat.MD)
        self.assertEqual(
            self.row_for("notes.txt")[2], "Ready — convert to MD · Final Report.md"
        )

        # Entering the default output base name resets the session override.
        reset_dialog = self._accepted_dialog("notes", "notes")
        with mock.patch("converter.ui.RenameDialog", return_value=reset_dialog):
            self.window.rename_btn.click()
            self.app.processEvents()
        self.assertNotIn(key, self.window._output_names)
        self.assertEqual(self.row_for("notes.txt")[2], "Ready — convert to MD")
        self.assertIn(
            "Output name for notes.txt reset to default.", self.window.log_view.toPlainText()
        )

        dialog = self._accepted_dialog("notes", "Final Report")
        with mock.patch("converter.ui.RenameDialog", return_value=dialog):
            self.window.rename_btn.click()
            self.app.processEvents()
        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        self.assertEqual(
            (self.root / "Final Report.md").read_text(encoding="utf-8"), "hello\n"
        )
        self.assertFalse((self.root / "notes.md").exists())
        self.assertEqual(self.row_for("notes.txt")[2], "Done → Final Report.md")
        self.assertIn("Converted notes.txt → Final Report.md", self.window.log_view.toPlainText())

    def test_custom_output_auto_numbers_and_edited_save_uses_it(self) -> None:
        source = self.write("note.txt", "plain")
        out = self.root / "out"
        out.mkdir()
        (out / "Final.md").write_text("KEEP", encoding="utf-8")
        self.window._on_files_dropped([str(source)])
        self.window._set_output_folder(out)
        self.select_row(0)

        dialog = self._accepted_dialog("note", "Final")
        with mock.patch("converter.ui.RenameDialog", return_value=dialog):
            self.window.rename_btn.click()
            self.app.processEvents()
        self.edit_selected("# Edited body\n")
        self.assertEqual(self.row_for("note.txt")[2], "Edited — save as Final (1).md")
        self.assertIn("Final (1).md", self.window.table.item(0, 4).toolTip())
        self.assertIn(str(out), self.window.table.item(0, 4).toolTip())

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        self.assertEqual((out / "Final.md").read_text(encoding="utf-8"), "KEEP")
        self.assertEqual(
            (out / "Final (1).md").read_text(encoding="utf-8"), "# Edited body\n"
        )
        self.assertIn(
            "auto-renamed because Final.md already exists in the output folder",
            self.window.log_view.toPlainText(),
        )
        self.assertEqual(self.row_for("note.txt")[2], "Done → Final (1).md")

    def test_rename_input_renames_disk_file_after_confirmation(self) -> None:
        old = self.write("old.txt", "hello rename")
        self.window._on_files_dropped([str(old)])
        self.select_row(0)
        dialog = self._accepted_dialog("new name", "new name")
        with mock.patch("converter.ui.RenameDialog", return_value=dialog), mock.patch(
            "converter.ui.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ) as ask, mock.patch("converter.ui.QMessageBox.warning") as warn:
            self.window.rename_btn.click()
            self.app.processEvents()
        self.assertTrue(ask.called)
        prompt = ask.call_args[0][2]
        self.assertIn("old.txt", prompt)
        self.assertIn("new name.txt", prompt)
        self.assertIn("actual file on disk", prompt)
        self.assertFalse(warn.called)

        new = self.root / "new name.txt"
        new_key = os.path.normcase(str(new))
        self.assertFalse(old.exists())
        self.assertTrue(new.is_file())
        self.assertEqual(new.read_text(encoding="utf-8"), "hello rename")
        self.assertEqual(self.window._paths, [str(new)])
        self.assertEqual(self.window._selected_keys(), [new_key])
        self.assertNotIn(os.path.normcase(str(old)), self.window._item_by_key)
        self.assertIn(new_key, self.window._item_by_key)
        self.assertEqual(self.row_for("new name.txt")[2], "Ready — convert to MD")
        self.assertNotIn(new_key, self.window._output_names)
        self.assertIn(
            "Renamed input old.txt → new name.txt.", self.window.log_view.toPlainText()
        )

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        self.assertTrue((self.root / "new name.md").is_file())
        self.assertEqual(self.row_for("new name.txt")[2], "Done → new name.md")

    def test_input_rename_cancel_and_failure_leave_state_untouched(self) -> None:
        old = self.write("old.txt", "old")
        taken = self.write("taken.txt", "KEEP")
        self.window._on_files_dropped([str(old)])
        self.select_row(0)
        old_key = os.path.normcase(str(old))

        def run_dialog(input_stem: str) -> None:
            dialog = self._accepted_dialog(input_stem, "Custom")
            with mock.patch("converter.ui.RenameDialog", return_value=dialog):
                self.window.rename_btn.click()
                self.app.processEvents()

        with mock.patch(
            "converter.ui.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Cancel,
        ) as ask:
            run_dialog("new")
            self.assertTrue(ask.called)
        self.assertTrue(old.is_file())
        self.assertFalse((self.root / "new.txt").exists())
        self.assertNotIn(old_key, self.window._output_names)
        self.assertEqual(self.window._paths, [str(old)])
        self.assertEqual(self.row_for("old.txt")[2], "Ready — convert to MD")

        with mock.patch(
            "converter.ui.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ), mock.patch("converter.ui.QMessageBox.warning") as warn:
            run_dialog("taken")
            self.assertTrue(warn.called)
            self.assertIn("already exists", warn.call_args[0][2])
        self.assertTrue(old.is_file())
        self.assertEqual(taken.read_text(encoding="utf-8"), "KEEP")
        self.assertEqual(self.window._paths, [str(old)])
        self.assertNotIn(old_key, self.window._output_names)
        self.assertEqual(self.row_for("old.txt")[2], "Ready — convert to MD")
        self.assertIn("Could not rename old.txt", self.window.log_view.toPlainText())

    def test_input_rename_remaps_editor_edits_previews_and_suggestions(self) -> None:
        old = self.write("draft.txt", "plain text")
        self.window._on_files_dropped([str(old)])
        self.open_editor("draft.txt")
        self.edit_selected("# Edited\n\nBody\n")
        old_key = os.path.normcase(str(old))
        self.assertIn(old_key, self.window._edits)
        self.assertIn(old_key, self.window._previews)
        self.window._suggestion_meta[old_key] = ("# Suggested\n", ["note"])

        dialog = self._accepted_dialog("final", "final")
        with mock.patch("converter.ui.RenameDialog", return_value=dialog), mock.patch(
            "converter.ui.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.window._rename_selected()
            self.app.processEvents()

        new = self.root / "final.txt"
        new_key = os.path.normcase(str(new))
        self.assertTrue(new.is_file())
        self.assertFalse(old.exists())
        self.assertNotIn(old_key, self.window._edits)
        self.assertNotIn(old_key, self.window._previews)
        self.assertNotIn(old_key, self.window._suggestion_meta)
        self.assertEqual(self.window._edits[new_key], "# Edited\n\nBody\n")
        self.assertIn(new_key, self.window._previews)
        self.assertEqual(self.window._suggestion_meta[new_key], ("# Suggested\n", ["note"]))
        self.assertEqual(self.window._editor_key, new_key)
        self.assertEqual(self.window._editor_loaded_key, new_key)
        self.assertTrue(self.window.editor_window.isVisible())
        self.assertEqual(self.window.editor_window.file_label.text(), "final.txt")
        self.assertEqual(self.window.editor_window.path_label.text(), str(new))
        self.assertEqual(self.editor().toPlainText(), "# Edited\n\nBody\n")
        self.assertEqual(self.row_for("final.txt")[2], "Edited — save as MD")

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        self.assertEqual(
            (self.root / "final.md").read_text(encoding="utf-8"), "# Edited\n\nBody\n"
        )

    def test_input_rename_remaps_exclusion_and_rebuilds_duplicate_plan(self) -> None:
        report_txt = self.write("Report.txt", "plain report")
        report_md = self.write("Report.md", "# Report\n")
        self.window._on_files_dropped([str(report_txt), str(report_md)])
        self.assertIn(
            "Skipped — duplicate name (kept Report.md)", self.row_for("Report.txt")[2]
        )
        self.select_row(self.row_index("Report.txt"))

        dialog = self._accepted_dialog("Unique", "Unique")
        with mock.patch("converter.ui.RenameDialog", return_value=dialog), mock.patch(
            "converter.ui.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.window.rename_btn.click()
            self.app.processEvents()
        self.assertEqual(self.row_for("Unique.txt")[2], "Ready — convert to MD")
        self.assertEqual(self.row_for("Report.md")[2], "Already Markdown — kept as is")
        self.assertTrue((self.root / "Unique.txt").is_file())
        self.assertFalse(report_txt.exists())
        self.assertIn("1 ready", self.window.count_label.text())
        self.assertNotIn("duplicate", self.window.count_label.text().lower())

        hold = self.write("Hold.txt", "hold")
        self.window._on_files_dropped([str(hold)])
        self.select_row(self.row_index("Hold.txt"))
        self.window.skip_selected_btn.click()
        self.app.processEvents()
        hold_key = os.path.normcase(str(hold))
        self.assertIn(hold_key, self.window._excluded)
        self.assertTrue(self.window.rename_btn.isEnabled())

        dialog = self._accepted_dialog("Later", "Custom Output")
        with mock.patch("converter.ui.RenameDialog", return_value=dialog), mock.patch(
            "converter.ui.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.window.rename_btn.click()
            self.app.processEvents()
        later = self.root / "Later.txt"
        later_key = os.path.normcase(str(later))
        self.assertTrue(later.is_file())
        self.assertFalse(hold.exists())
        self.assertNotIn(hold_key, self.window._excluded)
        self.assertIn(later_key, self.window._excluded)
        self.assertEqual(self.window._output_names[later_key], "Custom Output")
        self.assertEqual(self.row_for("Later.txt")[2], "Skipped — excluded by you")
        self.assertNotIn(hold_key, self.window._output_names)

        self.window.include_selected_btn.click()
        self.app.processEvents()
        self.assertEqual(
            self.row_for("Later.txt")[2], "Ready — convert to MD · Custom Output.md"
        )

    def test_case_only_input_rename_updates_spelling_and_selection(self) -> None:
        old = self.write("MiXeD.txt", "case")
        self.window._on_files_dropped([str(old)])
        self.select_row(0)
        key = os.path.normcase(str(old))
        dialog = self._accepted_dialog("mixed", "mixed")
        with mock.patch("converter.ui.RenameDialog", return_value=dialog), mock.patch(
            "converter.ui.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.window.rename_btn.click()
            self.app.processEvents()
        new = self.root / "mixed.txt"
        self.assertEqual(
            sorted(p.name for p in self.root.iterdir() if p.suffix == ".txt"),
            ["mixed.txt"],
        )
        self.assertEqual(self.window._paths, [str(new)])
        self.assertEqual(self.window._selected_keys(), [key])
        self.assertEqual(self.row_for("mixed.txt")[2], "Ready — convert to MD")
        self.assertEqual(self.row_for("mixed.txt")[1], str(self.root))
        self.assertNotIn(key, self.window._output_names)

    def test_custom_output_names_are_session_only_and_clear_on_remove_clear_restart(self) -> None:
        source = self.write("session.txt", "x")
        key = os.path.normcase(str(source))

        def set_custom() -> None:
            dialog = self._accepted_dialog("session", "Custom")
            with mock.patch("converter.ui.RenameDialog", return_value=dialog):
                self.window.rename_btn.click()
                self.app.processEvents()

        self.window._on_files_dropped([str(source)])
        self.select_row(0)
        set_custom()
        self.assertEqual(self.window._output_names.get(key), "Custom")
        self.assertEqual(self.row_for("session.txt")[2], "Ready — convert to MD · Custom.md")

        self.window.remove_btn.click()
        self.app.processEvents()
        self.assertEqual(self.window.table.rowCount(), 0)
        self.assertEqual(self.window._output_names, {})
        self.window._on_files_dropped([str(source)])
        self.assertEqual(self.window._output_names, {})
        self.assertEqual(self.row_for("session.txt")[2], "Ready — convert to MD")

        self.select_row(0)
        set_custom()
        self.assertEqual(self.window._output_names[key], "Custom")
        self.window.clear_btn.click()
        self.app.processEvents()
        self.assertEqual(self.window._output_names, {})

        self.window._on_files_dropped([str(source)])
        self.select_row(0)
        set_custom()
        self.assertEqual(self.window._output_names[key], "Custom")
        restored = MainWindow(settings=self._new_settings())
        try:
            restored._on_files_dropped([str(source)])
            self.assertEqual(restored._output_names, {})
            self.assertEqual(restored.table.item(0, 4).text(), "Ready — convert to MD")
        finally:
            restored._edits.clear()
            restored.close()
        self.app.processEvents()


class ThemeUiTests(UiTestBase):
    def test_light_and_dark_stylesheets_and_palettes_are_complete(self) -> None:
        light = theme.stylesheet_for("light")
        dark = theme.stylesheet_for("dark")
        self.assertEqual(theme.LIGHT_STYLESHEET, theme.STYLESHEET)
        self.assertEqual(theme.DARK_STYLESHEET, dark)
        self.assertNotEqual(light, dark)
        self.assertNotIn("$", light)
        self.assertNotIn("$", dark)
        for sheet in (light, dark):
            self.assertIn("QPushButton#themeButton", sheet)
            self.assertIn("QScrollArea#mainScroll", sheet)
            self.assertIn("QPlainTextEdit#markdownEditor", sheet)
            self.assertIn("QTableWidget#fileTable", sheet)
            self.assertIn("QDialog#renameDialog", sheet)
            self.assertIn("QLineEdit#renameInput", sheet)
            self.assertIn("QToolTip", sheet)
        self.assertIn("#F4F6FB", light)
        self.assertIn("#FFFFFF", light)
        self.assertIn("#0F172A", dark)
        self.assertIn("#151F33", dark)
        self.assertEqual(set(theme.LIGHT), set(theme.DARK))
        for mode, window_color, text_color in (
            ("light", "#f4f6fb", "#1b2333"),
            ("dark", "#0f172a", "#e2e8f0"),
        ):
            palette = theme.palette_for(mode)
            self.assertEqual(palette.window().color(), QColor(window_color))
            self.assertEqual(palette.windowText().color(), QColor(text_color))
        self.assertEqual(theme.normalize_mode("dark"), "dark")
        self.assertEqual(theme.normalize_mode("DARK"), "dark")
        self.assertEqual(theme.normalize_mode("light"), "light")
        self.assertEqual(theme.normalize_mode("purple"), "light")
        self.assertEqual(theme.normalize_mode(""), "light")

    def test_theme_button_toggles_and_updates_main_window_colors(self) -> None:
        window = self.window
        self.assertEqual(window._theme, "light")
        self.assertEqual(window.theme_btn.objectName(), "themeButton")
        self.assertEqual(window.theme_btn.text(), "Dark mode")
        self.assertIn("dark mode", window.theme_btn.toolTip().lower())
        self.assertEqual(theme.ACTIVE_MODE, "light")
        self.assertEqual(self.app.styleSheet(), theme.stylesheet_for("light"))

        path = self.write("plain.txt", "hello")
        window._on_files_dropped([str(path)])
        row = self.row_index("plain.txt")
        self.assertEqual(
            window.table.item(row, 1).foreground().color(), QColor(theme.LIGHT["text"])
        )
        self.assertEqual(
            window.table.item(row, 4).foreground().color(), QColor(theme.LIGHT["ready"])
        )

        window.theme_btn.click()
        self.app.processEvents()
        self.assertEqual(window._theme, "dark")
        self.assertEqual(theme.ACTIVE_MODE, "dark")
        self.assertEqual(window.theme_btn.text(), "Light mode")
        self.assertIn("white mode", window.theme_btn.toolTip().lower())
        self.assertEqual(self.app.styleSheet(), theme.stylesheet_for("dark"))
        self.assertEqual(self.app.palette().window().color(), QColor("#0F172A"))
        self.assertEqual(window._settings.value("theme"), "dark")
        self.assertEqual(
            window.table.item(row, 1).foreground().color(), QColor(theme.DARK["text"])
        )
        self.assertEqual(
            window.table.item(row, 4).foreground().color(), QColor(theme.DARK["ready"])
        )

        window.theme_btn.click()
        self.app.processEvents()
        self.assertEqual(window._theme, "light")
        self.assertEqual(theme.ACTIVE_MODE, "light")
        self.assertEqual(window.theme_btn.text(), "Dark mode")
        self.assertEqual(self.app.styleSheet(), theme.stylesheet_for("light"))
        self.assertEqual(window._settings.value("theme"), "light")
        self.assertEqual(
            window.table.item(row, 4).foreground().color(), QColor(theme.LIGHT["ready"])
        )

    def test_dark_theme_is_restored_and_button_state_matches(self) -> None:
        self.window._settings.setValue("theme", "dark")
        self.window._settings.sync()
        restored = MainWindow(settings=self._new_settings())
        try:
            restored.show()
            self.app.processEvents()
            self.assertEqual(restored._theme, "dark")
            self.assertEqual(theme.ACTIVE_MODE, "dark")
            self.assertEqual(restored.theme_btn.text(), "Light mode")
            self.assertEqual(self.app.styleSheet(), theme.stylesheet_for("dark"))
            self.assertEqual(self.app.palette().window().color(), QColor("#0F172A"))
        finally:
            restored.close()
            self.window._set_theme("light", persist=False)
            self.app.processEvents()
        self.assertEqual(theme.ACTIVE_MODE, "light")

    def test_theme_switch_remaps_in_progress_status_colors(self) -> None:
        path = self.write("work.txt", "work")
        key = os.path.normcase(str(path))
        self.window._overrides[key] = {
            "text": "Converting…",
            "color": theme.LIGHT["warning"],
            "tooltip": "Conversion in progress…",
        }
        self.window._set_theme("dark", persist=False)
        self.assertEqual(self.window._overrides[key]["color"], theme.DARK["warning"])
        self.window._set_theme("light", persist=False)
        self.assertEqual(self.window._overrides[key]["color"], theme.LIGHT["warning"])


if __name__ == "__main__":
    unittest.main()
