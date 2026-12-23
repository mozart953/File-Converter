"""Conversion planning and orchestration for the File Converter."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable, Iterable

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


class ConversionError(Exception):
    """A user-presentable conversion failure."""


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


def build_plan(paths: Iterable[str | Path], target: TargetFormat | str) -> Plan:
    """Decide what will happen to each file for the selected target format.

    Rules:
    * Files sharing the same base name (case-insensitive) are reduced to one:
      DOCX beats MD beats TXT; ties keep the first file in the list.
    * The surviving file is converted to the target format. If it is already
      in that format, it is reported as UP_TO_DATE.
    * Unsupported / missing files are reported and skipped.
    * Exact duplicate paths are ignored.
    """
    target_fmt = coerce_target(target)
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
        winner = winners[stem]
        if winner is not item:
            item.status = ItemStatus.DUPLICATE
            item.kept_path = winner.path
            item.detail = f"Duplicate name — kept {winner.path.name}"
        elif item.fmt == target_fmt.value:
            item.status = ItemStatus.UP_TO_DATE
            item.detail = f"Already {FORMATS[target_fmt.value].label}"

    return Plan(target=target_fmt, items=[item for item, _ in entries])


def unique_output_path(source: str | Path, target: TargetFormat | str) -> tuple[Path, bool]:
    """Return (output_path, renamed) next to the source, never overwriting."""
    source = Path(source)
    target_fmt = coerce_target(target)
    extension = FORMATS[target_fmt.value].extension
    parent = source.parent
    stem = source.stem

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


def convert_file(source: str | Path, target: TargetFormat | str) -> ConversionResult:
    """Convert one file, writing the result next to the source.

    Existing files are never overwritten: the output becomes ``name (1).ext`` etc.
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
    if source_fmt == target_fmt.value:
        raise ConversionError(f"Already a {target_info.label} file.")

    output_path, renamed = unique_output_path(source_path, target_fmt)
    warnings: list[str] = []

    try:
        if target_fmt is TargetFormat.MD:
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
