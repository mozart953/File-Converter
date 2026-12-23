# File Converter

A small offline Windows desktop app for converting documents between **plain text (TXT)**, **Markdown (MD)** and **Word (DOCX)**. Built with Python and PySide6, it converts batches of files in place, never overwrites existing outputs, and ships as a single `FileConverter.exe`.

![formats](https://img.shields.io/badge/formats-TXT%20%C2%B7%20MD%20%C2%B7%20DOCX-4F46E5) ![platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-64748B)

## Features

- **Any-direction conversion** between `.txt`, `.md` / `.markdown` and `.docx`.
- **Batch workflow** — drag and drop files anywhere on the window, drop them on the upload card, or pick many files at once with **Add Files…** (`Ctrl+O`).
- **Live per-file status** — each row shows format, location and what will happen (`Ready`, `Already …`, `Skipped — duplicate name`, `Converting…`, `Done → file`, `Failed — reason`).
- **Duplicate-name handling** — files with the same base name (case-insensitive) are reduced to one per name. Priority is **DOCX > MD > TXT**; ties keep the file added first. The skipped copies are listed with the file that was kept.
- **Never overwrites** — results are saved next to the source file. If a file with the output name already exists, the new output is auto-renamed `name (1).ext`, `name (2).ext`, … and the log explains why.
- **Ordered/unordered lists, tables, links, code blocks** survive Markdown → Word as real Word structures (including native Word numbering), and Word → Markdown extracts embedded images to a sibling `<name>_files\` folder.
- **Background conversion** in a worker thread with progress bar, activity log and partial-failure reporting; the UI stays responsive.
- **Open Output Folder** button, and double-click a finished row to open its converted file.
- Keyboard shortcuts: `Ctrl+O` add files, `Ctrl+Enter` / `Ctrl+Return` convert, `Delete` / `Backspace` remove selected rows.

## Conversion matrix

| Source | → TXT | → Markdown | → DOCX |
| --- | --- | --- | --- |
| **TXT** | already TXT | copy text verbatim as Markdown | headings/paragraphs as plain Word paragraphs |
| **Markdown** | strip Markdown syntax to readable text | already Markdown | styled Word document (headings, emphasis, lists, tables, code, links, images) |
| **DOCX** | readable plain text | Markdown with headings, lists, tables, quotes, code, links and images | already DOCX |

Details worth knowing:

- **TXT → MD** keeps the text verbatim (newlines normalized to LF, UTF-8 output, trailing newline ensured). Plain text is valid Markdown, so no markers are invented.
- **MD → TXT** parses CommonMark/GFM (tables, strikethrough) and emits readable plain text: heading markers, emphasis markers, list/quote/code markers and image syntax are removed, link URLs are kept in parentheses where useful.
- **Text encoding** — input files with a UTF-8/UTF-16/UTF-32 BOM are decoded directly; otherwise UTF-8 is tried, then `cp1252`, then `latin-1`. Outputs are always UTF-8 with LF newlines.
- **Images** — DOCX → MD extracts embedded images into `<output-name>_files\` beside the output and links them relatively. MD → DOCX embeds local images and scales them to fit the page. Remote (`http(s)`) or missing images are not downloaded; a warning is recorded in the Activity log.
- **DOCX → MD → DOCX** round-trips the supported structures; tables and code styles remain recognisable across round-trips.

## Duplicate-name rule

When several added files share the same base name (e.g. `Report.txt`, `Report.md`, `Report.docx`), only one survives:

1. Highest-priority format wins: **DOCX (3) > MD/Markdown (2) > TXT (1)**.
2. If formats tie, the file added first wins.
3. The other files stay visible in the list as `Skipped — duplicate name (kept <winner>)` and are never converted.

If the surviving file is already in the selected target format, it is marked `Already <format> — kept as is` and nothing is written for it.

## Limitations

- Only modern **`.docx`** Word files are supported. Legacy `.doc` (Word 97–2003), `.rtf`, `.pdf`, `.odt`, etc. are rejected as unsupported — resave them as `.docx` first.
- Damaged, encrypted/password-protected or fake `.docx` files fail for that file only with a readable error; the other files in the batch still convert.
- Conversion preserves document content and common structure, not pixel-perfect Word layout. Page setup, headers/footers, footnotes/endnotes, comments, text boxes, shapes, charts, SmartArt, custom fonts and complex field codes are not carried across.
- Folders cannot be dropped — drop the files inside instead.
- Everything runs locally; no network access is used.

## Using the prebuilt app

Run `dist\FileConverter.exe` — no Python installation is required. It is a single-file PyInstaller build for 64-bit Windows 10/11; the first launch takes a few seconds while it unpacks to a temporary folder.

Typical flow:

1. Drag files onto the window (or click **Add Files…**). Unsupported items and already-listed paths are ignored and noted in **Activity**.
2. Pick the target format (**Plain text · TXT**, **Markdown · MD** or **Word · DOCX**). Rows update immediately, including duplicate outcomes.
3. Press **Convert** (or `Ctrl+Enter`). Watch progress per row and in the status line.
4. Outputs appear in each source file's folder. **Open Output Folder** opens the folder of the most recently converted file; double-clicking a `Done → …` row opens that output.

## Project layout

```
File-Converter/
├─ app.py                  # entry point (QApplication + MainWindow)
├─ converter/
│  ├─ core.py              # planning, dedupe, output naming, atomic writes, convert_file()
│  ├─ text_conversion.py   # encoding detection, TXT→MD, MD→TXT
│  ├─ docx_read.py         # DOCX→Markdown walker
│  ├─ docx_write.py        # Markdown/TXT→DOCX writer
│  ├─ theme.py             # embedded QSS theme
│  └─ ui.py                # PySide6 window, drag & drop, table, worker thread
├─ assets/                 # app icon (.ico / .png)
├─ scripts/make_icon.py    # regenerates the icon assets
├─ tests/
│  ├─ test_core.py         # conversion + planning tests (no Qt)
│  └─ test_ui.py           # offscreen PySide6 window tests
├─ FileConverter.spec      # PyInstaller spec (one-file, windowed, icon, version info)
├─ version_info.txt        # Windows exe metadata
├─ build.ps1               # one-command rebuild
├─ requirements.txt
└─ dist/FileConverter.exe  # built application (after building)
```

## Development

Tested with Python 3.14.3 on Windows. Dependencies are pinned in `requirements.txt`.

```powershell
# 1. Create the virtual environment (already present in this workspace)
py -3 -m venv myenv

# 2. Install dependencies
.\myenv\Scripts\python.exe -m pip install -r requirements.txt

# 3. Run from source
.\myenv\Scripts\python.exe app.py
```

### Tests

```powershell
.\myenv\Scripts\python.exe -m unittest discover -s tests -v
```

- `tests/test_core.py` — 22 tests: planning/dedupe, auto-rename, every conversion direction, images, tables, lists, code, corrupt DOCX, round-trips.
- `tests/test_ui.py` — 15 offscreen UI tests: adding/ignoring files, drop events, dedupe and target switching, remove/clear, conversions through the worker thread, no-overwrite auto-renaming, partial failure handling, shortcuts.

The UI tests set `QT_QPA_PLATFORM=offscreen` automatically, so they also run without a visible desktop.

### Build the exe

```powershell
.\build.ps1
```

This runs `myenv\Scripts\python.exe -m PyInstaller --noconfirm --clean FileConverter.spec` and writes `dist\FileConverter.exe` (about 49 MB). Equivalent manual command:

```powershell
.\myenv\Scripts\python.exe -m PyInstaller --noconfirm --clean FileConverter.spec
```

The spec bundles `assets\icon.ico` and `assets\icon.png`, embeds the icon and `version_info.txt` metadata into the exe, and excludes unused Qt modules (WebEngine, Quick, Multimedia, Pdf, etc.) that come with the full PySide6 meta-package. `converter.ui.resource_path()` resolves bundled files from `sys._MEIPASS` when frozen and from the project root when running from source.
