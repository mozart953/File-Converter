"""Conversion planning and orchestration for the File Converter."""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import quote

from .docx_read import docx_to_markdown
from .docx_write import md_to_docx, txt_to_docx
from .text_conversion import md_to_text, read_text_file, txt_to_md


class TargetFormat(str, Enum):
    TXT = "txt"
    MD = "md"
    DOCX = "docx"


@dataclass(frozen=True)
class FormatInfo:
    key: str
    label: str
    short: str
    extension: str


FORMATS: dict[str, FormatInfo] = {
    "txt": FormatInfo("txt", "Plain text", "TXT", ".txt"),
    "md": FormatInfo("md", "Markdown", "MD", ".md"),
    "docx": FormatInfo("docx", "Word document", "DOCX", ".docx"),
}

#: Higher number wins when several uploaded files share the same base name.
FORMAT_PRIORITY: dict[str, int] = {"docx": 3, "md": 2, "txt": 1}

#: Accepted input suffixes (lower-case) mapped to their canonical format key.
SUPPORTED_EXTENSIONS: dict[str, str] = {
    ".txt": "txt",
    ".md": "md",
    ".markdown": "md",
    ".docx": "docx",
}

#: Characters Windows does not allow in a file name (path separators included).
_INVALID_NAME_CHARS = frozenset('<>:"/\\|?*')
#: Device names that Windows reserves even when an extension is appended.
_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "CONIN$",
        "CONOUT$",
        *(f"COM{index}" for index in range(1, 10)),
        *(f"LPT{index}" for index in range(1, 10)),
    }
)
MAX_BASE_NAME_LENGTH = 200


class ConversionError(Exception):
    """A user-presentable conversion failure."""


def validate_base_name(name: str) -> str:
    """Return a trimmed, Windows-safe file base name (without extension).

    Raises ConversionError with a readable explanation when the name is empty,
    too long, contains characters Windows forbids, ends with a period, or is a
    reserved Windows device name.
    """
    if not isinstance(name, str):
        raise ConversionError("Enter a file name.")
    cleaned = name.strip()
    if not cleaned:
        raise ConversionError("Enter a file name.")
    if cleaned in {".", ".."}:
        raise ConversionError("A file name cannot be “.” or “..”.")
    if cleaned.endswith("."):
        raise ConversionError("A file name cannot end with a period.")
    if any(
        character in _INVALID_NAME_CHARS or ord(character) < 32
        for character in cleaned
    ):
        raise ConversionError(
            'A file name cannot contain any of these characters: < > : " / \\ | ? *'
        )
    if len(cleaned) > MAX_BASE_NAME_LENGTH:
        raise ConversionError(
            f"A file name can be at most {MAX_BASE_NAME_LENGTH} characters long."
        )
    device = cleaned.split(".", 1)[0].rstrip(" ").upper()
    if device in _RESERVED_NAMES:
        raise ConversionError(
            f"“{cleaned}” is a reserved Windows name. Choose another name."
        )
    return cleaned


def rename_source_file(source: str | Path, new_base_name: str) -> Path:
    """Rename a real file on disk, keeping its extension and never overwriting.

    Returns the new Path. Only the base name is taken from ``new_base_name``;
    the original suffix (including its casing) is preserved. A case-only rename
    on the same file is allowed. Raises ConversionError on invalid names,
    missing files, existing destinations, or filesystem errors.
    """
    source_path = Path(source)
    stem = validate_base_name(new_base_name)
    if not source_path.is_file():
        raise ConversionError("File not found.")
    suffix = source_path.suffix
    destination = source_path.with_name(f"{stem}{suffix}")

    same_normalized = os.path.normcase(str(destination)) == os.path.normcase(
        str(source_path)
    )
    if not same_normalized:
        if destination.exists():
            raise ConversionError(
                f"A file named “{destination.name}” already exists in this folder."
            )
        # Match Windows' case-insensitive collision rules even on case-sensitive filesystems.
        target_key = os.path.normcase(destination.name)
        try:
            entries = list(source_path.parent.iterdir())
        except OSError as exc:
            raise ConversionError(f"Could not access the folder: {exc}") from exc
        for entry in entries:
            if os.path.normcase(entry.name) == target_key:
                raise ConversionError(
                    f"A file named “{destination.name}” already exists in this folder."
                )

    if destination.name == source_path.name:
        return source_path
    try:
        os.rename(source_path, destination)
    except FileExistsError as exc:
        raise ConversionError(
            f"A file named “{destination.name}” already exists in this folder."
        ) from exc
    except PermissionError as exc:
        raise ConversionError(
            f"Permission denied while renaming “{source_path.name}”. "
            "Close the file if it is open in another app and try again."
        ) from exc
    except OSError as exc:
        raise ConversionError(f"Could not rename the file: {exc}") from exc
    return destination


