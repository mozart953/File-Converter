"""Plain-text helpers: decoding text files, TXT -> Markdown and Markdown -> TXT."""

from __future__ import annotations

import codecs
import re
from pathlib import Path

from markdown_it import MarkdownIt

_BR_RE = re.compile(r"<\s*br\s*/?\s*>", re.IGNORECASE)


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read_text_file(path: str | Path) -> str:
    """Read a text file, detecting common encodings (UTF-8/16, cp1252, latin-1)."""
    data = Path(path).read_bytes()
    if data.startswith(codecs.BOM_UTF8):
        text = data.decode("utf-8-sig")
    elif data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        text = data.decode("utf-16")
    elif data.startswith(codecs.BOM_UTF32_LE) or data.startswith(codecs.BOM_UTF32_BE):
        text = data.decode("utf-32")
    else:
        text = None
        for encoding in ("utf-8", "cp1252"):
            try:
                text = data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = data.decode("latin-1")
    return normalize_newlines(text)


def _markdown_parser() -> MarkdownIt:
    parser = MarkdownIt(
        "commonmark",
        {"html": True, "breaks": False, "linkify": False, "typographer": False},
    )
    return parser.enable(["table", "strikethrough"])


def txt_to_md(text: str) -> str:
    """TXT -> Markdown.

    Plain text is kept verbatim (line endings normalized, UTF-8 output) so no
    content is ever altered or escaped.
    """
    text = normalize_newlines(text)
    if not text.strip():
        return ""
    return text.rstrip("\n") + "\n"


# ---------------------------------------------------------------------------
# Markdown -> plain text
# ---------------------------------------------------------------------------


def _inline_to_text(children) -> str:
    """Flatten markdown-it inline tokens into readable plain text."""
    out: list[str] = []
    links: list[dict] = []

    for tok in children or []:
        t = tok.type
        if t in ("text", "text_special", "code_inline"):
            out.append(tok.content)
        elif t in ("softbreak", "hardbreak"):
            out.append("\n")
        elif t in (
            "strong_open",
            "strong_close",
            "em_open",
            "em_close",
            "s_open",
            "s_close",
        ):
            continue
        elif t == "link_open":
            links.append({"href": tok.attrGet("href") or "", "start": len(out)})
        elif t == "link_close":
            if not links:
                continue
            info = links.pop()
            inner = "".join(out[info["start"] :])
            href = info["href"]
            stripped = inner.strip()
            display_url = href[7:] if href.lower().startswith("mailto:") else href
            if (
                not href
                or href.startswith("#")
                or not stripped
                or stripped == display_url
            ):
                out[info["start"] :] = [inner] if inner else []
            else:
                lead = inner[: len(inner) - len(inner.lstrip())]
                trail = inner[len(inner.rstrip()) :]
                out[info["start"] :] = [f"{lead}{stripped} ({href}){trail}"]
        elif t == "image":
            alt = " ".join(_inline_to_text(tok.children).split())
            out.append(f"[Image: {alt}]" if alt else "[Image]")
        elif t == "html_inline":
            if _BR_RE.match(tok.content):
                out.append("\n")
        elif getattr(tok, "children", None):
            out.append(_inline_to_text(tok.children))

    return "".join(out)


def _format_plain_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    width = max(len(row) for row in rows)
    if width == 0:
        return ""
    grid = []
    for row in rows:
        cells = [" ".join(cell.split()).replace("\n", " ") for cell in row]
        cells += [""] * (width - len(cells))
        grid.append(cells)

    widths = [max(len(row[col]) for row in grid) for col in range(width)]
    lines: list[str] = []
    for index, row in enumerate(grid):
        lines.append(
            "  ".join(row[col].ljust(widths[col]) for col in range(width)).rstrip()
        )
        if index == 0:
            lines.append(
                "  ".join("-" * max(widths[col], 1) for col in range(width)).rstrip()
            )
    return "\n".join(lines)


