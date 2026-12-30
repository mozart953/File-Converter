# File Converter

A small offline Windows desktop app for converting documents between **plain text (TXT)**, **Markdown (MD)** and **Word (DOCX)**. Built with Python and PySide6, it converts batches of files, lets you rename input files and set custom output names before converting, lets you review and edit each file's Markdown in a large separate editor window — with offline structure suggestions and a line-by-line Markdown style panel — never overwrites existing outputs, and ships as a single `FileConverter.exe`.

![formats](https://img.shields.io/badge/formats-TXT%20%C2%B7%20MD%20%C2%B7%20DOCX-4F46E5) ![platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-64748B)

## Features

- **Any-direction conversion** between `.txt`, `.md` / `.markdown` and `.docx`.
- **Batch workflow** — drag and drop files anywhere on the window, drop them on the upload card, or pick many files at once with **Add Files…** (`Ctrl+O`).
- **Rename input files** — select one row and click **Rename…** (or press `F2`) to change its input base name while keeping the original extension. After confirmation the actual file is renamed on disk, never overwriting an existing file, and the row path, edits, preview, exclusion and status follow the renamed file. Cancel or a collision leaves everything untouched.
- **Custom output names** — the same **Rename…** dialog lets you set a base name used by **Convert**; the extension follows the selected target format and changes when you switch targets. Output collisions still auto-number (`name (1).ext`, `name (2).ext`), and custom names are session-only: they reset when the row is removed, the list is cleared or the app restarts. All rename actions are locked while a conversion is running.
- **Separate Markdown editor window** — select a supported file and click **Edit Markdown…** (`Ctrl+E`) or double-click the row to open its Markdown in a large, resizable editor window, whatever the target format. Edit it there and **Convert** saves your edited content to MD, TXT or DOCX; unedited files convert normally. Closing the editor keeps your edits for Convert.
- **Automatic structure suggestions (offline)** — when the editor opens for an unedited file, local heuristics detect titles, headings and lists, tidy Markdown spacing and apply the suggestion directly in the editor. Detection works with or without blank lines between blocks and on text that is uniformly indented as a whole, so dense pasted text and space-indented files are structured too. **Ctrl+Z** undoes it, **Suggest Structure** re-runs it on the current text, and **Reset Edits** restores the generated preview. No AI, no network, no invented content.
- **Line-by-line Markdown style panel** — the editor window includes a side panel listing every line of the suggested Markdown with its detected role (Title, Heading, Subheading, Bold, Italic, Bullet, Numbered, Quote, Code, Table, Rule, Text). Select one line or several and click **Title**, **Heading**, **Subheading**, **Bold**, **Italic**, **Code**, **Bullet**, **Numbered**, **Quote**, **Code Block** or **Plain** to restyle them. Changes are undoable with **Ctrl+Z** and count as edits for Convert.
- **Choose an output folder (optional)** — by default converted files are saved next to their source. Use **Choose Folder…** to send every output (and any extracted DOCX image folder) to one folder instead; the choice is remembered between launches and restored on startup. **Use Source Folders** resets it.
- **Live per-file status** — each row shows format, location and what will happen (`Ready`, `Ready — convert to … · custom.ext`, `Edited — save as …`, `Already …`, `Skipped — duplicate name`, `Skipped — excluded by you`, `Converting…`, `Done → file`, `Failed — reason`), with tooltips showing the exact planned output name and destination.
- **Duplicate-name handling** — by default files with the same base name (case-insensitive) are reduced to one per name. Priority is **DOCX > MD > TXT**; ties keep the file added first. The skipped copies are listed with the file that was kept.
- **Optional repeated-name queue** — tick **Convert all files with repeated names** in the Files card to keep every repeated-name file in the queue, editable and convertible. Outputs are auto-numbered (`name.md`, `name (1).md`, …) without overwriting anything; the priority winner above gets the plain name. Files already in the target format stay `Already … — kept as is` unless edited. The checkbox is off by default, its choice is remembered between launches (`QSettings` key `queue_duplicates`), and it is locked while a conversion is running.
- **Search and filter the list** — the search box above the file list filters the visible rows by file name or folder path (case-insensitive). Filtering is view-only: hidden files stay queued and still convert, counts describe the whole list, and clearing the search shows every row again. Newly added files are filtered too, and a search with no matches shows “No files match your search”.
- **Exclude files from a conversion** — every row has an **Include** checkbox. Untick it, or select rows and click **Skip Selected**, to leave those files out of the conversion; they show `Skipped — excluded by you`, are locked in the editor, and do not take part in duplicate-name priority (the next eligible copy takes over). Use **Include Selected** or tick the checkbox to bring them back. Exclusions last for the current session only, are discarded when a file is removed or the list is cleared, and edits made before excluding are kept and restored when the file is included again.
- **Roomy, scrollable main window** — the app opens at a larger 1280×900 by default (minimum 1040×720), clamped to fit smaller screens, with more padding and taller Drop, Files, Convert, hint and Activity areas. The whole main window scrolls vertically when it does not fit, and the file list, hint box and Activity log each keep their own vertical scroll bar so no section or instruction is ever clipped.
- **Dark mode / white mode** — click the **Dark mode** button in the header to switch to a dark theme, or **Light mode** to switch back to the light/white theme. The choice applies across the whole app (main window, Markdown editor, dialogs and controls), is saved in `QSettings` under the key `theme` (`"light"` or `"dark"`, default `"light"`), and is restored on the next launch.
- **Scrollable instructions** — the hint area under the Convert controls is a taller read-only box with a vertical scroll bar, so the full guidance about editing, saving, searching and excluding is always readable.
- **Never overwrites** — if a file with the output name already exists (beside the source or in the chosen output folder), the new output is auto-renamed `name (1).ext`, `name (2).ext`, … and the log explains why. Input renames also refuse to overwrite an existing file. Editing a file that is already in the target format (for example MD → MD) saves a new copy rather than touching the original.
- **Ordered/unordered lists, tables, links, code blocks** survive Markdown → Word as real Word structures (including native Word numbering), and Word → Markdown extracts embedded images to a sibling `<name>_files\` folder.
- **Background conversion** in a worker thread with progress bar, activity log and partial-failure reporting; the UI stays responsive.
- **Open Output Folder** button, and double-click a finished row to open its converted file. Double-clicking an editable row (one not yet converted) opens the Markdown editor instead.
- **Unsaved-edit protection** — if you have modified previews, the app asks before discarding them when you remove files, clear the list or close the window. Untouched previews are discarded silently.
- Keyboard shortcuts: `Ctrl+O` add files, `Ctrl+E` open the Markdown editor for the selected file, `F2` rename the selected file/output, `Ctrl+Enter` / `Ctrl+Return` convert, `Delete` / `Backspace` remove selected rows, `Esc` close the editor window.

## Conversion matrix

| Source | → TXT | → Markdown | → DOCX |
| --- | --- | --- | --- |
| **TXT** | already TXT | copy text verbatim as Markdown (editable first) | headings/paragraphs as plain Word paragraphs |
| **Markdown** | strip Markdown syntax to readable text | already Markdown (editing saves a changed copy) | styled Word document (headings, emphasis, lists, tables, code, links, images) |
| **DOCX** | readable plain text | Markdown with headings, lists, tables, quotes, code, links and images (editable first) | already DOCX |

Details worth knowing:

- **Editable Markdown** — every supported file gets a Markdown preview in the editor window: TXT is shown as its text, MD as its own source, DOCX as its Markdown rendering. Edits are kept per file while you switch targets or select other files, and **Convert** uses your edited Markdown for whichever target is selected (MD writes it as Markdown, TXT strips the Markdown syntax, DOCX builds a Word document from it). **Reset Edits** restores the generated preview. After a successful save the edit is cleared.
- **DOCX preview images** — the preview links embedded images as `image1.ext`, `image2.ext`, … without writing anything. When saved as Markdown, images are extracted to `<output-name>_files\` beside the output and the links are rewritten to the final folder; when saved as DOCX, the images are embedded from a temporary extraction folder. The original document is never changed.
- **TXT → MD** keeps the text verbatim (newlines normalized to LF, UTF-8 output, trailing newline ensured). Plain text is valid Markdown, so no markers are invented.
- **MD → TXT** parses CommonMark/GFM (tables, strikethrough) and emits readable plain text: heading markers, emphasis markers, list/quote/code markers and image syntax are removed, link URLs are kept in parentheses where useful.
- **Text encoding** — input files with a UTF-8/UTF-16/UTF-32 BOM are decoded directly; otherwise UTF-8 is tried, then `cp1252`, then `latin-1`. Outputs are always UTF-8 with LF newlines.
- **Images** — DOCX → MD extracts embedded images into `<output-name>_files\` beside the output (or in the chosen output folder) and links them relatively. MD → DOCX embeds local images and scales them to fit the page. Remote (`http(s)`) or missing images are not downloaded; a warning is recorded in the Activity log.
- **DOCX → MD → DOCX** round-trips the supported structures; tables and code styles remain recognisable across round-trips.

## Markdown editor window

- Open the editor with **Edit Markdown…** (or `Ctrl+E`) for the selected file, or by double-clicking an editable row. It opens in its own large, resizable window (1060×780 by default, 760×560 minimum) showing the file name, full path, the format it will be saved as, and an info line for suggestions and preview warnings.
- The editing area is a splitter: the Markdown text editor is on the left and the **Line-by-line styles** panel is on the right. Drag the divider to give either side more room.
- The main window stays usable while the editor is open. The editor is reusable: it follows whichever row is selected in the file list. Rows that cannot be edited — excluded files, skipped duplicates (when **Convert all files with repeated names** is off), missing or unsupported files, and sources that cannot be previewed — show a read-only explanation instead of text, and the style panel is emptied and disabled. Excluding a file keeps any edits made to it; re-including it brings the edited text back.
- Closing the editor window (**Close**, `Esc` or the window's close button) keeps your edits for **Convert**. Reopening it keeps an existing edit without overwriting it; a file with no edit gets the opening suggestion run again.
- While a conversion is running the editor is read-only and **Suggest Structure** / **Reset Edits** / **Edit Markdown…** are disabled until it finishes. The style buttons are disabled too, while the line list remains visible for reference.
- **Reset Edits** discards the current file's edits and restores the generated preview.
- If the source file changes on disk, an unedited preview refreshes; an edited preview is left as you wrote it.

### Automatic structure suggestions (offline)

When the editor opens for a file with no existing edit, it runs a local heuristic pass over the preview and applies any improvement directly in the editor. Everything happens on your machine — no AI, no network access — and nothing is invented or removed.

What the pass can do:

- **Detect titles and headings** — ALL-CAPS lines, underlined (setext) headings, numbered section headings such as `1. Introduction` and `2.1 Getting started`, and standalone Title-Case lines at block boundaries become ATX headings at sensible levels (`#`, `##`, …). Underlined setext headings become ATX.
- **Work without blank-line spacing** — dense text with no blank lines between title, body, headings and lists is still recognised using sentence boundaries and the next line's role (for example a title-like line directly before a list, or a heading after a sentence that ends with punctuation). Ambiguous single words and lines that look like a list of names are left alone rather than guessed at.
- **Work on indented text** — a shared leading margin (spaces or tabs) across the document is stripped before parsing, so uniformly space-indented files are detected the same way as unindented ones. Relative indentation between lines (for example nested bullets) is preserved.
- **Normalise lists** — list-like lines (`*`, `•`, `·`, `◦`, `1)`, `(3)`, …) become `-` bullets or `1.` ordered items, with normalised indentation.
- **Tidy spacing and markers** — blank lines around headings, lists, blockquotes, horizontal rules, tables and code fences; trailing `###` closing markers removed; `***` rules normalised to `---`; nested blockquotes normalised.
- **Leave content alone** — code fences, tables, images, links and existing Markdown markup are preserved; wrapped prose lines are not turned into headings; callout labels (`TODO`, `NOTE`, `IMPORTANT`, …) and lone all-caps words are not treated as headings. Clean Markdown is left untouched, and a missing final newline on its own does not count as an edit.

After a suggestion is applied:

- The result is a normal editable change — the row becomes `Edited — save as …` and the text is yours to adjust. **Ctrl+Z** undoes the suggestion as one edit and returns the file to unedited.
- The info line reports what was done, e.g. `Structure suggested: detected 2 headings, formatted 2 list items. Ctrl+Z undoes it; Reset Edits restores the original.`
- The **Line-by-line styles** panel is refreshed from the suggested text, showing each line's detected role so you can refine individual lines.
- **Suggest Structure** re-runs the pass on the text currently in the editor (for example after you have typed more). If nothing further needs changing it says *“No further structural changes suggested — the Markdown already looks structured.”*
- **Reset Edits** discards the suggestion (and any other edits) and restores the generated preview.

Suggestions are best-effort heuristics, not a full Markdown formatter: ambiguous text is left as it is rather than guessed at, so review the result and edit freely.

### Line-by-line style panel

The **Line-by-line styles** panel on the right of the editor lists every line of the editor text with a 1-based line number, its current role and a short preview (hover for the full line). Roles are inferred locally from the line's Markdown: **Title** (`#`), **Heading** (`##`), **Subheading** (`###`+), **Bold** (`**…**`), **Italic** (`*…*`), **Code** (inline `` `…` `` or fenced code block), **Bullet**, **Numbered**, **Quote**, **Table**, **Rule**, **Text** and **Blank**.

- Click one line, or Ctrl/Shift-click several lines, to select them. The editor selection follows the panel, and moving the cursor in the editor selects the matching row in the panel. The line above the list reports the current choice, e.g. `Line 3 · Heading` or `2 lines selected · first: Text`.
- Click a style button to restyle the selected non-blank line(s):
  - **Title** / **Heading** / **Subheading** — `#`, `##`, `###` headings.
  - **Bold** / **Italic** / **Code** — whole-line emphasis or inline code.
  - **Bullet** / **Numbered** — `-` list items or `1.`, `2.`, … ordered items. When several lines are numbered they are renumbered starting at 1.
  - **Quote** — blockquote (`> …`).
  - **Code Block** — wraps the selected range in a fenced ```` ``` ```` block; clicking it on lines inside an existing fenced block removes that block's fences (toggle).
  - **Plain** — removes heading, list, quote and whole-line inline markers, leaving the text.
- Existing block markers and whole-line inline wrappers on a selected line are replaced, so applying the same style twice is stable (except the Code Block toggle). Blank lines are ignored.
- A style change is applied as one undoable edit: **Ctrl+Z** in the editor undoes it (or undo repeatedly to step back to the original preview). Changing the text refreshes the panel's roles and line list.
- Style application counts as an edit for **Convert**, just like typing or a structure suggestion; **Reset Edits** restores the generated preview and refreshes the panel. The panel is disabled when the editor is empty, read-only or showing a blocked file.

## Output folder

- Default: each converted file is saved next to its source (`name (1).ext` on conflict).
- **Choose Folder…** sets one destination for every output, including `<output-name>_files\` image folders. Names already present in that folder are never overwritten — the output gets ` (1)`, ` (2)`… and the log notes it was renamed in the output folder.
- The chosen folder is saved in the app settings (`QSettings`) and restored at the next launch. If the folder no longer exists at startup, the app falls back to source folders and notes it in the Activity log.
- **Use Source Folders** clears the saved choice. The folder controls are locked while a conversion is running.

## Renaming input and output files

- Select exactly one row in the file list and click **Rename…** or press `F2` to open the rename dialog. Both the input base name and the output base name can be edited together; the extensions are shown as fixed, non-editable suffixes.
- **Input name** — **Apply** asks for confirmation before changing anything on disk. Confirming renames the real source file in its folder (keeping its extension, casing of the extension and contents), updates the row path and reselects it, and carries its edits, preview, suggestion state, exclusion and custom output name across. Duplicate-name status is recalculated for the new name, so renaming a skipped duplicate to a unique name makes it ready. Cancel or a name collision leaves the file and all state untouched, and collisions show an error without overwriting. Case-only renames are allowed.
- **Output name** — the output base name is stored for the current session only (never in `QSettings`) and applies the next time you click **Convert**, whether the output goes next to the source or into the chosen output folder. The output extension follows the selected target format (`TXT`, `MD` or `DOCX`) and updates immediately if you switch targets. Existing files are still never overwritten: a colliding custom output is auto-numbered `name (1).ext`, `name (2).ext`, … and the log explains why. Entering the same name as the input base resets the output to the default. The output field follows input edits until you edit the output field yourself.
- **Validation** — empty names, invalid Windows characters (`< > : " / \ | ? *`), control characters, names ending with a period, overly long names and reserved Windows device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`, `CONIN$`, `CONOUT$`) are rejected inline in the dialog.
- **Session-only** — custom output names reset when the row is removed, the list is cleared, or the app restarts. Input renames persist on disk, of course, while **Rename…** / `F2` are disabled while a conversion is running and for missing or unsupported rows.

## Duplicate-name rule

By default, when several added files share the same base name (e.g. `Report.txt`, `Report.md`, `Report.docx`), only one survives:

1. Highest-priority format wins: **DOCX (3) > MD/Markdown (2) > TXT (1)**.
2. If formats tie, the file added first wins.
3. The other files stay visible in the list as `Skipped — duplicate name (kept <winner>)` and are never converted.

### Queueing repeated names

Tick **Convert all files with repeated names** above the file list to keep every repeated-name file instead:

- All supported files with the same name stay in the list as `Ready — convert to …` (or `Already <format> — kept as is` when already in the target format) and stay editable in the Markdown editor.
- Files are converted in priority order within each repeated name (DOCX > MD > TXT, ties keep the first added). The priority winner gets the plain output name; the others get ` (1)`, ` (2)`… because outputs are never overwritten, whether saved beside the source or in a chosen output folder.
- A file already in the target format is not converted unless you edit it; it remains `Already <format> — kept as is`, and an edited copy would be saved as an auto-numbered new file.
- The checkbox is off by default. Your choice is saved in the app settings (`QSettings` key `queue_duplicates`) and restored at the next launch. It is locked while a conversion is running.
- Turning the option off returns to the one-per-name view; edits already made to a now-skipped duplicate are kept in memory and restored if you turn the option back on.

If the surviving file is already in the selected target format, it is marked `Already <format> — kept as is` and nothing is written for it. Editing its Markdown preview changes the row to `Edited — save as <format>`; converting then saves your edits as a new auto-renamed copy (or into the chosen output folder) and leaves the original untouched.

## Searching and excluding files

- **Search** — type in the search box above the file list to show only rows whose file name or folder path contains the text (case-insensitive). Search only filters the view: hidden rows stay queued and still convert, and the counts and status line still describe the whole list. Files added while a filter is active are filtered too. Clear the box to show every row again.
- **Include checkbox** — each row starts checked. Unticking **Include** excludes that file immediately: it shows `Skipped — excluded by you`, appears as `excluded` in the summary, is not converted, and its Markdown editor becomes read-only with a short explanation. Excluding a repeated-name priority winner lets the next eligible file take its place.
- **Bulk actions** — select one or more rows and click **Skip Selected** to exclude them all, or **Include Selected** to bring excluded ones back. Each button is enabled based on the current selection, and both are locked while a conversion is running along with the Include checkboxes.
- **Edits and exclusions** — edits made before excluding a file are kept in memory; re-including it restores the edited text and its `Edited — save as …` status so Convert saves the edits. Exclusions are session-only: they are not saved between launches, and removing an excluded file or clearing the list discards its exclusion (re-adding the file starts included).

## Unsaved edits

- Edits are tracked per file and survive switching the target format, selecting other files, and closing/reopening the editor window, since the edited Markdown is the source for every target. A structure suggestion counts as an edit until you undo it (`Ctrl+Z`) or restore the original with **Reset Edits**. Edits are cleared for a file after it converts successfully, or when you click **Reset Edits** on the selected file.
- Toggling **Convert all files with repeated names** off keeps any edits made to files that become skipped duplicates; they are not converted while skipped and come back when the option is ticked again.
- Excluding a file keeps its edits; they are not converted while it is excluded and come back when it is included again. Removing an excluded file or clearing the list discards the file and its edit as usual.
- Closing the editor window does not discard anything. If you have modified previews, the app asks for confirmation before discarding them when you remove the selected files, clear the list, or close the main window (or stop a running conversion). Untouched previews are discarded silently.
- Conversion runs in a background thread; while it is in progress the editor, Include controls and file/folder controls are locked.

## Limitations

- Only modern **`.docx`** Word files are supported. Legacy `.doc` (Word 97–2003), `.rtf`, `.pdf`, `.odt`, etc. are rejected as unsupported — resave them as `.docx` first.
- Damaged, encrypted/password-protected or fake `.docx` files fail for that file only with a readable error; the other files in the batch still convert.
- Conversion preserves document content and common structure, not pixel-perfect Word layout. Page setup, headers/footers, footnotes/endnotes, comments, text boxes, shapes, charts, SmartArt, custom fonts and complex field codes are not carried across.
- Folders cannot be dropped — drop the files inside instead.
- Structure suggestions are offline heuristics tuned for common plain-text and exported-document layouts, including dense text without blank lines and uniformly indented text. Unusual layouts may be left unchanged; the suggestion is never required and can be undone with `Ctrl+Z` or **Reset Edits**.
- Line roles in the style panel are per-line heuristics: multi-line constructs (such as a paragraph wrapped over several lines) are listed as individual `Text` lines, and editing a line to partial or nested markup is not split into separate roles. Reselect lines and apply another style if the preview is not what you intended.
- Everything runs locally; no network access is used.

## Using the prebuilt app

Run `dist\FileConverter.exe` — no Python installation is required. It is a single-file PyInstaller build for 64-bit Windows 10/11; the first launch takes a few seconds while it unpacks to a temporary folder.

Typical flow:

1. Drag files onto the window (or click **Add Files…**). Unsupported items and already-listed paths are ignored and noted in **Activity**.
2. Pick the target format (**Plain text · TXT**, **Markdown · MD** or **Word · DOCX**). Rows update immediately, including duplicate outcomes. Use the search box to find a file by name or folder, untick **Include** (or select rows and click **Skip Selected**) for files you want left out of this conversion, and tick **Convert all files with repeated names** if you want every repeated-name file queued and auto-numbered instead of keeping one per name.
3. Optionally click **Choose Folder…** to pick a destination folder for all outputs.
4. Optionally select one row and click **Rename…** (or press `F2`) to rename the input file on disk (with confirmation) and/or set a custom output base name. Extensions stay locked; output names apply to this session only.
5. Select a file and click **Edit Markdown…** (or double-click the row). The editor window opens and, for an unedited file, applies a local structure suggestion; review or continue editing, use the **Line-by-line styles** panel to restyle individual lines, use **Suggest Structure** to re-run it on your text, or **Reset Edits** to go back to the generated preview. Closing the editor keeps your edits, which are applied when you convert.
6. Press **Convert** (or `Ctrl+Enter`). Watch progress per row and in the status line.
7. Outputs appear in each source file's folder or in the chosen output folder, using any custom output name you set. **Open Output Folder** opens the folder of the most recently converted file; double-clicking a `Done → …` row opens that output.

## Project layout

```
File-Converter/
├─ app.py                  # entry point (QApplication + MainWindow)
├─ converter/
│  ├─ core.py              # planning, dedupe / repeated-name queue, user exclusions, conversion order, base-name validation, input rename, output naming, atomic writes, convert_file()
│  ├─ text_conversion.py   # encoding detection, TXT→MD, MD→TXT
│  ├─ docx_read.py         # DOCX→Markdown walker
│  ├─ docx_write.py        # Markdown/TXT→DOCX writer
│  ├─ structure.py         # offline structure suggestions + line classification and restyling for the style panel
│  ├─ theme.py             # light/dark palettes, tokenized QSS and QPalette helpers
│  └─ ui.py                # PySide6 main window with whole-window scroll area, drag & drop, table with Include checkboxes, search filter, repeated-name checkbox, rename dialog (F2), scrollable hint box, separate MarkdownEditorWindow with style panel, output folder, worker thread
├─ assets/                 # app icon (.ico / .png)
├─ scripts/make_icon.py    # regenerates the icon assets
├─ tests/
│  ├─ test_core.py         # conversion + planning tests (no Qt)
│  ├─ test_structure.py    # structure suggestion and line classification/restyle tests
│  └─ test_ui.py           # offscreen PySide6 window + editor + style panel tests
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

- `tests/test_core.py` — 55 tests: planning/dedupe, repeated-name queue planning and conversion ordering, exclusions (winner promotion, queue mode, missing/unsupported and path normalization), Windows-safe base-name validation, input rename (suffix preserved, no overwrite, case-only rename, missing/invalid files), auto-rename, custom output stems following the target format and auto-numbering, output-folder routing and validation, every conversion direction, Markdown previews, edited-Markdown conversion (to MD/TXT/DOCX, including DOCX image handling, custom output assets and same-format copies), images, tables, lists, code, corrupt DOCX, round-trips.
- `tests/test_structure.py` — 25 tests: heading detection (ALL-CAPS, setext, Title Case, numbered sections vs ordered lists), dense no-blank-line text, uniformly space/tab-indented documents with relative indentation preserved, list-marker and indentation normalisation, callout exceptions, wrapped prose, spacing and marker tidying, code/table/image preservation, blockquotes and rules, no-op behaviour, idempotence, source-format informational behaviour, line classification roles/labels, every Markdown style, marker stripping, numbered renumbering, code-block wrapping/toggling, style idempotence and unknown-style errors.
- `tests/test_ui.py` — 80 offscreen UI tests: adding/ignoring files, drop events, dedupe and target switching, remove/clear, conversions through the worker thread, no-overwrite auto-renaming, partial failure handling, shortcuts, repeated-name checkbox default/toggle/persistence/lock and edit preservation, priority-order auto-numbered conversion beside sources and in an output folder, search filtering by name/folder with hidden files still converting, selection reset and filtering of newly added files, Include checkbox exclusion/inclusion, locked editor and edit preservation/restoration for excluded files, priority promotion when excluding a winner, bulk Skip/Include Selected buttons and their enabled states, locked include controls while converting, session-only exclusions reset on remove/clear/new window, read-only scrollable hint box content, output-folder selection/persistence/fallback, whole-window scroll area and scrollbar policies, roomier section sizes and larger default window constants, clamped centring on small screens, scrolling the main window/file list/hint/log on overflow, separate editor window behaviour (open/reuse/close, double-click, blocked states, read-only while running, source refresh), editing in the separate window, automatic suggestion on open with undo (including dense text), **Suggest Structure**, **Reset Edits**, style panel rows/roles after suggestion, panel/editor selection syncing, applying styles, multi-line numbering, undo, disabled states and reset, edits applied to each target, edits kept on close, discard confirmations and close behaviour, rename dialog validation/auto-follow/locked extensions, rename button and `F2` behaviour and lock while converting, input rename confirmation/cancel/collision failure, remapping of edits/previews/suggestions/editor/exclusions and duplicate-plan rebuild on input rename, case-only rename, custom output names before Convert with target-extension switching, edited custom output collision auto-numbering in an output folder, reset to default and session-only clearing on remove/clear/restart, and `ThemeUiTests` covering light/dark stylesheets and palettes, the header toggle updating window/table/status colors, persisted dark-theme restore, and in-progress status color remapping when switching themes.

The UI tests set `QT_QPA_PLATFORM=offscreen` automatically, so they also run without a visible desktop.

### Build the exe

```powershell
.\build.ps1
```

This runs `myenv\Scripts\python.exe -m PyInstaller --noconfirm --clean FileConverter.spec` and writes `dist\FileConverter.exe` (about 50 MB; 49.4 MB / 51,805,251 bytes as built for v1.8.0). Equivalent manual command:

```powershell
.\myenv\Scripts\python.exe -m PyInstaller --noconfirm --clean FileConverter.spec
```

The spec bundles `assets\icon.ico` and `assets\icon.png`, embeds the icon and `version_info.txt` metadata into the exe, and excludes unused Qt modules (WebEngine, Quick, Multimedia, Pdf, etc.) that come with the full PySide6 meta-package. `converter.ui.resource_path()` resolves bundled files from `sys._MEIPASS` when frozen and from the project root when running from source.