def coerce_target(target: TargetFormat | str) -> TargetFormat:
    if isinstance(target, TargetFormat):
        return target
    try:
        return TargetFormat(str(target).lower())
    except ValueError as exc:
        raise ValueError(f"Unknown target format: {target!r}") from exc


def format_for_path(path: str | Path) -> str | None:
    """Return the canonical source format key for a path, or None."""
    return SUPPORTED_EXTENSIONS.get(Path(path).suffix.lower())


class ItemStatus(str, Enum):
    READY = "ready"
    UP_TO_DATE = "up_to_date"
    DUPLICATE = "duplicate"
    EXCLUDED = "excluded"
    UNSUPPORTED = "unsupported"
    MISSING = "missing"


@dataclass
class PlanItem:
    path: Path
    fmt: str | None
    status: ItemStatus
    kept_path: Path | None = None
    detail: str = ""


@dataclass
class Plan:
    target: TargetFormat
    items: list[PlanItem] = field(default_factory=list)

    def by_status(self, status: ItemStatus) -> list[PlanItem]:
        return [item for item in self.items if item.status == status]

    @property
    def ready(self) -> list[PlanItem]:
        return self.by_status(ItemStatus.READY)

    def count(self, status: ItemStatus) -> int:
        return sum(1 for item in self.items if item.status == status)


def build_plan(
    paths: Iterable[str | Path],
    target: TargetFormat | str,
    queue_duplicates: bool = False,
    excluded_keys: Iterable[str | Path] | None = None,
) -> Plan:
    """Decide what will happen to each file for the selected target format.

    Rules:
    * Paths listed in ``excluded_keys`` stay in the plan as EXCLUDED and do not
      take part in duplicate-name priority or conversion.
    * Files sharing the same base name (case-insensitive) are reduced to one by
      default: DOCX beats MD beats TXT; ties keep the first file in the list.
      When ``queue_duplicates`` is True all of them are kept instead.
    * Every kept file is converted to the target format. If it is already in
      that format, it is reported as UP_TO_DATE.
    * Unsupported / missing files are reported and skipped.
    * Exact duplicate paths are ignored.
    """
    target_fmt = coerce_target(target)
    excluded: set[str] = set()
    for raw_excluded in excluded_keys or ():
        excluded.add(
            os.path.normcase(os.path.abspath(str(raw_excluded)))
        )
    entries: list[tuple[PlanItem, str]] = []
    winners: dict[str, PlanItem] = {}
    seen_paths: set[str] = set()

    for raw in paths:
        path = Path(os.path.abspath(str(raw)))
        key = os.path.normcase(str(path))
        if key in seen_paths:
            continue
        seen_paths.add(key)

        fmt = format_for_path(path)
        if key in excluded:
            item = PlanItem(
                path=path,
                fmt=fmt,
                status=ItemStatus.EXCLUDED,
                detail="Excluded by user",
            )
            entries.append((item, ""))
            continue
        if not path.is_file():
            item = PlanItem(path=path, fmt=fmt, status=ItemStatus.MISSING, detail="File not found")
            entries.append((item, ""))
            continue
        if fmt is None:
            suffix = path.suffix or "no extension"
            item = PlanItem(
                path=path,
                fmt=None,
                status=ItemStatus.UNSUPPORTED,
                detail=f"Unsupported format ({suffix})",
            )
            entries.append((item, ""))
            continue

        stem = path.stem.casefold()
        item = PlanItem(path=path, fmt=fmt, status=ItemStatus.READY)
        entries.append((item, stem))

        current = winners.get(stem)
        if current is None or FORMAT_PRIORITY[fmt] > FORMAT_PRIORITY[current.fmt]:
            winners[stem] = item

    for item, stem in entries:
        if item.status is not ItemStatus.READY:
            continue
        if not queue_duplicates:
            winner = winners[stem]
            if winner is not item:
                item.status = ItemStatus.DUPLICATE
                item.kept_path = winner.path
                item.detail = f"Duplicate name — kept {winner.path.name}"
                continue
        if item.fmt == target_fmt.value:
            item.status = ItemStatus.UP_TO_DATE
            item.detail = f"Already {FORMATS[target_fmt.value].label}"

    return Plan(target=target_fmt, items=[item for item, _ in entries])


