"""Offscreen UI tests for the PySide6 File Converter window."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QMimeData, QPointF, QTimer, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QApplication

from converter.core import TargetFormat
from converter.ui import DropZone, MainWindow


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


class UiTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = _app()

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.window = MainWindow()
        self.window.show()
        self.app.processEvents()

    def tearDown(self) -> None:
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


if __name__ == "__main__":
    unittest.main()
