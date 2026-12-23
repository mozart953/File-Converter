"""Tests for the offline Markdown structure suggestion heuristics."""

from __future__ import annotations

import unittest

from converter.structure import suggest_markdown_structure


class StructureSuggestionTests(unittest.TestCase):
    def test_plain_text_detects_headings_and_normalises_lists(self) -> None:
        source = (
            "PROJECT PLAN\n\n"
            "This document explains the plan.\n\n"
            "Goals\n\n"
            "- first goal\n- second goal\n\n"
            "1) Do this\n2) Do that\n"
        )
        result, notes = suggest_markdown_structure(source, "txt")
        self.assertEqual(
            result,
            "# PROJECT PLAN\n\n"
            "This document explains the plan.\n\n"
            "## Goals\n\n"
            "- first goal\n- second goal\n\n"
            "1. Do this\n2. Do that\n",
        )
        self.assertEqual(notes, ["detected 2 headings", "formatted 2 list items"])

    def test_underlined_setext_headings_become_atx(self) -> None:
        source = "Annual Report\n=============\n\nOverview\n--------\n\nBody text.\n"
        result, notes = suggest_markdown_structure(source, "txt")
        self.assertEqual(result, "# Annual Report\n\n## Overview\n\nBody text.\n")
        self.assertEqual(notes, ["spacing and markers tidied"])

    def test_title_case_headings_and_bullets(self) -> None:
        source = (
            "Meeting Notes\n\n"
            "Some body text.\n\n"
            "Action Items\n\n"
            "* Call Bob\n* Send email\n"
        )
        result, notes = suggest_markdown_structure(source, "txt")
        self.assertEqual(
            result,
            "# Meeting Notes\n\n"
            "Some body text.\n\n"
            "## Action Items\n\n"
            "- Call Bob\n- Send email\n",
        )
        self.assertEqual(notes, ["detected 2 headings", "formatted 2 list items"])

    def test_numbered_headings_are_detected_but_ordered_lists_are_kept(self) -> None:
        source = (
            "1. Introduction\n\n"
            "This chapter introduces things.\n\n"
            "2.1 Getting started\n\n"
            "Some details.\n"
        )
        result, notes = suggest_markdown_structure(source, "txt")
        self.assertEqual(
            result,
            "# 1. Introduction\n\n"
            "This chapter introduces things.\n\n"
            "## 2.1 Getting started\n\n"
            "Some details.\n",
        )
        self.assertEqual(notes, ["detected 2 headings"])

        ordered = "Steps:\n\n1. Buy milk\n2. Buy eggs\n3. Cook\n\nDone.\n"
        result, notes = suggest_markdown_structure(ordered, "txt")
        self.assertEqual(result, ordered)
        self.assertEqual(notes, [])

    def test_parenthesised_and_plain_ordered_markers_are_normalised(self) -> None:
        source = "1) First\n2) Second\n\n(3) Third\n"
        result, notes = suggest_markdown_structure(source, "txt")
        self.assertEqual(result, "1. First\n2. Second\n\n3. Third\n")
        self.assertEqual(notes, ["formatted 3 list items"])

    def test_mixed_bullets_and_tab_indentation_are_normalised(self) -> None:
        source = "TODO\n\n• item one\n\t◦ nested\n\nNOTE\n\nThis is fine.\n"
        result, notes = suggest_markdown_structure(source, "txt")
        self.assertEqual(
            result,
            "TODO\n\n- item one\n    - nested\n\nNOTE\n\nThis is fine.\n",
        )
        self.assertEqual(notes, ["formatted 2 list items"])

    def test_callout_labels_and_single_all_caps_words_are_not_headings(self) -> None:
        source = "TODO\n\nNOTE\n\nIMPORTANT\n\nThis is plain body text.\n"
        result, notes = suggest_markdown_structure(source, "txt")
        self.assertEqual(result, source)
        self.assertEqual(notes, [])

    def test_wrapped_sentence_is_not_turned_into_a_heading(self) -> None:
        source = (
            "This is a sentence that happens to continue on\n"
            "the next line and ends with a period.\n"
        )
        result, notes = suggest_markdown_structure(source, "txt")
        self.assertEqual(result, source)
        self.assertEqual(notes, [])

    def test_all_caps_heading_after_sentence_boundary(self) -> None:
        source = "Intro.\nSUMMARY\n\nDetails here.\n"
        result, notes = suggest_markdown_structure(source, "txt")
        self.assertEqual(result, "Intro.\n\n## SUMMARY\n\nDetails here.\n")
        self.assertEqual(notes, ["detected 1 heading"])

    def test_markdown_spacing_and_markers_are_tidied(self) -> None:
        source = "#Title\n\nSome text.\n- a\n- b\nParagraph without blank\n### Section ###\n"
        result, notes = suggest_markdown_structure(source, "md")
        # "#Title" (no space) is intentionally left alone rather than guessed.
        self.assertEqual(
            result,
            "#Title\n\nSome text.\n\n- a\n- b\n\nParagraph without blank\n\n### Section\n",
        )
        self.assertEqual(notes, ["spacing and markers tidied"])

    def test_code_fences_tables_and_images_are_preserved(self) -> None:
        source = (
            "TITLE\n\n"
            "| Name | Value |\n| --- | ---: |\n| A | 1 |\n\n"
            "```python\n# not a heading\nx = 1\n\nprint(x)\n```\n\n"
            "End.\n"
        )
        result, notes = suggest_markdown_structure(source, "docx")
        self.assertEqual(
            result,
            "# TITLE\n\n"
            "| Name | Value |\n| --- | ---: |\n| A | 1 |\n\n"
            "```python\n# not a heading\nx = 1\n\nprint(x)\n```\n\n"
            "End.\n",
        )
        self.assertEqual(notes, ["detected 1 heading"])

        image_preview = (
            "![pic](image1.png)\n\n"
            "## Existing\n\n"
            "Body with **bold** and `code`.\n\n"
            "> quote line\ncontinued?\n"
        )
        result, notes = suggest_markdown_structure(image_preview, "docx")
        self.assertTrue(result.startswith("![pic](image1.png)\n\n## Existing\n\n"))
        self.assertIn("> quote line\n\ncontinued?\n", result)
        self.assertEqual(notes, ["spacing and markers tidied"])

    def test_horizontal_rule_and_blockquote_are_normalised(self) -> None:
        source = "***\n\n>> nested\n> outer\n"
        result, notes = suggest_markdown_structure(source, "md")
        self.assertEqual(result, "---\n\n> > nested\n> outer\n")
        self.assertEqual(notes, ["spacing and markers tidied"])

    def test_noop_returns_original_text_and_empty_notes(self) -> None:
        source = "# Title\n\nA paragraph.\n\n- one\n- two\n"
        result, notes = suggest_markdown_structure(source, "md")
        self.assertEqual(result, source)
        self.assertEqual(notes, [])

        no_newline = "# Note\n\nSome body text."
        result, notes = suggest_markdown_structure(no_newline, "md")
        self.assertEqual(result, no_newline)
        self.assertEqual(notes, [])

        whitespace = "   \n\t\n"
        result, notes = suggest_markdown_structure(whitespace, "txt")
        self.assertEqual(result, whitespace)
        self.assertEqual(notes, [])

    def test_suggestions_are_idempotent(self) -> None:
        samples = [
            "PROJECT PLAN\n\nIntro.\n\nGoals\n\n* one\n* two\n",
            "Annual Report\n=============\n\nOverview\n--------\n\nBody.\n",
            "Meeting Notes\n\nSome text.\n\nAction Items\n\n* Call Bob\n",
            "1. Introduction\n\nText.\n\n2.1 Getting started\n\nDetails.\n",
            "# Title\n\nSome text.\n- a\n- b\nParagraph.\n### Section ###\n",
            "| A | B |\n| --- | --- |\n| 1 | 2 |\n\n```\n# code\n```\n",
            "![pic](image1.png)\n\n## Existing\n\nText.\n\n> quote\nnext\n",
        ]
        for sample in samples:
            with self.subTest(sample=sample[:24]):
                first, first_notes = suggest_markdown_structure(sample)
                second, second_notes = suggest_markdown_structure(first)
                self.assertEqual(second, first)
                self.assertEqual(second_notes, [])
                if first == sample:
                    self.assertEqual(first_notes, [])

    def test_source_format_is_informational(self) -> None:
        source = "TITLE\n\nBody text.\n"
        txt_result = suggest_markdown_structure(source, "txt")
        md_result = suggest_markdown_structure(source, "md")
        docx_result = suggest_markdown_structure(source, "docx")
        self.assertEqual(txt_result, md_result)
        self.assertEqual(txt_result, docx_result)


if __name__ == "__main__":
    unittest.main()