def conversion_order(items: Iterable[PlanItem]) -> list[PlanItem]:
    """Order files to convert when repeated names are queued.

    Files are grouped by case-insensitive base name in first-appearance order;
    within a group the normal priority winner converts first (DOCX > MD > TXT,
    ties keep the earlier item) so it receives the unnumbered output name.
    """
    grouped: dict[str, list[tuple[int, PlanItem]]] = {}
    group_order: list[str] = []
    for index, item in enumerate(items):
        stem = item.path.stem.casefold()
        if stem not in grouped:
            grouped[stem] = []
            group_order.append(stem)
        grouped[stem].append((index, item))

    ordered: list[PlanItem] = []
    for stem in group_order:
        group = grouped[stem]
        group.sort(
            key=lambda pair: (-FORMAT_PRIORITY.get(pair[1].fmt or "", 0), pair[0])
        )
        ordered.extend(item for _index, item in group)
    return ordered


def unique_output_path(
    source: str | Path,
    target: TargetFormat | str,
    output_dir: str | Path | None = None,
    output_stem: str | None = None,
) -> tuple[Path, bool]:
    """Return (output_path, renamed) in output_dir or beside the source, never overwriting.

    ``output_stem`` optionally replaces the source base name with a custom one.
    """
    source = Path(source)
    target_fmt = coerce_target(target)
    extension = FORMATS[target_fmt.value].extension
    parent = Path(output_dir) if output_dir is not None else source.parent
    stem = validate_base_name(output_stem) if output_stem is not None else source.stem

    candidate = parent / f"{stem}{extension}"
    if not candidate.exists():
        return candidate, False

    index = 1
    while True:
        candidate = parent / f"{stem} ({index}){extension}"
        if not candidate.exists():
            return candidate, True
        index += 1


def _write_text_atomic(path: Path, text: str) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".fc_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _save_docx_atomic(output: Path, writer: Callable[[str], list[str]]) -> list[str]:
    fd, tmp_name = tempfile.mkstemp(prefix=".fc_", suffix=".docx", dir=str(output.parent))
    os.close(fd)
    try:
        warnings = writer(tmp_name)
        os.replace(tmp_name, output)
        return warnings
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


@dataclass
class ConversionResult:
    source: Path
    output: Path
    target: TargetFormat
    renamed: bool
    warnings: list[str] = field(default_factory=list)


def _validate_output_dir(output_dir: str | Path | None) -> Path | None:
    if output_dir is None:
        return None
    destination = Path(output_dir)
    if not destination.is_dir():
        raise ConversionError(f"Output folder is not available: {destination}")
    return destination


def markdown_preview(source: str | Path) -> tuple[str, list[str]]:
    """Return (editable Markdown, warnings) for a supported source file.

    TXT is shown verbatim as Markdown, MD as its own content, and DOCX as the
    Markdown rendering of the document. Embedded DOCX images are referenced as
    ``imageN.ext``; no files are written while previewing.
    """
    source_path = Path(source)
    source_fmt = format_for_path(source_path)
    if source_fmt is None:
        suffix = source_path.suffix or "no extension"
        raise ConversionError(f"Unsupported file type ({suffix}).")
    if not source_path.is_file():
        raise ConversionError("File not found.")
    try:
        if source_fmt == "txt":
            return txt_to_md(read_text_file(source_path)), []
        if source_fmt == "md":
            return read_text_file(source_path), []
        return docx_to_markdown(source_path, assets_dir=None)
    except ConversionError:
        raise
    except PermissionError as exc:
        raise ConversionError(f"Permission denied while reading '{source_path.name}'.") from exc
    except OSError as exc:
        raise ConversionError(f"Could not access the file: {exc}") from exc
    except Exception as exc:
        if source_fmt == "docx":
            raise ConversionError(
                "Could not read the Word document. It may be damaged, "
                f"password-protected, or not a real .docx file ({type(exc).__name__}: {exc})."
            ) from exc
        raise ConversionError(f"Could not read the file: {exc}") from exc


def _write_edited_markdown(
    source_path: Path, source_fmt: str, markdown_text: str, output_path: Path
) -> list[str]:
    """Save edited Markdown as .md, extracting DOCX images beside the output."""
    if source_fmt != "docx":
        _write_text_atomic(output_path, markdown_text)
        return []

    if not re.search(r"\]\(image\d+\b", markdown_text):
        # The user removed every embedded-image link: nothing to extract.
        _write_text_atomic(output_path, markdown_text)
        return []

    assets_dir = output_path.parent / f"{output_path.stem}_files"
    try:
        extracted_md, warnings = docx_to_markdown(source_path, assets_dir=assets_dir)
    except Exception as exc:
        warnings = [f"Embedded images could not be extracted ({exc}); the Markdown text was saved."]
        _write_text_atomic(output_path, markdown_text)
        return warnings

    prefix = quote(f"{assets_dir.name}/", safe="/")
    targets = [
        target.strip()
        for target in re.findall(r"\]\(([^)]+)\)", extracted_md)
        if target.strip().startswith(prefix)
    ]
    text = markdown_text
    for index, target in enumerate(targets, start=1):
        suffix = Path(target).suffix
        text = text.replace(f"](image{index}{suffix})", f"]({target})")
    _write_text_atomic(output_path, text)
    return warnings


