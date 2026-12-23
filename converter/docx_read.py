"""Word (.docx) -> Markdown conversion.

Walks the document body in order and emits readable CommonMark/GFM markdown:
headings, paragraphs, lists, links, inline formatting, tables, blockquotes,
code-styled paragraphs and embedded images (extracted beside the output file).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from docx import Document
from docx.document import Document as DocumentObject
from docx.oxml.ns import qn
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph

VML_IMAGEDATA = "{urn:schemas-microsoft-com:vml}imagedata"
OFFICE_RELID = "{urn:schemas-microsoft-com:office:office}relid"

_CONTENT_TYPE_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
    "image/tiff": ".tiff",
    "image/x-emf": ".emf",
    "image/x-wmf": ".wmf",
    "image/svg+xml": ".svg",
}

_INLINE_WRAPPERS = {
    qn("w:ins"),
    qn("w:smartTag"),
    qn("w:sdt"),
    qn("w:sdtContent"),
    qn("w:fldSimple"),
    qn("w:customXml"),
    qn("w:moveTo"),
    qn("w:dir"),
    qn("w:bdo"),
}

_RE_HEADING_START = re.compile(r"^(\s*)(#{1,6})(?=\s|$)")
_RE_BULLET_START = re.compile(r"^(\s*)([-+])(?=\s)")
_RE_QUOTE_START = re.compile(r"^(\s*)(>)(?=\s)")
_RE_ORDERED_START = re.compile(r"^(\s*)(\d{1,9})([.)])(?=\s)")
_RE_UNDERLINE_LINE = re.compile(r"^(\s*)([-=])\2{2,}\s*$")


@dataclass
class _ListInfo:
    ordered: bool
    level: int
    key: tuple
    start: int = 1


def _iter_block_items(parent):
    if isinstance(parent, DocumentObject):
        parent_elm = parent.element.body
    elif isinstance(parent, _Cell):
        parent_elm = parent._tc
    else:
        raise TypeError(f"Unsupported container: {type(parent)!r}")

    for child in parent_elm.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, parent)
        elif child.tag == qn("w:tbl"):
            yield Table(child, parent)


def _style_chain(style):
    seen: set[int] = set()
    while style is not None and id(style) not in seen:
        seen.add(id(style))
        yield style
        try:
            style = style.base_style
        except Exception:
            style = None


def _build_numbering_map(document) -> dict[tuple[str, str], dict]:
    """Map (numId, ilvl) -> {"ordered": bool, "start": int}."""
    result: dict[tuple[str, str], dict] = {}
    try:
        numbering = document.part.numbering_part.element
    except Exception:
        return result
    if numbering is None:
        return result

    abstract: dict[str, dict[str, dict]] = {}
    for abs_el in numbering.findall(qn("w:abstractNum")):
        abs_id = abs_el.get(qn("w:abstractNumId"))
        if abs_id is None:
            continue
        levels: dict[str, dict] = {}
        for lvl in abs_el.findall(qn("w:lvl")):
            ilvl = lvl.get(qn("w:ilvl")) or "0"
            fmt_el = lvl.find(qn("w:numFmt"))
            start_el = lvl.find(qn("w:start"))
            num_fmt = fmt_el.get(qn("w:val")) if fmt_el is not None else "decimal"
            try:
                start = int(start_el.get(qn("w:val"))) if start_el is not None else 1
            except (TypeError, ValueError):
                start = 1
            levels[ilvl] = {
                "ordered": num_fmt not in ("bullet", "none", None),
                "start": start,
            }
        abstract[abs_id] = levels

    for num_el in numbering.findall(qn("w:num")):
        num_id = num_el.get(qn("w:numId"))
        abs_ref = num_el.find(qn("w:abstractNumId"))
        if num_id is None or abs_ref is None:
            continue
        levels = dict(abstract.get(abs_ref.get(qn("w:val")), {}))
        for override in num_el.findall(qn("w:lvlOverride")):
            ilvl = override.get(qn("w:ilvl")) or "0"
            start_ov = override.find(qn("w:startOverride"))
            if start_ov is None:
                continue
            try:
                start = int(start_ov.get(qn("w:val")))
            except (TypeError, ValueError):
                continue
            base = levels.get(ilvl, {"ordered": True, "start": 1})
            levels[ilvl] = {**base, "start": start}
        for ilvl, info in levels.items():
            result[(num_id, ilvl)] = info
    return result


def _escape_md(text: str) -> str:
    text = text.replace("\\", "\\\\")
    text = re.sub(r"([`*\[\]<>~])", r"\\\1", text)
    # Intraword underscores are safe in CommonMark; escape only boundary ones.
    text = re.sub(r"(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])", r"\\_", text)
    return text


def _escape_alt(text: str) -> str:
    text = " ".join((text or "").split())
    return text.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


def _escape_block_starts(text: str) -> str:
    lines = text.split("\n")
    out: list[str] = []
    for line in lines:
        # Setext underline / thematic break made only of - or =
        if _RE_UNDERLINE_LINE.match(line):
            stripped = line.lstrip()
            indent = line[: len(line) - len(stripped)]
            line = indent + "\\" + stripped
        elif _RE_HEADING_START.match(line) or _RE_BULLET_START.match(line) or _RE_QUOTE_START.match(line):
            stripped = line.lstrip()
            indent = line[: len(line) - len(stripped)]
            line = indent + "\\" + stripped
        else:
            m = _RE_ORDERED_START.match(line)
            if m:
                cut = len(m.group(1)) + len(m.group(2))
                line = line[:cut] + "\\" + line[cut:]
        out.append(line)
    return "\n".join(out)


def _code_span(text: str) -> str:
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * (longest + 1)
    needs_pad = (
        text.startswith("`")
        or text.endswith("`")
        or (text.startswith(" ") and text.endswith(" ") and text.strip() != "")
    )
    pad = " " if needs_pad else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _format_text(text: str, fmt: tuple[bool, bool, bool, bool], ignore_bold: bool = False) -> str:
    """Apply markdown inline markers to a same-formatted text chunk."""
    if not text:
        return ""
    bold, italic, strike, code = fmt
    if ignore_bold:
        bold = False
    if not any((bold, italic, strike, code)):
        return _escape_md(text)

    m = re.match(r"^(\s*)(.*?)(\s*)$", text, re.S)
    lead, core, trail = m.groups()
    if not core:
        return text

    core_md = _code_span(core) if code else _escape_md(core)
    if bold and italic:
        core_md = f"***{core_md}***"
    elif bold:
        core_md = f"**{core_md}**"
    elif italic:
        core_md = f"*{core_md}*"
    if strike:
        core_md = f"~~{core_md}~~"
    return lead + core_md + trail


class _ImageExporter:
    def __init__(self, document, assets_dir: Path | None, warnings: list[str]):
        self.document = document
        self.assets_dir = assets_dir
        self.warnings = warnings
        self.counter = 0

    def export(self, rid: str | None, alt: str) -> str | None:
        if not rid:
            return None
        try:
            part = self.document.part.related_parts[rid]
        except Exception:
            self.warnings.append("An embedded image could not be read and was skipped.")
            return None
        blob = getattr(part, "blob", None)
        if blob is None:
            return None
        partname = Path(str(getattr(part, "partname", "image")))
        ext = partname.suffix.lower() or _CONTENT_TYPE_EXT.get(getattr(part, "content_type", ""), ".bin")

        if self.assets_dir is None:
            self.counter += 1
            filename = f"image{self.counter}{ext}"
        else:
            try:
                self.assets_dir.mkdir(parents=True, exist_ok=True)
                while True:
                    self.counter += 1
                    filename = f"image{self.counter}{ext}"
                    target = self.assets_dir / filename
                    if not target.exists():
                        break
                target.write_bytes(blob)
            except OSError as exc:
                self.warnings.append(f"Could not save an embedded image: {exc}")
                return None

        rel = quote(f"{self.assets_dir.name}/{filename}" if self.assets_dir is not None else filename, safe="/")
        return f"![{_escape_alt(alt)}]({rel})"


class _MarkdownRenderer:
    def __init__(
        self,
        document,
        images: _ImageExporter,
        numbering: dict,
        warnings: list[str],
        ignore_bold: bool = False,
    ):
        self.document = document
        self.images = images
        self.numbering = numbering
        self.warnings = warnings
        self.ignore_bold = ignore_bold

        self.lines: list[str] = []
        self.in_list = False
        self.list_outer_key: tuple | None = None
        self.list_counters: dict[tuple, int] = {}

    # -- block writer -----------------------------------------------------
    def render_container(self, parent) -> str:
        for block in _iter_block_items(parent):
            if isinstance(block, Paragraph):
                self._paragraph(block)
            elif isinstance(block, Table):
                self._table(block)
        content = "\n".join(self.lines).rstrip()
        return content + "\n" if content else ""

    def _separate(self) -> None:
        if self.lines and self.lines[-1] != "":
            self.lines.append("")

    def block(self, text: str) -> None:
        text = text.strip("\n")
        if not text:
            return
        self.in_list = False
        self.list_outer_key = None
        self._separate()
        self.lines.extend(text.split("\n"))

    def list_line(self, text: str) -> None:
        if not self.in_list:
            self._separate()
            self.in_list = True
        self.lines.append(text)

    def _reset_style_counters(self) -> None:
        self.list_counters = {
            key: value for key, value in self.list_counters.items() if key[0][0] != "style"
        }

    # -- style helpers ----------------------------------------------------
    def _safe_style(self, paragraph: Paragraph):
        try:
            return paragraph.style
        except Exception:
            return None

    def _style_names(self, paragraph: Paragraph) -> list[str]:
        names = []
        for style in _style_chain(self._safe_style(paragraph)):
            name = (getattr(style, "name", "") or "").strip().lower()
            if name:
                names.append(name)
        return names

    def _list_info(self, paragraph: Paragraph) -> _ListInfo | None:
        pPr = paragraph._p.pPr
        num_id = None
        ilvl = 0
        if pPr is not None:
            numPr = pPr.numPr
            if numPr is not None:
                if numPr.numId is not None:
                    num_id = str(numPr.numId.val)
                if numPr.ilvl is not None:
                    ilvl = int(numPr.ilvl.val)

        style_names = self._style_names(paragraph)
        if num_id not in (None, "0"):
            info = self.numbering.get((num_id, str(ilvl)))
            if info is not None:
                return _ListInfo(info["ordered"], ilvl + 1, ("num", num_id), info["start"])
            ordered = any("number" in name for name in style_names)
            return _ListInfo(ordered, ilvl + 1, ("num", num_id), 1)

        for name in style_names:
            m = re.match(r"^list (bullet|number)(?: (\d+))?$", name)
            if m:
                level = int(m.group(2)) if m.group(2) else 1
                return _ListInfo(m.group(1) == "number", level, ("style", name), 1)
        return None

    def _heading_level(self, paragraph: Paragraph, is_list: bool) -> int | None:
        for style in _style_chain(self._safe_style(paragraph)):
            name = (getattr(style, "name", "") or "").strip().lower()
            if name == "title":
                return 1
            m = re.match(r"heading\s*(\d+)$", name)
            if m:
                return max(1, min(6, int(m.group(1))))
            style_id = (getattr(style, "style_id", "") or "").lower()
            m = re.match(r"heading(\d+)$", style_id)
            if m:
                return max(1, min(6, int(m.group(1))))

        if not is_list and paragraph._p.pPr is not None:
            outline = paragraph._p.pPr.find(qn("w:outlineLvl"))
            if outline is not None:
                try:
                    value = int(outline.get(qn("w:val")))
                except (TypeError, ValueError):
                    return None
                if 0 <= value <= 5:
                    return value + 1
        return None

    # -- paragraphs -------------------------------------------------------
    def _paragraph(self, paragraph: Paragraph) -> None:
        style_names = self._style_names(paragraph)
        list_info = self._list_info(paragraph)
        heading = self._heading_level(paragraph, list_info is not None)

        is_code_style = any(
            name in ("code", "code block", "source code", "html code", "preformatted text")
            or name.endswith(" source code")
            for name in style_names
        )
        if is_code_style and heading is None and list_info is None:
            raw = self._plain_text(paragraph).rstrip("\n")
            if raw.strip():
                self.block("```\n" + raw + "\n```")
            return

        text = self._inline(paragraph).strip()
        if not text:
            return

        if heading is not None:
            single = " ".join(
                part.strip() for part in text.replace("\\\n", "\n").split("\n") if part.strip()
            )
            self.block("#" * heading + " " + single)
            return

        if list_info is not None:
            self._list_paragraph(text, list_info)
            return

        self._reset_style_counters()
        is_quote = any(name in ("quote", "intense quote", "block quote", "pull quote") for name in style_names)
        text = _escape_block_starts(text)
        if is_quote:
            quoted = "\n".join(("> " + line) if line else ">" for line in text.split("\n"))
            self.block(quoted)
        else:
            self.block(text)

    def _list_paragraph(self, text: str, info: _ListInfo) -> None:
        counters = self.list_counters
        for key in [k for k in counters if k[0] == info.key and k[1] > info.level]:
            del counters[key]

        if info.ordered:
            current = counters.get((info.key, info.level), info.start - 1) + 1
            counters[(info.key, info.level)] = current
            marker = f"{current}. "
        else:
            marker = "- "

        indent = "    " * max(info.level - 1, 0)
        prefix = indent + marker
        if info.level == 1:
            if not self.in_list:
                self._separate()
                self.in_list = True
                self.list_outer_key = info.key
            elif self.list_outer_key != info.key:
                # A different top-level list directly after the previous one
                # (e.g. bullets then numbers) needs a separating blank line.
                self._separate()
                self.list_outer_key = info.key
        continuation = " " * len(prefix)
        body = _escape_block_starts(text).replace("\n", "\n" + continuation)
        self.list_line(prefix + body)

    # -- inline -----------------------------------------------------------
    def _plain_text(self, paragraph: Paragraph) -> str:
        parts: list[str] = []
        for node in paragraph._p.iter():
            tag = node.tag
            if tag == qn("w:t"):
                parts.append(node.text or "")
            elif tag == qn("w:tab"):
                parts.append("\t")
            elif tag in (qn("w:br"), qn("w:cr")):
                parts.append("\n")
        return "".join(parts)

    def _run_format(self, r) -> tuple[bool, bool, bool, bool]:
        rPr = r.find(qn("w:rPr"))

        def flag(tag: str) -> bool:
            if rPr is None:
                return False
            el = rPr.find(qn(tag))
            if el is None:
                return False
            return el.get(qn("w:val")) not in ("0", "false", "off")

        bold = flag("w:b") or flag("w:bCs")
        italic = flag("w:i") or flag("w:iCs")
        strike = flag("w:strike") or flag("w:dstrike")
        code = False
        if rPr is not None:
            rstyle = rPr.find(qn("w:rStyle"))
            if rstyle is not None:
                val = (rstyle.get(qn("w:val")) or "").lower()
                if val == "strong":
                    bold = True
                elif val == "emphasis":
                    italic = True
                if "code" in val:
                    code = True
        return bold, italic, strike, code

    def _drawing_events(self, drawing) -> list[tuple]:
        alt = ""
        doc_pr = drawing.find(".//" + qn("wp:docPr"))
        if doc_pr is not None:
            alt = doc_pr.get("descr") or doc_pr.get("title") or ""
        events: list[tuple] = []
        blips = drawing.findall(".//" + qn("a:blip"))
        for blip in blips:
            rid = blip.get(qn("r:embed")) or blip.get(qn("r:link"))
            md = self.images.export(rid, alt)
            events.append(("image", md if md is not None else f"![{_escape_alt(alt)}](image)"))
        return events

    def _pict_events(self, pict) -> list[tuple]:
        events: list[tuple] = []
        for imagedata in pict.findall(".//" + VML_IMAGEDATA):
            rid = imagedata.get(qn("r:id")) or imagedata.get(OFFICE_RELID)
            alt = imagedata.get("alt") or ""
            if not alt:
                shape = pict.find(".//{urn:schemas-microsoft-com:vml}shape")
                if shape is not None:
                    alt = shape.get("alt") or ""
            md = self.images.export(rid, alt)
            events.append(("image", md if md is not None else f"![{_escape_alt(alt)}](image)"))
        return events

    def _run_events(self, r) -> list[tuple]:
        fmt = self._run_format(r)
        events: list[tuple] = []
        for child in r.iterchildren():
            tag = child.tag
            if tag == qn("w:t"):
                events.append(("text", child.text or "", fmt))
            elif tag == qn("w:tab"):
                events.append(("text", " ", fmt))
            elif tag in (qn("w:br"), qn("w:cr")):
                events.append(("break",))
            elif tag == qn("w:noBreakHyphen"):
                events.append(("text", "-", fmt))
            elif tag == qn("w:drawing"):
                events.extend(self._drawing_events(child))
            elif tag == qn("w:pict"):
                events.extend(self._pict_events(child))
        return events

    def _container_events(self, element, paragraph: Paragraph) -> list[tuple]:
        events: list[tuple] = []
        for child in element.iterchildren():
            if child.tag == qn("w:r"):
                events.extend(self._run_events(child))
            elif child.tag == qn("w:hyperlink"):
                md = self._hyperlink_md(child, paragraph)
                if md:
                    events.append(("raw", md))
            elif child.tag in _INLINE_WRAPPERS:
                events.extend(self._container_events(child, paragraph))
        return events

    def _hyperlink_md(self, element, paragraph: Paragraph) -> str:
        events = self._container_events(element, paragraph)
        inner = self._events_to_md(events).strip()
        if not inner:
            return ""
        rid = element.get(qn("r:id"))
        anchor = element.get(qn("w:anchor"))
        url = ""
        if rid:
            try:
                url = paragraph.part.rels[rid].target_ref or ""
            except Exception:
                url = ""
        if not url:
            return inner if anchor else inner
        dest = f"<{url}>" if re.search(r"[\s()<>]", url) else url
        return f"[{inner}]({dest})"

    def _events_to_md(self, events: list[tuple]) -> str:
        pieces: list[str] = []
        buf: list[str] = []
        buf_fmt: tuple | None = None

        def flush() -> None:
            nonlocal buf, buf_fmt
            if buf:
                pieces.append(_format_text("".join(buf), buf_fmt, ignore_bold=self.ignore_bold))
                buf = []
                buf_fmt = None

        for event in events:
            kind = event[0]
            if kind == "text":
                _, text, fmt = event
                if not text:
                    continue
                if buf_fmt is None:
                    buf_fmt = fmt
                if fmt == buf_fmt:
                    buf.append(text)
                else:
                    flush()
                    buf_fmt = fmt
                    buf.append(text)
            elif kind == "break":
                flush()
                pieces.append("\\\n")
            elif kind == "image":
                flush()
                pieces.append(event[1])
            elif kind == "raw":
                flush()
                pieces.append(event[1])
        flush()
        return "".join(pieces)

    def _inline(self, paragraph: Paragraph) -> str:
        events: list[tuple] = []
        for child in paragraph._p.iterchildren():
            tag = child.tag
            if tag == qn("w:r"):
                events.extend(self._run_events(child))
            elif tag == qn("w:hyperlink"):
                md = self._hyperlink_md(child, paragraph)
                if md:
                    events.append(("raw", md))
            elif tag in _INLINE_WRAPPERS:
                events.extend(self._container_events(child, paragraph))
        return self._events_to_md(events)

    # -- tables -----------------------------------------------------------
    def _render_cell(self, cell: _Cell, ignore_bold: bool = False) -> str:
        sub = _MarkdownRenderer(
            self.document, self.images, self.numbering, self.warnings, ignore_bold=ignore_bold
        )
        try:
            return sub.render_container(cell)
        except Exception as exc:
            self.warnings.append(f"Could not fully convert a table cell: {exc}")
            return _escape_md(cell.text or "")

    def _table(self, table: Table) -> None:
        rows: list[list[str]] = []
        try:
            table_rows = list(table.rows)
        except Exception:
            table_rows = []
        for row_index, row in enumerate(table_rows):
            cells_md: list[str] = []
            seen: set[int] = set()
            try:
                row_cells = list(row.cells)
            except Exception:
                row_cells = []
            for cell in row_cells:
                key = id(cell._tc)
                if key in seen:
                    continue
                seen.add(key)
                # Markdown header cells are bold by definition, so drop the
                # direct bold formatting Word applies to a header row.
                cell_md = self._render_cell(cell, ignore_bold=(row_index == 0)).strip()
                cell_md = re.sub(r"\\\n", "<br>", cell_md)
                cell_md = re.sub(r"\n+", "<br>", cell_md).replace("|", "\\|")
                cells_md.append(cell_md)
            if cells_md:
                rows.append(cells_md)
        if not rows:
            return
        ncols = max(len(row) for row in rows)
        if ncols == 0:
            return
        normalized = [row + [""] * (ncols - len(row)) for row in rows]

        lines = [
            "| " + " | ".join(normalized[0]) + " |",
            "| " + " | ".join(["---"] * ncols) + " |",
        ]
        for row in normalized[1:]:
            lines.append("| " + " | ".join(row) + " |")
        self.block("\n".join(lines))


def docx_to_markdown(source: str | Path, assets_dir: str | Path | None = None) -> tuple[str, list[str]]:
    """Convert a .docx file to markdown.

    Returns (markdown, warnings). When ``assets_dir`` is provided, embedded
    images are written there and linked relatively from the markdown.
    """
    document = Document(str(source))
    warnings: list[str] = []
    images = _ImageExporter(document, Path(assets_dir) if assets_dir is not None else None, warnings)
    numbering = _build_numbering_map(document)
    renderer = _MarkdownRenderer(document, images, numbering, warnings)
    return renderer.render_container(document), warnings
