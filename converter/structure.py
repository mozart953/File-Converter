"""Offline, heuristic Markdown structure suggestions.

The rules are deterministic and local: no AI and no network access.  They
never invent or remove wording, they only:

* detect existing and implied structure (titles, headings, lists),
* convert implied structure to Markdown headings/lists, and
* tidy spacing so Markdown blocks render consistently.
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

    lines = normalised.split("\n")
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

        starts_indented = line[:1] in (" ", "\t")

        if starts_indented:
            list_match = _list_match(line)
            if list_match is not None:
                kind, match = list_match
                if kind == "bullet":
                    indent = match.group(1).replace("\t", "    ")
                    normalised_line = f"{indent}- {match.group(3)}"
                else:
                    if match.re is _ORDERED_RE:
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
            stripped = line.rstrip()
            if prev_kind in {"list", "cont"}:
                emit("cont", [stripped])
            else:
                emit("paragraph", [stripped])
            index += 1
            continue

        # Unindented numbered heading vs ordered list.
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

        # Inferred headings from plain lines.
        if _plain_candidate(line):
            stripped = line.strip()
            if _all_caps_heading(stripped) and at_block_boundary(lines, index, prev_kind):
                emit_heading(inferred_level(), stripped, detected=True)
                index += 1
                continue
            next_is_blank_or_end = index + 1 >= total or not lines[index + 1].strip()
            if (
                (pending_blank or not tokens)
                and next_is_blank_or_end
                and _title_case_phrase(stripped)
            ):
                emit_heading(inferred_level(), stripped, detected=True)
                index += 1
                continue

        # A tab/indented continuation was handled above; plain paragraph line.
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
