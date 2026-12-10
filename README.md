# XLDB

A Flask interface for searching, comparing, and editing linguistic collections,
branded **Parallel Words**. Each collection has its own SQLite database,
workbook template, content, column and row type definitions, and Trash.
Collections can be etymon tables or plain tables. A small catalog database lists
the collections and stores browser preferences.

Read [HANDOFF.md](HANDOFF.md) for development continuity and
[DEPLOYMENT.md](DEPLOYMENT.md) before deployment work.
Use [MANUAL_TESTING.md](MANUAL_TESTING.md) for the user acceptance checklist.
The checklist currently marks T01–T16 and T81–T82 complete; the remaining 90 of
108 tasks, including import-review/Trash-rename checks T107–T108, are pending. Automated test results are
recorded separately in HANDOFF.md and do not change user acceptance status.
Administration is available at `/admin/` (also linked from the page header).
See [ADMIN_DESIGN.md](ADMIN_DESIGN.md) for its interface and access rules; the
[original static preview](design/admin/index.html) remains available as a design reference.

**Interface language and editing translations**

Romanian is the default. Use **Română / English** in any page header to switch
between the two languages. The choice is saved in a separate browser cookie for
one year and also applies to administration and export pages. The switch works
without JavaScript. A cell editor must be closed or cancelled before switching;
the current applied search/filters and selected etymon are retained.

All interface messages are in [translations.json](translations.json), encoded in
UTF-8. Each stable English message key has editable `ro` and `en` display values:

```json
"Search": {
  "en": "Search",
  "ro": "Caută"
}
```

Edit the values, keeping the keys and named placeholders such as `{count}`,
`{name}`, or `{value1}` intact. Values are plain text, not HTML. Restart the server
and reload open pages after editing the file. No translation service or network
request is used. `DEFAULT_UI_LANGUAGE` in `config.py` controls the default for
browsers without a saved choice; its normal value is `ro`.

Collection names, worksheet names, imported column/row labels, saved content,
formatting, snapshots, and editor names retain their original text in either
interface language. A new entry's suggested initial text is localized as
`[De completat]` / `[To be added]`. DELETE remains the exact confirmation token.
Command-line tools continue to use English. Romanian administrator timestamps
use `dd.mm.yyyy`, with the existing Europe/Bucharest UTC offset.

**Create collections and start the server**

Run these commands from the project directory after installing `requirements.txt`:

```bash
# Import one sheet; omit --sheet to select the first worksheet.
.venv/bin/python manage_collections.py create "Gastronomy" --workbook "db/my workbook.xlsx" --sheet "Sheet 1"

# An empty collection starts with the standard language columns and four row types.
.venv/bin/python manage_collections.py create "Fashion"

# Plain tables: headed columns, ordinary rows, no etymon grouping.
.venv/bin/python manage_collections.py create "Editorial notes" --type plain --workbook "db/notes.xlsx" --sheet "Notes"
.venv/bin/python manage_collections.py create "New notes" --type plain
.venv/bin/python manage_collections.py list

# Set the shared edit password (hidden prompts); browsing works without it.
.venv/bin/python manage_access.py set-edit-password

# Defaults to data/catalog.sqlite3 and http://127.0.0.1:5000.
.venv/bin/python main.py
```

Choose a collection in the page header. Bookmarks and all search/edit/export
requests use `/collections/<collection-id>/...`. Different tabs can work in
different collections safely. Search, selection, display mode, and Edit mode
are remembered separately for each browser profile and collection; tabs showing
the same collection still share these preferences. Table layouts are stored
locally in the browser, keyed by collection identity.
Resized column widths remain in place while saving cells, searching, or receiving
live updates in either table type, and return after reloading. **Reset layout**
clears the saved layout. If browser storage is unavailable, widths still remain
in place during the current page session.

Selecting an etymon keeps the left list at its current scroll position. Previous/
next navigation reveals the selected item only when it would be offscreen; a
reload reveals the remembered selection. The selected item has a green edge and
an arrow; hovering another item does not mark it as selected. Cell saves, display
switches, and live updates keep the list position, including when deliberately
scrolled away from the selection. New searches start at their first result.

No collections are imported automatically. An empty catalog shows an empty
landing page until an administrator creates a collection. **Admin → Collections**
creates empty collections, imports Excel worksheets, and manages recoverable
Collections Trash. Import names default to the selected worksheet, with (1), (2),
and so on added for names already used by active or trashed collections. Automatic
suggestions follow worksheet changes; a name you type is retained. **Suggest name
for worksheet** refreshes the suggestion and also works without JavaScript.

**Admin → Collections → Rename collection** changes an active collection's name.
**Collections Trash → Rename collection** changes a removed collection's name
without restoring it, freeing its previous name for a corrected import. It stays
in Trash with the same ID, contents, history, and preferences; later restoration
uses its new name. Names must remain unique across active collections and Trash.
Renaming a trashed collection changes only the catalog and does not open its
retained database. Old rename/restoration forms must be refreshed after a rename.
An active collection rename requires a unique name and is blocked while any cell
editor is open in that collection. Edit mode without an open cell is allowed;
editors in other collections do not block it. Closing/Cancel releases the restriction. Renaming
preserves the collection's ID/bookmarks, workbook, content, history, Trash, and
preferences. An already-open collection page picks up its new name on the next
live refresh. The main header prominently shows only the collection name; in
single-database mode it uses the worksheet name. Local create/import/register commands remain available;
registering an existing database still requires the local command.

To put the catalog elsewhere, pass the same path to both commands:

```bash
.venv/bin/python manage_collections.py --catalog /path/to/catalog.sqlite3 create "Gastronomy" --workbook /path/to/source.xlsx
.venv/bin/python main.py --catalog /path/to/catalog.sqlite3 --local --port 8080
```

Collection files are created under `collections/` beside the catalog, with
UUID filenames. The catalog records their absolute paths. Keep the catalog and
its collection files together when backing up; moving them to another directory
requires updating the catalog paths or registering the files in a new catalog.
Register an existing **new-format** collection with
`manage_collections.py register "Collection name" /path/to/collection.sqlite3`.
The same identity or name cannot be registered twice in one catalog.

**Plain tables**

Choose **Plain table** under **Table type** in Admin → Create collection or the
Excel import review. The local create command uses `--type plain`; its default is
`--type etymon`. Existing collections keep their etymon type. An empty plain
table starts with one editable `Cuvânt` column. Types cannot be changed in place.

A plain import uses nonblank first-row headings, including column A. Unheaded
columns are ignored, as are rows with no data in any headed column. Blank cells
inside included rows stay blank. Duplicate exact headings and any merged cells
in the selected worksheet abort import. Text, spacing, line breaks, and supported
rich fonts are retained; source backgrounds are ignored. Formula expressions
become literal text. **Import review** lists formula coordinates for all worksheets, including before
a different worksheet is selected without JavaScript. **Review worksheet** also
checks the selected table type's layout. When **Etymon table** is selected, it
checks ETIMON/ markers in column A, headed data columns, duplicate headings,
and content before the first marker. Data only in column A without a marker
is rejected too. Errors identify rows/cells and suggest **Plain table** for
ordinary rows; the selected type and typed name stay unchanged. Empty/header-only
worksheets and marker-only etymon sections remain valid. A successful review
confirms validity without creating a collection or consuming the upload. The
same checks run on import even when review is skipped. Formula warnings do not
block import. CLI imports print formula coordinates as warnings and keep the
formulas as literal text. Source files are never changed.

Plain rows have no etymon membership, category, or label column. Double-click any
content cell in Edit mode, including the first column, to use the shared rich-text
editor. **Add row** appends at the bottom using the first stored column for its
initial text. Row deletion uses recoverable Trash, with the usual authentication,
locks, attribution, revision checks, and automatic refresh.

**Manage columns** in Edit mode appends at the right, renames, moves a column to a
chosen position, or permanently deletes it. New headings must be nonblank,
unique, and at most 200 characters. Column order is shared and exported; surviving
row/column/cell identities stay stable. Close every cell editor in that collection
before a column change. Editors in other collections do not block it. Old forms
and drafts are rejected after relevant content/structure changes.

**Permanently delete column** requires `DELETE` and warns that recovery is
impossible. It removes all cells in that column, including cells in trashed rows,
column-specific history, and those values in retained row/deletion/recovery
snapshots. A minimal audit retains the column name, editor, and time, with no cell
contents. Later row recovery cannot restore the column. The stored selected-sheet
template is scrubbed too. Other collections, original files, and external backups
are untouched; this is application-level removal, not storage-level erasure.

