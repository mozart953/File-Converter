"""Offline, heuristic Markdown structure suggestions.

The rules are deterministic and local: no AI and no network access.  They
never invent or remove wording, they only:

* detect existing and implied structure (titles, headings, lists), whether
  or not the text is separated by blank lines or indented as a block,
* convert implied structure to Markdown headings/lists,
* tidy spacing so Markdown blocks render consistently, and
* classify / restyle individual lines for the line-by-line editor panel.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_ATX_RE = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)[ \t]*$")
_SETEXT_RE = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
_HR_RE = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_BLOCKQUOTE_RE = re.compile(r"^ {0,3}((?:>[ \t]*)+)(.*)$")
_BULLET_RE = re.compile(r"^([ \t]*)([-*+•●▪◦‣–—])[ \t]+(\S.*)$")
_ORDERED_RE = re.compile(r"^([ \t]*)(\d{1,3})[.)][ \t]+(\S.*)$")
_ORDERED_PAREN_RE = re.compile(r"^([ \t]*)\((\d{1,3})\)[ \t]+(\S.*)$")
_NUMBERED_RE = re.compile(r"^(\d{1,3}(?:\.\d{1,3})*)([.)])?[ \t]+(\S.*)$")
_ORDERED_SIBLING_RE = re.compile(r"^\d{1,3}[.)][ \t]+\S")
_TABLE_DELIM_RE = re.compile(
    r"^ {0,3}\|?[ \t]*:?-{3,}:?[ \t]*(?:\|[ \t]*:?-{3,}:?[ \t]*)+\|?[ \t]*$"
)

_CONNECTORS = {
    "a", "an", "the", "and", "but", "or", "nor", "for", "so", "yet", "of",
    "in", "on", "at", "by", "to", "from", "with", "as", "per", "via", "vs",
    "into", "onto", "over", "under", "between", "within", "without",
}

# Single ALL-CAPS words that are usually callouts/labels, not headings.
_CALLOUT_LABELS = {
    "NOTE", "TODO", "TIP", "WARNING", "IMPORTANT", "CAUTION", "DANGER",
    "INFO", "EXAMPLE", "OK", "YES", "NO", "TBD", "TBA", "PS",
}

_MARKDOWN_START_CHARS = "#>*_-+`~!|[<"


@dataclass
class _Token:
    kind: str
    lines: list[str]
    blank_before: bool = False


def _normalise_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _dedent_lines(lines: list[str]) -> list[str]:
    """Strip a shared leading indentation from non-blank lines.

    A uniformly indented document (for example text pasted from a fixed
    layout) is treated as having an outer margin, so heading and list
    detection sees the same structure as unindented text.  Relative
    indentation between lines is preserved.
    """
    widths: list[int] = []
    for line in lines:
        if not line.strip():
            continue
        stripped = line.lstrip(" \t")
        prefix = line[: len(line) - len(stripped)]
        widths.append(len(prefix.expandtabs(4)))
    if not widths:
        return lines
    margin = min(widths)
    if margin <= 0:
        return lines
    result: list[str] = []
    for line in lines:
        if not line.strip():
            result.append("")
            continue
        stripped = line.lstrip(" \t")
        prefix = line[: len(line) - len(stripped)]
        expanded = prefix.expandtabs(4)
        result.append(expanded[margin:] + stripped)
    return result


def _next_line_kind(lines: list[str], index: int, total: int) -> str:
    nxt_index = index + 1
    if nxt_index >= total:
        return "end"
    nxt = lines[nxt_index]
    if not nxt.strip():
        return "blank"
    if _FENCE_RE.match(nxt):
        return "code"
    if _is_table_start(lines, nxt_index):
        return "table"
    if _clean_atx(nxt) is not None:
        return "heading"
    if _is_hr(nxt):
        return "hr"
    if _blockquote_match(nxt):
        return "quote"
    if _list_match(nxt) is not None:
        return "list"
    return "text"


def _heading_boundary_ok(
    lines: list[str],
    index: int,
    prev_kind: str | None,
    pending_blank: bool,
    next_kind: str,
) -> bool:
    """Whether a title-like line sits where a heading can start.

    Unlike pure Markdown block parsing this also accepts dense text with no
    blank lines between blocks: after a sentence, or directly before a list.
    """
    if pending_blank or prev_kind is None:
        return True
    if prev_kind in {"quote", "code", "table", "hr"}:
        return True
    if prev_kind == "heading":
        # Two title-like lines in a row without a blank are ambiguous unless
        # the second one clearly introduces a list.
        return next_kind == "list"
    if index > 0 and _ends_sentence(lines[index - 1]):
        return True
    if prev_kind == "paragraph" and next_kind == "list":
        return True
    if prev_kind == "list" and next_kind in {"blank", "list"}:
        # A multi-word heading such as "Action Items" can follow a list
        # without a blank line, but a lone word like "Done" is left as text.
        return len(lines[index].strip().split()) >= 2
    return False


def _title_next_ok(
    lines: list[str], index: int, total: int, next_kind: str
) -> bool:
    if next_kind in {
        "blank", "end", "list", "quote", "code", "table", "hr", "heading",
    }:
        return True
    if next_kind == "text":
        nxt_raw = lines[index + 1]
        nxt = nxt_raw.strip()
        if not _plain_candidate(nxt_raw):
            return False
        # A lone capitalised word directly above body text is too ambiguous
        # without blank-line separation (e.g. "Hello\nworld").
        if len(lines[index].split()) < 2:
            return False
        # Do not turn a list of names/titles with no spacing into headings.
        if _title_case_phrase(nxt) or _all_caps_heading(nxt):
            return False
        return True
    return False


def _is_table_start(lines: list[str], index: int) -> bool:
    line = lines[index]
    if "|" not in line or index + 1 >= len(lines):
        return False
    return bool(_TABLE_DELIM_RE.match(lines[index + 1]))


def _is_table_row(line: str) -> bool:
    return "|" in line


def _can_be_setext_text(line: str) -> bool:
    stripped = line.strip()
    if not stripped or len(stripped) > 120:
        return False
    if "\t" in line[:4] or len(line) - len(line.lstrip(" ")) > 3:
        return False
    if _HR_RE.match(line) or _blockquote_match(line) or _list_match(line):
        return False
    return True


def _clean_atx(line: str) -> tuple[int, str] | None:
    match = _ATX_RE.match(line)
    if not match:
        return None
    level = len(match.group(1))
    content = match.group(2) or ""
    content = re.sub(r"[ \t]+#+[ \t]*$", "", content).strip()
    return level, content


def _is_hr(line: str) -> bool:
    return bool(_HR_RE.match(line))


def _blockquote_match(line: str):
    return _BLOCKQUOTE_RE.match(line)


def _list_match(line: str):
    bullet = _BULLET_RE.match(line)
    if bullet:
        return "bullet", bullet
    ordered = _ORDERED_RE.match(line)
    if ordered:
        return "ordered", ordered
    paren = _ORDERED_PAREN_RE.match(line)
    if paren:
        return "ordered", paren
    return None


def _all_caps_heading(text: str) -> bool:
    stripped = text.strip()
    if not stripped or len(stripped) > 80:
        return False
    if stripped[-1] in ".,;:!?":
        return False
    letters = [char for char in stripped if char.isalpha()]
    if len(letters) < 2:
        return False
    if not all(char.isupper() for char in letters):
        return False
    words = [word for word in stripped.split() if any(c.isalpha() for c in word)]
    if not words:
        return False
    if len(words) == 1:
        alpha = "".join(char for char in words[0] if char.isalpha())
        if len(alpha) < 4 or alpha.upper() in _CALLOUT_LABELS:
            return False
    return True


def _title_case_phrase(text: str) -> bool:
    stripped = text.strip()
    if not (1 <= len(stripped) <= 64):
        return False
    if stripped[-1] in ".,;:?!":
        return False
    if "](" in stripped or stripped.startswith("!"):
        return False
    words = stripped.split()
    if len(words) > 8:
        return False
    letters_total = sum(1 for char in stripped if char.isalpha())
    if letters_total < 2:
        return False
    if len(words) == 1:
        if letters_total < 4:
            return False
        # ALL-CAPS single words are handled by _all_caps_heading (which
        # filters out callout labels such as NOTE or TODO).
        if all(char.isupper() for char in stripped if char.isalpha()):
            return False

    significant = 0
    for index, raw_word in enumerate(words):
        core = raw_word.strip("\"'“”‘’()[]")
        if not core:
            return False
        letters = [char for char in core if char.isalpha()]
        if not letters:
            continue  # numbers and symbols like "2.0" or "&"
        first_index = next(i for i, char in enumerate(core) if char.isalpha())
        first = core[first_index]
        lowered = core.lower().strip(".")
        if index > 0 and lowered in _CONNECTORS:
            # Connectors may be lowercase or Capitalised mid-title.
            if not all(char.isupper() for char in letters):
                if not (first.isupper() and all(char.islower() for char in letters[1:])):
                    return False
            continue
        if not first.isupper():
            return False
        if not (
            all(char.islower() for char in letters[1:])
            or all(char.isupper() for char in letters)
        ):
            return False
        significant += 1
    return significant >= 1


def _sentence_heading_phrase(text: str) -> bool:
    """A capitalised, title-length phrase such as 'Getting started'."""
    stripped = text.strip()
    if not (1 <= len(stripped) <= 64):
        return False
    if stripped[-1] in ".,;:?!":
        return False
    words = stripped.split()
    if len(words) > 8:
        return False
    letters = [char for char in stripped if char.isalpha()]
    if len(letters) < 2:
        return False
    first_alpha = next((char for char in stripped if char.isalpha()), "")
    return first_alpha.isupper()


def _plain_candidate(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    first = stripped[0]
    if first in _MARKDOWN_START_CHARS:
        # Allow ordinary sentences that merely start with a dash-like
        # character only if they are not Markdown markers; lists and HRs
        # were already classified before this check.
        return False
    if "`" in stripped or "](" in stripped:
        return False
    return True


def _ends_sentence(line: str) -> bool:
    return line.rstrip().endswith((".", "!", "?", ":"))


def _next_nonblank_is_ordered(lines: list[str], index: int) -> bool:
    for candidate in lines[index + 1 :]:
        if not candidate.strip():
            continue
        return bool(_ORDERED_SIBLING_RE.match(candidate))
    return False


def _blank_needed(prev_kind: str | None, kind: str) -> bool:
    if prev_kind is None:
        return False
    if kind == "heading" or prev_kind == "heading":
        return True
    if kind in {"code", "table", "hr"} or prev_kind in {"code", "table", "hr"}:
        return True
    if prev_kind == kind:
        return False
    special = {"list", "quote", "cont"}
    if prev_kind in special or kind in special:
        if {prev_kind, kind} <= {"list", "cont"}:
            return False
        return True
    return False


def _normalise_blockquote(prefix: str, content: str) -> str:
    levels = prefix.count(">")
    content = content.strip()
    if not content:
        return " > ".join([">"] * levels) if levels > 1 else ">"
    return f"{'> ' * levels}{content}"


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    return singular if count == 1 else (plural or singular + "s")


def suggest_markdown_structure(
    markdown_text: str, source_format: str = "txt"
) -> tuple[str, list[str]]:
    """Return ``(suggested_markdown, notes)`` for the given preview Markdown.

    ``source_format`` is one of ``"txt"``, ``"md"`` or ``"docx"`` and is
    informational; the rules operate on the preview text itself.  When no
    improvement is found the original string is returned with no notes.
    """
    del source_format  # rules operate on the generated preview Markdown
    normalised = _normalise_newlines(markdown_text)
    if not normalised.strip():
        return markdown_text, []

    lines = _dedent_lines(normalised.split("\n"))
    total = len(lines)
    tokens: list[_Token] = []
    pending_blank = False
    heading_seen = False
    detected_headings = 0
    formatted_lists = 0
    index = 0

    def emit(kind: str, block_lines: list[str]) -> None:
        nonlocal pending_blank
        tokens.append(_Token(kind, block_lines, pending_blank))
        pending_blank = False

    def inferred_level() -> int:
        return 1 if not tokens and not heading_seen else 2

    def emit_heading(level: int, text: str, detected: bool = False) -> None:
        nonlocal heading_seen, detected_headings
        heading_seen = True
        if detected:
            detected_headings += 1
        line = "#" * level + (f" {text}" if text else "")
        emit("heading", [line])

    def at_block_boundary(raw_lines: list[str], line_index: int, prev_kind: str | None) -> bool:
        if pending_blank or not tokens:
            return True
        if prev_kind in {"heading", "list", "quote", "code", "table", "hr"}:
            return True
        return _ends_sentence(raw_lines[line_index - 1])

    while index < total:
        line = lines[index]
        if not line.strip():
            pending_blank = True
            index += 1
            continue

        prev_kind = tokens[-1].kind if tokens else None

        # Fenced code blocks are preserved verbatim and kept as one block.
        fence = _FENCE_RE.match(line)
        if fence:
            marker = fence.group(1)
            char = marker[0]
            min_len = len(marker)
            closing = re.compile(rf"^ {{0,3}}{re.escape(char)}{{{min_len},}}[ \t]*$")
            block = [line]
            index += 1
            while index < total:
                inner = lines[index]
                block.append(inner)
                index += 1
                if closing.match(inner):
                    break
            emit("code", block)
            continue

        # Pipe tables are preserved verbatim as one block.
        if _is_table_start(lines, index):
            block = []
            while index < total and lines[index].strip() and _is_table_row(lines[index]):
                block.append(lines[index].rstrip())
                index += 1
            emit("table", block)
            continue

        # Existing ATX heading: normalise spacing and closing hashes.
        atx = _clean_atx(line)
        if atx is not None:
            heading_seen = True
            level, content = atx
            emit("heading", ["#" * level + (f" {content}" if content else "")])
            index += 1
            continue

        # Setext heading: underlined title / section.
        if index + 1 < total and _can_be_setext_text(line):
            underline = _SETEXT_RE.match(lines[index + 1])
            if underline and len(underline.group(1)) >= 2:
                level = 1 if underline.group(1)[0] == "=" else 2
                emit_heading(level, line.strip())
                index += 2
                continue

        # Horizontal rule.
        if _is_hr(line):
            emit("hr", ["---"])
            index += 1
            continue

        # Blockquote.
        quote_match = _blockquote_match(line)
        if quote_match:
            emit("quote", [_normalise_blockquote(quote_match.group(1), quote_match.group(2))])
            index += 1
            continue

        indented = line[:1] in (" ", "\t")

        # Numbered heading vs ordered list.
        numbered = _NUMBERED_RE.match(line)
        if numbered:
            number, delimiter, content = numbered.groups()
            content = content.strip()
            boundary_ok = at_block_boundary(lines, index, prev_kind)
            looks_like_heading = (
                _all_caps_heading(content)
                or _title_case_phrase(content)
                or ("." in number and _sentence_heading_phrase(content))
            )
            if (
                prev_kind != "list"
                and boundary_ok
                and looks_like_heading
                and not _next_nonblank_is_ordered(lines, index)
            ):
                label = number + ("." if delimiter else "")
                emit_heading(inferred_level(), f"{label} {content}", detected=True)
                index += 1
                continue

        # Bullet and ordered lists (normalise markers, keep indentation).
        list_match = _list_match(line)
        if list_match is not None:
            kind, match = list_match
            if kind == "bullet":
                indent = match.group(1).replace("\t", "    ")
                normalised_line = f"{indent}- {match.group(3)}"
            elif match.re is _ORDERED_RE:
                indent = match.group(1).replace("\t", "    ")
                normalised_line = f"{indent}{match.group(2)}. {match.group(3)}"
            else:
                indent = match.group(1).replace("\t", "    ")
                normalised_line = f"{indent}{match.group(2)}. {match.group(3)}"
            if normalised_line != line.rstrip():
                formatted_lists += 1
            emit("list", [normalised_line])
            index += 1
            continue

        # Indented non-list text directly below a list stays a continuation.
        if indented and prev_kind in {"list", "cont"}:
            emit("cont", [line.rstrip()])
            index += 1
            continue

        # Inferred headings from plain lines (works with dense text too).
        if _plain_candidate(line):
            stripped = line.strip()
            next_kind = _next_line_kind(lines, index, total)
            boundary_ok = _heading_boundary_ok(
                lines, index, prev_kind, pending_blank, next_kind
            )
            if _all_caps_heading(stripped) and boundary_ok:
                emit_heading(inferred_level(), stripped, detected=True)
                index += 1
                continue
            if (
                _title_case_phrase(stripped)
                and boundary_ok
                and _title_next_ok(lines, index, total, next_kind)
            ):
                emit_heading(inferred_level(), stripped, detected=True)
                index += 1
                continue

        # Plain paragraph line.
        emit("paragraph", [line.rstrip()])
        index += 1

    out: list[str] = []
    previous_kind: str | None = None
    for token in tokens:
        if out:
            needs_blank = token.blank_before or _blank_needed(previous_kind, token.kind)
            if needs_blank and out[-1] != "":
                out.append("")
        out.extend(token.lines)
        previous_kind = token.kind
    while out and out[-1] == "":
        out.pop()
    result = ("\n".join(out) + "\n") if out else ""

    if result == markdown_text:
        return markdown_text, []
    # Do not create an edit solely to add a missing final newline when the
    # content is otherwise already clean; opening an unedited Markdown file
    # should not mark it as edited for an invisible end-of-file newline.
    if not normalised.endswith("\n") and result == normalised + "\n":
        return markdown_text, []

    notes: list[str] = []
    if detected_headings:
        notes.append(
            f"detected {detected_headings} {_plural(detected_headings, 'heading')}"
        )
    if formatted_lists:
        notes.append(
            f"formatted {formatted_lists} {_plural(formatted_lists, 'list item')}"
        )
    if not notes:
        notes.append("spacing and markers tidied")
    return result, notes


# --------------------------------------------------------------- line styles

ROLE_LABELS: dict[str, str] = {
    "title": "Title",
    "heading": "Heading",
    "subheading": "Subheading",
    "bold": "Bold",
    "italic": "Italic",
    "bullet": "Bullet",
    "numbered": "Numbered",
    "quote": "Quote",
    "code": "Code",
    "table": "Table",
    "rule": "Rule",
    "paragraph": "Text",
    "blank": "Blank",
}

STYLE_SPECS: tuple[tuple[str, str, str], ...] = (
    ("title", "Title", "Turn the selected line(s) into a level-1 heading: # Title"),
    ("heading", "Heading", "Turn the selected line(s) into a level-2 heading: ## Heading"),
    (
        "subheading",
        "Subheading",
        "Turn the selected line(s) into a level-3 heading: ### Subheading",
    ),
    ("bold", "Bold", "Wrap the selected line(s) in bold: **text**"),
    ("italic", "Italic", "Wrap the selected line(s) in italics: *text*"),
    ("code", "Code", "Wrap the selected line(s) as inline code: `code`"),
    ("bullet", "Bullet", "Turn the selected line(s) into a bullet list: - item"),
    ("numbered", "Numbered", "Turn the selected line(s) into a numbered list: 1. item"),
    ("quote", "Quote", "Turn the selected line(s) into a blockquote: > quote"),
    (
        "codeblock",
        "Code Block",
        "Wrap the selected line(s) in a fenced code block (or remove the fences)",
    ),
    ("plain", "Plain", "Remove Markdown heading, list, quote and inline markers"),
)

_STYLE_KEYS = frozenset(key for key, _label, _tooltip in STYLE_SPECS)


@dataclass(frozen=True)
class MarkdownLine:
    """One classified line of editor text (1-based line number)."""

    number: int
    text: str
    role: str
    label: str


def _classify_line_role(line: str) -> str:
    if not line.strip():
        return "blank"
    atx = _clean_atx(line)
    if atx is not None:
        level, _content = atx
        if level == 1:
            return "title"
        if level == 2:
            return "heading"
        return "subheading"
    if _is_hr(line):
        return "rule"
    if _blockquote_match(line):
        return "quote"
    list_match = _list_match(line)
    if list_match is not None:
        return "bullet" if list_match[0] == "bullet" else "numbered"
    stripped = line.strip()
    if re.fullmatch(r"\*\*(.+)\*\*", stripped) or re.fullmatch(
        r"__(.+)__", stripped
    ):
        return "bold"
    if re.fullmatch(r"\*(.+)\*", stripped) or re.fullmatch(r"_(.+)_", stripped):
        return "italic"
    if len(stripped) >= 3 and stripped.startswith("`") and stripped.endswith("`"):
        return "code"
    return "paragraph"


def classify_markdown_lines(text: str) -> list[MarkdownLine]:
    """Classify each line of ``text`` for the line-by-line style panel."""
    normalised = _normalise_newlines(text)
    if not normalised:
        return []
    lines = normalised.split("\n")
    total = len(lines)
    result: list[MarkdownLine] = []

    def add(index: int, role: str) -> None:
        line = lines[index]
        result.append(
            MarkdownLine(index + 1, line, role, ROLE_LABELS.get(role, role))
        )

    closing: re.Pattern[str] | None = None
    index = 0
    while index < total:
        line = lines[index]
        if closing is not None:
            add(index, "code")
            if closing.match(line):
                closing = None
            index += 1
            continue
        fence = _FENCE_RE.match(line)
        if fence:
            marker = fence.group(1)
            closing = re.compile(
                rf"^ {{0,3}}{re.escape(marker[0])}{{{len(marker)},}}[ \t]*$"
            )
            add(index, "code")
            index += 1
            continue
        if _is_table_start(lines, index):
            row = index
            while row < total and lines[row].strip() and _is_table_row(lines[row]):
                add(row, "table")
                row += 1
            index = row
            continue
        add(index, _classify_line_role(line))
        index += 1
    return result


def _strip_inline_wrappers(text: str) -> str:
    value = text.strip()
    while len(value) >= 2:
        if len(value) > 4 and value.startswith("**") and value.endswith("**"):
            value = value[2:-2].strip()
        elif len(value) > 4 and value.startswith("__") and value.endswith("__"):
            value = value[2:-2].strip()
        elif len(value) > 2 and value.startswith("*") and value.endswith("*"):
            value = value[1:-1].strip()
        elif len(value) > 2 and value.startswith("_") and value.endswith("_"):
            value = value[1:-1].strip()
        elif len(value) > 2 and value.startswith("`") and value.endswith("`"):
            value = value[1:-1].strip()
        else:
            break
    return value


def _strip_markdown_line(line: str) -> str:
    """Remove block markers (heading/list/quote) and inline wrappers."""
    value = line.strip()
    value = re.sub(r"^(?:>[ \t]*)+", "", value)
    heading = re.match(r"^#{1,6}[ \t]+(.*)$", value)
    if heading:
        value = re.sub(r"[ \t]+#+[ \t]*$", "", heading.group(1))
    bullet = re.match(
        r"^(?:[-*+•●▪◦‣–—]|\d{1,3}[.)]|\(\d{1,3}\))[ \t]+", value
    )
    if bullet:
        value = value[bullet.end() :]
    value = re.sub(r"^(?:>[ \t]*)+", "", value)
    return _strip_inline_wrappers(value)


def _fence_ranges(lines: list[str]) -> list[tuple[int, int | None]]:
    """Return ``(open_index, close_index_or_None)`` for fenced code blocks."""
    ranges: list[tuple[int, int | None]] = []
    index = 0
    total = len(lines)
    while index < total:
        match = _FENCE_RE.match(lines[index])
        if not match:
            index += 1
            continue
        marker = match.group(1)
        closing = re.compile(
            rf"^ {{0,3}}{re.escape(marker[0])}{{{len(marker)},}}[ \t]*$"
        )
        close: int | None = None
        probe = index + 1
        while probe < total:
            if closing.match(lines[probe]):
                close = probe
                break
            probe += 1
        ranges.append((index, close))
        index = (close + 1) if close is not None else total
    return ranges


def _apply_codeblock(lines: list[str], selected: list[int]) -> list[str]:
    indexes = {number - 1 for number in selected}
    for start, close in _fence_ranges(lines):
        block_end = close if close is not None else len(lines) - 1
        if indexes and all(start <= idx <= block_end for idx in indexes):
            remove = {start}
            if close is not None:
                remove.add(close)
            return [line for pos, line in enumerate(lines) if pos not in remove]
    first = selected[0] - 1
    last = selected[-1] - 1
    result = list(lines)
    result.insert(last + 1, "```")
    result.insert(first, "```")
    return result


_STYLE_FORMATTERS = {
    "title": lambda content: f"# {content}",
    "heading": lambda content: f"## {content}",
    "subheading": lambda content: f"### {content}",
    "bold": lambda content: f"**{content}**",
    "italic": lambda content: f"*{content}*",
    "code": lambda content: f"`{content}`",
    "bullet": lambda content: f"- {content}",
    "quote": lambda content: f"> {content}",
    "plain": lambda content: content,
}


def apply_markdown_style(
    text: str, line_numbers, style: str
) -> str:
    """Restyle the selected 1-based non-blank lines with one Markdown style.

    Existing block markers and whole-line inline wrappers are replaced, so
    applying the same style twice is idempotent (except ``codeblock``, which
    toggles the fences of a selected fenced block off).  Blank lines are
    ignored.  ``numbered`` renumbers the selected lines starting at 1.
    """
    if style not in _STYLE_KEYS:
        raise ValueError(f"Unknown Markdown style: {style!r}")
    normalised = _normalise_newlines(text)
    if not normalised:
        return text
    lines = normalised.split("\n")
    total = len(lines)
    selected_set: set[int] = set()
    for number in line_numbers:
        try:
            value = int(number)
        except (TypeError, ValueError):
            continue
        if 1 <= value <= total and lines[value - 1].strip():
            selected_set.add(value)
    if not selected_set:
        return text
    selected = sorted(selected_set)

    if style == "codeblock":
        result_lines = _apply_codeblock(lines, selected)
    else:
        result_lines = list(lines)
        contents: list[tuple[int, str]] = []
        for number in selected:
            content = _strip_markdown_line(lines[number - 1])
            if content:
                contents.append((number, content))
        if not contents:
            return text
        if style == "numbered":
            for counter, (number, content) in enumerate(contents, 1):
                result_lines[number - 1] = f"{counter}. {content}"
        else:
            formatter = _STYLE_FORMATTERS[style]
            for number, content in contents:
                result_lines[number - 1] = formatter(content)
    result = "\n".join(result_lines)
    if result == normalised:
        return text
    return result
