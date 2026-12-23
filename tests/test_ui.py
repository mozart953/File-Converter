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
    QSettings,
    QTimer,
    Qt,
    QUrl,
)
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QApplication, QMessageBox

from converter.core import TargetFormat
from converter.ui import DropZone, MainWindow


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
                    table.item(row, 0).text(),
                    table.item(row, 1).text(),
                    table.item(row, 2).text(),
                    table.item(row, 3).text(),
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

    def edit_selected(self, text: str) -> None:
        self.window.editor.setPlainText(text)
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
        self.assertEqual(self.window.table.item(1, 1).text(), "DOCX")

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

    def test_shortcuts_are_wired_to_conversion(self) -> None:
        source = self.write("short.txt", "keyboard")
        self.window._on_files_dropped([str(source)])
        self.assertTrue(self.window.convert_btn.isEnabled())

        shortcuts = {s.key().toString(): s for s in self.window._shortcuts}
        self.assertEqual(set(shortcuts), {"Ctrl+O", "Ctrl+Return", "Ctrl+Enter"})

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
        self.assertIn("in the output folder", self.window.table.item(0, 3).toolTip())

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


class EditorUiTests(UiTestBase):
    def test_preview_appears_on_selection_for_txt_md_docx(self) -> None:
        from docx import Document

        txt = self.write("hello.txt", "Hello\nworld")
        md = self.write("note.md", "# Note\n\nBody")
        docx_path = self.root / "guide.docx"
        doc = Document()
        doc.add_heading("Guide", level=1)
        doc.add_paragraph("From Word.")
        doc.save(str(docx_path))

        self.window._on_files_dropped([str(txt), str(md), str(docx_path)])
        # Nothing selected yet: editor is read-only with a hint.
        self.assertTrue(self.window.editor.isReadOnly())
        self.assertIn("Select a file", self.window.editor_info_label.text())

        self.select_row(self.row_index("hello.txt"))
        self.assertFalse(self.window.editor.isReadOnly())
        self.assertEqual(self.window.editor.toPlainText(), "Hello\nworld\n")
        self.assertEqual(self.window.editor_file_label.text(), "hello.txt")
        self.assertIn("Editable Markdown", self.window.editor_info_label.text())
        self.assertIn("Markdown", self.window.editor_info_label.text())
        self.assertFalse(self.window.reset_edit_btn.isEnabled())

        self.select_row(self.row_index("note.md"))
        self.assertEqual(self.window.editor.toPlainText(), "# Note\n\nBody")
        self.assertEqual(self.window.editor_file_label.text(), "note.md")
        self.assertFalse(self.window.editor.isReadOnly())

        self.select_row(self.row_index("guide.docx"))
        text = self.window.editor.toPlainText()
        self.assertIn("# Guide", text)
        self.assertIn("From Word.", text)
        self.assertEqual(self.window.editor_file_label.text(), "guide.docx")
        self.assertFalse(self.window.editor.isReadOnly())

    def test_editor_disabled_for_duplicate_and_multi_selection(self) -> None:
        txt = self.write("Report.txt", "plain")
        md = self.write("Report.md", "# Report")
        self.window._on_files_dropped([str(txt), str(md)])

        self.select_row(self.row_index("Report.txt"))  # duplicate; Report.md wins
        self.assertTrue(self.window.editor.isReadOnly())
        self.assertEqual(self.window.editor.toPlainText(), "")
        info = self.window.editor_info_label.text()
        self.assertIn("duplicate", info.lower())
        self.assertIn("Report.md", info)
        self.assertFalse(self.window.reset_edit_btn.isEnabled())

        # Add the other row to the selection -> multi-selection disables editing.
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        self.window.table.selectionModel().select(
            self.window.table.model().index(self.row_index("Report.md"), 0), flags
        )
        self.app.processEvents()
        self.assertEqual(len(self.window._selected_keys()), 2)
        self.assertTrue(self.window.editor.isReadOnly())
        self.assertIn("single file", self.window.editor_info_label.text().lower())

    def test_editor_preview_error_for_corrupt_docx(self) -> None:
        bad = self.write("broken.docx", "not a zip file")
        self.window._on_files_dropped([str(bad)])
        self.select_row(0)

        self.assertTrue(self.window.editor.isReadOnly())
        self.assertEqual(self.window.editor.toPlainText(), "")
        self.assertIn("Cannot preview:", self.window.editor_info_label.text())
        self.assertEqual(self.window.editor_file_label.text(), "broken.docx")
        self.assertFalse(self.window.reset_edit_btn.isEnabled())

        # Conversion is still attempted and reported as a failed row.
        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (0, 1))
        self.assertTrue(self.row_for("broken.docx")[2].startswith("Failed —"))

    def test_preview_regenerates_when_source_changes_on_disk(self) -> None:
        source = self.write("live.md", "# v1\n")
        self.window._on_files_dropped([str(source)])
        self.select_row(0)
        self.assertEqual(self.window.editor.toPlainText(), "# v1\n")

        source.write_text("# version 2\n", encoding="utf-8")
        self.window._sync_editor()
        self.app.processEvents()
        self.assertEqual(self.window.editor.toPlainText(), "# version 2\n")

    def test_editing_up_to_date_md_saves_renamed_copy(self) -> None:
        source = self.write("note.md", "# Note\n\nOriginal.\n")
        self.window._on_files_dropped([str(source)])
        self.assertEqual(self.row_for("note.md")[2], "Already Markdown — kept as is")
        self.assertFalse(self.window.convert_btn.isEnabled())

        self.select_row(0)
        self.assertEqual(self.window.editor.toPlainText(), "# Note\n\nOriginal.\n")
        self.edit_selected("# Note\n\nEdited before saving.\n")

        self.assertEqual(self.row_for("note.md")[2], "Edited — save as MD")
        self.assertTrue(self.window.convert_btn.isEnabled())
        self.assertTrue(self.window.reset_edit_btn.isEnabled())
        self.assertIn("1 edited", self.window.count_label.text())
        self.assertIn(
            "Ready to convert 1 file to Markdown (1 edited).", self.window.status_label.text()
        )
        self.assertIn(
            "Edited — Convert will save your changes as Markdown.",
            self.window.editor_info_label.text(),
        )

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        self.assertEqual(source.read_text(encoding="utf-8"), "# Note\n\nOriginal.\n")
        created = self.root / "note (1).md"
        self.assertTrue(created.is_file())
        self.assertEqual(created.read_text(encoding="utf-8"), "# Note\n\nEdited before saving.\n")
        self.assertEqual(self.row_for("note.md")[2], "Done → note (1).md")
        self.assertFalse(self.window.convert_btn.isEnabled())
        self.assertFalse(self.window.reset_edit_btn.isEnabled())
        log = self.window.log_view.toPlainText()
        self.assertIn("saved your edits", log)
        self.assertIn("auto-renamed because note.md already exists", log)
        self.assertIn(
            "Editable Markdown", self.window.editor_info_label.text()
        )

    def test_edit_applies_when_converting_to_docx(self) -> None:
        from docx import Document

        source = self.write("draft.txt", "plain original")
        self.window._on_files_dropped([str(source)])
        docx_button = next(b for b in self.window.target_buttons if "DOCX" in b.text())
        docx_button.click()
        self.app.processEvents()

        self.select_row(0)
        self.assertFalse(self.window.editor.isReadOnly())
        self.assertEqual(self.window.editor.toPlainText(), "plain original\n")
        self.edit_selected("# Draft title\n\nIntro with **bold** text.\n\n- first\n- second\n")
        self.assertEqual(self.row_for("draft.txt")[2], "Edited — save as DOCX")
        self.assertIn("Word document", self.window.editor_info_label.text())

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
        self.assertFalse(self.window.reset_edit_btn.isEnabled())

    def test_edit_applies_when_converting_to_txt(self) -> None:
        source = self.write("notes.md", "# Original\n\nOriginal body.\n")
        self.window._on_files_dropped([str(source)])
        self.window._set_target(TargetFormat.TXT)
        self.select_row(0)
        self.assertEqual(self.window.editor.toPlainText(), "# Original\n\nOriginal body.\n")

        self.edit_selected("# Changed\n\nSome **bold** words and [link](https://example.com).\n")
        self.assertEqual(self.row_for("notes.md")[2], "Edited — save as TXT")
        self.assertIn("Plain text", self.window.editor_info_label.text())

        ok, failed = self.convert_and_wait()
        self.assertEqual((ok, failed), (1, 0))
        out = self.root / "notes.txt"
        self.assertTrue(out.is_file())
        text = out.read_text(encoding="utf-8")
        self.assertIn("Changed", text)
        self.assertIn("Some bold words and link (https://example.com).", text)
        self.assertNotIn("Original", text)
        self.assertNotIn("**", text)

    def test_reset_edits_and_typing_original_clears_dirty_state(self) -> None:
        source = self.write("plain.txt", "hello")
        self.window._on_files_dropped([str(source)])
        self.select_row(0)
        self.edit_selected("# Changed")
        self.assertTrue(self.window.reset_edit_btn.isEnabled())
        self.assertEqual(self.row_for("plain.txt")[2], "Edited — save as MD")
        self.assertIn("1 edited", self.window.count_label.text())

        self.window.reset_edit_btn.click()
        self.app.processEvents()
        self.assertEqual(self.window.editor.toPlainText(), "hello\n")
        self.assertEqual(self.row_for("plain.txt")[2], "Ready — convert to MD")
        self.assertFalse(self.window.reset_edit_btn.isEnabled())
        self.assertNotIn("edited", self.window.count_label.text().lower())

        key = self.window._selected_keys()[0]
        self.edit_selected("# Changed again")
        self.assertIn(key, self.window._edits)
        self.edit_selected("hello\n")  # typing back the original text is not an edit
        self.assertNotIn(key, self.window._edits)
        self.assertFalse(self.window.reset_edit_btn.isEnabled())
        self.assertEqual(self.row_for("plain.txt")[2], "Ready — convert to MD")

    def test_edits_persist_across_target_switch(self) -> None:
        source = self.write("swap.txt", "plain")
        self.window._on_files_dropped([str(source)])
        self.select_row(0)
        self.edit_selected("# Swapped\n\nBody.\n")
        key = self.window._selected_keys()[0]

        self.window._set_target(TargetFormat.TXT)
        self.assertIn(key, self.window._edits)
        self.assertEqual(self.row_for("swap.txt")[2], "Edited — save as TXT")
        self.assertTrue(self.window.convert_btn.isEnabled())
        self.assertIn("Plain text", self.window.editor_info_label.text())
        self.assertEqual(self.window.editor.toPlainText(), "# Swapped\n\nBody.\n")

        self.window._set_target(TargetFormat.MD)
        self.assertIn(key, self.window._edits)
        self.assertEqual(self.row_for("swap.txt")[2], "Edited — save as MD")

    def test_remove_and_clear_confirm_before_discarding_edits(self) -> None:
        first = self.write("first.txt", "one")
        second = self.write("second.txt", "two")
        self.window._on_files_dropped([str(first), str(second)])

        self.select_row(self.row_index("first.txt"))
        self.edit_selected("# Edited one\n")
        key = self.window._selected_keys()[0]
        self.assertIn(key, self.window._edits)

        with mock.patch.object(self.window, "_confirm_discard", return_value=False) as confirm:
            self.window.remove_btn.click()
            self.app.processEvents()
            confirm.assert_called_once_with("remove the selected files", 1)
        self.assertIn("first.txt", [row[0] for row in self.rows()])
        self.assertIn(key, self.window._edits)

        with mock.patch.object(self.window, "_confirm_discard", return_value=True):
            self.window.remove_btn.click()
            self.app.processEvents()
        self.assertNotIn("first.txt", [row[0] for row in self.rows()])
        self.assertNotIn(key, self.window._edits)
        self.assertNotIn(key, self.window._previews)
        self.assertTrue(self.window.editor.isReadOnly())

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

        with mock.patch.object(self.window, "_confirm_discard", return_value=True):
            self.window.clear_btn.click()
            self.app.processEvents()
        self.assertEqual(self.window._paths, [])
        self.assertEqual(self.window._edits, {})
        self.assertEqual(self.window._previews, {})
        self.assertTrue(self.window.editor.isReadOnly())
        self.assertFalse(self.window.reset_edit_btn.isEnabled())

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
        self.assertIn(self.window._selected_keys()[0], self.window._edits)

        with mock.patch.object(self.window, "_confirm_discard", return_value=True):
            self.window.close()
            self.app.processEvents()
        self.assertFalse(self.window.isVisible())


if __name__ == "__main__":
    unittest.main()