**Sort by** and **Ascending / Descending** change only this browser's view, using
case-insensitive text. **Stored order** returns to imported/appended row order.
Search hides nonmatching rows while retaining their relative order or the applied
view sort. Regex, diacritics, highlights, first-match scrolling, column visibility,
widths, and draft protection use the shared controls. Sorting survives searches
and live refresh within the current page; a full reload starts in stored order.

Every plain export uses all active database rows in stored order and the shared
column order, regardless of search or hidden columns. It uses the same clean
SQLite-only exporter as etymon tables: one worksheet per selected collection,
left/top aligned wrapped text, saved font formatting, calculated widths/heights,
and white backgrounds unless a different whole-cell fill is explicitly saved.
Formula-looking cells export empty; SQLite values remain unchanged. Single exports
omit unrelated original sheets. Combined exports may mix plain and etymon tables.

**Fresh database format**

The collection redesign starts from scratch, as agreed. Schema versions 1–3 are rejected
with a reimport message and left unchanged. Reimport the desired Excel workbook
into a new collection; export older saved edits using the previous application
version first if they need to be carried forward. No migration is attempted.
Existing source workbooks and database files are not replaced by collection creation.
Normalized schema-4/5/6/7 collections upgrade automatically to schema 8, retaining
existing etymon contents and adding canonical collection type/structure metadata.
Earlier upgrades add
edit history, its editing lifecycle fields, and a committed-content version
counter. Their content, IDs, formatting, and Trash are retained. No reimport is needed for that update. Earlier edits have no retroactive attribution.

Within each collection, `column_definitions` stores exact names, display order,
original Excel column positions, and result-title priority. `row_types` stores
the default labels, display order, etymon-marker role, whether rows can be added,
and default background colors. `dataset.initial_column_id` selects the etymon initial-text column (French by
default); plain rows initialize the first column in stored order.
`row_metadata` links each row to its type while retaining its exact original
label spelling/spacing and number. `cells` links permanent row and column IDs
to saved HTML, searchable text, fill, revision, and line spacing.
`cell_records` is a joined view exposing the familiar DataFrame fields.
Etymons, columns, row types, rows, and cells have stable IDs; each collection
has a UUID. Original label variants remain intact even if a type's default
label is changed for future rows.

Runtime display order, title selection, row creation, and marker protection use
these database definitions. Constants in `df_search.py` and `config.py` only
seed the default definitions on import/empty creation. Etymon definition management
requires local database administration. Plain-table columns have the Edit-mode
management described above. The etymon importer expects the source layout documented below.
A temporary DataFrame reconstructs the selected etymon's display; SQLite is
the source of truth.

**Clean up existing etymon cell colors**

`normalize_etymon_colors.py` regularizes colors and sets all cell fonts to
**Times New Roman** in existing schema-7/8 etymon collections
directly in SQLite, without reimporting Excel. Preview a test collection first:

```bash
.venv/bin/python normalize_etymon_colors.py /path/to/test-collection.sqlite3 --details

# Close/cancel cell editors, then stop the app before applying.
.venv/bin/python normalize_etymon_colors.py /path/to/test-collection.sqlite3 --apply
```

The default (or explicit `--dry-run`) is read-only. `--apply` automatically creates
a timestamped, owner-only SQLite backup beside each database before changing it;
`--backup-dir /path/to/backups` chooses another directory. Backups include committed
WAL data. Restart the app after applying and reload browser pages, because the
app caches some empty-cell backgrounds. An unexpired cell editor blocks cleanup.

The script sets the **whole content cell's** font color to:

- Blue `#0000FF` when its initial sequence of uppercase words includes a word
  starting with `NEPRELUAT`, including `TERMEN NEPRELUAT`, `SENS NEPRELUAT`, and
  inflected forms such as `NEPRELUATĂ`. Leading spaces/quotes and punctuation
  between uppercase words are allowed; the first lowercase/mixed-case word ends
  the prefix. An occurrence later in ordinary prose does not qualify.
- Otherwise red `#FF0000` for the etymon-marker row type
  (`ETIMON/ CORESPONDENTE ROMANICE`, including its existing label variants).
- Otherwise black `#000000` for other row types.

Cell and row-label backgrounds are reset to each collection's saved row-type
defaults, including empty cells. The standard backgrounds are light blue
`#D9E2F3`, orange `#F7CAAC`, yellow `#FEF2CB`, and green `#B7E1CD` in canonical
row order. Every content cell and rich-text run uses Times New Roman; exported
worksheet headers and row labels use it too. Text, spacing, bold/italic/underline,
font sizes, other formatting, IDs, and search text are preserved. Existing font
families, intentional old font colors, and inline background highlights are
replaced by these rules. If you already ran the color-only version, rerun the
updated script with the same preview/apply commands to normalize the font family.

The saved workbook template is patched so exports and empty cells use the cleaned
colors too. Original Excel files, other worksheets, credentials, and catalog
preferences are untouched. Recoverably deleted rows inside the selected collection
are cleaned as well, so restoring them retains the new colors. Existing history
is preserved; changed cells receive attributed before/after history records
(`--editor-name "Your name"` changes the default `Local administrator`). Repeating
the cleanup without intervening changes makes no further edits or backups.

Select several explicit database paths, or use a catalog to choose active
collections by name/UUID:

```bash
.venv/bin/python normalize_etymon_colors.py /path/to/first.sqlite3 /path/to/second.sqlite3
.venv/bin/python normalize_etymon_colors.py --catalog data/catalog.sqlite3 --collection "Test collection" --details
.venv/bin/python normalize_etymon_colors.py --catalog data/catalog.sqlite3 --all
# After reviewing the preview, stop the app, then add --apply to the same command.
```

`--collection` can be repeated. `--all` excludes Collections Trash; an explicit
database path can target a collection stored there if needed. A catalog or access
database cannot be used as a collection database. Unsupported schema versions are
rejected without migration. All selected databases are checked before applying,
and each database commits atomically; a later failure does not undo changes already
committed to earlier databases. Keep the printed backups until you have verified
the results. This is a one-time maintenance tool, not a formatting restriction on
future edits or imports. It uses the existing project environment and requires no
Nginx change.

**Audit repeated etymon rows (read-only CLI)**

`check_etymon_rows.py` checks that each active etymon has one etymon-category
row, using the saved `row_types.is_etymon` role rather than matching a label's
spelling. It counts table rows, not individual language cells. This detects a
missing category label after an ETIMON/ row: the importer carries the last label
forward, potentially classifying several definition rows as etymon rows.

Run on the actual remote databases after copying/pulling the script:

```bash
cd /opt/ParallelRomanceDB
sudo -u xldb .venv/bin/python check_etymon_rows.py \
  --catalog data/catalog.sqlite3 --all \
  --base-url https://capibara.hopto.org:8080/

# Or choose one active collection by exact name or UUID; repeatable.
sudo -u xldb .venv/bin/python check_etymon_rows.py \
  --catalog data/catalog.sqlite3 --collection "MODA_test" \
  --base-url https://capibara.hopto.org:8080/

# Explicit collection database paths are also accepted, without --catalog.
.venv/bin/python check_etymon_rows.py /path/to/collection.sqlite3
```

The report gives collection, etymon number/title, marker-row count, stable row/
cell IDs, short text previews, and original worksheet rows where available.
Browser links open the affected etymon; inspect its numbered ETIMON/ rows there.
Stored sheet positions are database metadata, not necessarily coordinates in a
fresh alphabetized export. `--json` emits the same report as structured JSON.
No website credentials are required by the script; it does not contact the site.

This is a **read-only, standard-library-only script**: it opens existing SQLite
files with `mode=ro` and query-only transactions, performs no migration/repair,
and can run while the server is available, including with committed WAL data.
It supports collection schemas 7/8, skips plain tables, and excludes Collections
Trash and trashed rows/etymons. Empty imported marker headings can legitimately
have no stored data row; these are accepted and counted separately. A missing
marker without such a source heading is reported too. The script does not read
the saved workbook blob or change import/export behavior.

Exit status is **0 when the audit completes**, including when findings need
review; **2 means a usage, database, or partial-audit error**. A failed collection
is listed as an error while other selected collections are still inspected.

**Repair the seven BLOUSE etymon rows (remote CLI)**

`repair_blouse_rows.py` performs only the agreed BLOUSE correction. It finds the
active BLOUSE headword in the chosen collection, checks for seven consecutive
etymon rows numbered 1–7, and previews these changes:

