"""Tests for the conversion core (no Qt required)."""

from __future__ import annotations

import base64
import os
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote

from docx import Document
from docx.oxml.ns import qn

from converter.core import (
    ConversionError,
    ItemStatus,
    TargetFormat,
    build_plan,
    conversion_order,
    convert_file,
    format_for_path,
    markdown_preview,
    rename_source_file,
    unique_output_path,
    validate_base_name,
)
from converter.text_conversion import md_to_text, read_text_file

# 1x1 transparent PNG
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
    "YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


class TempDirTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, name: str, content: str = "", encoding: str = "utf-8") -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode(encoding))
        return path


class PlanTests(TempDirTestCase):
    def test_format_detection(self) -> None:
        self.assertEqual(format_for_path("a.TXT"), "txt")
        self.assertEqual(format_for_path("a.md"), "md")
        self.assertEqual(format_for_path("a.markdown"), "md")
        self.assertEqual(format_for_path("a.DOCX"), "docx")
        self.assertIsNone(format_for_path("a.pdf"))
        self.assertIsNone(format_for_path("a.doc"))

    def test_duplicate_name_priority_docx_md_txt(self) -> None:
        txt = self.write("notes.txt", "plain")
        md = self.write("notes.md", "# markdown")
        docx = self.write("notes.docx")
        Document().save(str(docx))

        for order in ([txt, md, docx], [docx, txt, md], [md, txt, docx]):
            plan = build_plan(order, TargetFormat.MD)
            by_name = {Path(item.path).name: item for item in plan.items}
            self.assertEqual(by_name["notes.docx"].status, ItemStatus.READY)
            self.assertEqual(by_name["notes.md"].status, ItemStatus.DUPLICATE)
            self.assertEqual(by_name["notes.txt"].status, ItemStatus.DUPLICATE)
            self.assertEqual(Path(by_name["notes.md"].kept_path).name, "notes.docx")
            self.assertEqual(Path(by_name["notes.txt"].kept_path).name, "notes.docx")
            self.assertEqual([Path(p.path).name for p in plan.ready], ["notes.docx"])

    def test_duplicate_name_priority_md_beats_txt(self) -> None:
        txt = self.write("Notes.TXT", "plain")
        md = self.write("notes.md", "md")
        plan = build_plan([txt, md], TargetFormat.TXT)
        statuses = {item.path.name: item.status for item in plan.items}
        self.assertEqual(statuses["notes.md"], ItemStatus.READY)
        self.assertEqual(statuses["Notes.TXT"], ItemStatus.DUPLICATE)

    def test_tie_keeps_first_file(self) -> None:
        first = self.write("a/report.docx")
        second = self.write("b/report.docx")
        Document().save(str(first))
        Document().save(str(second))
        plan = build_plan([second, first], TargetFormat.MD)
        self.assertEqual(plan.items[0].status, ItemStatus.READY)
        self.assertEqual(plan.items[1].status, ItemStatus.DUPLICATE)
        self.assertEqual(plan.items[1].kept_path, second)

    def test_survivor_already_in_target_is_up_to_date(self) -> None:
        txt = self.write("notes.txt", "plain")
        md = self.write("notes.md", "# hi")
        plan = build_plan([txt, md], TargetFormat.MD)
        by_name = {item.path.name: item for item in plan.items}
        self.assertEqual(by_name["notes.md"].status, ItemStatus.UP_TO_DATE)
        self.assertEqual(by_name["notes.txt"].status, ItemStatus.DUPLICATE)
        self.assertEqual(plan.ready, [])

    def test_unsupported_and_missing(self) -> None:
        pdf = self.write("file.pdf", "x")
        missing = self.root / "nope.txt"
        plan = build_plan([pdf, missing], TargetFormat.MD)
        self.assertEqual(plan.items[0].status, ItemStatus.UNSUPPORTED)
        self.assertEqual(plan.items[1].status, ItemStatus.MISSING)
        self.assertEqual(plan.ready, [])

    def test_exact_duplicate_paths_are_ignored(self) -> None:
        txt = self.write("a.txt", "hello")
        plan = build_plan([txt, txt], TargetFormat.MD)
        self.assertEqual(len(plan.items), 1)
        self.assertEqual(plan.items[0].status, ItemStatus.READY)

    def test_queue_duplicates_keeps_all_files_and_marks_same_format_up_to_date(self) -> None:
        txt = self.write("notes.txt", "plain")
        md = self.write("notes.md", "# markdown")
        docx = self.write("notes.docx")
        Document().save(str(docx))

        plan = build_plan([txt, md, docx], TargetFormat.MD, queue_duplicates=True)
        self.assertEqual(
            [Path(item.path).name for item in plan.items],
            ["notes.txt", "notes.md", "notes.docx"],
        )
        by_name = {Path(item.path).name: item for item in plan.items}
        self.assertEqual(by_name["notes.txt"].status, ItemStatus.READY)
        self.assertEqual(by_name["notes.md"].status, ItemStatus.UP_TO_DATE)
        self.assertIn("Already Markdown", by_name["notes.md"].detail)
        self.assertEqual(by_name["notes.docx"].status, ItemStatus.READY)
        self.assertEqual(plan.count(ItemStatus.DUPLICATE), 0)
        self.assertEqual(len(plan.ready), 2)

    def test_queue_duplicates_same_format_copies_stay_up_to_date(self) -> None:
        first = self.write("a/report.md", "# one")
        second = self.write("b/report.md", "# two")
        plan = build_plan([first, second], TargetFormat.MD, queue_duplicates=True)
        self.assertEqual(len(plan.items), 2)
        self.assertEqual(
            [item.status for item in plan.items],
            [ItemStatus.UP_TO_DATE, ItemStatus.UP_TO_DATE],
        )
        self.assertEqual(plan.ready, [])

    def test_queue_duplicates_still_ignores_exact_paths_unsupported_and_missing(self) -> None:
        txt = self.write("a.txt", "hello")
        pdf = self.write("file.pdf", "x")
        missing = self.root / "gone.txt"
        plan = build_plan(
            [txt, txt, pdf, missing], TargetFormat.MD, queue_duplicates=True
        )
        self.assertEqual(
            [item.status for item in plan.items],
            [ItemStatus.READY, ItemStatus.UNSUPPORTED, ItemStatus.MISSING],
        )

    def test_conversion_order_groups_names_and_puts_priority_winner_first(self) -> None:
        txt = self.write("Report.txt", "plain")
        notes = self.write("notes.txt", "notes")
        md = self.write("Report.md", "# report")
        docx = self.write("Report.docx")
        Document().save(str(docx))
        other = self.write("other.txt", "other")

        plan = build_plan(
            [txt, notes, md, docx, other], TargetFormat.MD, queue_duplicates=True
        )
        ordered = conversion_order(plan.ready)
        self.assertEqual(
            [Path(item.path).name for item in ordered],
            ["Report.docx", "Report.txt", "notes.txt", "other.txt"],
        )

        # Same-format ties keep the earlier-added file first.
        first = self.write("a/report.docx")
        second = self.write("b/report.docx")
        Document().save(str(first))
        Document().save(str(second))
        tie_plan = build_plan([second, first], TargetFormat.MD, queue_duplicates=True)
        self.assertEqual(
            [item.path for item in conversion_order(tie_plan.ready)],
            [second, first],
        )

    def test_excluded_winner_is_skipped_and_next_priority_becomes_ready(self) -> None:
        txt = self.write("notes.txt", "plain")
        md = self.write("notes.md", "# markdown")
        docx = self.write("notes.docx")
        Document().save(str(docx))

        plan = build_plan([txt, md, docx], TargetFormat.TXT, excluded_keys=[docx])
        by_name = {item.path.name: item for item in plan.items}
        self.assertEqual(by_name["notes.docx"].status, ItemStatus.EXCLUDED)
        self.assertEqual(by_name["notes.docx"].detail, "Excluded by user")
        self.assertEqual(by_name["notes.md"].status, ItemStatus.READY)
        self.assertEqual(by_name["notes.txt"].status, ItemStatus.DUPLICATE)
        self.assertEqual(Path(by_name["notes.txt"].kept_path).name, "notes.md")
        self.assertEqual([item.path.name for item in plan.ready], ["notes.md"])

        # Excluding the next winner promotes the lowest-priority copy, which is
        # already TXT so it is reported as up to date instead of duplicated.
        plan2 = build_plan([txt, md, docx], TargetFormat.TXT, excluded_keys=[docx, md])
        by_name = {item.path.name: item for item in plan2.items}
        self.assertEqual(by_name["notes.md"].status, ItemStatus.EXCLUDED)
        self.assertEqual(by_name["notes.txt"].status, ItemStatus.UP_TO_DATE)
        self.assertEqual(plan2.ready, [])

        # Without exclusions the DOCX is the priority winner again.
        restored = build_plan([txt, md, docx], TargetFormat.TXT)
        restored_by_name = {item.path.name: item for item in restored.items}
        self.assertEqual(restored_by_name["notes.docx"].status, ItemStatus.READY)
        self.assertEqual(restored_by_name["notes.md"].status, ItemStatus.DUPLICATE)
        self.assertEqual(restored_by_name["notes.txt"].status, ItemStatus.DUPLICATE)

    def test_excluded_files_stay_out_when_queue_duplicates_is_on(self) -> None:
        txt = self.write("notes.txt", "plain")
        md = self.write("notes.md", "# markdown")
        docx = self.write("notes.docx")
        Document().save(str(docx))

        plan = build_plan(
            [txt, md, docx],
            TargetFormat.MD,
            queue_duplicates=True,
            excluded_keys=[md],
        )
        by_name = {item.path.name: item for item in plan.items}
        self.assertEqual(by_name["notes.md"].status, ItemStatus.EXCLUDED)
        self.assertEqual(by_name["notes.txt"].status, ItemStatus.READY)
        self.assertEqual(by_name["notes.docx"].status, ItemStatus.READY)
        self.assertEqual(
            [item.path.name for item in plan.ready],
            ["notes.txt", "notes.docx"],
        )
        ordered = conversion_order(plan.ready)
        self.assertEqual(
            [item.path.name for item in ordered], ["notes.docx", "notes.txt"]
        )

    def test_excluded_checked_before_missing_and_unsupported(self) -> None:
        pdf = self.write("file.pdf", "x")
        missing = self.root / "nope.txt"
        plan = build_plan(
            [pdf, missing], TargetFormat.MD, excluded_keys=[pdf, missing]
        )
        self.assertEqual(
            [item.status for item in plan.items],
            [ItemStatus.EXCLUDED, ItemStatus.EXCLUDED],
        )
        self.assertEqual(plan.ready, [])

    def test_excluded_keys_are_normalized_like_plan_paths(self) -> None:
        txt = self.write("folder/notes.txt", "plain")
        variants = [
            str(txt.parent / "." / txt.name),
            str(txt.parent / ".." / txt.parent.name / txt.name),
        ]
        if os.name == "nt":
            variants.append(str(txt).upper())
        for excluded in variants:
            with self.subTest(excluded=excluded):
                plan = build_plan([txt], TargetFormat.MD, excluded_keys=[excluded])
                self.assertEqual(plan.items[0].status, ItemStatus.EXCLUDED)
                self.assertEqual(plan.ready, [])


