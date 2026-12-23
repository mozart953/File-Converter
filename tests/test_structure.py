"""Tests for the offline Markdown structure suggestion heuristics."""

from __future__ import annotations

import unittest

from converter.structure import (
    ROLE_LABELS,
    STYLE_SPECS,
    MarkdownLine,
    apply_markdown_style,
    classify_markdown_lines,
    suggest_markdown_structure,
)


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

    def test_dense_text_without_blank_lines_detects_headings_and_lists(self) -> None:
        source = (
            "Project Plan\n"
            "This document explains the plan.\n"
            "Goals\n"
            "* first goal\n"
            "* second goal\n"
            "Action Items\n"
            "1) Call Bob\n"
            "2) Send email\n"
        )
        expected = (
            "# Project Plan\n\n"
            "This document explains the plan.\n\n"
            "## Goals\n\n"
            "- first goal\n- second goal\n\n"
            "## Action Items\n\n"
            "1. Call Bob\n2. Send email\n"
        )
        result, notes = suggest_markdown_structure(source, "txt")
        self.assertEqual(result, expected)
        self.assertEqual(notes, ["detected 3 headings", "formatted 4 list items"])

        # Running the suggestion again on the dense source output is a no-op.
        again, again_notes = suggest_markdown_structure(result, "txt")
        self.assertEqual(again, result)
        self.assertEqual(again_notes, [])

    def test_uniformly_space_indented_text_is_dedented_and_structured(self) -> None:
        source = (
            "   Project Plan\n\n"
            "   This document explains the plan.\n\n"
            "   Goals\n\n"
            "   * first goal\n"
            "   * second goal\n\n"
            "   Action Items\n\n"
            "   1) Call Bob\n"
            "   2) Send email\n"
        )
        expected = (
            "# Project Plan\n\n"
            "This document explains the plan.\n\n"
            "## Goals\n\n"
            "- first goal\n- second goal\n\n"
            "## Action Items\n\n"
            "1. Call Bob\n2. Send email\n"
        )
        result, notes = suggest_markdown_structure(source, "txt")
        self.assertEqual(result, expected)
        self.assertEqual(notes, ["detected 3 headings", "formatted 4 list items"])

        # Relative indentation between lines is preserved after dedenting.
        nested = "  PLAN\n\n  * top\n    * nested\n"
        result, notes = suggest_markdown_structure(nested, "txt")
        self.assertEqual(result, "# PLAN\n\n- top\n  - nested\n")
        self.assertEqual(notes, ["detected 1 heading", "formatted 2 list items"])

        tabbed = "\tTitle\n\n\t- one\n"
        result, notes = suggest_markdown_structure(tabbed, "txt")
        self.assertEqual(result, "# Title\n\n- one\n")
        self.assertEqual(notes, ["detected 1 heading"])

    def test_indented_and_unindented_documents_suggest_identically(self) -> None:
        unindented = (
            "Project Plan\n\n"
            "This document explains the plan.\n\n"
            "Goals\n\n"
            "* first goal\n"
            "* second goal\n"
        )
        indented = "\n".join(
            "    " + line if line else line for line in unindented.split("\n")
        )
        self.assertEqual(
            suggest_markdown_structure(indented, "txt"),
            suggest_markdown_structure(unindented, "txt"),
        )

    def test_dense_idempotence_samples(self) -> None:
        samples = [
            "Project Plan\nThis document explains the plan.\nGoals\n* first goal\n* second goal\nAction Items\n1) Call Bob\n2) Send email\n",
            "   Project Plan\n\n   Intro.\n\n   Goals\n\n   * one\n   * two\n",
            "PROJECT PLAN\nThis document explains the plan.\nGOALS\n* first goal\n* second goal\n",
        ]
        for sample in samples:
            with self.subTest(sample=sample[:24]):
                first, _first_notes = suggest_markdown_structure(sample, "txt")
                second, second_notes = suggest_markdown_structure(first, "txt")
                self.assertEqual(second, first)
                self.assertEqual(second_notes, [])

    def test_source_format_is_informational(self) -> None:
        source = "TITLE\n\nBody text.\n"
        txt_result = suggest_markdown_structure(source, "txt")
        md_result = suggest_markdown_structure(source, "md")
        docx_result = suggest_markdown_structure(source, "docx")
        self.assertEqual(txt_result, md_result)
        self.assertEqual(txt_result, docx_result)

    def test_classify_markdown_lines_roles_and_labels(self) -> None:
        text = (
            "# Title\n\n"
            "## Heading\n"
            "### Subheading\n"
            "**bold**\n"
            "*italic*\n"
            "`code`\n"
            "- bullet\n"
            "1. numbered\n"
            "> quote\n"
            "| A | B |\n"
            "| --- | --- |\n"
            "| 1 | 2 |\n"
            "---\n"
            "```\n"
            "x = 1\n"
            "```\n"
            "plain"
        )
        lines = classify_markdown_lines(text)
        self.assertEqual(
            [line.role for line in lines],
            [
                "title", "blank",
                "heading", "subheading", "bold", "italic", "code",
                "bullet", "numbered", "quote",
                "table", "table", "table",
                "rule",
                "code", "code", "code",
                "paragraph",
            ],
        )
        self.assertTrue(all(isinstance(line, MarkdownLine) for line in lines))
        self.assertEqual([line.number for line in lines], list(range(1, 19)))
        self.assertEqual(lines[0].text, "# Title")
        self.assertEqual(lines[0].label, "Title")
        self.assertEqual(lines[17].label, "Text")
        self.assertEqual(lines[17].text, "plain")
        self.assertEqual(ROLE_LABELS["paragraph"], "Text")
        self.assertEqual(ROLE_LABELS["code"], "Code")
        self.assertEqual(classify_markdown_lines(""), [])

    def test_apply_markdown_style_for_every_style(self) -> None:
        base = "alpha\nbeta\ngamma\n"
        cases = {
            "title": "# alpha\nbeta\ngamma\n",
            "heading": "## alpha\nbeta\ngamma\n",
            "subheading": "### alpha\nbeta\ngamma\n",
            "bold": "**alpha**\nbeta\ngamma\n",
            "italic": "*alpha*\nbeta\ngamma\n",
            "code": "`alpha`\nbeta\ngamma\n",
            "bullet": "- alpha\nbeta\ngamma\n",
            "numbered": "1. alpha\nbeta\ngamma\n",
            "quote": "> alpha\nbeta\ngamma\n",
            "codeblock": "```\nalpha\n```\nbeta\ngamma\n",
            "plain": "alpha\nbeta\ngamma\n",
        }
        self.assertEqual(set(cases), {key for key, _label, _tooltip in STYLE_SPECS})
        for style, expected in cases.items():
            with self.subTest(style=style):
                self.assertEqual(apply_markdown_style(base, [1], style), expected)

    def test_apply_markdown_style_strips_markers_and_renumbers(self) -> None:
        source = (
            "alpha\n"
            "\n"
            "beta\n"
            "gamma\n"
        )
        self.assertEqual(
            apply_markdown_style(source, [1, 2, 3, 4], "numbered"),
            "1. alpha\n\n2. beta\n3. gamma\n",
        )
        self.assertEqual(
            apply_markdown_style("intro\n1. one\n2. two\n", [2, 3], "numbered"),
            "intro\n1. one\n2. two\n",
        )

        marked = "# Old Title\n- **item**\n> `quoted`\n"
        self.assertEqual(
            apply_markdown_style(marked, [1, 2, 3], "plain"),
            "Old Title\nitem\nquoted\n",
        )
        self.assertEqual(
            apply_markdown_style(marked, [1], "bullet"),
            "- Old Title\n- **item**\n> `quoted`\n",
        )
        self.assertEqual(
            apply_markdown_style(marked, [2], "heading"),
            "# Old Title\n## item\n> `quoted`\n",
        )
        # Blank lines and missing selections leave text untouched.
        self.assertEqual(apply_markdown_style(source, [2], "bold"), source)
        self.assertEqual(apply_markdown_style(source, [], "bold"), source)
        self.assertEqual(apply_markdown_style("", [1], "bold"), "")

    def test_apply_markdown_style_codeblock_wraps_and_toggles(self) -> None:
        wrapped = apply_markdown_style("alpha\nbeta\ngamma\n", [1, 2], "codeblock")
        self.assertEqual(wrapped, "```\nalpha\nbeta\n```\ngamma\n")
        self.assertEqual(
            apply_markdown_style(wrapped, [1, 2, 3], "codeblock"),
            "alpha\nbeta\ngamma\n",
        )
        self.assertEqual(
            apply_markdown_style(wrapped, [2], "codeblock"),
            "alpha\nbeta\ngamma\n",
        )
        # Trailing newline structure is preserved when wrapping at the end.
        self.assertEqual(
            apply_markdown_style("alpha\nbeta", [2], "codeblock"),
            "alpha\n```\nbeta\n```",
        )

    def test_apply_markdown_style_is_idempotent_and_rejects_unknown(self) -> None:
        for key, _label, _tooltip in STYLE_SPECS:
            if key == "codeblock":
                continue
            with self.subTest(style=key):
                once = apply_markdown_style("some text\n", [1], key)
                twice = apply_markdown_style(once, [1], key)
                self.assertEqual(twice, once)
        with self.assertRaises(ValueError):
            apply_markdown_style("some text\n", [1], "bogus")

    def test_dense_suggestion_then_line_styles_round_trip(self) -> None:
        source = "Project Plan\nThis document explains the plan.\nGoals\n* one\n* two\n"
        suggested, _notes = suggest_markdown_structure(source, "txt")
        self.assertTrue(suggested.startswith("# Project Plan\n\n"))
        roles = [line.role for line in classify_markdown_lines(suggested)]
        self.assertEqual(roles[0], "title")
        self.assertIn("heading", roles)
        self.assertIn("bullet", roles)
        # Restyling a line to the same style keeps the suggestion stable.
        self.assertEqual(apply_markdown_style(suggested, [1], "title"), suggested)


if __name__ == "__main__":
    unittest.main()