- N=1 stays unchanged, including all its cell content and formatting.
- N=2–3 become **SENSURI DE BAZĂ**, numbered 1–2.
- N=4–7 become **EXTENSII SEMANTICE**, numbered 1–4, using the existing full
  category name and its configured background color.
- The six changed rows receive their category backgrounds, including empty
  browser cells. Their text becomes black except existing pure-blue text
  (`#0000FF`, including equivalent CSS spellings), which stays blue. Text
  highlights, other formatting, whitespace, cell/row IDs and source positions
  are preserved. Other rows, including specialized senses, are untouched.

Run from the installed project directory with its existing environment. Default
mode is read-only and the default catalog selection is `MODA_test`; no local
etymon number or collection UUID is hardcoded for the remote database.

```bash
cd /opt/ParallelRomanceDB
sudo -u xldb .venv/bin/python repair_blouse_rows.py \
  --catalog data/catalog.sqlite3 --collection MODA_test

# Close/cancel browser editors, take the normal database backup, then:
sudo systemctl stop parallel-words.service
sudo -u xldb .venv/bin/python repair_blouse_rows.py \
  --catalog data/catalog.sqlite3 --collection MODA_test --apply
sudo systemctl start parallel-words.service

# Recheck after restarting, then reload BLOUSE in the browser.
sudo -u xldb .venv/bin/python check_etymon_rows.py \
  --catalog data/catalog.sqlite3 --collection MODA_test \
  --base-url https://capibara.hopto.org:8080/
```

Apply also makes its own SQLite backup, including committed WAL data, beside the
collection DB: `DB.sqlite3.blouse-rows-backup-TIMESTAMP.sqlite3`, readable only by
its owner. `--backup-dir PATH` selects another directory writable by `xldb`.
Inspect the printed backup path. The correction commits in one transaction;
backup failure or any repair/history error leaves database content unchanged.
History records the six before/after rows and their existing cells as a
**Formatting cleanup** event attributed to **BLOUSE row repair**.

The script refuses active editors, unexpected row layouts, occupied destination
numbers (including Trash), missing/ambiguous categories or unsupported cell
markup/colors. Do not force past an error; inspect it first. It supports schema
7/8 etymon collections without migration and accepts an explicit DB path instead
of `--catalog`. `--etymon N` adds an optional ID check, while still verifying the
BLOUSE title. A repeat run with the requested categories/numbers already present
makes no changes or backup; it does not overwrite subsequent formatting edits.
The original Excel file stays untouched. Only targeted fills in the database's
saved template change, because the browser still uses these for empty cells;
clean exports continue to use SQLite data exclusively.

**General formatting cleanup (remote CLI)**

Use the new `normalize_formatting.py` for the agreed, color-preserving cleanup of
schema-7/8 etymon collections and schema-8 plain collections. The older
`normalize_etymon_colors.py` deliberately overwrites foreground colors and is a
different operation; do not substitute it for this cleanup.

Run the new script from the installed project directory, using the same account
that owns the application data. No app startup or schema migration is performed.
First make your normal backup, then preview while the website remains available:

```bash
# Replace the website URL (including its port/path prefix if applicable).
.venv/bin/python normalize_formatting.py --catalog data/catalog.sqlite3 --all \
  --report data/formatting-preview.html --base-url https://YOUR-HOST/

# Or choose one collection by exact name/UUID; --collection is repeatable.
.venv/bin/python normalize_formatting.py --catalog data/catalog.sqlite3 \
  --collection "Test collection" --report data/formatting-test-preview.html \
  --base-url https://YOUR-HOST/
```

Download the HTML report and open it in your browser. It lists all flags first,
with readable original text, proposed formatting, foreground/background swatches,
collection/category/row/column, and stable cell/row IDs. Website links open the
etymon or search the plain table; they do not yet pinpoint a particular cell or
distinguish duplicate search results automatically. The reported row/category
and column identify the target. Normal browser navigation may change the current
search/selection. Row/etymon Trash links require administrator access. The script
does not upload/publish reports, access the website, or require its credentials.
Reports are created owner-only and never overwrite an existing file.

After reviewing, close/cancel editors, stop the application service, and take a
fresh backup if browser edits occurred after the earlier backup. On the remote
installation described in DEPLOYMENT.md, the service is `parallel-words.service`.
Apply with a **new report filename**, then restart the service and reload browsers:

```bash
.venv/bin/python normalize_formatting.py --catalog data/catalog.sqlite3 --all \
  --apply --editor-name "Local administrator" \
  --report data/formatting-applied.html --base-url https://YOUR-HOST/
```

The script also creates a timestamped, owner-only `.formatting-backup-*.sqlite3`
backup before changing each database, including committed WAL data.
`--backup-dir PATH` chooses another backup directory. `--all` excludes Collections
Trash; an explicit database path can target one retained there, but its website
view is unavailable until restored. Deleted rows inside a selected collection
are included, so recovery keeps their cleaned formatting. Missing/unsupported
databases and active cell editors block apply. Preview is allowed with editors
open; apply recomputes from current data under a write transaction. All selected
collections are validated before the first write, but commits are per database:
a later failure does not undo earlier successful collections. Retain the printed
backups. Repeating an unchanged cleanup performs no writes or new backups.

The cleanup:

- Sets existing content to **Times New Roman, 12 pt**, removes stored line-spacing
  overrides, and lets the browser inherit its current 1.6 line spacing. Scripts
  retain their superscript/subscript position and relative smaller size. Preserves
  bold, italic, underline variants, strikethrough, and exact foreground colors
  (including existing blue notices); color spellings are canonicalized to hex.
- Sets whole-cell/row fills to each saved category default, or white in plain
  tables, preserving inline text highlights. Normalizes stored rich plain-table
  heading HTML without changing exact heading names/whitespace, IDs or order.
- Removes ordinary spaces at cell/line edges; internal runs of **20 or more**
  ordinary spaces become one newline, even across rich-text runs. Runs of **8–19**
  spaces are retained and flagged for review. Existing line breaks, blank lines,
  tabs, nonbreaking spaces, diacritics and all other characters survive. Search
  text is updated consistently with the cleaned content.
- Removes inherited font/size/spacing/layout clutter and redundant spans while
  retaining meaningful formatting/reset boundaries. Unsupported markup/colors/CSS
  and mixed paragraph alignment are flagged and the cell is left unchanged,
  rather than silently losing information.
- Flags matching foreground/background colors, contrast ratios below 3 against
  the resulting background, ambiguous spacing, and potentially oversized export
  cells. It does **not** silently recolor flagged content. Text beginning with `=`
  is retained and flagged; rendering it blank belongs to the later exporter work.

Cell changes increment revisions and receive attributed before/after `save_cell`
history; row-background and plain-heading changes use `normalize_formatting`
history events. Affected row generations/content versions advance to reject stale
drafts. Existing history, Trash/deletion snapshots, identities, names/order,
translations, browser preferences/layout storage, original workbooks and
credentials are retained. The stored etymon template's selected-sheet base fonts
and fills are patched for the **current browser's empty-cell backgrounds**; its
formulas/references, rich strings, unrelated sheets and other ZIP parts remain.

This command does not change future editing/import defaults or add paragraph
alignment controls. The separate clean exporter now uses SQLite formatting with
left alignment and calculated sizing, as described in the export section below.

**Inspect cleanup differences in History**

Admin → History → an event now compares saved before/after content. Changed text
is red; additions are underlined and removals are struck through. Changed spaces
appear as `·`, tabs as `⇥`, and line breaks as `↵`; runs longer than eight whitespace
characters show a count (for example `⟦448 × ·⟧`). Unchanged text retains its normal
appearance. The comparison reads saved HTML as text, so leading/trailing spaces
trimmed from older search-text snapshots are still visible as removals.

Expand **Formatting (HTML as text)** to see changes to font/style markup, or
**Snapshot details** for metadata changes such as cell backgrounds. The original
JSON remains available under **Original snapshot (JSON)** for exact inspection or
copying; visual whitespace markers are only part of the diff view. Formatting-only
edits are identified explicitly. Cleanup metadata events have a **Formatting
cleanup** action/filter. Added/deleted/recovered cells are paired by their stable
identities; unsaved/cancelled editing sessions are not shown as saved deletions.
All saved markup stays escaped. These are read-only views: existing records,
snapshots, attribution and contents are not rewritten. English/Romanian and
JavaScript-disabled administration are supported. Install the changed app files
before using this view remotely; no remote update is performed automatically.

**Serving and single-database tools**