class RenameTests(TempDirTestCase):
    def test_validate_base_name_accepts_and_trims_safe_names(self) -> None:
        for raw, expected in (
            ("Notes", "Notes"),
            ("  My Report  ", "My Report"),
            ("v1.2 final", "v1.2 final"),
            ("Résumé — final", "Résumé — final"),
            ("  spaced  ", "spaced"),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(validate_base_name(raw), expected)

    def test_validate_base_name_rejects_invalid_windows_names(self) -> None:
        invalid = [
            "",
            "   ",
            ".",
            "..",
            "name.",
            "bad/name",
            "bad\\name",
            "bad:name",
            "bad*name",
            "bad?name",
            'bad"name',
            "bad<name",
            "bad>name",
            "bad|name",
            "bad\nname",
            "bad\tname",
            "A" * 201,
        ]
        reserved = [
            "CON",
            "con.txt",
            "PrN",
            "nul",
            "COM1",
            "com9",
            "LPT1",
            "lpt9",
            "CONOUT$",
        ]
        for bad in invalid + reserved:
            with self.subTest(bad=bad):
                with self.assertRaises(ConversionError):
                    validate_base_name(bad)

    def test_rename_source_file_keeps_suffix_and_never_overwrites(self) -> None:
        source = self.write("Old.TXT", "content")
        taken = self.write("taken.TXT", "KEEP")

        with self.assertRaises(ConversionError) as ctx:
            rename_source_file(source, "taken")
        self.assertIn("already exists", str(ctx.exception))
        self.assertTrue(source.is_file())
        self.assertEqual(taken.read_text(encoding="utf-8"), "KEEP")

        with self.assertRaises(ConversionError):
            rename_source_file(source, "bad:name")

        same = rename_source_file(source, "Old")
        self.assertEqual(same, source)

        renamed = rename_source_file(source, "New Name")
        self.assertEqual(renamed, self.root / "New Name.TXT")
        self.assertFalse(source.exists())
        self.assertEqual(renamed.read_text(encoding="utf-8"), "content")

        with self.assertRaises(ConversionError):
            rename_source_file(self.root / "gone.TXT", "anything")

    def test_rename_source_file_allows_case_only_rename(self) -> None:
        source = self.write("Case.TXT", "case")
        renamed = rename_source_file(source, "case")
        self.assertEqual(renamed, self.root / "case.TXT")
        self.assertEqual(renamed.read_text(encoding="utf-8"), "case")
        self.assertEqual(
            sorted(entry.name for entry in self.root.iterdir()), ["case.TXT"]
        )


class OutputNamingTests(TempDirTestCase):
    def test_unique_output_path_increments(self) -> None:
        source = self.write("notes.txt", "hello")
        out, renamed = unique_output_path(source, TargetFormat.MD)
        self.assertEqual(out.name, "notes.md")
        self.assertFalse(renamed)

        out.write_text("existing", encoding="utf-8")
        out2, renamed2 = unique_output_path(source, TargetFormat.MD)
        self.assertEqual(out2.name, "notes (1).md")
        self.assertTrue(renamed2)

        out2.write_text("existing", encoding="utf-8")
        out3, renamed3 = unique_output_path(source, "md")
        self.assertEqual(out3.name, "notes (2).md")
        self.assertTrue(renamed3)

    def test_unique_output_path_custom_stem_follows_target_and_auto_numbers(self) -> None:
        source = self.write("notes.txt", "hello")
        out, renamed = unique_output_path(source, "md", output_stem=" Custom Report ")
        self.assertEqual(out, self.root / "Custom Report.md")
        self.assertFalse(renamed)

        out.write_text("KEEP", encoding="utf-8")
        out2, renamed2 = unique_output_path(source, "docx", output_stem="Custom Report")
        self.assertEqual(out2, self.root / "Custom Report.docx")
        self.assertFalse(renamed2)

        out3, renamed3 = unique_output_path(source, "md", output_stem="Custom Report")
        self.assertEqual(out3, self.root / "Custom Report (1).md")
        self.assertTrue(renamed3)

        with self.assertRaises(ConversionError):
            unique_output_path(source, "md", output_stem="bad/name")


class TextConversionTests(TempDirTestCase):
    def test_txt_to_md_and_auto_rename(self) -> None:
        source = self.write("notes.txt", "Hello\r\nWorld\r\n")
        result = convert_file(source, "md")
        self.assertEqual(result.output.name, "notes.md")
        self.assertFalse(result.renamed)
        self.assertEqual(result.output.read_text(encoding="utf-8"), "Hello\nWorld\n")

        again = convert_file(source, "md")
        self.assertEqual(again.output.name, "notes (1).md")
        self.assertTrue(again.renamed)
        self.assertEqual(result.output.read_text(encoding="utf-8"), "Hello\nWorld\n")

    def test_cp1252_txt_is_decoded(self) -> None:
        source = self.write("cafe.txt", "Café — 5 €", encoding="cp1252")
        result = convert_file(source, "md")
        self.assertIn("Café — 5 €", result.output.read_text(encoding="utf-8"))

    def test_md_to_txt_removes_markdown_syntax(self) -> None:
        source = self.write(
            "guide.md",
            "# Title\n\n"
            "A **bold** and *italic* word with ~~old~~ text and `code`.\n\n"
            "A [link](https://example.com) and an ![image](pic.png).\n\n"
            "- one\n  - nested\n- two\n\n"
            "3. third\n4. fourth\n\n"
            "> quoted line\n\n"
            "```python\nprint('hi')\n```\n\n"
            "| Name | Value |\n| --- | --- |\n| A | 1 |\n| B | 2 |\n\n"
            "---\n",
        )
        result = convert_file(source, TargetFormat.TXT)
        self.assertEqual(result.output.name, "guide.txt")
        text = result.output.read_text(encoding="utf-8")
        self.assertIn("Title", text)
        self.assertIn("A bold and italic word with old text and code.", text)
        self.assertIn("A link (https://example.com) and an [Image: image].", text)
        self.assertIn("- one\n    - nested\n- two", text)
        self.assertIn("3. third\n4. fourth", text)
        self.assertIn("    quoted line", text)
        self.assertIn("print('hi')", text)
        self.assertIn("Name  Value", text)
        self.assertIn("----  -----", text)
        self.assertIn("A     1", text)
        self.assertNotIn("**", text)
        self.assertNotIn("```", text)
        self.assertNotIn("](", text)

    def test_md_to_text_empty_and_plain(self) -> None:
        self.assertEqual(md_to_text(""), "")
        self.assertEqual(md_to_text("just words"), "just words\n")
        self.assertEqual(md_to_text("first<br>second"), "first\nsecond\n")


class DocxConversionTests(TempDirTestCase):
    def test_txt_to_docx_to_txt(self) -> None:
        source = self.write("meeting.txt", "First line\nsecond line\n\nSecond paragraph\n")
        docx_result = convert_file(source, TargetFormat.DOCX)
        self.assertEqual(docx_result.output.name, "meeting.docx")
        doc = Document(str(docx_result.output))
        texts = [p.text for p in doc.paragraphs]
        self.assertEqual(texts, ["First line\nsecond line", "Second paragraph"])

        txt_result = convert_file(docx_result.output, TargetFormat.TXT)
        # Original meeting.txt still exists, so the output is auto-renamed.
        self.assertEqual(txt_result.output.name, "meeting (1).txt")
        self.assertTrue(txt_result.renamed)
        self.assertIn("First line\nsecond line", txt_result.output.read_text(encoding="utf-8"))
        self.assertIn("Second paragraph", txt_result.output.read_text(encoding="utf-8"))

    def test_md_to_docx_structure(self) -> None:
        markdown = (
            "# Title\n\n"
            "A paragraph with **bold**, *italic*, ***both***, ~~strike~~ and `code`.\n\n"
            "A [link](https://example.com) here.\n\n"
            "- bullet one\n  - nested bullet\n- bullet two\n\n"
            "3. third\n4. fourth\n\n"
            "Separator paragraph.\n\n"
            "1. restart\n\n"
            "> A quote\n\n"
            "```\ncode line 1\ncode line 2\n```\n\n"
            "---\n\n"
            "| Name | Value |\n| :--- | ---: |\n| A | **1** |\n| B | 2 |\n"
        )
        source = self.write("rich.md", markdown)
        result = convert_file(source, TargetFormat.DOCX)
        doc = Document(str(result.output))

        styles = [(p.style.name, p.text) for p in doc.paragraphs if p.text.strip()]
        self.assertIn(("Heading 1", "Title"), styles)
        self.assertIn(("List Bullet", "bullet one"), styles)
        self.assertIn(("List Bullet 2", "nested bullet"), styles)
        # Ordered lists use real Word numbering with separate numIds so the
        # first list keeps its start=3 and the second restarts at 1.
        ordered_paras = [p for p in doc.paragraphs if p.text in ("third", "fourth", "restart")]
        self.assertEqual([p.text for p in ordered_paras], ["third", "fourth", "restart"])
        self.assertTrue(all(p.style.name.startswith("List Number") for p in ordered_paras))
        num_ids = [p._p.pPr.numPr.numId.val for p in ordered_paras]
        self.assertEqual(num_ids[0], num_ids[1])
        self.assertNotEqual(num_ids[1], num_ids[2])
        numbering = doc.part.numbering_part.element
        first_list_num = None
        for el in numbering.findall(qn("w:num")):
            if el.get(qn("w:numId")) == str(num_ids[0]):
                first_list_num = el
        self.assertIsNotNone(first_list_num)
        override = first_list_num.find(qn("w:lvlOverride"))
        self.assertIsNotNone(override)
        self.assertEqual(override.find(qn("w:startOverride")).get(qn("w:val")), "3")
        self.assertTrue(any(p.style.name == "Quote" for p in doc.paragraphs if p.text == "A quote"))

        # Hyperlink exists in XML and resolves to the URL
        links = doc.element.body.findall(".//" + "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}hyperlink")
        self.assertEqual(len(links), 1)
        rid = links[0].get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        self.assertEqual(doc.part.rels[rid].target_ref, "https://example.com")

        # Inline formatting present
        runs = [r for p in doc.paragraphs for r in p.runs]
        bold_texts = [r.text for r in runs if r.bold]
        self.assertIn("bold", bold_texts)
        self.assertIn("both", bold_texts)
        italic_texts = [r.text for r in runs if r.italic]
        self.assertIn("italic", italic_texts)
        strike_texts = [r.text for r in runs if r.font.strike]
        self.assertIn("strike", strike_texts)
        def is_code_run(run) -> bool:
            return run.font.name == "Consolas" or run.style.name == "Code Char"

        code_texts = [r.text for r in runs if is_code_run(r)]
        self.assertIn("code", code_texts)
        self.assertIn("code line 1", code_texts)
        # Code block paragraphs use the "Code Block" paragraph style.
        self.assertTrue(any(p.style.name == "Code Block" for p in doc.paragraphs))

        # Table built with shaded bold header
        self.assertEqual(len(doc.tables), 1)
        table = doc.tables[0]
        self.assertEqual([c.text for c in table.rows[0].cells], ["Name", "Value"])
        self.assertEqual([c.text for c in table.rows[1].cells], ["A", "1"])
        self.assertTrue(all(r.bold for r in table.rows[0].cells[0].paragraphs[0].runs))

    def test_md_to_docx_to_md_roundtrip(self) -> None:
        markdown = (
            "# Heading One\n\n"
            "## Heading Two\n\n"
            "Paragraph with **bold**, *italic* and `inline code` plus a "
            "[link](https://example.com).\n\n"
            "- item a\n- item b\n  - nested item\n\n"
            "1. first\n2. second\n\n"
            "> quoted text\n\n"
            "```\ncode line 1\ncode line 2\n```\n\n"
            "| Col A | Col B |\n| --- | --- |\n| 1 | 2 |\n| 3 | 4 |\n"
        )
        source = self.write("doc.md", markdown)
        docx = convert_file(source, TargetFormat.DOCX).output
        back = convert_file(docx, TargetFormat.MD)
        # doc.md still exists, so nothing is overwritten.
        self.assertEqual(back.output.name, "doc (1).md")
        self.assertTrue(back.renamed)
        text = back.output.read_text(encoding="utf-8")

        self.assertIn("# Heading One", text)
        self.assertIn("## Heading Two", text)
        self.assertIn("**bold**", text)
        self.assertIn("*italic*", text)
        self.assertIn("`inline code`", text)
        self.assertIn("[link](https://example.com)", text)
        self.assertIn("- item a", text)
        self.assertIn("- item b", text)
        self.assertIn("    - nested item", text)
        self.assertIn("1. first", text)
        self.assertIn("2. second", text)
        self.assertIn("> quoted text", text)
        self.assertIn("```\ncode line 1\ncode line 2\n```", text)
        self.assertIn("| Col A | Col B |", text)
        self.assertIn("| --- | --- |", text)
        self.assertIn("| 1 | 2 |", text)
        self.assertIn("| 3 | 4 |", text)

    def test_docx_rich_reader(self) -> None:
        doc = Document()
        doc.add_heading("My Title", level=1)
        doc.add_heading("Sub", level=2)
        p = doc.add_paragraph("Plain ")
        p.add_run("bold").bold = True
        p.add_run(" and ")
        p.add_run("italic").italic = True
        p = doc.add_paragraph("Bullet item", style="List Bullet")
        doc.add_paragraph("Nested bullet", style="List Bullet 2")
        doc.add_paragraph("Numbered one", style="List Number")
        doc.add_paragraph("Numbered two", style="List Number")
        doc.add_paragraph("A quoted sentence", style="Quote")
        table = doc.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "H1"
        table.cell(0, 1).text = "H2"
        table.cell(1, 0).text = "a|b"
        table.cell(1, 1).text = "line1\nline2"
        doc.add_paragraph("Uses snake_case and *stars* literally.")

        source = self.root / "rich.docx"
        doc.save(str(source))
        result = convert_file(source, TargetFormat.MD)
        text = result.output.read_text(encoding="utf-8")

        self.assertIn("# My Title", text)
        self.assertIn("## Sub", text)
        self.assertIn("Plain **bold** and *italic*", text)
        self.assertIn("- Bullet item", text)
        self.assertIn("    - Nested bullet", text)
        self.assertIn("\n\n1. Numbered one", text)
        self.assertIn("2. Numbered two", text)
        self.assertIn("> A quoted sentence", text)
        self.assertIn("| H1 | H2 |", text)
        self.assertIn("| a\\|b | line1<br>line2 |", text)
        self.assertIn("snake_case", text)
        self.assertIn("\\*stars\\*", text)

    def test_docx_to_txt(self) -> None:
        doc = Document()
        doc.add_heading("Title", level=1)
        doc.add_paragraph("First paragraph.")
        doc.add_paragraph("Bullet", style="List Bullet")
        table = doc.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "A"
        table.cell(0, 1).text = "B"
        source = self.root / "source.docx"
        doc.save(str(source))

        result = convert_file(source, TargetFormat.TXT)
        self.assertEqual(result.output.name, "source.txt")
        text = result.output.read_text(encoding="utf-8")
        self.assertIn("Title", text)
        self.assertIn("First paragraph.", text)
        self.assertIn("- Bullet", text)
        self.assertIn("A  B", text)
        self.assertNotIn("#", text)

    def test_docx_image_extraction_and_reembedding(self) -> None:
        png = self.root / "pic.png"
        png.write_bytes(TINY_PNG)
        doc = Document()
        p = doc.add_paragraph("Before image")
        p.add_run().add_picture(str(png))
        doc.save(str(self.root / "with-image.docx"))

        md = convert_file(self.root / "with-image.docx", TargetFormat.MD)
        assets = self.root / "with-image_files"
        self.assertTrue((assets / "image1.png").is_file())
        md_text = md.output.read_text(encoding="utf-8")
        self.assertIn("![", md_text)
        self.assertIn("with-image_files/image1.png", md_text)

        back = convert_file(md.output, TargetFormat.DOCX)
        back_doc = Document(str(back.output))
        self.assertEqual(len(back_doc.inline_shapes), 1)

    def test_md_image_missing_and_remote_warn(self) -> None:
        source = self.write("img.md", "![local](missing.png)\n\n![remote](https://example.com/x.png)\n")
        result = convert_file(source, TargetFormat.DOCX)
        doc = Document(str(result.output))
        full = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("[Image: local]", full)
        self.assertIn("[Image: remote]", full)
        self.assertGreaterEqual(len(result.warnings), 2)

    def test_invalid_docx_raises_conversion_error(self) -> None:
        bad = self.write("broken.docx", "this is not a zip file")
        with self.assertRaises(ConversionError):
            convert_file(bad, TargetFormat.MD)
        # No partial output file left behind
        self.assertFalse((self.root / "broken.md").exists())

    def test_already_in_target_raises(self) -> None:
        source = self.write("a.md", "# A")
        with self.assertRaises(ConversionError):
            convert_file(source, TargetFormat.MD)

    def test_empty_markdown_to_docx_and_back(self) -> None:
        source = self.write("empty.md", "")
        docx_result = convert_file(source, TargetFormat.DOCX)
        self.assertTrue(docx_result.output.is_file())
        back = convert_file(docx_result.output, TargetFormat.MD)
        self.assertEqual(back.output.read_text(encoding="utf-8"), "")


class OutputFolderTests(TempDirTestCase):
    def test_unique_output_path_uses_output_dir(self) -> None:
        source = self.write("src/notes.txt", "hello")
        out_dir = self.root / "out"
        out_dir.mkdir()
        out, renamed = unique_output_path(source, "md", output_dir=out_dir)
        self.assertEqual(out, out_dir / "notes.md")
        self.assertFalse(renamed)
        out.write_text("existing", encoding="utf-8")
        out2, renamed2 = unique_output_path(source, "md", output_dir=out_dir)
        self.assertEqual(out2, out_dir / "notes (1).md")
        self.assertTrue(renamed2)
        self.assertFalse((source.parent / "notes.md").exists())

    def test_convert_txt_to_md_in_output_folder_and_auto_rename(self) -> None:
        source = self.write("src/notes.txt", "Hello")
        out_dir = self.root / "out"
        out_dir.mkdir()
        (out_dir / "notes.md").write_text("KEEP", encoding="utf-8")

        result = convert_file(source, "md", output_dir=out_dir)
        self.assertEqual(result.output, out_dir / "notes (1).md")
        self.assertTrue(result.renamed)
        self.assertEqual((out_dir / "notes.md").read_text(encoding="utf-8"), "KEEP")
        self.assertEqual(result.output.read_text(encoding="utf-8"), "Hello\n")
        self.assertFalse((source.parent / "notes.md").exists())

        again = convert_file(source, "md", output_dir=out_dir)
        self.assertEqual(again.output, out_dir / "notes (2).md")
        self.assertTrue(again.renamed)

    def test_docx_images_extracted_into_output_folder(self) -> None:
        png = self.root / "pic.png"
        png.write_bytes(TINY_PNG)
        source_dir = self.root / "src"
        source_dir.mkdir()
        doc = Document()
        p = doc.add_paragraph("Before image")
        p.add_run().add_picture(str(png))
        source = source_dir / "with-image.docx"
        doc.save(str(source))
        out_dir = self.root / "out"
        out_dir.mkdir()

        result = convert_file(source, "md", output_dir=out_dir)
        self.assertEqual(result.output, out_dir / "with-image.md")
        self.assertTrue((out_dir / "with-image_files" / "image1.png").is_file())
        self.assertIn("with-image_files/image1.png", result.output.read_text(encoding="utf-8"))
        self.assertFalse((source_dir / "with-image_files").exists())
        self.assertFalse((source_dir / "with-image.md").exists())

    def test_txt_to_docx_in_output_folder(self) -> None:
        source = self.write("src/note.txt", "First\n\nSecond")
        out_dir = self.root / "out"
        out_dir.mkdir()
        result = convert_file(source, "docx", output_dir=out_dir)
        self.assertEqual(result.output, out_dir / "note.docx")
        self.assertIn("Second", "\n".join(p.text for p in Document(str(result.output)).paragraphs))
        self.assertFalse((source.parent / "note.docx").exists())

    def test_custom_output_stem_follows_target_and_auto_numbers_in_folder(self) -> None:
        source = self.write("src/notes.txt", "Hello custom")
        out_dir = self.root / "out"
        out_dir.mkdir()
        (out_dir / "Report.md").write_text("KEEP", encoding="utf-8")

        md_result = convert_file(source, "md", output_dir=out_dir, output_stem="Report")
        self.assertEqual(md_result.output, out_dir / "Report (1).md")
        self.assertTrue(md_result.renamed)
        self.assertEqual((out_dir / "Report.md").read_text(encoding="utf-8"), "KEEP")
        self.assertEqual(md_result.output.read_text(encoding="utf-8"), "Hello custom\n")
        self.assertFalse((source.parent / "Report.md").exists())

        docx_result = convert_file(source, "docx", output_dir=out_dir, output_stem="Report")
        self.assertEqual(docx_result.output, out_dir / "Report.docx")
        self.assertFalse(docx_result.renamed)
        self.assertFalse((source.parent / "Report.docx").exists())

    def test_missing_or_invalid_output_folder_raises(self) -> None:
        source = self.write("notes.txt", "x")
        missing = self.root / "missing"
        with self.assertRaises(ConversionError) as ctx:
            convert_file(source, "md", output_dir=missing)
        self.assertIn("Output folder is not available", str(ctx.exception))
        self.assertFalse((self.root / "notes.md").exists())

        not_a_folder = self.write("plain.txt", "x")
        with self.assertRaises(ConversionError):
            convert_file(source, "md", output_dir=not_a_folder)


class MarkdownPreviewAndEditTests(TempDirTestCase):
    def _docx_with_image(self, name: str = "doc.docx", heading: str = "Doc title") -> Path:
        png = self.root / "pic.png"
        png.write_bytes(TINY_PNG)
        doc = Document()
        doc.add_heading(heading, level=1)
        p = doc.add_paragraph("Before image")
        p.add_run().add_picture(str(png))
        doc.add_paragraph("After image")
        path = self.root / name
        doc.save(str(path))
        return path

    def test_preview_txt_md_and_docx(self) -> None:
        txt = self.write("hello.txt", "Hello\r\nworld")
        markdown, warnings = markdown_preview(txt)
        self.assertEqual(markdown, "Hello\nworld\n")
        self.assertEqual(warnings, [])

        md_file = self.write("note.md", "# Note\n\nBody")
        markdown, warnings = markdown_preview(md_file)
        self.assertEqual(markdown, "# Note\n\nBody")
        self.assertEqual(warnings, [])

        doc = Document()
        doc.add_heading("Doc title", level=1)
        doc.add_paragraph("A paragraph.")
        docx_path = self.root / "doc.docx"
        doc.save(str(docx_path))
        markdown, warnings = markdown_preview(docx_path)
        self.assertIn("# Doc title", markdown)
        self.assertIn("A paragraph.", markdown)
        self.assertEqual(warnings, [])

    def test_preview_docx_image_links_without_writing_files(self) -> None:
        docx_path = self._docx_with_image()
        markdown, warnings = markdown_preview(docx_path)
        self.assertIn("](image1.png)", markdown)
        self.assertEqual(warnings, [])
        self.assertFalse((self.root / "doc_files").exists())
        self.assertFalse(any("_files" in p.name for p in self.root.iterdir()))

    def test_preview_errors(self) -> None:
        bad = self.write("broken.docx", "not a zip")
        with self.assertRaises(ConversionError):
            markdown_preview(bad)
        with self.assertRaises(ConversionError):
            markdown_preview(self.root / "missing.txt")
        pdf = self.write("paper.pdf", "%PDF")
        with self.assertRaises(ConversionError):
            markdown_preview(pdf)

    def test_edited_markdown_saved_as_md(self) -> None:
        source = self.write("notes.txt", "original text")
        edited = "# Edited title\n\nNew **content** here.\n"
        result = convert_file(source, "md", markdown_text=edited)
        self.assertEqual(result.output, self.root / "notes.md")
        self.assertFalse(result.renamed)
        self.assertEqual(result.output.read_text(encoding="utf-8"), edited)
        self.assertEqual(source.read_text(encoding="utf-8"), "original text")

    def test_edited_markdown_in_output_folder_auto_renames(self) -> None:
        source = self.write("src/notes.txt", "orig")
        out_dir = self.root / "out"
        out_dir.mkdir()
        (out_dir / "notes.md").write_text("KEEP", encoding="utf-8")
        result = convert_file(source, "md", output_dir=out_dir, markdown_text="# New\n")
        self.assertEqual(result.output, out_dir / "notes (1).md")
        self.assertTrue(result.renamed)
        self.assertEqual((out_dir / "notes.md").read_text(encoding="utf-8"), "KEEP")
        self.assertFalse((source.parent / "notes.md").exists())

    def test_edited_markdown_to_txt_uses_edits(self) -> None:
        source = self.write("notes.md", "# Original\n\nOriginal body\n")
        edited = "# Edited\n\nSome **bold** words and [a link](https://example.com).\n"
        result = convert_file(source, "txt", markdown_text=edited)
        self.assertEqual(result.output, self.root / "notes.txt")
        text = result.output.read_text(encoding="utf-8")
        self.assertIn("Edited", text)
        self.assertIn("Some bold words and a link (https://example.com).", text)
        self.assertNotIn("Original", text)
        self.assertNotIn("**", text)

    def test_edited_markdown_to_docx_uses_edits(self) -> None:
        source = self.write("notes.txt", "original plain")
        edited = "# Edited Heading\n\nA paragraph with **bold** text.\n\n- one\n- two\n"
        result = convert_file(source, "docx", markdown_text=edited)
        self.assertEqual(result.output, self.root / "notes.docx")
        doc = Document(str(result.output))
        styles = [(p.style.name, p.text) for p in doc.paragraphs if p.text.strip()]
        self.assertIn(("Heading 1", "Edited Heading"), styles)
        self.assertIn(("List Bullet", "one"), styles)
        self.assertIn(("List Bullet", "two"), styles)
        bold_texts = [r.text for p in doc.paragraphs for r in p.runs if r.bold]
        self.assertIn("bold", bold_texts)
        self.assertNotIn("original plain", "\n".join(p.text for p in doc.paragraphs))

    def test_edited_same_format_md_saves_renamed_copy(self) -> None:
        source = self.write("note.md", "# Original\n")
        result = convert_file(source, "md", markdown_text="# Changed\n")
        self.assertEqual(result.output, self.root / "note (1).md")
        self.assertTrue(result.renamed)
        self.assertEqual(source.read_text(encoding="utf-8"), "# Original\n")
        self.assertEqual(result.output.read_text(encoding="utf-8"), "# Changed\n")

        out_dir = self.root / "out"
        out_dir.mkdir()
        copy_result = convert_file(source, "md", output_dir=out_dir, markdown_text="# Changed\n")
        self.assertEqual(copy_result.output, out_dir / "note.md")
        self.assertFalse(copy_result.renamed)

    def test_edited_docx_to_md_extracts_images_and_rewrites_links(self) -> None:
        docx_path = self._docx_with_image()
        preview, _ = markdown_preview(docx_path)
        self.assertIn("](image1.png)", preview)
        edited = preview + "\n\nEdited paragraph.\n"
        out_dir = self.root / "out"
        out_dir.mkdir()

        result = convert_file(docx_path, "md", output_dir=out_dir, markdown_text=edited)
        self.assertEqual(result.output, out_dir / "doc.md")
        self.assertTrue((out_dir / "doc_files" / "image1.png").is_file())
        text = result.output.read_text(encoding="utf-8")
        self.assertIn("](doc_files/image1.png)", text)
        self.assertNotIn("](image1.png)", text)
        self.assertIn("Edited paragraph.", text)

    def test_edited_docx_to_md_uses_auto_renamed_assets_folder(self) -> None:
        docx_path = self._docx_with_image()
        preview, _ = markdown_preview(docx_path)
        out_dir = self.root / "out"
        out_dir.mkdir()
        (out_dir / "doc.md").write_text("existing", encoding="utf-8")

        result = convert_file(docx_path, "md", output_dir=out_dir, markdown_text=preview + "\nEdited.\n")
        self.assertEqual(result.output, out_dir / "doc (1).md")
        self.assertTrue(result.renamed)
        assets_dir = out_dir / "doc (1)_files"
        self.assertTrue((assets_dir / "image1.png").is_file())
        text = result.output.read_text(encoding="utf-8")
        expected_link = quote("doc (1)_files/image1.png", safe="/")
        self.assertIn(f"]({expected_link})", text)
        self.assertNotIn("](doc_files/", text)

    def test_edited_docx_to_docx_keeps_embedded_image(self) -> None:
        docx_path = self._docx_with_image()
        preview, _ = markdown_preview(docx_path)
        edited = preview + "\n\nTail paragraph.\n"
        out_dir = self.root / "out"
        out_dir.mkdir()

        result = convert_file(docx_path, "docx", output_dir=out_dir, markdown_text=edited)
        self.assertEqual(result.output, out_dir / "doc.docx")
        self.assertFalse(result.renamed)
        new_doc = Document(str(result.output))
        self.assertEqual(len(new_doc.inline_shapes), 1)
        texts = [p.text for p in new_doc.paragraphs]
        self.assertIn("Tail paragraph.", texts)
        self.assertIn("Before image", "\n".join(texts))
        # The original source file is untouched.
        self.assertEqual(len(Document(str(docx_path)).inline_shapes), 1)

    def test_edited_docx_without_image_links_writes_no_assets_folder(self) -> None:
        docx_path = self._docx_with_image()
        out_dir = self.root / "out"
        out_dir.mkdir()
        result = convert_file(
            docx_path, "md", output_dir=out_dir, markdown_text="# Text only\n"
        )
        self.assertEqual(result.output, out_dir / "doc.md")
        self.assertEqual(result.output.read_text(encoding="utf-8"), "# Text only\n")
        self.assertFalse((out_dir / "doc_files").exists())

    def test_edited_docx_to_txt_uses_edits(self) -> None:
        docx_path = self._docx_with_image()
        result = convert_file(
            docx_path, "txt", markdown_text="# Changed\n\nBody **bold** words.\n"
        )
        self.assertEqual(result.output, self.root / "doc.txt")
        text = result.output.read_text(encoding="utf-8")
        self.assertIn("Changed", text)
        self.assertIn("Body bold words.", text)
        self.assertNotIn("#", text)
        self.assertNotIn("**", text)

    def test_edited_markdown_and_assets_use_custom_output_stem(self) -> None:
        source = self.write("notes.txt", "original")
        out_dir = self.root / "out"
        out_dir.mkdir()
        (out_dir / "Final Report.md").write_text("KEEP", encoding="utf-8")
        result = convert_file(
            source,
            "md",
            output_dir=out_dir,
            markdown_text="# Custom output\n",
            output_stem="Final Report",
        )
        self.assertEqual(result.output, out_dir / "Final Report (1).md")
        self.assertTrue(result.renamed)
        self.assertEqual((out_dir / "Final Report.md").read_text(encoding="utf-8"), "KEEP")
        self.assertEqual(result.output.read_text(encoding="utf-8"), "# Custom output\n")

        docx_path = self._docx_with_image()
        preview, _ = markdown_preview(docx_path)
        asset_result = convert_file(
            docx_path,
            "md",
            output_dir=out_dir,
            markdown_text=preview + "\nEdited.\n",
            output_stem="My Report",
        )
        self.assertEqual(asset_result.output, out_dir / "My Report.md")
        self.assertTrue((out_dir / "My Report_files" / "image1.png").is_file())
        text = asset_result.output.read_text(encoding="utf-8")
        self.assertIn(f"]({quote('My Report_files/image1.png', safe='/')})", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