def _convert_edited_markdown(
    source_path: Path,
    source_fmt: str,
    target_fmt: TargetFormat,
    markdown_text: str,
    output_path: Path,
) -> list[str]:
    """Run the final conversion step using user-edited intermediate Markdown."""
    if target_fmt is TargetFormat.MD:
        return _write_edited_markdown(source_path, source_fmt, markdown_text, output_path)
    if target_fmt is TargetFormat.TXT:
        _write_text_atomic(output_path, md_to_text(markdown_text))
        return []

    # Target DOCX: relative image links resolve against the source file's folder.
    # For a DOCX source, embedded images exist only as preview references, so
    # extract them to a temporary folder for this save.
    if source_fmt == "docx":
        with tempfile.TemporaryDirectory(prefix="fc_images_") as temp_dir:
            temp_path = Path(temp_dir)
            try:
                docx_to_markdown(source_path, assets_dir=temp_path)
            except Exception:
                pass
            return _save_docx_atomic(
                output_path,
                lambda tmp: md_to_docx(markdown_text, temp_path / "preview.md", tmp),
            )
    return _save_docx_atomic(
        output_path, lambda tmp: md_to_docx(markdown_text, source_path, tmp)
    )


def convert_file(
    source: str | Path,
    target: TargetFormat | str,
    output_dir: str | Path | None = None,
    markdown_text: str | None = None,
    output_stem: str | None = None,
) -> ConversionResult:
    """Convert one file, writing the result next to the source or in output_dir.

    Existing files are never overwritten: the output becomes ``name (1).ext`` etc.
    When ``markdown_text`` is given it is used as the (possibly edited)
    intermediate Markdown instead of converting the source's original content.
    ``output_stem`` optionally sets a custom output base name; the extension
    still follows the target format.
    Raises ConversionError with a readable message on failure.
    """
    source_path = Path(source)
    target_fmt = coerce_target(target)
    source_fmt = format_for_path(source_path)
    target_info = FORMATS[target_fmt.value]

    if source_fmt is None:
        suffix = source_path.suffix or "no extension"
        raise ConversionError(f"Unsupported file type ({suffix}).")
    if not source_path.is_file():
        raise ConversionError("File not found.")
    if markdown_text is None and source_fmt == target_fmt.value:
        raise ConversionError(f"Already a {target_info.label} file.")

    destination = _validate_output_dir(output_dir)
    output_path, renamed = unique_output_path(
        source_path, target_fmt, destination, output_stem=output_stem
    )
    warnings: list[str] = []

    try:
        if markdown_text is not None:
            warnings = _convert_edited_markdown(
                source_path, source_fmt, target_fmt, markdown_text, output_path
            )
        elif target_fmt is TargetFormat.MD:
            if source_fmt == "txt":
                _write_text_atomic(output_path, txt_to_md(read_text_file(source_path)))
            else:  # docx
                assets_dir = output_path.parent / f"{output_path.stem}_files"
                markdown, warnings = docx_to_markdown(source_path, assets_dir=assets_dir)
                _write_text_atomic(output_path, markdown)
        elif target_fmt is TargetFormat.TXT:
            if source_fmt == "md":
                _write_text_atomic(output_path, md_to_text(read_text_file(source_path)))
            else:  # docx
                markdown, warnings = docx_to_markdown(source_path, assets_dir=None)
                _write_text_atomic(output_path, md_to_text(markdown))
        else:  # DOCX
            if source_fmt == "md":
                text = read_text_file(source_path)
                warnings = _save_docx_atomic(
                    output_path, lambda tmp: md_to_docx(text, source_path, tmp)
                )
            else:  # txt
                text = read_text_file(source_path)
                warnings = _save_docx_atomic(output_path, lambda tmp: txt_to_docx(text, tmp))
    except ConversionError:
        raise
    except PermissionError as exc:
        raise ConversionError(
            f"Permission denied while writing in '{output_path.parent}'. "
            "Check write access or whether the folder is read-only."
        ) from exc
    except OSError as exc:
        raise ConversionError(f"Could not access the file: {exc}") from exc
    except Exception as exc:
        if source_fmt == "docx":
            raise ConversionError(
                "Could not read the Word document. It may be damaged, "
                f"password-protected, or not a real .docx file ({type(exc).__name__}: {exc})."
            ) from exc
        raise ConversionError(f"Conversion failed: {exc}") from exc

    return ConversionResult(
        source=source_path,
        output=output_path,
        target=target_fmt,
        renamed=renamed,
        warnings=warnings,
    )