Local access is the default. Use `--public --port 8080` to bind all IPv4
interfaces, or `--host IP` for a specific interface. These flags are mutually
exclusive. Waitress serves the app. Read [DEPLOYMENT.md](DEPLOYMENT.md) for
HTTPS proxy settings, trusted hosts, secure cookies, and service permissions.
Browsing, search, and Excel download are public. Editing requires the shared
global edit password and a self-declared editor name, as described below.

**Administration**

Set a separate global administrator password locally before using `/admin/`:

```bash
.venv/bin/python manage_access.py set-admin-password
# If the server uses a custom access file:
.venv/bin/python manage_access.py --database /path/to/access.sqlite3 set-admin-password
```

Use the same access file as the running server (normally `data/access.sqlite3`).
The command prompts twice with hidden input; no default admin password is created.
Use a different password from the shared edit password. Until it is configured,
the admin login page explains that local setup is required. The same command
resets a forgotten administrator password and revokes existing administrator logins.

Open **Admin** in the header, or visit `/admin/`, and enter an administrator name
and password. This browser-session login is independent of editing: the edit
password grants no administration access, and an admin login does not silently
activate editing. Admin sign-out leaves an independent editor login intact.
The interface uses plain HTML forms and works with JavaScript disabled.

The overview and collection selector lead to:

- **Collections:** create a uniquely named empty collection, or upload an `.xlsx`
  or `.xlsm` workbook and choose the exact worksheet and new collection name.
  Etymon tables start with standard columns/row types; plain tables start with one ordinary column. Imports use the existing
  workbook layout validation. The original workbook is retained internally; exports
use only the saved collection data and formatting.
  A failed import leaves no partial collection. Cancel removes the staged upload.
  Pending uploads belong to the current admin login, expire after 30 minutes,
  and are cleaned up on the next upload/import request.
- **Collections Trash:** review removal, type `DELETE`, and confirm. Active cell
  editors block removal. Removed collections disappear from public routes and
  both collection selectors; existing bookmarks return 404 until restoration.
  Reload an already-open page to update its collection chooser. Restore from
  Collections Trash with the original IDs, database, workbook, content, history,
  preferences, and row/etymon Trash. Names remain reserved until a collection is renamed in Trash; its previous name
  then becomes available. Restoration uses the current name. There is no permanent
  deletion. Collections Trash is separate from the selected collection's row Trash.
- **Passwords:** change either global password after re-entering the current
  administrator password. Changing the edit password revokes editor logins while
  retaining admin access. Changing the admin password signs out all administrators,
  including the current one, without revoking independent editor logins.
- **Trash:** filter pending/recovered rows or etymons, inspect retained text, then
  review and confirm recovery. Restore a containing etymon before a separately
  deleted row. Original IDs, numbers, content, and formatting return, recovery is
  attributed to the admin name, and open collection views update automatically.
  Large previews show at most 200 cells; recovery restores the complete entry.
- **History:** filter by etymon, editor, action, outcome, and local date range;
  browse 50 events per page; inspect before/after text and escaped formatting
  snapshots. Saved changes are the default; activity shows cancelled, unchanged,
  active, expired, and revoked editors. Unsaved typing is never recorded.
- **Active editors:** see current cell locks and contact/expiry times, with a
  manual Refresh link. This does not provide forced lock takeover.

Times display Europe/Bucharest with UTC offsets; storage remains UTC. Every
admin POST checks the admin grant and CSRF. Recovery confirmations also bind the
collection, item, and login's form context. Admin pages are uncached. Permanent plain-column deletion is available to authenticated editors as described
above. Other permanent purges, revision revert, and etymon definition editing
remain unavailable.
Local tools remain available. Use HTTPS for remote admin access, as for editing.

The access database upgrades additively from schema 1 to 2, retaining existing
credentials and grants and adding `admin_events`. Password changes and their
audit metadata commit together, without passwords/hashes in audit records.
Recoveries use the collection's existing transactional history. Collection schema
7 and workbook data are unchanged by the access upgrade. No reimport is needed.
The catalog upgrades additively from schema 1 to 2, retaining collection entries
and browser preferences and adding removal state and attributed collection events.
Collection management requires catalog mode (`--catalog`), not single-file mode.

Workbook uploads default to 25 MiB, with a 100 MiB expanded archive limit,
2,000 archive members, 500,000 populated cells across the workbook, and a
2,000,000-cell selected-sheet grid. Browser imports support up to 100,000 rows
and 256 columns. DTD/entity XML, encrypted archives, and duplicate ZIP members
are rejected. `COLLECTION_UPLOAD_*` settings in `config.py` control the configurable
bounds. Only workbook uploads get the larger body allowance; other requests
retain the 64 KiB limit. See DEPLOYMENT.md for the proxy upload setting.

**Edit access and attribution**

Before enabling edits, set the global password locally:

```bash
.venv/bin/python manage_access.py set-edit-password
```

The command prompts twice with hidden input. It stores a salted password hash,
never the password, in `data/access.sqlite3`. Do not put passwords in source,
command arguments, or environment variables. Setting/changing the password
revokes all existing edit logins immediately, without restarting the server.
If no password is configured, browsing/export work and editing stays disabled.

With a custom catalog, the access database defaults to `access.sqlite3` beside
that catalog; single-file mode uses the collection database's directory. To
select an explicit shared location, use matching paths:

```bash
.venv/bin/python manage_access.py --database /path/to/access.sqlite3 set-edit-password
.venv/bin/python main.py --catalog /path/to/catalog.sqlite3 --auth-database /path/to/access.sqlite3
```

`AUTH_DATABASE_PATH` in `config.py` is another option. New access files are
created with owner-only permissions. Keep the access database in backups too;
losing it requires setting a new edit password and signing in again.

Click **Edit mode** to open **Who is editing?** and enter your name and the shared
password. Cancel or an incorrect password leaves the collection unchanged.
The header shows the signed-in name and offers **Change editor** and **Sign out**.
This login covers all collections and tabs in the same browser session. Switching
to Search mode retains the login. A later browser session must sign in again;
there is no “remember me” option and no login data in localStorage.
Browser session restoration can restore session cookies; **Sign out** explicitly
revokes access even if a browser restores an old cookie.

Close/cancel a cell draft before changing identity or signing out. A draft/token
opened under one login cannot be saved under another person's name. Creation
dialogs also carry the opening login identity, so an old tab's Add action is
rejected after changing editor elsewhere. Sign-out
and password changes revoke access on the server across tabs; a stale tab may
still show old controls until refresh, but cannot save. Rejected saves retain
the draft so the user can copy it before cancelling/reloading. Password attempts
are limited to ten failures per client IP in five minutes per application process.

Each successful cell save completes its open `edit_history` record. A row/etymon
addition, deletion, or local Trash recovery adds a completed record to that collection's database. It includes
UTC time, action, editor name/session identity, permanent target IDs, exact row
label/number and column name, and before/after content snapshots. The content
write and history completion commit together. A rejected save leaves its
editing-session record active until closed or expired, with no saved change.
Local Python/CLI modifications without a browser identity are attributed to
**Local administrator**. No-op Close records an unchanged editing session without writing cell content. Existing imported content has no invented editor identity.

Administrators can inspect history locally:

```bash
.venv/bin/python history.py data/collections/COLLECTION-ID.sqlite3
.venv/bin/python history.py data/collections/COLLECTION-ID.sqlite3 --etymon 1 --limit 50
.venv/bin/python history.py data/collections/COLLECTION-ID.sqlite3 --json
```

`--json` includes exact before/after snapshots. History is available through the protected admin interface or local CLI;
it is not public or exported into Excel. There is no revision-revert UI.
Cell editors now acquire an exclusive lock before Quill opens. Another editor
cannot open that cell or delete its containing row/etymon, including from another
tab under the same login. The server names the person holding the lock. Editing
a different cell in the same row or etymon remains allowed; an inline notice
lists the other editors and their row/column. It requires no extra confirmation.
Notices update with background contacts. Collections remain independent.

An open editor sends a heartbeat every **30 seconds**, independently of typing
or mouse activity. It can remain open indefinitely while connected. Without
contact for **five minutes**, its lock expires. Save, Cancel, and unchanged Close
release it immediately when connected. Page departure attempts a best-effort
release; a crash, sleep, or network interruption can leave the lock until expiry.
These intervals are `EDIT_HEARTBEAT_SECONDS` and `EDIT_LEASE_SECONDS` in config.py.