def md_to_text(markdown_text: str) -> str:
    """Markdown -> plain text (syntax removed, structure preserved)."""
    tokens = _markdown_parser().parse(markdown_text)

    blocks: list[str] = []
    list_stack: list[dict] = []
    item_stack: list[dict] = []
    outer_list_buffer: list[str] | None = None
    quote_depth = 0
    table_stack: list[dict] = []

    def emit(text: str) -> None:
        nonlocal outer_list_buffer
        if not text:
            return
        if quote_depth > 0:
            indent = "    " * quote_depth
            text = "\n".join(
                (indent + line) if line.strip() else line for line in text.split("\n")
            )
        if outer_list_buffer is not None:
            outer_list_buffer.append(text)
        else:
            blocks.append(text)

    def emit_in_list_item(text: str) -> None:
        item = item_stack[-1]
        lines = text.split("\n")
        indent = item["indent"]
        continuation = indent + " " * (len(item["marker"]) + 1)
        if item["first"]:
            built = indent + item["marker"] + " " + lines[0]
            if len(lines) > 1:
                built += "\n" + "\n".join(continuation + ln for ln in lines[1:])
            item["first"] = False
        else:
            built = "\n" + "\n".join(continuation + ln for ln in lines)
        emit(built)

    for tok in tokens:
        t = tok.type

        if t == "inline":
            text = _inline_to_text(tok.children)
            top_table = table_stack[-1] if table_stack else None
            if top_table is not None and top_table["cell"] is not None:
                top_table["cell"].append(text)
            elif item_stack:
                emit_in_list_item(text.strip("\n"))
            else:
                emit(text.strip())
        elif t in ("bullet_list_open", "ordered_list_open"):
            ordered = t == "ordered_list_open"
            start = 1
            if ordered:
                try:
                    start = int(tok.attrGet("start") or 1)
                except (TypeError, ValueError):
                    start = 1
            list_stack.append({"ordered": ordered, "next": start})
            if len(list_stack) == 1:
                outer_list_buffer = []
        elif t in ("bullet_list_close", "ordered_list_close"):
            if list_stack:
                list_stack.pop()
            if not list_stack and outer_list_buffer is not None:
                buffer = outer_list_buffer
                outer_list_buffer = None
                if buffer:
                    blocks.append("\n".join(buffer))
        elif t == "list_item_open":
            ctx = list_stack[-1] if list_stack else {"ordered": False, "next": 1}
            if ctx["ordered"]:
                marker = f"{ctx['next']}."
                ctx["next"] += 1
            else:
                marker = "-"
            item_stack.append(
                {
                    "marker": marker,
                    "indent": "    " * max(len(list_stack) - 1, 0),
                    "first": True,
                }
            )
        elif t == "list_item_close":
            if item_stack:
                item_stack.pop()
        elif t == "blockquote_open":
            quote_depth += 1
        elif t == "blockquote_close":
            quote_depth = max(0, quote_depth - 1)
        elif t in ("fence", "code_block"):
            content = tok.content.rstrip("\n")
            if not content:
                continue
            if item_stack:
                item = item_stack[-1]
                continuation = item["indent"] + " " * (len(item["marker"]) + 1)
                text = "\n".join(
                    (continuation + line) if line else "" for line in content.split("\n")
                )
                if not item["first"]:
                    text = "\n" + text
                item["first"] = False
                emit(text)
            else:
                emit(content)
        elif t == "hr":
            emit("-" * 40)
        elif t == "html_block":
            # Raw HTML blocks are intentionally dropped from plain text.
            continue
        elif t == "table_open":
            table_stack.append({"rows": [], "row": None, "cell": None})
        elif t == "tr_open":
            if table_stack:
                table_stack[-1]["row"] = []
        elif t in ("th_open", "td_open"):
            if table_stack:
                table_stack[-1]["cell"] = []
        elif t in ("th_close", "td_close"):
            if table_stack:
                table = table_stack[-1]
                cell = table["cell"] or [""]
                row = table["row"] if table["row"] is not None else []
                row.append(" ".join("".join(cell).split()))
                table["row"] = row
                table["cell"] = None
        elif t == "tr_close":
            if table_stack:
                table = table_stack[-1]
                if table["row"] is not None:
                    table["rows"].append(table["row"])
                table["row"] = None
        elif t == "table_close":
            if table_stack:
                table = table_stack.pop()
                formatted = _format_plain_table(table["rows"])
                if formatted:
                    emit(formatted)
        # Other block wrappers (paragraph_open/close, heading_open/close,
        # thead/tbody open/close) need no special handling.

    content = "\n\n".join(block for block in blocks if block.strip())
    content = content.rstrip("\n")
    return content + "\n" if content else ""
