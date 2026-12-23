"""Create Word (.docx) documents from Markdown or plain text."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.image.image import Image as DocxImage
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Emu, Inches, Pt, RGBColor
from markdown_it import MarkdownIt

# Schema order helpers: Word is strict about child element order inside pPr/rPr/tcPr.
_PPR_AFTER_PBDR = (
    "w:shd",
    "w:tabs",
    "w:suppressAutoHyphens",
    "w:kinsoku",
    "w:wordWrap",
    "w:overflowPunct",
    "w:topLinePunct",
    "w:autoSpaceDE",
    "w:autoSpaceDN",
    "w:bidi",
    "w:adjustRightInd",
    "w:snapToGrid",
    "w:spacing",
    "w:ind",
    "w:contextualSpacing",
    "w:mirrorIndents",
    "w:suppressOverlap",
    "w:jc",
    "w:textDirection",
    "w:textAlignment",
    "w:textboxTightWrap",
    "w:outlineLvl",
    "w:divId",
    "w:cnfStyle",
    "w:rPr",
    "w:sectPr",
    "w:pPrChange",
)
_PPR_AFTER_SHD = _PPR_AFTER_PBDR[1:]
_RPR_AFTER_SHD = (
    "w:fitText",
    "w:vertAlign",
    "w:rtl",
    "w:cs",
    "w:em",
    "w:lang",
    "w:eastAsianLayout",
    "w:specVanish",
    "w:oMath",
)
_TCPR_AFTER_SHD = (
    "w:noWrap",
    "w:tcMar",
    "w:textDirection",
    "w:tcFitText",
    "w:vAlign",
    "w:hideMark",
    "w:headers",
    "w:cellIns",
    "w:cellDel",
    "w:cellMerge",
    "w:tcPrChange",
)

_LINK_COLOR = RGBColor(0x05, 0x63, 0xC1)
_CODE_FONT = "Consolas"
_HTML_TAG_RE = re.compile(r"^<\s*(/?)\s*([a-zA-Z0-9]+)")
_REMOTE_SCHEME_RE = re.compile(r"^(?:https?|ftp|data):", re.IGNORECASE)
_ALIGN_RE = re.compile(r"text-align\s*:\s*(left|right|center)", re.IGNORECASE)


def _insert_before(parent, child, successors: tuple[str, ...]):
    # insert_element_before expects prefix-style tag names (e.g. "w:shd").
    parent.insert_element_before(child, *successors)
    return child


def _shade_run(run, fill: str) -> None:
    rPr = run._element.get_or_add_rPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    _insert_before(rPr, shd, _RPR_AFTER_SHD)


def _shade_cell(cell, fill: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    _insert_before(tcPr, shd, _TCPR_AFTER_SHD)


def _markdown_parser() -> MarkdownIt:
    parser = MarkdownIt(
        "commonmark",
        {"html": True, "breaks": False, "linkify": False, "typographer": False},
    )
    return parser.enable(["table", "strikethrough"])


def _format_code_font(run) -> None:
    run.font.name = _CODE_FONT
    run.font.size = Pt(9.5)
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.rFonts
    if rFonts is not None:
        rFonts.set(qn("w:eastAsia"), _CODE_FONT)
        rFonts.set(qn("w:cs"), _CODE_FONT)


class _MarkdownToDocx:
    def __init__(self, source_dir: Path, doc: Document | None = None):
        self.source_dir = source_dir
        self.doc = doc if doc is not None else Document()
        self.warnings: list[str] = []

        section = self.doc.sections[0]
        self.max_width = int(section.page_width - section.left_margin - section.right_margin)
        self.max_height = int(section.page_height - section.top_margin - section.bottom_margin)

        self.list_stack: list[dict] = []
        self.item_stack: list[dict] = []
        self.quote_depth = 0
        self.table_stack: list[dict] = []
        self.current_para = None

        # Ordered lists get real Word numbering: one shared multi-level
        # abstract definition plus a fresh w:num per list so numbering
        # restarts correctly and honours custom start values.
        self._numbering_el = None
        self._ordered_abstract_id: int | None = None
        self._next_num_id: int | None = None

        # Custom Word styles for code (also lets DOCX -> MD detect code again).
        self._code_char_style = None
        self._code_block_style = None

    def _ensure_code_char_style(self):
        if self._code_char_style is None:
            try:
                style = self.doc.styles["Code Char"]
            except KeyError:
                style = self.doc.styles.add_style("Code Char", WD_STYLE_TYPE.CHARACTER)
                style.font.name = _CODE_FONT
                style.font.size = Pt(9.5)
                try:
                    rPr = style.element.get_or_add_rPr()
                    rFonts = rPr.rFonts
                    if rFonts is not None:
                        rFonts.set(qn("w:eastAsia"), _CODE_FONT)
                        rFonts.set(qn("w:cs"), _CODE_FONT)
                except Exception:
                    pass
            self._code_char_style = style
        return self._code_char_style

    def _ensure_code_block_style(self):
        if self._code_block_style is None:
            try:
                style = self.doc.styles["Code Block"]
            except KeyError:
                style = self.doc.styles.add_style("Code Block", WD_STYLE_TYPE.PARAGRAPH)
                style.base_style = self.doc.styles["Normal"]
                style.font.name = _CODE_FONT
                style.font.size = Pt(9.5)
                fmt = style.paragraph_format
                fmt.space_before = Pt(4)
                fmt.space_after = Pt(10)
                fmt.line_spacing = 1.0
                fmt.left_indent = Inches(0.15)
                fmt.right_indent = Inches(0.15)
                pPr = style.element.get_or_add_pPr()
                border = OxmlElement("w:pBdr")
                for side in ("top", "left", "bottom", "right"):
                    el = OxmlElement(f"w:{side}")
                    el.set(qn("w:val"), "single")
                    el.set(qn("w:sz"), "4")
                    el.set(qn("w:space"), "6")
                    el.set(qn("w:color"), "D9DEE8")
                    border.append(el)
                _insert_before(pPr, border, _PPR_AFTER_PBDR)
                shade = OxmlElement("w:shd")
                shade.set(qn("w:val"), "clear")
                shade.set(qn("w:color"), "auto")
                shade.set(qn("w:fill"), "F6F8FA")
                _insert_before(pPr, shade, _PPR_AFTER_SHD)
            self._code_block_style = style
        return self._code_block_style

    # -- ordered-list numbering ------------------------------------------
    def _ensure_ordered_numbering(self) -> None:
        if self._numbering_el is not None:
            return
        numbering = self.doc.part.numbering_part.element

        abs_ids: list[int] = []
        for el in numbering.findall(qn("w:abstractNum")):
            try:
                abs_ids.append(int(el.get(qn("w:abstractNumId"))))
            except (TypeError, ValueError):
                pass
        num_ids: list[int] = []
        for el in numbering.findall(qn("w:num")):
            try:
                num_ids.append(int(el.get(qn("w:numId"))))
            except (TypeError, ValueError):
                pass

        self._ordered_abstract_id = max(abs_ids, default=-1) + 1
        self._next_num_id = max(num_ids, default=0) + 1

        abstract = parse_xml(
            f'<w:abstractNum {nsdecls("w")} w:abstractNumId="{self._ordered_abstract_id}">'
            '<w:multiLevelType w:val="hybridMultilevel"/>'
            "</w:abstractNum>"
        )
        for ilvl in range(9):
            left = 720 * (ilvl + 1)
            level_el = parse_xml(
                f'<w:lvl {nsdecls("w")} w:ilvl="{ilvl}">'
                '<w:start w:val="1"/>'
                '<w:numFmt w:val="decimal"/>'
                f'<w:lvlText w:val="%{ilvl + 1}."/>'
                '<w:lvlJc w:val="left"/>'
                f'<w:pPr><w:tabs><w:tab w:val="num" w:pos="{left}"/></w:tabs>'
                f'<w:ind w:left="{left}" w:hanging="360"/></w:pPr>'
                "</w:lvl>"
            )
            abstract.append(level_el)

        # Schema order: every w:abstractNum must precede every w:num.
        first_num = numbering.find(qn("w:num"))
        if first_num is not None:
            first_num.addprevious(abstract)
        else:
            numbering.append(abstract)
        self._numbering_el = numbering

    def _create_ordered_num(self, level: int, start: int) -> int:
        self._ensure_ordered_numbering()
        assert self._numbering_el is not None and self._next_num_id is not None
        num_id = self._next_num_id
        self._next_num_id += 1
        ilvl = max(0, min(level - 1, 8))
        num_el = parse_xml(
            f'<w:num {nsdecls("w")} w:numId="{num_id}">'
            f'<w:abstractNumId w:val="{self._ordered_abstract_id}"/>'
            "</w:num>"
        )
        if start != 1:
            clamped = min(max(start, 0), 999_999_999)
            num_el.append(
                parse_xml(
                    f'<w:lvlOverride {nsdecls("w")} w:ilvl="{ilvl}">'
                    f'<w:startOverride w:val="{clamped}"/>'
                    "</w:lvlOverride>"
                )
            )
        self._numbering_el.append(num_el)
        return num_id

    # -- public API -------------------------------------------------------
    def render(self, markdown_text: str) -> list[str]:
        tokens = _markdown_parser().parse(markdown_text)
        for tok in tokens:
            self._handle_token(tok)
        self._finalize()
        return self.warnings

    def _handle_token(self, tok) -> None:
        t = tok.type

        if t == "heading_open":
            level = int(tok.tag[1]) if tok.tag[1:].isdigit() else 1
            style = f"Heading {min(max(level, 1), 6)}"
            try:
                self.current_para = self.doc.add_paragraph(style=style)
            except KeyError:
                self.current_para = self.doc.add_paragraph()
        elif t == "heading_close":
            self.current_para = None
        elif t == "paragraph_open":
            if self.table_stack:
                return
            if self.item_stack and self.item_stack[-1]["para"] is None:
                para = self._new_list_paragraph()
                self.item_stack[-1]["para"] = para
                self.current_para = para
            elif self.item_stack:
                para = self.doc.add_paragraph()
                para.paragraph_format.left_indent = Inches(0.5 * len(self.list_stack))
                self.current_para = para
            elif self.quote_depth > 0:
                self.current_para = self.doc.add_paragraph(style="Quote")
            else:
                self.current_para = self.doc.add_paragraph()
        elif t == "paragraph_close":
            self.current_para = None
        elif t == "inline":
            if self.table_stack and self.table_stack[-1]["cell"] is not None:
                self.table_stack[-1]["cell"]["tokens"].append(tok)
            elif self.current_para is not None:
                self._write_inline(self.current_para, tok.children)
        elif t == "bullet_list_open":
            self.list_stack.append({"ordered": False, "num_id": None})
        elif t == "ordered_list_open":
            try:
                start = int(tok.attrGet("start") or 1)
            except (TypeError, ValueError):
                start = 1
            level = len(self.list_stack) + 1
            num_id = self._create_ordered_num(level, start)
            self.list_stack.append({"ordered": True, "num_id": num_id})
        elif t in ("bullet_list_close", "ordered_list_close"):
            if self.list_stack:
                self.list_stack.pop()
        elif t == "list_item_open":
            self.item_stack.append({"para": None, "level": len(self.list_stack)})
        elif t == "list_item_close":
            if self.item_stack:
                self.item_stack.pop()
        elif t == "blockquote_open":
            self.quote_depth += 1
        elif t == "blockquote_close":
            self.quote_depth = max(0, self.quote_depth - 1)
        elif t in ("fence", "code_block"):
            self._add_code_block(tok.content)
        elif t == "hr":
            self._add_horizontal_rule()
        elif t == "html_block":
            # Raw HTML blocks are intentionally not inserted into the document.
            return
        elif t == "table_open":
            self.table_stack.append({"rows": [], "row": None, "cell": None})
        elif t == "tr_open":
            if self.table_stack:
                self.table_stack[-1]["row"] = []
        elif t in ("th_open", "td_open"):
            if self.table_stack:
                align = None
                style = tok.attrGet("style") or ""
                m = _ALIGN_RE.search(style)
                if m:
                    value = m.group(1).lower()
                    align = {
                        "left": WD_ALIGN_PARAGRAPH.LEFT,
                        "center": WD_ALIGN_PARAGRAPH.CENTER,
                        "right": WD_ALIGN_PARAGRAPH.RIGHT,
                    }[value]
                self.table_stack[-1]["cell"] = {
                    "tokens": [],
                    "header": t == "th_open",
                    "align": align,
                }
        elif t in ("th_close", "td_close"):
            if self.table_stack:
                stack = self.table_stack[-1]
                if stack["cell"] is not None and stack["row"] is not None:
                    stack["row"].append(stack["cell"])
                stack["cell"] = None
        elif t == "tr_close":
            if self.table_stack:
                stack = self.table_stack[-1]
                if stack["row"] is not None:
                    stack["rows"].append(stack["row"])
                stack["row"] = None
        elif t == "table_close":
            if self.table_stack:
                stack = self.table_stack.pop()
                self._build_table(stack["rows"])

    # -- blocks -----------------------------------------------------------
    def _new_list_paragraph(self):
        level = max(len(self.list_stack), 1)
        ctx = self.list_stack[-1] if self.list_stack else {"ordered": False, "num_id": None}
        if ctx["ordered"]:
            style = "List Number" if level <= 1 else f"List Number {min(level, 3)}"
            try:
                para = self.doc.add_paragraph(style=style)
            except KeyError:
                para = self.doc.add_paragraph()
            pPr = para._p.get_or_add_pPr()
            numPr = pPr.get_or_add_numPr()
            numPr.get_or_add_ilvl().val = min(level - 1, 8)
            numPr.get_or_add_numId().val = ctx["num_id"]
            return para
        style = "List Bullet" if level <= 1 else f"List Bullet {min(level, 3)}"
        try:
            return self.doc.add_paragraph(style=style)
        except KeyError:
            return self.doc.add_paragraph()

    def _add_code_block(self, content: str) -> None:
        code = content.rstrip("\n")
        try:
            para = self.doc.add_paragraph(style=self._ensure_code_block_style())
        except Exception:
            para = self.doc.add_paragraph()
        if self.item_stack:
            para.paragraph_format.left_indent = Inches(0.5 * len(self.list_stack) + 0.15)

        lines = code.split("\n") if code else [""]
        for index, line in enumerate(lines):
            if index:
                para.add_run().add_break()
            if line:
                run = para.add_run(line)
                try:
                    run.style = self._ensure_code_char_style()
                except Exception:
                    _format_code_font(run)

    def _add_horizontal_rule(self) -> None:
        para = self.doc.add_paragraph()
        para.paragraph_format.space_before = Pt(6)
        para.paragraph_format.space_after = Pt(10)
        pPr = para._p.get_or_add_pPr()
        border = OxmlElement("w:pBdr")
        bottom = OxmlElement("w:bottom")
        bottom.set(qn("w:val"), "single")
        bottom.set(qn("w:sz"), "6")
        bottom.set(qn("w:space"), "1")
        bottom.set(qn("w:color"), "B8C0D0")
        border.append(bottom)
        _insert_before(pPr, border, _PPR_AFTER_PBDR)

    def _build_table(self, rows: list[list[dict]]) -> None:
        if not rows:
            return
        n_cols = max((len(row) for row in rows), default=0)
        if n_cols == 0:
            return
        table = self.doc.add_table(rows=len(rows), cols=n_cols)
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER

        for r_idx, row in enumerate(rows):
            for c_idx in range(n_cols):
                cell = table.cell(r_idx, c_idx)
                data = row[c_idx] if c_idx < len(row) else {
                    "tokens": [],
                    "header": False,
                    "align": None,
                }
                para = cell.paragraphs[0]
                para.paragraph_format.space_before = Pt(3)
                para.paragraph_format.space_after = Pt(3)
                para.paragraph_format.line_spacing = 1.0
                if data["align"] is not None:
                    para.alignment = data["align"]
                if data["header"]:
                    _shade_cell(cell, "EEF2FF")
                for tok in data["tokens"]:
                    self._write_inline(para, tok.children, force_bold=data["header"])

    def _finalize(self) -> None:
        """Word prefers a paragraph after a trailing table."""
        body = self.doc.element.body
        last = None
        for child in body.iterchildren():
            if child.tag != qn("w:sectPr"):
                last = child
        if last is not None and last.tag == qn("w:tbl"):
            para = self.doc.add_paragraph()
            para.paragraph_format.space_before = Pt(0)
            para.paragraph_format.space_after = Pt(0)
            para.paragraph_format.line_spacing = 1.0

    # -- inline -----------------------------------------------------------
    def _write_inline(self, paragraph, children, force_bold: bool = False) -> None:
        depths = {
            "bold": 1 if force_bold else 0,
            "italic": 0,
            "strike": 0,
            "underline": 0,
        }
        state = {"link_el": None, "link_has": False}

        def emit_text(text: str, code: bool = False) -> None:
            if not text:
                return
            run = paragraph.add_run(text)
            if depths["bold"] > 0:
                run.bold = True
            if depths["italic"] > 0:
                run.italic = True
            if depths["underline"] > 0:
                run.underline = True
            if depths["strike"] > 0:
                run.font.strike = True
            if code:
                try:
                    run.style = self._ensure_code_char_style()
                except Exception:
                    _format_code_font(run)
                _shade_run(run, "EEF2FF")
            el = state["link_el"]
            if el is not None:
                run.font.color.rgb = _LINK_COLOR
                run.underline = True
                el.append(run._r)
                state["link_has"] = True

        def emit_break(soft: bool = False) -> None:
            if soft:
                emit_text(" ")
                return
            run = paragraph.add_run()
            if depths["bold"] > 0:
                run.bold = True
            run.add_break()
            el = state["link_el"]
            if el is not None:
                el.append(run._r)
                state["link_has"] = True

        for tok in children or []:
            t = tok.type
            if t in ("text", "text_special"):
                emit_text(tok.content)
            elif t == "code_inline":
                emit_text(tok.content, code=True)
            elif t == "softbreak":
                emit_break(soft=True)
            elif t == "hardbreak":
                emit_break()
            elif t == "strong_open":
                depths["bold"] += 1
            elif t == "strong_close":
                depths["bold"] = max(0, depths["bold"] - 1)
            elif t == "em_open":
                depths["italic"] += 1
            elif t == "em_close":
                depths["italic"] = max(0, depths["italic"] - 1)
            elif t == "s_open":
                depths["strike"] += 1
            elif t == "s_close":
                depths["strike"] = max(0, depths["strike"] - 1)
            elif t == "link_open":
                href = tok.attrGet("href") or ""
                if not href or state["link_el"] is not None:
                    continue
                el = OxmlElement("w:hyperlink")
                if href.startswith("#"):
                    el.set(qn("w:anchor"), href[1:])
                else:
                    try:
                        rid = paragraph.part.relate_to(href, RT.HYPERLINK, is_external=True)
                        el.set(qn("r:id"), rid)
                    except Exception:
                        continue
                paragraph._p.append(el)
                state["link_el"] = el
                state["link_has"] = False
            elif t == "link_close":
                el = state["link_el"]
                if el is not None:
                    if not state["link_has"]:
                        parent = el.getparent()
                        if parent is not None:
                            parent.remove(el)
                    state["link_el"] = None
                    state["link_has"] = False
            elif t == "image":
                self._insert_image(paragraph, tok)
            elif t == "html_inline":
                content = tok.content
                m = _HTML_TAG_RE.match(content.strip())
                if not m:
                    continue
                closing, name = bool(m.group(1)), m.group(2).lower()
                if name == "br":
                    emit_break()
                elif name == "u":
                    depths["underline"] = max(0, depths["underline"] + (-1 if closing else 1))
                elif name in ("strong", "b"):
                    depths["bold"] = max(0, depths["bold"] + (-1 if closing else 1))
                elif name in ("em", "i"):
                    depths["italic"] = max(0, depths["italic"] + (-1 if closing else 1))
                elif name in ("s", "del", "strike"):
                    depths["strike"] = max(0, depths["strike"] + (-1 if closing else 1))
            elif t == "html_block":
                continue

        # Close a dangling hyperlink if markup was malformed.
        el = state["link_el"]
        if el is not None and not state["link_has"]:
            parent = el.getparent()
            if parent is not None:
                parent.remove(el)

    def _plain_inline(self, children) -> str:
        parts: list[str] = []
        for tok in children or []:
            t = tok.type
            if t in ("text", "text_special", "code_inline"):
                parts.append(tok.content)
            elif t in ("softbreak", "hardbreak"):
                parts.append(" ")
            elif t == "image":
                parts.append(self._plain_inline(tok.children))
            elif getattr(tok, "children", None):
                parts.append(self._plain_inline(tok.children))
        return "".join(parts)

    def _insert_image(self, paragraph, tok) -> None:
        src = (tok.attrGet("src") or "").strip()
        alt = self._plain_inline(tok.children).strip()
        title = tok.attrGet("title") or ""
        if not src:
            return
        if _REMOTE_SCHEME_RE.match(src):
            self.warnings.append(f"Remote image was not downloaded: {src}")
            paragraph.add_run(f"[Image: {alt or title or src}]")
            return

        raw_path = unquote(src.split("#", 1)[0].split("?", 1)[0])
        path = Path(raw_path)
        if not path.is_absolute():
            path = self.source_dir / path
        try:
            path = path.resolve()
            if not path.is_file():
                raise FileNotFoundError("file not found")
            info = DocxImage.from_file(str(path))
            width = int(info.width)
            height = int(info.height)
            scale = 1.0
            if width > 0 and width > self.max_width:
                scale = min(scale, self.max_width / width)
            if height > 0 and height * scale > self.max_height:
                scale = min(scale, self.max_height / height)
            kwargs = {}
            if scale < 1.0:
                kwargs = {
                    "width": Emu(int(width * scale)),
                    "height": Emu(int(height * scale)),
                }
            run = paragraph.add_run()
            shape = run.add_picture(str(path), **kwargs)
            doc_pr = shape._inline.docPr
            doc_pr.set("descr", alt or path.name)
            doc_pr.set("name", alt or path.stem or "Picture")
        except Exception as exc:
            self.warnings.append(f"Image was not embedded ({src}): {exc}")
            paragraph.add_run(f"[Image: {alt or path.name}]")


def md_to_docx(markdown_text: str, source_path: str | Path, output_path: str | Path) -> list[str]:
    """Convert Markdown text to a .docx file. Returns a list of warnings."""
    source_dir = Path(source_path).resolve().parent
    renderer = _MarkdownToDocx(source_dir)
    warnings = renderer.render(markdown_text)
    renderer.doc.save(str(output_path))
    return warnings


def txt_to_docx(text: str, output_path: str | Path) -> list[str]:
    """Convert plain text to a .docx file (blank lines separate paragraphs)."""
    doc = Document()
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    groups: list[list[str]] = []
    current: list[str] = []
    for line in normalized.split("\n"):
        if line.strip() == "":
            if current:
                groups.append(current)
                current = []
        else:
            current.append(line.rstrip().replace("\t", "    "))
    if current:
        groups.append(current)

    for group in groups:
        para = doc.add_paragraph()
        for index, line in enumerate(group):
            if index:
                para.add_run().add_break()
            if line:
                para.add_run(line)

    doc.save(str(output_path))
    return []