If a lease expires, is revoked, or cannot be renewed before its deadline, the
draft stays visible and selectable for copying, with saving/typing disabled.
Copy it, Cancel, reload, and open the cell again. A late heartbeat/save cannot
reclaim a lock now held by someone else, and closing an old editor cannot
release the replacement editor's lock. Existing revision/generation checks
remain in force. Password changes/sign-out make old locks available to another
valid login on their next lock/deletion request. A server restart invalidates
open editor tokens; Cancel can release the old lock, otherwise it expires.

The **same `edit_history` row** controls an open editor and records its outcome.
It starts as `active` with the person, permanent row/column IDs, exact
label/number/column, original content, start time, last-contact time, expiry,
and a hash of an opaque per-editor lease token. Save updates that row to
`saved`, adding the new content, cell ID if newly populated, and finish time,
in the same transaction as the content write. Close without changes becomes
`unchanged`; Cancel becomes `cancelled`; abandonment becomes `expired`; a
revoked login becomes `revoked`. These states never masquerade as saved changes.
Creation, deletion, and local writes remain completed history events.

The normal history command lists actual changes, newest completion first.
Include editing activity, cancellations, and expiry with:

```bash
.venv/bin/python history.py data/collections/COLLECTION-ID.sqlite3 --sessions
.venv/bin/python history.py data/collections/COLLECTION-ID.sqlite3 --sessions --json
```

`store.edit_history(include_sessions=True)` exposes the same lifecycle records.
Expiration is applied when needed by a lock, write, deletion, or history request;
no separate cleanup daemon is required.

**Updates from other users**

Visible collection pages check for saved changes every **five seconds**, including
pages used only for browsing. A lightweight version check fetches a new workspace
only when content changes. Cell saves, row/etymon additions and deletions, local
Trash recovery, and definition changes are included. Opening/closing an editor,
heartbeats, and other activity without a content change do not trigger refreshes.

Updates preserve the selected etymon (while it still matches), applied search,
formatted/plain display, table widths/visibility, saved row heights, scroll
positions, and unsubmitted search text/filter choices. Result counts, titles,
and previous/next links update too. If the selected etymon disappears or no
longer matches, the view selects the first remaining match or shows no results.

An open cell editor or creation/deletion/login dialog postpones refreshes. A
notice explains that changes are waiting; drafts remain intact and locks keep
renewing. Closing the editor/dialog allows the pending update. A refresh already
in flight is discarded if an editor opens or navigation changes the view before
it arrives. Browsers retry after temporary network failures and check when a
hidden tab becomes visible again. Hidden tabs pause periodic checks.

`LIVE_REFRESH_SECONDS` in config.py controls the interval (a positive integer;
restart after changing it). Change checks and background workspace GETs are
collection-scoped, public, uncached, and do not save browser preferences. Schema 7
stores `dataset.content_revision`; SQLite triggers advance it in the same
transaction as content changes, including local tools. Failed/rolled-back writes
never announce a change. No WebSocket service or separate background worker is
needed.

`access_control.py` separates credentials, browser sessions, and authorization.
Credentials have role (`editor`/`admin`) and scope (`global`/`collection`) fields;
the **global editor** and **global administrator** grants are implemented.
Collection-specific policies remain future work in the authorization layer. There are no
personal accounts or name-uniqueness rules; names are self-declared.
Hashing uses [Werkzeug's password helpers](https://werkzeug.palletsprojects.com/en/stable/utils/#werkzeug.security.generate_password_hash),
and cookie lifetime follows [Flask's browser-session settings](https://flask.palletsprojects.com/en/stable/web-security/#set-cookie-options).

Single-database mode remains available for local tools and explicit exports:

```bash
# Import into a fresh file, or reopen it if already initialized.
.venv/bin/python main.py "db/my workbook.xlsx" --database db/new-research.sqlite3

# The workbook is no longer needed after import, including for export.
.venv/bin/python main.py --database data/collections/COLLECTION-ID.sqlite3
.venv/bin/python main.py --database data/collections/COLLECTION-ID.sqlite3 --export
.venv/bin/python main.py --database data/collections/COLLECTION-ID.sqlite3 --export --export-dir exports
```

Explicit workbook mode without `--database` uses a sidecar named
`<workbook filename>[.<sheet-name hash>].sqlite3`. Existing initialized databases
win over Excel: restart never reimports a changed workbook. Use a new path to
import another version. Relative CLI paths resolve from the working directory.
Use `.venv/bin/python main.py --help` for all options without opening a database.
Python callers can use `create_app(catalog_path='data/catalog.sqlite3')` or
`create_app(workbook, sheet_name='Sheet1', database_path='db/new-research.sqlite3')`.

**Export Excel** in the page header opens a collection picker. Only the current
collection is checked by default, each time it opens. Select collections and
choose **Download Excel**; Cancel/Escape leaves the page unchanged. Close or
cancel an open editor first. Browsing and downloads remain public, and a plain
HTML selection page works without JavaScript.

Every download is a **fresh `.xlsx` workbook**, containing **one worksheet per
selected collection**. A single selection exports only that collection, without
other sheets from its original workbook. Single exports retain the saved sheet
name (made Excel-safe if necessary); combined tabs use valid, unique versions of
the collection names. Neither
export path reads the saved workbook template. No template formulas, conditional
formatting, merges, charts, comments, macros, defined names or external links are
carried over. All output files use `.xlsx`, including collections imported from
`.xlsm` sources. Original files and stored templates remain unchanged.

Every active saved cell is exported, including cells never edited in the browser.
Font family, size, foreground color, bold, italic, underline/double underline,
strikethrough, superscript/subscript, and whole-cell backgrounds come from SQLite.
Explicit saved formatting takes precedence; bare text falls back to Times New
Roman 12 pt, red for etymon data and black otherwise. Saved blue notices remain
blue; the exporter does not independently recolor NEPRELUAT text. Text, diacritics,
spaces, tabs, nonbreaking spaces and explicit line breaks are retained. Values
whose first non-whitespace character is `=` export **empty**, without evaluating
the expression or changing the saved value/history. Other values, including dates
and numeric-looking strings, export as text.

Etymon sections follow the existing case-insensitive alphabetical order, retaining
their saved internal row order. Plain tables follow their saved row/column order.
Trashed rows/etymons are excluded. Rows are compact: template-only blank rows and
label-only rows absent from SQLite are not recreated. Empty active etymons receive
a marker row so they survive export/reimport. Column A is synthesized as `Label`
for etymon tables; original label/header styles not stored in SQLite cannot be
recovered. Saved plain-table header HTML is retained. Only the header row is
frozen; all columns scroll horizontally.

All table cells, including headers and blanks, have **thin black borders** on all
four sides. Cells align **left/top**, with wrapping and no shrinking. Column widths are
estimated from saved text/font sizes: etymon tables use half-width estimates,
bounded to **9–35** normal-font characters; plain tables use more generous
full-width estimates, bounded to **18–70**. Single and combined exports apply
the policy for each sheet's collection type. Row heights account for the resulting
widths, font sizes, newlines and saved line spacing
(default 1.6). Heights are estimates, not Excel's own font-layout calculation.
Exported rows cap at **120 points** to keep the table easy to scan. If a cell's
estimated height exceeds that limit, its **full text stays in one cell**, without
length-warning comments. Enlarge the row manually (up to Excel's
409-point maximum), widen the column, or expand the formula bar to read the text.
No continuation rows, extra sheets,
text truncation or database writes are introduced. Excel cannot reproduce
background highlights on individual text runs: those stay in SQLite, and affected
export cells receive an explanatory comment while retaining their whole-cell fill.

Cells exceeding 32,767 UTF-16 code units (conservative for supplementary Unicode)
or 253 newline characters cause an actionable export error naming the sheet and
cell; no partial file is created. Readability and rich-text rendering still need
user verification in the actual Excel/LibreOffice installation.

Combined files go to `exports/combined/` beside the catalog (or under
`--export-dir`), named `Parallel_Words_YYYY-MM-DD_HH-MM-SS_microseconds+offset.xlsx`.
Single files go to `exports/<collection-id>/` in catalog mode, or `exports/` beside
the database in single-file mode. `--export-dir` overrides the export root.
Single filenames use `<source-stem>_YYYY-MM-DD_HH-MM-SS_microseconds+offset.xlsx`.
The time zone is Europe/Bucharest. Files are created atomically and never replace
an existing export. Back up SQLite as well: Excel is a working copy, not a complete
backup of identities, history, Trash, or unsupported browser formatting.

Python export helpers in `excel_export.py`:

```python
from lexicon_db import LexiconDB
from excel_export import export_timestamped, overwrite_sheet

store = LexiconDB('data/collections/COLLECTION-ID.sqlite3')  # Open an initialized database.
try:
    new_file = export_timestamped(store, 'exports')
    # Explicit opt-in: overwrite an existing sheet; never invoked by the website.
    overwrite_sheet(store, 'a-copy-of-my-workbook.xlsx', sheet_name='Sheet1')
finally:
    store.close()
```

The overwrite helper copies the database's selected sheet into the named
existing sheet and preserves the other sheets' data. It uses openpyxl's
supported worksheet features; advanced drawings and unsupported Excel features
can be affected. Normal timestamped exports create independent workbooks from
SQLite. Personal accounts and revision revert remain future work.

**Deleting and recovering rows/etymons**

In Edit mode, **Delete row** appears beneath each non-etymon row's label;
**Delete etymon** in the table toolbar removes the whole etymon, in every
language. An etymon marker cannot be deleted as an individual row. Close or
cancel an open cell editor first. The dialog identifies the item, asks
“Are you really, really sure?”, and requires typing `DELETE` before **Move to
Trash** becomes available. Cancel or Escape leaves everything intact. If another
edit changed the item since the page loaded, reload and review it before deleting.

Deleted items disappear from searches, navigation, counts, and Excel exports.
SQLite retains every cell's exact text, formatting, ID, revision, and spacing,
plus its row metadata. The `trash` table records the item, UTC deletion time,
etymon, and (for a single row) its label/number; `row_metadata.trash_id` links
the retained rows to that entry. There is no automatic purge. Numbers remain
reserved and surviving app entries are not renumbered. Excel exports physically
remove deleted rows and adjust references; references to deleted cells become
`#REF!`, and ranges shrink. Reimporting Excel numbers rows/etymons sequentially,
as with any workbook import.

Recovery is available in **Admin → Trash**. Local administrator commands remain
available for access to the database file on the server:

```bash
.venv/bin/python trash.py data/collections/COLLECTION-ID.sqlite3 list
.venv/bin/python trash.py data/collections/COLLECTION-ID.sqlite3 restore 12  # Use the listed Trash ID.
```

Recovery restores the entire Trash entry with its existing IDs and saved
formatting. It works while the server is running; open browsers update automatically.
If a row was deleted separately before deleting its etymon, restore the etymon
first, then the row's separate entry. Restored entries are marked with a UTC
recovery time and omitted from the pending Trash list. Editors opened before
deletion/recovery must reload before saving. Older database formats require a
fresh workbook import; they are never upgraded in place.
Python callers can use `store.list_trash()` and `store.restore_trash(trash_id)`.

**Etymon workbook layout and import errors**

The etymon importer expects column headings in **row 1**, row labels in **column A**,
and etymon sections starting with a label beginning `ETIMON/`. Blank label cells
inherit the preceding label. It does not detect alternate spreadsheet layouts
or repair them automatically.

| Input | Behavior |
| --- | --- |
| Missing/unreadable file, unsupported Excel format, corrupt archive, or nonexistent sheet | Startup stops with an error; the command exits with status 2. Use `.xlsx` or `.xlsm`, not legacy `.xls`. |
| Data before the first `ETIMON/` marker | Startup stops with the offending row number. |
| Data only in column A, with no `ETIMON/` marker | Review/import stops with a missing-marker error and the first populated row; select Plain table for ordinary rows. |
| Populated data cell without a heading in row 1 | Startup stops with the cell coordinate. |
| Duplicate column headings | Startup stops with the heading and both header-cell coordinates. Names are compared exactly. |
| Empty sheet, or headings/labels without data cells | The app starts with an empty collection. |
| Different labels, additional columns, or missing standard language columns | Accepted. Original names are retained; missing standard columns display empty. Result titles may say “No language form” if no standard language entry is available. |

These are structural checks, not validation of linguistic content. Importing
never saves changes to the source workbook. Direct Python calls to
`excel_to_dataframe`/`create_app` raise exceptions for import errors; the
command-line entry point formats common errors as readable startup messages.

The initial page lists all etymons and displays the first. Search is
case-insensitive, with two independent checkboxes (both off by default):

| Match diacritics | Regex | Search behavior |
| --- | --- | --- |
| Off | Off | Literal substring in normalized text: `prajitura` matches `Prăjitură`. |
| On | Off | Literal substring in original plaintext: `café` matches `CAFÉ`, but `cafe` does not match `café`. |
| Off | On | Regular expression in normalized text; accented query literals are normalized too. |
| On | On | Regular expression in original plaintext, retaining accented literals. |

With **Regex** enabled, `cafe|vin` matches either word, `^cafe` matches at the
start of a cell, and `\bcafé\b` matches a whole word. Matching uses Unicode
word boundaries and case folding. Regex syntax applies to cell plaintext,
including line breaks, rather than the HTML markup. Anchors use stored plaintext;
outer spaces retained in imported rich text stay visible around the highlights.
Ordinary punctuation stays literal when Regex is off.

With **Match diacritics** off, submitting Search replaces the input with the
normalized expression actually used: `café|cœur` becomes `cafe|coeur`.
Successful-search explanations are hidden by default. Set `SEARCH_SHOW_NOTICES = True`
in `config.py` and restart to show notices such as query normalization. Search
errors always remain visible. The short search hint sits beside the two checkboxes
and uses your editable translations. Regex operators, escapes, group names, and character
properties retain their meaning. Ligatures are grouped before repetition:
`œ+` becomes `(?:oe)+`; `[éœx]+` becomes `(?:[ex]|oe)+`. Literal Catalan
`l·l` becomes `ll`. Ambiguous transformations, such as negated ligature classes
(`[^œ]`), isolated combining marks, or middle dots whose context is hidden by
regex structure, show an error asking for a rewritten pattern or Match diacritics.
Ranges larger than 256 characters cannot be normalized; enable Match diacritics
or narrow the range.

Regex patterns are limited to 500 characters before and after normalization,
32 nested groups, counted repetitions up to 1,000 and a conservative combined
counted-repetition limit of 10,000. Ordinary/named groups, lookarounds,
backreferences, Unicode properties, and inline `i/m/s/f/a/u` flags are supported.
Recursive, fuzzy, verbose, and version-changing constructs are rejected.
The pinned `regex` dependency runs matching with a cumulative time budget,
defaulting to one second per request, including highlights. Configure
`SEARCH_REGEX_TIMEOUT_SECONDS` in `config.py` (greater than zero, at most five).
Invalid, unsupported, or slow patterns show a translated inline message;
a failed search does not replace the last valid saved search. A highlight
failure clears all marks and reports the error; complete matching results
remain available. Zero-length regex matches can select cells but are not marked.

Both switches are remembered with the applied search per collection, and stay
applied during navigation, language changes, and automatic updates. Background
updates preserve any unsubmitted query and checkbox changes. Clear resets the
query, filters, and both switches. The permanent × inside the search box only
clears its text and focuses the input, keeping filters and switches; submit
Search to apply it. The search controls and errors also work
without JavaScript.

`excel_to_dataframe` adds `nodiacritics_plaintext` for searching while retaining
the original HTML and plaintext for display. Column and label checkbox menus
allow multiple selections; no selections means all. A cell must match any
selected column and any selected label, using exact values for both filters.
Search normalization also expands `œ/Œ` to `oe/OE`, `æ/Æ` to `ae/AE`,
`ø/Ø` to `o/O`, `ł/Ł` to `l/L`, and Catalan `l·l` to `ll` (including
uppercase forms and the older `ŀl` spelling).
Selecting an etymon displays its complete table, including cells that did not
match the search. Each browser remembers its search, selected etymon, and
formatted/plaintext preference separately per collection. Clear returns to the full collection.

After searching or selecting another matching etymon, the table scrolls down
and across to its first highlighted match in table order, respecting the searched
columns and labels. A hidden target column is revealed for that view without
changing saved visibility preferences. The first text fragment is brought into
view even inside a tall cell; keyboard focus stays where it was. Live updates
and closing/saving a cell editor keep their existing scroll behavior. Empty
queries, errors, and regex matches with no highlighted text do not trigger a jump.
This uses JavaScript and also works with the standard table if Tabulator fails
to load.

Search terms are highlighted throughout the displayed cell content in both
formatted and plain-text views, including the HTML fallback table. Highlighting
uses the same case/diacritic normalization as search and preserves original text,
rich-text formatting, and whitespace. Clear removes the highlights.
Solid Excel background fills are also imported for content cells and cover the
whole displayed cell in both formatted and plain-text views. Search highlighting
is drawn over the fill and keeps its configured color. RGB, indexed, and
theme/tinted fills are supported. Patterned fills, gradients, and conditional
formatting are not rendered. Cells without text remain omitted by the importer.
Label-cell fills also color the displayed label, its number, and empty cells
across that row (including empty language/notes columns). Populated content
cells keep their own fills. An empty cell with its own Excel fill uses that
color; otherwise it uses the label background. Adding text to an empty cell
retains that background during editing and after saving, including on reload.
Blank label cells inherit the preceding explicit
label's fill unless they have a fill of their own; a new uncolored label resets
that inheritance. With no imported label fill, labels, numbers, and empty cells
share the table's neutral label background. Entirely empty rows remain omitted.

New collections seed their row type defaults from `ROW_BACKGROUND_COLORS` in
`config.py`: etymons blue (`#D9E2F3`),
basic senses orange (`#F7CAAC`), semantic extensions yellow (`#FEF2CB`), and
specialized senses green (`#B7E1CD`), sampled from the existing workbook.
The type's color covers the label, number, and every content/empty cell in the
browser and Excel export. The mapping uses the four canonical labels; imported
label spelling and spacing are retained when selecting a type's color.
Seed values accept `#RGB` or `#RRGGBB`. Changes to `config.py` affect newly
initialized collections. Existing collections use their stored
`row_types.default_background` values for future rows. Created rows retain
their saved colors, and imported rows keep their original fills.

Set the highlight background in `config.py`, then restart the server:

```python
SEARCH_HIGHLIGHT_COLOR = '#ffff00'  # Standard highlight yellow; #RGB or #RRGGBB.
```

Search controls sit in a compact bar. A side list headed **ETYMONS** shows the
results. Use **«** to hide it and give the table more width, or **»** to show it
again. The choice survives etymon selection and display-mode changes; a new
search reveals the results. On narrow screens, the list opens over the left
side of the table. The table fills the remaining viewport height.
The results list has a persistent, draggable scrollbar on its right whenever
the entries exceed the available height, synchronized with wheel and keyboard
scrolling even after hiding/showing the sidebar.
The current etymon and its smaller previous/next links form a compact group
alongside the table controls. These links follow the current result list and
disappear at either end. Controls wrap on narrow screens.

Searches, etymon selection, Clear, and the formatted/plaintext switch update
the workspace through htmx without reloading the page. Tabulator provides the
interactive table. Use **Table columns** to choose visible columns. Its first
checkbox, **All columns / Toate coloanele**, selects every content column; it
automatically unchecks when an individual column is hidden, and rechecks when
all are visible. Unchecking it hides the content columns, keeping the row
identifiers visible. These choices use the existing saved layout preferences.
Drag column-header edges to resize widths and row borders to resize heights.
Labels and label numbers remain visible while scrolling horizontally.
Persistent, draggable scrollbars sit **above the table** for left/right scrolling
and at its **right edge** for up/down scrolling. They stay visible whenever
content overflows, regardless of the system's overlay-scrollbar setting. Click
a track or drag its thumb; wheel, touch, and keyboard scrolling stay synchronized.
Focused scrollbars also support arrow keys, Page Up/Down, Home, and End.

The browser remembers column widths and visibility for each collection, and row
heights for each etymon. **Reset layout** clears those display preferences for
the current collection. These layout controls do not change cell contents.

**Inline cell editing**

The app starts in **Search mode**, where cells are read-only. Click **Edit mode**
in the header to enable editing. Search controls and filters remain available
in both modes, and switching mode retains the current search and selection.
The choice is remembered for the current browser and collection.
Close or cancel an open editor before changing mode. Entering Edit mode requires
the global edit login; the server checks authentication on every content write.

In Edit mode, double-click a language or notes cell, including an empty cell, to open Quill
inside it. Labels, label numbers, and headings remain fixed. The editor always
loads the original formatted content, including in plain-text view, without
search highlights. **Close** (or Ctrl/Cmd+Enter) saves and closes; **Cancel**
(or Escape) discards the draft. Closing without changes preserves the exact
original HTML. Close or cancel before navigating, searching, or changing the
table layout. Refreshing/closing the browser tab discards an unsaved draft.
The editor places the caret at the end of the cell contents, ready for immediate
typing after double-clicking; toolbar/button text is excluded from selection.
Saving, cancelling, and closing without changes retain the table's horizontal
and vertical scroll position.

Saved edits commit to **SQLite**: they survive server restarts, and search,
highlighting, and titles use the committed content on the next request. The
source workbook is never overwritten by the website. Run one application
process for now; the signed editor-token handling is scoped to that process.

The toolbar supports bold, italics, underline, strikethrough, sub/superscript,
text colors, text highlights, and **left, right, center and justified paragraph
alignment**. Alignment applies to the current paragraph or all paragraphs touched
by the selection. It is saved in SQLite and restored when reopening a cell;
Excel export remains left-aligned throughout. Blank paragraphs and existing
line breaks/spaces remain part of the text.
Active formatting and alignment buttons are marked in blue.

Unformatted typing and newly created content default to **Times New Roman,
12 pt**, with red (`#FF0000`) in etymon rows and black elsewhere. Font defaults
are included in saved HTML as well as editor display. Existing font families/sizes are retained
where supported by Quill; saving an edited cell converts that cell's formatting
to Quill's supported formats (for example, double underline becomes underline).
Content cells in etymon-marker rows default to plain red (`#FF0000`), including
new etymons, empty-cell typing, and the text-color picker's default/reset option.
Explicit text colors, including blue warning text, take precedence. Saved default
red text retains that color in Excel exports. Imported explicit colors are preserved.
Workbook cell and label background fills remain separate and unchanged.
There are no images, links, or embedded HTML in edited content. The server
validates text/format operations and creates escaped HTML itself.
The cell editor disables browser spellchecking, autocomplete, autocorrection,
automatic capitalization, and writing suggestions for multilingual entries.

Pasted text adopts **Times New Roman 12 pt**, preserving supported emphasis,
colors, text highlights, scripts and alignment. Superscripts/subscripts remain
relatively smaller. This applies to rich and plain clipboard text, including
paste at a differently styled cursor. To restore the previous paste behavior,
set `EDITOR_NORMALIZE_PASTED_FONT = False` in `config.py`, restart the app and
reload browsers. Pasted fonts/sizes are then retained where Quill supports them.
The switch affects future paste operations only; opening an existing cell does
not normalize its saved formatting, and it does not change Excel import rules.

When rich clipboard HTML and plain text otherwise match exactly, paste uses the
plain text's ordinary spaces rather than HTML-generated nonbreaking spaces.
This prevents copied paragraphs from wrapping mid-word. Genuine nonbreaking
spaces in the plain text remain intact. Missing or differing plain text leaves
the HTML's spaces untouched. This applies with either paste-font setting; it
does not rewrite spaces already saved in a collection.

The **Typography** menu has been removed. Font size and line spacing have no
editor controls. The normal line spacing is **1.6**; saved overrides from older
cells remain respected and are preserved when editing. **Close** saves text and
formatting; **Cancel** discards the draft. Closing without changes retains the
original HTML exactly. No database cleanup or migration is needed for this UI
update.

**Adding rows and etymons**

In Edit mode, click **Add row** to open its dropdown and choose a row type for
the selected etymon. The database's addable row types are offered, initially the three non-etymon categories: basic senses, semantic
extensions, and specialized senses. Existing label spelling/spacing is reused.
The new label number is one greater than the largest number for that row type in
that etymon. Existing entries keep their numbers.

**Add etymon** in the header creates the next etymon number across the whole
collection, with an etymon row numbered 1. Both commands open a dialog requiring
initial text in the collection's configured column (**French** by default), prefilled with `[To be added]` and selected for easy
replacement. Keep it or enter your own text. **Create** commits the new entry to SQLite; **Cancel**
or Escape discards the dialog without creating anything. Initial text can have
multiple lines; use Quill afterward to add rich formatting. The display updates
and scrolls to the new row, bringing that initial-text cell into view and focusing it.
A new etymon becomes selected, with
its title, count, and navigation updated; creating it clears prior search filters.

Initial text is required so new entries survive Excel export/reimport without
hidden placeholders or auxiliary sheets. If all content is subsequently cleared
from a row, SQLite retains it, but the Excel importer still skips empty rows.
Older schema versions require a new collection and workbook reimport.

Simultaneous edits to different cells are accepted. A stale save to a cell
already changed by someone else is rejected and keeps the draft open; copy
the draft before cancelling and reloading. Editor tokens also expire when
the server restarts. There are no personal user accounts; the shared global edit password grants
write access and the self-declared name supplies attribution. CSRF and revision
checks remain additional protections.

The pinned htmx and Tabulator files are bundled under `static/vendor`, including
their licenses, so no CDN connection or frontend build step is required. A
standard HTML table remains available if the interactive grid cannot load.

Result titles use the first line of the etymon entry, before grammatical notes,
following the database's `title_priority` order: initially French, then Romanian,
Italian, Spanish, Portuguese, and Catalan.
The etymon list, filtered results, and previous/next navigation sort by these
titles alphabetically, ignoring case with Unicode case folding. Accents remain
significant. Equal titles retain their permanent ID order, and entries without
a title come last. Headword edits, additions, and recovery update the ordering;
existing IDs and each etymon's internal row order stay unchanged. Plain tables
retain their separate stored/view sorting behavior.
The table retains the HTML text formatting produced by `excel_to_dataframe`.

The app uses Flask, Waitress, pandas, and openpyxl >= 3.1 from the virtual environment.
The working environment uses Python 3.13.12. To set up a new environment,
install the direct dependency versions recorded in `requirements.txt`:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Run the checks with:

```bash
.venv/bin/python -m unittest -v
node --check static/i18n.js
node --check static/admin.js
node --check static/app.js
node --check static/cell_editor.js
node --check static/scrollbars.js
node tests/test_scrollbars.js
node tests/test_i18n.js
```

Node is optional for JavaScript checks; serving the application needs no Node
or npm. Latest verification results are recorded in HANDOFF.md. The checks include
Python tests, six Node scrollbar tests, JavaScript syntax checks, and Chromium
editor, collection, authentication, lock, live-update, and admin browser suites. Tests cover independent collections, explicit
request/token scope, per-collection browser preferences, definition-driven
behavior, imports, editing conflicts, rich text, Trash, and full Excel export.
An export regression exercises a 1,200-row worksheet.

Some legacy tests use the committed `db/example.xlsx` fixture. If your working
copy omits that file, run the suite in a temporary checkout with the fixture
restored there; do not replace your working workbook or database.

Optional browser regressions use temporary databases and loopback servers.
With Playwright and Chromium installed, run:

```bash
node tests/test_cell_editor_browser.js
node tests/test_collections_browser.js
node tests/test_authentication_browser.js
node tests/test_edit_sessions_browser.js
node tests/test_history_diff_browser.js
node tests/test_localization_browser.js
node tests/test_collection_names_browser.js
```

Set `NODE_PATH` and `PLAYWRIGHT_BROWSERS_PATH` if installed outside the project.
These scripts never connect to a deployed server. This milestone has not been
deployed remotely by this work.

**Project files**

| File | Purpose |
| --- | --- |
| `main.py` | Flask factory, collection routes, browser preferences, grid payloads, Excel download |
| `collection_catalog.py` | Collection registry, separate databases, scoped browser preferences |
| `manage_collections.py` | Local create/import/register/list commands |
| `access_control.py` | Scoped credentials, revocable browser logins, authorization policy |
| `manage_access.py` | Local hidden-prompt setup/reset of global editor/admin passwords |
| `admin.py` | Protected HTML administration routes and independent administrator login |
| `admin_data.py` | Collection-scoped Trash/history previews, SQL filters/pagination, active editors |
| `admin_imports.py` | Private expiring uploads, bounded archive/XML validation, worksheet selection |
| `templates/admin/`, `static/admin.css` | Plain HTML administration pages and styling |
| `MANUAL_TESTING.md` | 84 user acceptance tasks and isolated test setup |
| `ADMIN_DESIGN.md` | Administration access rules, pages, routes, and implementation notes |
| `history.py` | Local attribution/history inspection, including before/after JSON |
| `lexicon_db.py` | SQLite schema, first import, SQL searches, atomic edits, export snapshots |
| `excel_export.py` / `excel_clean.py` | Clean SQLite-only single/combined XLSX exports, sizing and explicit existing-sheet overwrite |
| `excel_merge.py` | Combines selected worksheet packages, styles, related parts, and references |
| `excel_rows.py` | Excel row insertion/removal, inherited labels, and reference adjustments |
| `cell_editing.py` | Validates Quill text operations and renders safe formatted HTML |
| `config.py` | Highlight color, language default, allowed hosts, secure cookies, and request limits |
| `translations.json` | Editable Romanian and English interface text; preserve message keys/placeholders |
| `i18n.py` | Server translation lookup, browser language preference, localized HTTP errors |
| `static/i18n.js` | Browser translation lookup, localized validation, request language headers |
| `static/admin.js` | Optional worksheet-based import name suggestions |
| `HANDOFF.md` | Continuation prompt, current state, contracts, verification, and future work |
| `DEPLOYMENT.md` | Local/public startup, HTTPS proxy, permissions, and deployment limits |
| `search_highlighting.py` | Normalized match ranges and formatting-preserving highlights |
| `extract_sheet.py` | Worksheet extraction, dictionary find/replace, Excel-to-DataFrame conversion |
| `df_search.py` | DataFrame search, etymon table reconstruction, label/column ordering |
| `text_normalization.py` | Shared accent removal and Latin-letter expansion |
| `templates/index.html` | Full page and search form |
| `templates/_workspace.html` | htmx fragment, results list, grid data and fallback table |
| `static/app.js` | Tabulator lifecycle, display preferences, htmx integration |
| `static/cell_editor.js` | Inline Quill lifecycle, Close/Cancel, and draft handling |
| `static/scrollbars.js` | Persistent top/right scroll controls and native-scroll synchronization |
| `static/style.css` | Page, fallback table, and grid styling |
| `static/vendor/` | htmx 2.0.8, Tabulator 6.3.1, Quill 2.0.3, licenses and source references |
| `to_replace.py` | User-maintained label-cleanup dictionary; not applied automatically |
| `tests/` | Python unittest coverage and dependency-free Node scrollbar tests |

**Python usage**

```python
from extract_sheet import excel_to_dataframe, extract_sheet, find_replace_excel
from df_search import search_dataframe, get_etimon

df = excel_to_dataframe('db/example.xlsx', sheet_name='Sheet1')
numbers = search_dataframe(
    df, 'prajitura', column=['LIMBA ROMÂNĂ', 'LIMBA FRANCEZĂ'],
    label=['SENSURI DE BAZĂ', 'SENSURI SPECIALIZATE'], case_sensitive=False,
)
table_html = get_etimon(df, 2)
table_plain = get_etimon(df, 2, plaintext=True)

# Optional preprocessing utilities; these save workbooks.
extract_sheet('db/orig.xlsx', 'Sheet1', 'db/sheet.xlsx')
find_replace_excel(
    'db/sheet.xlsx', {'old text': 'new text'},
    cell_range='A1:A1048576', output_file='db/replaced.xlsx',
)
```

`search_dataframe` defaults to literal, diacritic-insensitive but
**case-sensitive** matching. Pass `diacritics=True` to search original plaintext,
`regex=True` to interpret the query as a regex, and `case_sensitive=False` to
ignore case. Database searches and the website ignore case by default. Its `column` and `label` arguments each accept a single
string or an iterable of strings; `None` or an empty iterable means all values.
`get_etimon` returns a wide DataFrame with label and
label number first, one column per language/notes field, and empty strings for
missing cells. It defaults to HTML values.

`excel_to_dataframe` returns these columns, in order:

| Column | Meaning |
| --- | --- |
| `etimon_number` | 1-based subtable number in the worksheet |
| `column` | Original language or notes column heading |
| `label` | Original row label, inherited when the label cell is blank |
| `label_number` | 1-based data-row number within that exact label and etymon |
| `content` | HTML preserving text formatting, solid background fill, and original whitespace |
| `plaintext_content` | Plain text with outer whitespace trimmed |
| `nodiacritics_plaintext` | Derived search text with accents removed and letter variants expanded |
| `background_color` | Solid cell fill as a CSS hex color; empty string for absent or unsupported fills |

Row-label fills are metadata in `df.attrs['label_backgrounds']`, keyed by
`(etimon_number, label, label_number)`. They do not add data records or change
searchable text or row numbering.

Detached database snapshots from `store.to_dataframe()` expose saved spacing
in `df.attrs['cell_line_heights']`, keyed by
`(etimon_number, label, label_number, column)`. SQLite stores it on the cell
record, and formatted HTML includes it too. Snapshot mutations do not save edits.

Quill and new rows/etymons save to SQLite with edit attribution. Collection-specific access policies and revision revert remain future work.
