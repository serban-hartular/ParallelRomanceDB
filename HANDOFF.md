# XLDB development handoff

Updated 2026-12-09: paragraph alignment/editor defaults/configurable paste fonts implemented;
targeted BLOUSE row-repair CLI added (user reports remote BLOUSE issue solved);
read-only etymon-row audit CLI added;
clean SQLite-only Excel exports implemented (milestones below);
read-only history diffs added for cleanup review;
color-preserving formatting-cleanup CLI built (milestones below);
case-insensitive alphabetical etymon browsing/export implemented.
Etymon list scroll/selection persistence remains fixed. Column-width
persistence, import layout validation and renaming in Collections Trash remain implemented.
Schema-8 plain/etymon collections remain supported.
User acceptance testing of existing features remains incomplete.
Workspace: `/home/hartular/Lingv/XLDB`. User-facing name: **Parallel Words**.
Read `README.md` first, and `DEPLOYMENT.md` before deployment work.

**Current acceptance status**

MANUAL_TESTING.md currently marks **T01–T16 and T81–T82 complete**; preserve
these user checkbox marks. Details (browser/date/environment) have not been
entered in its result table. The other **90 of 108 tasks remain unchecked and
pending**, including all administrator tasks T60–T80, language tasks T85–T90,
collection-name tasks T91–T93, search-mode tasks T94–T98, plain-table tasks T99–T106, and import-correction tasks T107–T108. Agent-run automated tests and screenshot reviews do not
complete user acceptance tasks.

The latest clean-export disposable full Python verification passed 364 tests;
14 final focused checks passed, including the additional sanitized-title overwrite
case. Three export browser download groups and a generated LibreOffice round trip
passed. Earlier history-diff verification passed 352 tests and 67 focused checks. Alphabetical
ordering previously passed six Chromium browser groups (details below). Earlier focused
checks and browser groups are recorded in the plain-table milestone below.
The earlier scrolling feature passed 44 focused tests and 16 browser groups.
Scrollbar and JavaScript syntax checks also passed. Browser verification details
are recorded in the milestones below. Real Excel
desktop checks, the full manual two-user workflows, and the latest remote
HTTPS/proxy/cookie/admin checks remain for the user's acceptance pass. Earlier
informal confirmations of editing/export apply to earlier checks, not this full
checklist. The user reports the remote systemd service now works using
`/opt/ParallelRomanceDB`, account `xldb`, and `parallel-words.service` (loopback
8081, existing HTTPS/Nginx on 8080). The full remote manual acceptance pass,
administrator-password setup, and deployment of the new default-red text change
remain unconfirmed. The agent has not accessed/deployed remotely or set real credentials.

The agreed plain-table feature is implemented in the current working tree;
the original requirements below remain its implementation contract. Preserve the
user's translations, `paste_this.txt`, and all existing manual acceptance marks.
Only `paste_this.txt` was untracked at the start of this implementation. No real
collections, source workbooks, credentials, remote deployment, commit, or push
were changed by this work.

**Paragraph alignment, editor defaults and paste policy (2026-12-09)**

- Wrapping follow-up: user reported Chrome breaking ordinary-looking words in
  a justified paragraph, persisting after switching it to left. Their supplied
  text has U+00A0 at every space. Generated ordinary-space paragraphs wrapped
  normally in Chromium and Firefox; generated NBSP text reproduced the exact
  split of "lungeste". No matching example exists in local collections (read-only
  inspection only), so no claim of inspecting the affected remote cell's HTML.
- Reproduced a concrete source in bundled Quill: justified typing keeps ordinary
  spaces, but native copy supplies getSemanticHTML with ordinary spaces encoded
  as &nbsp;, alongside text/plain with the original ordinary spaces. The custom
  preserving text matcher had retained these generated NBSPs on rich paste.
  New `clipboardSpaces` restores only HTML NBSPs whose corresponding plain-text
  character is an ordinary space, and only when both representations otherwise
  match exactly. It allows CRLF/LF comparison and one structural terminal newline,
  retaining run attributes and original text lengths/positions. Genuine NBSPs,
  tabs, repeated spaces, Unicode and all differing/HTML-only clipboard content
  remain intact. Runs before optional font normalization, so both font-policy
  settings benefit. Initial loading has no text/plain and is unchanged; no CSS
  change, global whitespace cleanup or existing-data rewrite was introduced.
- Expanded browser regression uses native Quill copy/paste, verifies the full
  text/meaningful NBSP and bold survive, saves/reopens, and checks rendered word
  ranges for within-word wraps. Added mismatching/absent plain-text preservation,
  structural newlines, Windows line endings, emoji and combining diacritics.
  The new regression failed before the fix, with every ordinary space changed
  into NBSP. Verification uses only disposable collections.
  All four etymon/plain × font policy on/off cases passed after the fix, as did
  JavaScript syntax and git diff whitespace checks. The user must replace
  spaces in the already-affected paragraph manually; a clean ordinary-space copy
  is supplied in the reply. No real data, deployment, commit/push or credentials
  changed. Git was clean at start of this follow-up.
- User authorized implementing TNR 12 editor/new-content defaults, correct row
  foregrounds, removal of Tipografie/Typography, and four paragraph alignment
  buttons. They accepted TNR 12 for pasted text provided a config switch makes
  this policy easy to reverse. They report the remote BLOUSE issue is solved.
- Follow-up: user found mouse clicks on bold/italic/underline/strike ineffective
  and their active indicators inverted, while keyboard shortcuts worked. The
  toolbar change had incorrectly assigned `value=""` to Boolean toggle buttons;
  Quill treats these as reset/default controls. Fixed by assigning a value only
  to valued script/alignment buttons, retaining the empty value for Align left.
  Quill now marks active emphasis and alignment consistently blue. Added actual
  button on/off checks for all four formats, Ctrl+B/I/U synchronization, SVG
  blue/black and aria-pressed state, bold-only vs italic-off, cursor typing, and
  saving/reopening mouse-applied bold to the browser matrix. The regression
  failed before the fix (plain text incorrectly had Bold aria-pressed=true).
  All four etymon/plain × paste on/off browser combinations passed after the
  fix, including existing alignment/whitespace/paste checks. JavaScript syntax
  and git diff whitespace checks passed; no backend/data change for this fix.
- `config.py`: `EDITOR_NORMALIZE_PASTED_FONT = True`; Boolean validated at app
  startup and sent in both etymon/plain workspace payloads. False restores
  supported pasted font families/sizes. Restart/reload after changing it. The
  setting applies only to future rich/plain clipboard conversions, not initial
  loading, existing SQLite content or workbook imports. Existing translation
  values remain unchanged; four translated alignment labels were appended.
- `static/cell_editor.js` uses TNR 12 and row red/black as the unformatted
  baseline; explicit colors including blue and inline formatting remain in
  force. Rich/plain paste adopts TNR 12 when enabled, retaining emphasis,
  scripts (relative smaller size), highlights, colors and paragraph alignment.
  Existing fonts/sizes load intact; no-op Close preserves original HTML exactly.
  The Typography menu, font-size input and line-spacing controls are removed.
  Existing saved line-height overrides remain respected and preserved; default
  is 1.6. Removing controls no longer writes an inherited line height on save.
- Bundled Quill's style alignment attributor is enabled. Left/right/center/
  justify buttons format the cursor paragraph or all selected paragraphs.
  `cell_editing.py` accepts allowlisted alignment on newline operations only,
  builds escaped zero-margin paragraphs with visible empty placeholders, and
  stores explicit TNR 12 + default foregrounds in the wrapper (also for newly
  created rows/etymons/plain cells). Existing supported inline overrides remain
  valid. No schema migration or bulk rewrite. Excel stays left-aligned and
  keeps every saved line break; tested with mixed alignment and blank lines.
- Quill can treat a terminal stored newline as its mandatory document newline.
  Browser loading now compares source text with clipboard Delta text and adds
  only missing terminal newlines, preserving trailing blank lines after resetting
  all alignment to left. Script HTML with relative `smaller` no longer reloads
  as an invalid numeric font-size attribute. `normalize_formatting.parse_runs`
  now recognizes empty paragraph `<br>` placeholders without adding extra
  breaks, matching existing History/export readers. Direct preservation tests
  cover these representations and the cleanup parser.
- New Python checks cover default font/foreground/script sizing, paragraph
  whitespace/diacritics/escaping/blank lines, History/plaintext/left XLSX export,
  rejected unsafe/misplaced alignments without data changes, and config payload.
  The initial 41 editor/cleanup checks passed. The full Python attempt ran 369
  tests, with 11 errors and two failures entirely due to missing ignored
  `db/example.xlsx` (DeploymentTests/FlaskAppTests setup, two example import/search
  cases and CLI default-workbook cases). This is a fixture limitation, not a
  passing full-suite claim. No real data was substituted for it. The final
  expanded editor/plain/creation/export/cleanup/history/localization/BLOUSE
  verification passed all 125 tests. JavaScript syntax and git diff whitespace
  checks passed.
- Browser verification uses only generated temporary collections/workbooks:
  new `test_editor_alignment_browser.js` passed all four etymon/plain × paste
  on/off combinations, including actual rich/plain paste events, styled-caret
  paste, legacy Arial 19 loading/no-op, four alignments, multi-paragraph reset,
  leading/interior/trailing blank lines, save/reopen, scripts and Cancel.
  Updated existing editor regression passed 17 groups; its removed typography
  expectations were replaced with alignment checks and stale export-template
  assertions updated to the existing clean/selected-sheet/alphabetical exporter.
  Localization (three), column width (seven), and lease/session (six) browser
  groups also passed. All five browser scripts exited successfully. Final
  paragraph-newline fix was covered by the new matrix plus subsequent localization,
  width and lease runs; the first 17-group editor pass preceded that loading fix.
- No real collection normalization/repair, credentials, deployment, commit/push,
  `paste_this.txt`, manual acceptance marks, alphabetical ordering or layout
  preferences changed. Git was clean at task start. README documents defaults,
  alignment and the paste-policy rollback switch.

**Targeted BLOUSE row repair CLI (2026-12-09)**

- After the audit found only BLOUSE, the user authorized building a repair
  script for their remote database: keep ETYMON N=1 unchanged; reclassify N=2–3
  as basic senses 1–2 and N=4–7 as semantic extensions 1–4, with appropriate
  category fills and black foreground except existing blue. Local/remote data
  have diverged; do not apply to real databases or infer remote IDs from local.
- New `repair_blouse_rows.py` selects an explicit DB or catalog collection
  (default name MODA_test), verifies the unique active BLOUSE title, the exact
  seven-marker layout and unoccupied destination keys including Trash. Uses
  existing category definitions/full names/default fills. Optional `--etymon N`
  adds an ID check. No schema migration, app startup, credentials or import-rule
  changes. Supports schema-7/8 etymon collections.
- Default preview uses a read-only transaction. `--apply` requires the user to
  close/cancel editors, stop the service and take their normal backup. It also
  refuses live leases and creates its own owner-only SQLite backup including
  WAL beside the DB (or `--backup-dir`) before writing atomically. Backup or
  history failure leaves the database content unchanged. Repeating the exact
  corrected category/number layout makes no changes/backup and preserves later
  formatting edits. Unexpected layouts/categories/markup/colors fail safely.
- Only six row definitions and their existing cells change. IDs, text/search
  fields, whitespace, diacritics, emphasis/scripts/highlights, font family/size,
  line height, positions, old History and Trash are preserved. Reclassified
  cells' foregrounds become black except pure blue #0000FF (equivalent CSS
  spellings recognized), which remains blue. Row generations/cell revisions/
  dataset content revisions advance; stale drafts cannot overwrite the repair.
- The saved template receives only targeted fill/style clones for those six
  rows, including empty cells and labels, because the browser still reads some
  empty-cell fills from it. N=1 styles, source text/labels/fonts, other rows,
  other worksheets and unrelated ZIP parts stay intact; original Excel files
  are untouched. Clean export keeps using SQLite alone. No broad normalization.
- One existing `normalize_formatting` History event (UI **Formatting cleanup**)
  attributed to **BLOUSE row repair** records all six row and existing cell
  snapshots. Existing History diff and JSON views handle these snapshots
  without adding a new action/translation/UI dependency. README has commands.
- All 13 new disposable tests passed, including mapping/identity/style/blue/text
  preservation, N=1/unrelated rows/Trash/history, empty browser fills and clean
  export, original workbook/unrelated ZIP parts, owner-only pre-change backup,
  idempotence, unexpected numbering/ID/collisions including Trash aliases,
  unsupported markup, backup/history failures with rollback, live editor/stale
  draft handling, schema 7 without migration, committed WAL backup, catalog CLI.
  The combined repair/audit/clean-export/history-diff run passed 47 tests.
- Read-only local preview matched BLOUSE etymon 3, six rows IDs 28–33 and 37
  existing cells, using #F7CAAC / #FEF2CB. Catalog and all collection DB hashes
  stayed unchanged. No real repair, remote execution, deployment, commit/push,
  credentials, translations, `paste_this.txt` or manual acceptance marks changed.
  Git was clean at task start; only repair script/tests and README/HANDOFF edits
  were added by this task.

**Read-only etymon-row audit CLI (2026-12-09)**

- User found BLOUSE in MODA_test classified as multiple etymon rows, probably
  from missing category labels in the original Excel. They requested a script
  to run remotely because local and remote databases have diverged. No repair
  or import-rule change was authorized/requested.
- New standalone, Python-standard-library-only `check_etymon_rows.py` accepts
  explicit collection DB paths or `--catalog PATH --all` / repeatable
  `--collection NAME_OR_UUID`; optional `--base-url` prints browser links, and
  `--json` emits structured output. Exit 0 means completed (findings may exist),
  2 means invalid scope/database or partial failure; errors do not hide results
  from other selected collections. Empty active catalogs are accepted.
- Opens existing files via SQLite URI `mode=ro`, enables query_only, and uses
  read transactions, including committed WAL data. No app startup, credentials,
  migrations, workbook-blob reads/imports, writes, backups, repairs, or deployment.
  The server can remain running. Schemas 7/8 are supported. Plain tables and
  Collections Trash are skipped; trashed rows/etymons are excluded.
- Counts row_metadata rows by row_types.is_etymon, rather than counting language
  cells or assuming the literal label spelling. Reports counts >1; also reports
  missing markers without an imported source heading. Empty imported marker-only
  headings legitimately have zero saved data rows and are counted separately.
  Titles follow the browser's title-priority/first-line rules. Findings identify
  collection, etymon ID/title, stable row/cell IDs, category number, stored sheet
  position, original worksheet row and short cell previews. Browser links open
  the actual etymon; no exact-cell locator or HTML report is added.
- Read-only local audit: 72 etymons across four active etymon collections, four
  plain collections skipped. Only finding: MODA_test, etymon 3 BLOUSE, seven
  marker rows, original worksheet rows 28–34. No other local duplicates. Remote
  results may differ and must be obtained by running the script there. Catalog
  plus all eight active collection database hashes stayed unchanged. Private
  local diagnostic JSON: `/tmp/xldb-etymon-row-local-audit.json`.
- All ten new tests passed using generated temporary databases/workbooks:
  inherited-label reproduction, row-vs-cell counting, valid empty markers, missing
  markers, row/whole-etymon Trash, schema 7 without migration/renamed marker role,
  read-only enforcement and byte/history/schema preservation, live WAL visibility,
  catalog scope/plain skip/partial errors, working browser HTTP links, standalone
  isolated CLI execution, and rejected unsupported schemas/URLs. `git diff --check`
  passed. README contains remote commands and output/exit-code contracts.
- Prior uncommitted export work and all user changes are preserved. No commit,
  push, remote execution, real-data repair, or normalization by the agent.

**Clean SQLite-only XLSX export (2026-12-09)**

- The user reported the remote server/review looks good and authorized replacing
  template-based exports. For cells exceeding practical display height, they
  chose to keep full content in one cell rather than split it across continuation
  rows. They subsequently asked to remove distracting long-cell warning flags;
  exports now silently cap row heights without clipping-warning comments.
- `excel_clean.py` builds fresh worksheets exclusively from SQLite snapshots;
  `excel_export.py` routes both single and combined exports through it. Exactly
  one sheet per checked collection; single exports no longer contain unrelated
  original sheets. Output is always `.xlsx`, including `.xlsm` imports. Source
  workbooks and saved template blobs are retained but never read by the export
  builder. No template formulas/references/conditional styles/merges/drawings/
  charts/comments/macros/external links are copied. The explicit `overwrite_sheet`
  helper remains opt-in and preserves other sheets in its caller-supplied target.
- All active saved cells export, regardless of revision. Saved HTML determines
  font/size/color/emphasis/scripts; SQL cell/row fills supply whole-cell colors.
  Bare text falls back to TNR12, red in etymon data, black otherwise; generated
  labels use TNR12 with red marker labels. Blue NEPRELUAT notices remain blue
  when saved blue; no independent recoloring rule. Uniform font runs use a normal
  string/cell font; mixed runs use rich text with explicit reset and whitespace
  serialization. Paragraphs/blank lines/tabs/NBSP/CR/diacritics are preserved.
- User-requested standard thin black borders surround every table cell, including
  headers, empty cells and labels, in both single and combined exports. Borders
  are generated uniformly rather than inherited from the source template.
- Left/top alignment, wrapping, no shrinking. Etymon column widths use half the
  original estimates, bounded to 9–35 normal-font characters. Plain tables use
  full estimates, bounded to 18–70, per the user's follow-up requesting more
  generous widths for their usual 2–3 columns. Both single and combined exports
  choose widths by collection type; heights account for those widths, font sizes/newlines and saved
  line spacing (default 1.6), capped at **120 points** after the user's follow-up
  that very tall rows make tables unreadable. The 120-point default was selected
  by the agent (roughly six default-spaced lines); Excel still permits manual
  enlargement up to 409 points. Oversized cells keep full content without length-
  warning comments; users can resize rows or read the formula bar. Inline text highlights cannot be represented in XLSX rich text; an
  explanatory comment is added and the saved highlights stay in SQLite.
- Leading-whitespace-trimmed text beginning `=` exports empty; SQLite/history are
  untouched. Hard limits (>32,767 UTF-16 code units conservatively, >253 newlines,
  or worksheet row/column limits) raise a translated error before creating a
  partial export. Every other value exports as text, including dates/numeric-
  looking strings. Files retain atomic creation/non-overwrite timestamp naming.
- Existing alphabetical etymon order is consumed from `etymon_order`; browsing,
  filtering/navigation and identity/history/Trash behavior are unchanged. Plain
  rows/columns retain database order. Template-only blank/label-only worksheet
  rows absent from SQLite are omitted; empty active etymons get a marker row.
  Category labels are explicit on each saved row. Etymon header `Label` is
  generated; saved plain header HTML is preserved. Only the header row is frozen
  (`A2`) in both collection types; the first column scrolls normally.
- Export/import help text and README/DEPLOYMENT updated; seven new English/
  Romanian message pairs appended without changing existing translations.
  Earlier export tests now assert this contract. Unrelated migration/history/
  rename tests directly verify the original stored template remains unchanged,
  rather than equating a fresh export with that original archive.
- Verification: full 364-test Python regression suite passed in disposable
  snapshot `/tmp/xldb-clean-export-full-gvjcbcsi` (historical fixture restored
  only there). Final 14 focused checks passed after adding the optional overwrite
  sanitized-title regression, including all 13 new clean-export tests. Three browser download
  groups passed (single sheet selection, plain HTML combined, JS/mobile picker)
  on generated data. LibreOffice opened/resaved the generated sample; full text,
  TNR12, blue notice, left alignment and clipping comment survived. Sample at
  `/tmp/parallel-words-clean-export-example.xlsx`, round-trip under
  `/tmp/xldb-clean-export-lo/`. `git diff --check`, browser syntax and preservation
  of every pre-existing translation value also passed.
  Follow-up 120-point cap: 27 focused clean-export/rich-text/combined/translation
  tests passed; the sample was regenerated with the lower cap and revised comments.
  Subsequent requested layout changes: freeze only the top row (`A2`) and halve
  every calculated column width (9–35); heights/comments use the narrower widths.
  All 56 focused export/ordering/cleanup checks passed. The regenerated sample
  was verified to have exactly half each prior width and no frozen first column.
  Next follow-up restores full-width estimates (18–70) for plain tables only;
  etymon widths stay 9–35. All 42 focused clean/mixed/plain export checks passed.
  Generated single/combined verification covered the plain 70-width cap, header-
  only freezing and 120-point row cap. Mixed sample:
  `/tmp/parallel-words-export-widths-example.xlsx`.
  Latest follow-up removes all long-cell/clipping warning comments from exports
  and the associated picker wording; full text, width policies, wrapping and
  the 120-point row cap remain. Inline-highlight compatibility comments remain
  a separate feature. All 27 focused export/translation checks and three browser
  download groups passed; both generated sample workbooks were regenerated
  without length-warning comments. Existing translation values are preserved.
  Thin black border follow-up: all 55 clean/creation/combined/plain export checks
  passed; borders were verified on all cells (including blanks/headers) of the
  regenerated mixed sample. Both sample workbooks now include the borders.
- No real database normalization, credentials, deployment, commit or push by the
  agent. `paste_this.txt`, manual acceptance marks, editor/scroll/selection/width
  behavior and pre-existing translations retained. Editor/import defaults and
  paragraph-alignment controls are still separate future work. Deploy both Python
  files together, restart the service and reload browsers; no schema/dependency
  change is needed. Actual Microsoft Excel readability remains a user check.

**History differences for cleanup review (2026-12-07)**

- The user requested visible before/after differences before remote cleanup.
  New `history_diff.py` and the admin event view show changes in red: added text
  is underlined, removed text struck through. Changed spaces/tabs/newlines use
  visible markers; runs longer than eight show an exact count instead of hundreds
  of dots. NBSP/narrow NBSP and other Unicode whitespace have named tooltips.
- Comparisons extract text from saved HTML, retaining outer whitespace that old
  search snapshots trimmed. Saved markup is parsed only to recover text, then
  escaped for rendering; it is never executed/applied. Grapheme-aware fine diffs
  keep combining diacritics together. Token/block fallbacks bound matching work on
  large/repetitive snapshots without dropping any content. Cells pair by stable
  row/column IDs or legacy identity, not snapshot position.
- Formatting HTML, line spacing and snapshot metadata also get red differences;
  formatting-only edits are identified. Original JSON remains separately
  available for exact inspection/copying. The script's `normalize_formatting`
  metadata action now has a translated “Formatting cleanup” label/filter.
  Cancelled/active/unchanged sessions retain their old lifecycle notices and do
  not masquerade as saved additions/deletions.
- Added English/Romanian messages without replacing existing translations.
  Updated admin Python helpers, event template and CSS only; no database/schema,
  history/snapshot rewrites, credentials, data normalization or deployment.
  Existing editor/export behavior, ordering, layouts and manual marks remain.
- Verification: 11 new unit/HTTP tests and the focused 67-test admin/localization/
  cleanup/diff run passed on disposable data. Six Chromium groups at 1440px/390px
  passed without JavaScript, checking actual red/underline/strike styles,
  whitespace counts, formatting and metadata details, cleanup filter, and
  Romanian labels. Screenshots: `/tmp/xldb-history-diff-1440.png` and
  `/tmp/xldb-history-diff-390.png`. Browser syntax and `git diff --check` passed.
  Full regression verification passed all 352 Python tests in disposable source
  snapshot `/tmp/xldb-history-diff-full-1hnlg7cp`, with the historical workbook
  fixture restored only there. No real collections or original workbooks were
  used for tests; all pre-existing translation values and manual marks remain.

**Next chat: formatting cleanup — discuss design first (2026-12-07)**

The original discussion handoff below is historical. Subsequent decisions and
the implemented cleanup script are recorded in the following milestone;
Times New Roman 12 pt and the whitespace/background policy are now agreed.

**Formatting-cleanup CLI (2026-12-07)**

- The user authorized building the cleanup script only at this stage. New
  `normalize_formatting.py` supports schema-7/8 etymon and schema-8 plain
  collections without migrations. Default preview is read-only and allowed while
  browsing; explicit apply requires closing editors/stopping the service, refuses
  live leases, takes an additional owner-only SQLite backup including WAL, and
  commits atomically per DB. Select explicit DB paths or catalog names/UUIDs/all
  active collections. Collections Trash is excluded from catalog selection;
  retained deleted rows inside selected DBs are included. No real data was
  normalized, deployed, committed or pushed by development.
- Agreed existing-data baseline: Times New Roman **12 pt**; remove per-cell line
  spacing overrides and inherit browser 1.6. Preserve bold/italic/underline
  variants/strike/script and foreground colors, including existing blue warnings.
  Scripts keep relative smaller size. Existing colors are not forced to red/black;
  those are the separately agreed defaults for future unformatted content.
  The old etymon color tool remains unchanged and is a different operation.
- Uniform cell backgrounds use saved row-type defaults (white for plain tables),
  preserving inline text highlights. Exact heading names, column/row/etymon IDs,
  order, old history and Trash snapshots stay intact. Plain rich heading HTML is
  normalized too. The current browser still reads some empty-cell fills from the
  template, so the script patches selected-sheet base font/fill styles only,
  cloning shared styles and retaining source colors, formulas/references, rich
  strings, other sheets and unrelated ZIP parts. This does not implement the
  future exporter or remove old template references.
- Whitespace: trim ordinary spaces at cell/line edges, replace internal runs of
  20+ ordinary spaces with one newline across rich-run boundaries; retain and flag
  8–19-space runs. Preserve existing line breaks/blank lines/tabs/nonbreaking
  spaces/diacritics. Unsupported markup/styles/colors and mixed paragraph
  alignment are flagged and retained unchanged instead of losing information.
- HTML reports (`--report NEW.html --base-url https://HOST/`) are owner-only,
  exclusively created, escaped/allowlisted, local artifacts (no server upload).
  Flag entries give readable text, before/proposed samples, color pairs, exact
  collection/category/row/column and stable IDs. Links use existing routes to open
  an etymon or search a plain table; no exact-cell locator UI was implemented.
  Normal browser navigation can update search/selection. Trash links require
  admin access; removed whole collections must first be restored to browse.
- Matching colors, low contrast (<3), ambiguous spaces and oversized content are
  flagged without automatic recoloring. A visible value beginning with `=` is
  flagged and retained in SQLite/history; blank export output is future work.
  Cell changes get `save_cell` before/after history; metadata changes use
  `normalize_formatting` events. Revisions/generations/content versions advance;
  unchanged reruns do not write or back up. All targets are previewed/validated
  before applying, but there is no cross-DB atomic transaction.
- Later agreed work, **not implemented in this script**: future content defaults
  (TNR12, red marker/black others, category/white fills, normal character spacing,
  browser 1.6); paragraph alignment controls including justification; new single/
  combined exports built exclusively from saved SQLite content/formatting,
  ignoring the old template, left/top aligned, bounded widths, multiline wrapping
  and calculated heights. User accepted the wrapping recommendation. Export cells
  whose trimmed visible text begins `=` should be empty, without evaluating it or
  deleting the stored text. Alphabetical ordering remains completed and intact.
- Local read-only audit (remote data may differ): eight active collections, 2,192
  cells; 556 internal 8+-space runs in 429 cells. The 448 spaces in both
  GASTRONOMIE collections separate definition/translation (etymon 3, basic #7,
  Spanish, cell ID 89, original E17). No cell formulas/internal hyperlinks found;
  references occur in old filter/conditional-formatting metadata. ȘARLOTĂ and
  CHARLOTTE foreground/background matches were fixed remotely by the user; the
  script must detect actual remote values rather than hardcode those cells.
- Usage and remote preview/backup/stop/apply/restart workflow are documented in
  README's “General formatting cleanup (remote CLI)”. Verification: 340 Python
  tests passed in disposable source snapshot `/tmp/xldb-formatting-full-igdkev2h`,
  with the historical fixture restored only there. After the final conservative
  decoration validation and stale-draft/Trash-restore coverage, all 19 cleanup
  tests passed. The earlier focused cleanup/old maintenance/ordering/plain/export
  run passed 62 tests. Two Chromium groups at 1280px and 390px passed report
  rendering, no-script-injection, computed TNR12, whitespace previews and actual
  etymon/plain website links using generated databases and a temporary loopback
  server. Report artifacts are in `/tmp/xldb-formatting-browser-HTnPwk`.
  `git diff --check` passed. Manual acceptance marks remain unchanged. Preserve
  `paste_this.txt`, the prior alphabetical changes and untracked
  `tests/test_etymon_order.py`.

Current request: prepare a handoff for a new chat. No formatting cleanup or data
normalization is authorized by this handoff. The user explicitly separated the
alphabetical-order implementation from the remaining formatting discussion.
`formatting_cleanup_next_chat.txt` contains a ready-to-paste starting prompt.
Keep `paste_this.txt` intact; it contains an older prompt and an unrelated TODO.

The user's remaining requests, in their own terms:

> Cell edits to allow paragraph alignment (left, right, center, justified if the
> latter comes out of package).
>
> Making sure the exported excels look good -- the cells can be distorted, the
> text sometimes can't be seen.
>
> I think 2 and 3 should be part of a general cleanup of the existing formatting.
> The original data was imported from excel, and I asked that the formatting be
> preserved as much as possible. I think we should clean it up, set some reasonable
> defaults for font type, size and color (red for etymons, black otherwise) and
> remove what isn't necessary otherwise. This will probably help the exported
> xlsx look reasonable as well. What do you think?

Decisions to discuss before implementing:

- Confirm the content font and size, and distinguish content defaults from the
  site's navigation/control typography. Times New Roman was explicitly requested
  for the existing maintenance tool (see its milestone below). A uniform size
  for the broader cleanup has not been agreed. Do not treat any suggested size
  as approved.
- The requested color baseline is red for etymon-marker rows and black elsewhere.
  Existing cleanup has a deliberate blue `NEPRELUAT...` prefix exception; confirm
  whether it should remain. Distinguish defaults for new unformatted text from
  overwriting deliberate user formatting. Keep category backgrounds unless a
  change is agreed.
- Decide which formatting has linguistic meaning and must survive (e.g. italics,
  bold, underline, superscript/subscript), versus imported font/size/color/layout
  artifacts to remove. Preserve text, diacritics, whitespace and paragraph/line
  breaks; do not silently flatten content to plain text.
- Clarify paragraph alignment versus whole-cell alignment. The editor uses Quill,
  but its allowed formats and server renderer currently accept inline formats
  only. Inspect the bundled package's alignment support, including justification.
  Browser paragraph alignment can vary within a cell; XLSX horizontal alignment
  is a cell property. Agree how this difference should export.
- Decide how cleanup applies to existing collections, future imports, newly typed
  content, and exports. Consider an explicit preview/apply normalization tool
  alongside consistent defaults. Do not silently normalize existing databases on
  startup or apply a maintenance tool to real data without instructions.
- Improve exported readability through an agreed policy for wrapping, top/other
  vertical alignment, column widths and row heights. Investigate stale fixed
  heights, narrow/wide columns, font metrics and hidden/clipped text using
  generated examples. Excel has row-height limits and does not support mixed
  paragraph alignment or CSS line-height like the browser; describe practical
  limits rather than promise every long cell can fit automatically. Keep browser
  view widths distinct from persistent export layout unless explicitly agreed.

Relevant implementation and existing behavior:

- `static/cell_editor.js`: Quill setup/format allowlist, clipboard import,
  typography controls and saving. `cell_editing.py`: Delta validation, safe HTML
  rendering and `ETYMON_TEXT_COLOR = '#FF0000'`. Paragraph/block alignment is not
  supported end-to-end yet; adding toolbar buttons alone is insufficient.
- `static/style.css`: grid/editor content defaults and layout. Inspect its actual
  selectors before choosing shared font/size/color constants.
- `excel_export.py`: etymon rich-text conversion, explicit resets of inherited
  run styles, and surgical template patching. Bare exported runs currently use
  Segoe UI 9 pt / `#253B35`, while etymon rendering supplies red. Imported font
  styles remain explicit; avoid assuming the old defaults are already uniform.
- `plain_table.py`: separate rebuilt text-sheet export, wrapping and multiline
  sizing. Plain and etymon exports need separate coverage; plain tables do not
  have etymon-marker rows or category backgrounds.
- `extract_sheet.py` / `lexicon_db.py`: import, stored HTML, line-height metadata,
  revisions/history and consistent export snapshots. Follow existing edit leases,
  generation/version checks and audit behavior if normalization writes content.
- `normalize_etymon_colors.py`: existing opt-in, idempotent etymon-only cleanup
  with read-only preview, backup/apply, history and template synchronization.
  It normalizes Times New Roman and colors/backgrounds, preserving existing sizes
  and inline emphasis. Its blue prefix exception and safety behavior are detailed
  below; it is not an ongoing formatting rule for editing/imports. The handoff
  does not establish whether the user has since applied it to real collections.
- Preserve rich text, formulas, comments, unrelated sheets/ZIP parts and combined
  export relationships where supported. Alphabetical export now moves complete
  sections, adjusts references and rejects merges/arrays that cannot move intact.
  Retain this completed feature, stable IDs, internal row order, sidebar selection/
  scrolling and column-width persistence. The no-op exact-byte export contract
  must be reconsidered explicitly if cleanup intentionally changes old templates.

Workspace/testing constraints for the next chat:

- Inspect Git status first. Alphabetical ordering and its docs/tests are still
  uncommitted, with `tests/test_etymon_order.py` untracked; preserve them. They are
  completed work, not an unfinished feature to replace. This handoff adds only
  documentation and a prompt file.
- Baseline: all 322 Python tests and six results-list Chromium groups passed on
  disposable data. New formatting work should cover browser display/edit/save/
  reopen and single/combined XLSX round trips for both collection types, including
  multiline/long text, rich emphasis/scripts, selected defaults and alignment.
  Automated openpyxl/XML checks do not replace a real Excel visual review.
- Test only disposable databases/workbooks. Legacy suite setup requires restoring
  `e3112e5:db/example.xlsx` into a temporary source snapshot because the fixture is
  absent here. Never restore it over a working/user workbook.
- The latest browser run used `NODE_PATH=/home/hartular/Educational/ActionModel/node_modules`
  and `PLAYWRIGHT_BROWSERS_PATH=/tmp/xldb-order-browsers` (Playwright Chromium
  headless shell build 1194). These paths are environment-specific and may need
  rediscovery in the new chat.
- Preserve all existing translations and manual acceptance marks. Automated tests
  do not check off user acceptance tasks. Do not change real data, credentials,
  remote deployment, or commit/push as part of this discussion. Read
  `DEPLOYMENT.md` before any separately requested deployment work.

**Alphabetical etymon browsing/export (2026-12-07)**

- The user authorized alphabetical ordering only. Paragraph alignment and
  formatting/default-font/export-layout cleanup remain deferred for discussion.
- `LexiconDB.entries()` sorts displayed headwords with Unicode `casefold()`;
  accents remain significant, identical folded titles use permanent ID order,
  and missing titles come last independently of the translated placeholder.
  Literal/regex filtered results and previous/next navigation use the same order.
- Export snapshots capture the same ordering within their read transaction.
  Single and combined exports move whole active etymon sections, including
  blank/label-only rows, after applying saved edits/additions/Trash. Internal
  row order, rich text, styles, heights, comments, and workbook references follow
  the moved sections. Shared formulas expand before sorting; cross-section
  formula ranges retain exact unions. Combined sheets sort after package merging
  so references between selected sheets follow their new positions as well.
- A merge or array formula spanning sections that cannot move intact produces
  a localized export error instead of silently damaging the workbook. Single
  downloads now display export errors using the existing export selection page,
  as combined downloads already did.
- No schema/dependency change, content migration, permanent-ID renumbering,
  or source/template rewriting is needed. No deployment was performed. Plain
  tables keep their existing ordering/export contract. The exact-byte etymon
  no-op export contract now applies when the template is already alphabetized.
- Tests use generated disposable databases/workbooks and a temporary source
  snapshot for the legacy suite; no real collection or workbook is used.
  Existing translations and manual acceptance marks are preserved.
- Verification: all 322 Python tests passed in a disposable source snapshot
  using the historical `e3112e5:db/example.xlsx` fixture restored only there.
  The seven new ordering tests cover mixed case/Unicode ties, missing/fallback
  titles, filtered browsing/navigation, additions/Trash/recovery, complete Excel
  sections, shared formulas, cross-sheet references, and localized export errors.
  All six groups in `tests/test_results_list_browser.js` passed with a generated
  70-etymon workbook: alphabetical navigation, selection/list scrolling, saves,
  live updates, reload/filter/collapsed-list behavior, and HTML-table fallback.
  Browser script syntax and `git diff --check` passed too.

**Etymon list position and selection (2026-12-02)**

- Reproduced the reported GELEE navigation failure with a generated 70-etymon
  workbook: clicking GELEE kept the correct server-rendered selection, heading,
  table data and document title, but reset the list from scrollTop 1820 to zero.
  The hover style also showed the same arrow as selection; this could explain
  another item (such as SOUFFLE) appearing selected, though no actual wrong-ID
  selection was reproduced.
- Before workspace replacement, capture the visible list position, applied search
  scope, collection and selected ID. Restore it after the new list is laid out,
  including cell saves, display changes, live updates and HTML-table fallback.
  A new search resets the list; initial loads/navigation reveal an offscreen
  selection with only the necessary scroll. Updates to the same selection retain
  a deliberately scrolled-away list. Collapsed lists keep their last visible
  position and reveal a newly selected item on reopening. No database schema,
  browser-storage key or translation changes.
- Selection is now visually distinct with a green inset edge and stronger border.
  Only the actual `.is-selected` item shows the arrow; hover no longer imitates
  selection. The server still supplies the single selected class/aria-current
  from the same ID as the displayed etymon; no client-side guessing is added.
- `tests/test_results_list_browser.js` uses only disposable workbook/catalog/
  collection files. It checks GELEE versus ASPIC/SOUFFLE, list and keyboard
  navigation, scrollbar state, collapse/display switches, saves, peer refresh,
  deliberately scrolled-away lists, reload, collapsed navigation, filtered/empty
  results, Clear, and Tabulator-unavailable fallback. Existing untracked
  `run_local.sh` and `tutorial/`, user translations and manual acceptance marks
  were preserved. No real databases/workbooks or deployment were changed.
- Verification: all six new results-list browser groups, eight existing live-
  update groups and three existing search-scroll groups passed (**17 browser
  groups**), plus six scrollbar unit tests, JavaScript syntax checks and
  `git diff --check`. The final results-list run included real keyboard activation
  of previous/next links and scrollbar aria-valuenow checks. Translations and
  MANUAL_TESTING.md were verified byte-identical to HEAD; no user acceptance
  checkbox was changed.

**Column widths during editing (2026-11-27)**

- Tabulator's forced `fitData` redraw reapplied definition widths after saving a
  cell. Workspace refreshes now capture actual widths before data/column changes
  and restore them after redraw, using the existing collection-specific column
  identities. The same helper preserves widths when revealing a hidden search
  result or collapsing/reopening the etymon list. Live visibility, row heights,
  scroll restoration, and Reset layout retain their existing behavior.
- Existing browser-local layout storage still restores widths after reload;
  in-memory widths survive cell saves when localStorage is unavailable. No
  database/schema, translation, manual acceptance mark, or deployment changes.
- `tests/test_column_widths_browser.js` generates disposable plain/etymon
  collections and exercises mouse resizing of the second content column,
  repeated cell saves/cancellation, search/clear, etymon list toggles, reload,
  peer live updates, Reset layout, and unavailable browser storage. Running the
  new test with HEAD's original JavaScript reproduced the reported failure:
  the manually resized 425px column reverted to 290px after the first cell save.
- Verification: all seven new column-width browser groups and all three existing
  search-scroll browser groups passed against disposable workbooks/databases.
  Six scrollbar tests, four translation-helper tests, JavaScript syntax checks,
  and `git diff --check` passed. Real collections/workbooks, translations, and
  manual acceptance marks were untouched. No deployment was performed.

**Import review and renaming in Collections Trash (2026-11-27)**

- Review worksheet now validates both selected types. For etymon tables, it uses
  the same `excel_to_dataframe()` parser as actual import. Missing ETIMON/ markers,
  data before the first marker, duplicate headed data columns, and populated
  unheaded cells produce localized inline alerts with row/cell details and a
  suggestion to choose Plain table for ordinary rows. The selected type and
  custom name remain unchanged, and the upload remains available for correction.
  Success displays a localized status without creating a collection. Import
  repeats validation even if review was skipped. Formula warnings stay nonblocking.
- The etymon parser now rejects label-only data with no marker, closing the case
  where an ordinary one-column sheet could silently become an empty etymon
  collection. Empty/header-only sheets and marker-only etymon sections remain
  valid. Existing collection databases are reopened as usual without reimport.
- Collections Trash now offers Rename collection. It changes catalog metadata
  only, preserves removal state/ID/path/data/history/preferences, and frees the
  previous name immediately. Restoration uses the new name, so the archived
  mistaken import and a corrected import can coexist. Active and trashed names
  remain globally unique. Rename events retain administrator attribution; the
  name, lifecycle revision, and audit commit in one catalog transaction. Old
  rename/restore forms fail after a rename. Renaming in Trash does not open or
  migrate the retained collection database, and even works if that file is missing.
  Active collection renaming retains its existing cell-lease guard.
- New messages are appended to translations.json, preserving previous values.
  Manual tasks T107–T108 are new and unchecked; all existing marks remain intact.
  No schema, production dependency, or deployment configuration changes are needed.
  `paste_this.txt` and the untracked `data/` existed at the start and were preserved.
  Real workbooks, databases, credentials, and remote deployment were not touched.
- Verification: all **315 Python tests** passed in the disposable source snapshot
  `/tmp/xldb-import-trash-full-_c_kepyx`, using generated workbooks/databases and
  the historical `e3112e5:db/example.xlsx` fixture recovered read-only from Git.
  The initial 62 focused checks also passed. All five collection-name browser
  groups passed, including the complete JavaScript-disabled wrong-type review,
  Trash rename, name reuse, and restore workflow, plus existing active-cell lease
  restrictions, live headers, mobile, and Romanian controls. Translation catalog
  completeness/substitution and browser-script syntax checks passed. All 644
  previous translations and 106 previous manual marks were verified unchanged.
  Temporary Playwright 1.56.1/Chromium were installed under `/tmp/xldb-browser`
  because the previous test harness had been removed. These checks do not count
  as user acceptance or remote deployment verification.

**Plain-table implementation (2026-11-25)**

- Collection schema **8** stores `dataset.collection_type` (`etymon`/`plain`)
  and `structure_revision`; catalog/access schemas remain 2. Existing schemas
  4–7 upgrade without reimport; 1–3 remain rejected. `collection_schema.py`
  transactionally rebuilds the constrained definitions/row/Trash/history tables,
  preserving IDs/data/template/history, then recreates the shared view, indexes,
  and content-version triggers and checks foreign keys. Real old schema-7 code
  from HEAD was used on a disposable database to verify cells, active leases,
  history, Trash, workbook, and export remain identical through migration.
- Plain rows use `row_metadata` with NULL etymon and row-type membership, their
  own stable number and stored order; there is no dummy etymon or row category.
  Column IDs use AUTOINCREMENT so a deleted ID cannot be reused. Nullable
  etymon-aware storage/lease predicates use SQL `IS`, preserving etymon behavior.
  Empty plain collections start with one ordinary `Cuvânt` column.
- `plain_table.py` owns plain import, row append, structural operations, and
  selected-sheet packaging. Only headed columns/nonempty included rows import;
  any merged cell or exact duplicate header aborts. Rich font runs, text,
  spaces, and newlines survive; backgrounds are ignored. Formulas become text.
  `read_plain()` reports coordinates, and admin review lists formula coordinates
  for every worksheet before submission, including without JavaScript. Formula
  warnings do not block import; CLI creation prints them to stderr. CLI uses `--type plain`
  on `manage_collections.py create`; catalog/Python creation accepts
  `collection_type='plain'`. Existing defaults remain etymon.
- `plain_workspace.py` and `_plain_workspace.html` reuse the shared grid, Quill,
  auth/attribution/CSRF, leases, rich/plain display, regex/diacritic highlighting,
  first-match scrolling, layouts, row Trash/history, and live updates. Search
  hides nonmatching rows. Sort controls use casefolded text in the browser only;
  Stored order clears sorting. Sort persists during search/live refresh in that
  page, and resets on full navigation/reload. All plain cells are editable.
- Add row appends to stored order and initializes the first stored column.
  Its dialog carries `structure_version` so a concurrent column change cannot
  redirect its initial text. Manage columns appends at right, renames, moves to
  a selected shared position, and permanently deletes with the exact DELETE
  confirmation and an explicit irreversible warning. Header names are nonblank,
  unique, and bounded. Surviving identities remain stable. Column changes require
  the opening editor identity, structure version, current content version, and
  no active cell lease anywhere in that collection. Other collections do not
  block them. All row generations advance to invalidate stale drafts/deletes;
  content versions notify other browsers. Structural changes commit atomically.
- Permanent deletion removes that column's cells in active AND trashed rows,
  its direct edit/lease/column audit records, and its cells from retained
  add/delete/restore snapshots. Unrelated history remains. A minimal deletion
  event stores name/editor/time with no content and no dangling column FK.
  Restoring a row never reads deleted snapshot data back into cells. New columns
  cannot reuse removed IDs. Template or SQL failures roll the entire purge back.
- Plain templates retain an empty selected sheet; SQLite is the only retained
  selected-sheet content. Packaging removes its unused shared strings and its
  private worksheet dependencies/comments while preserving other sheets and
  shared dependencies. A purge repeats this scrub defensively. Original external
  workbook files and external backups are untouched. This is application-level
  removal; there is no storage-level secure erasure or new collection/etymon purge.
- Single exports rebuild the selected sheet from all active rows in stored order
  and shared column order, preserving unrelated sheets. Every cell, including
  headers/blanks/formula/numeric-looking strings, is inline text with the Excel
  text format; rich font runs, wrapping, and multiline heights are written.
  Mixed plain/etymon combined export uses the existing package merger. Search,
  view sorting, and hidden columns never restrict exported data. Selected-sheet
  formulas/comments/layout relationships are deliberately not carried into the
  plain sheet. No-op byte-identical exports remain an etymon-only contract.
- Administration type selection/import review/create and lifecycle operations
  work without JavaScript. Plain Trash/history/editor pages use row/column
  terminology. Romanian remains default. New messages are appended to
  `translations.json`; all preexisting translation values are preserved.
  Manual tasks T99–T106 are added unchecked; no existing checkbox is changed.
  `normalize_etymon_colors.py` now accepts schema-7/8 etymon collections and
  explicitly refuses plain tables.
- Verification: the disposable full-source snapshot
  `/tmp/xldb-plain-full-idddwzih` passed **304 Python tests**, using only generated
  databases/workbooks and the read-only historical fixture from
  `e3112e5:db/example.xlsx`. After final import/dialog/template refinements, **68** focused plain-table,
  localization, CLI, color-cleanup, and administrator-collection tests passed,
  including 20 plain-table tests. Six new plain-browser
  groups, all 17 existing etymon editor groups, and all eight existing live-update
  browser groups passed. Four translation helper and six scrollbar tests,
  JavaScript syntax checks, and dependency validation passed. Shared-string and
  private-comment template cleanup checks passed; unrelated sheets and their
  comments remain intact. These checks do
  not constitute user acceptance or actual desktop Excel/remote HTTPS validation.
- Deployment documentation is updated for schema 8 and the new modules/assets.
  Stop/back up/update/restart/reload when the user deploys. No additional
  dependency, proxy setting, or service is needed. This agent has not deployed
  remotely and has not opened or migrated real local collections.

**Etymon-row default text color (2026-11-24)**

The user requested plain red `#FF0000` as the default font color for etymon-row
content cells. The default follows row-type metadata (`is_etymon`), not exact label
spelling. `cell_editing.ETYMON_TEXT_COLOR` is shared by workspace payloads and
storage writes. New etymons and saves of etymon cells use an inherited outer HTML
color; explicit run colors continue to override it, including blue warnings.
Other row types retain the existing editor default. Existing explicit/imported
colors are not rewritten. The separate maintenance script still handles bulk
normalization when the user explicitly runs it.

Workspace rows expose `default_text_color`; Tabulator content cells and the HTML
fallback apply it, including plain-text display. Quill inherits the content
cell's color while retaining normal toolbar/control colors; empty typing and the
color picker's default/reset use red. Saved HTML carries the default into Excel
exports. No schema, dependencies, or Nginx changes are needed; deploy updated code,
restart the service, and refresh browser assets. README and pending manual tasks
T20/T27 explain the behavior; all acceptance checkboxes remain unchanged.
Verification passed 147 focused Python tests covering editing, creation, exports,
storage, cleanup, authentication, leases, live updates, regex, and highlighting;
four translation helper tests, six scrollbar tests, and JavaScript syntax checks
also passed. All 17 editor browser groups passed, including actual computed red
defaults, preserved imported/blue colors, empty-cell typing, color reset,
save/reload, creation, export, and Trash recovery. The existing browser script's
Search selectors, collection-count assertions, and accented-query expectation
were updated for the current clear button, count label, and normalized queries.
No real databases, credentials, source workbooks, or translation edits were changed.

**Etymon color cleanup maintenance tool (2026-11-24)**

The user found imported cells whose font matched the background and requested
a Python tool to regularize existing databases directly, without Excel reimport.
`normalize_etymon_colors.py` is implemented; see README's “Clean up existing etymon
cell colors” section for preview/apply commands. It has not been run on real local
or remote collections. The user intends to try a test collection, then run it on
the remote machine after reviewing the results. Do not run it on their data without
their instruction.

- The whole content cell becomes blue `#0000FF` if its initial uppercase-word
  sequence contains a word beginning `NEPRELUAT` (including TERMEN/SENS NEPRELUAT
  and inflected forms). Leading whitespace/quotes and punctuation are allowed;
  a lowercase/mixed-case word ends the prefix. Otherwise etymon-marker row cells
  become red `#FF0000`; other row cells become black `#000000`.
- Backgrounds use each collection's stored `row_types.default_background` across
  content and row labels, including empty cells. Standard colors remain blue
  `#D9E2F3`, orange `#F7CAAC`, yellow `#FEF2CB`, and green `#B7E1CD`.
- The user additionally requested **Times New Roman for all fonts**. The script
  normalizes HTML font families and legacy font faces, template cell fonts, and
  inline/shared rich-text run fonts; exported headers/row labels also use it.
  Theme font schemes are removed from targeted fonts so they cannot override the
  typeface. Font sizes, bold/italic/underline/script, spacing, text/search data,
  and IDs are preserved. Existing font families and intentional color accents are
  replaced. Rerun the script if the earlier color-only version was already used;
  it recognizes font-only changes and applies the same backup/history safeguards.
- Default/`--dry-run` is read-only. Explicit `--apply` creates a timestamped,
  owner-only SQLite backup first (including WAL commits), writes atomically per
  database, increments cell revisions/affected row generations/content versions,
  and records cell before/after history as `save_cell` attributed to the supplied
  `--editor-name` or Local administrator. Existing historical records stay intact.
- Takes explicit database path(s), or `--catalog PATH --collection NAME_OR_UUID`
  (repeatable) / `--all`. Catalog selection excludes Collections Trash. Rows already
  in a selected collection's row/etymon Trash are cleaned so recovery keeps the
  new formatting. All targets are previewed/validated before writes; commits
  across different collection files are independent.
- Refuses unexpired active cell editors, nonexistent databases, and unsupported
  schemas. Close/cancel editors, stop the app before applying, restart afterward,
  and reload browsers to discard cached empty-cell backgrounds. The tool performs
  no migrations. It supported schema 7 at this milestone and now also accepts
  migrated schema-8 **etymon** collections, while continuing to exclude plain tables.
- Patches only the stored template's selected worksheet and styles XML, preserving
  unrelated ZIP members/sheets. Shared rich strings are cloned per targeted cell
  before recoloring. It changes no original workbook files or credentials.
  Existing app export functions carry the new colors into single/combined exports.
- Idempotent with unchanged input: subsequent runs make no further edits/backups.
  This is a maintenance operation, not a continuing rule imposed on editing/import.
- Verification including the font-family addition: 13 new disposable-database
  tests plus storage/export/creation/Trash/multi-export/edit-session/live-update
  regressions passed (96 Python tests total). Coverage includes read-only previews,
  rollback, backup failure/WAL, idempotence, rich text, shared strings, unchanged
  unrelated workbook parts, formula-looking text, expired/stale editors, Trash
  recovery, Times New Roman on exported headers/runs, theme-font removal, and
  font-only updates after a previous cleanup. These are
  automated results, not user acceptance. Real data and manual checkmarks remain
  untouched.

**Plain-table requirements (agreed 2026-11-24; implemented 2026-11-25)**

The following agreed requirements are retained as the implementation contract.
The 2026-11-25 milestone above records the resulting implementation and automated
verification. No real user plain-table workbook was imported during development.

Scope and shared behavior:

- Support two collection/table types throughout the system: existing **etymon
  tables** and new **plain tables**. Preserve existing etymon behavior and data.
  A plain table mirrors the headed columns and nonempty data rows of one sheet;
  it has no etymon grouping, row categories, marker rows, or special label column.
  Its first column is ordinary editable content too.
- The user's examples have headings such as `Cuvânt` and `Observații`, with
  linguistic editorial notes about `pantalone`, `berretta`, `VESTE`, and
  `JAQUETTE (cat.), 77G`. These notes are cell content, including any written
  instructions; do not interpret them as changes to apply to other collections.
  References such as `77G` remain plain text. No links or cross-table workflow.
- Reuse adjustable column widths, scrollbars, rich-text cell editing, search,
  regex/diacritics options, highlighting, first-match scrolling, editor
  authentication/attribution, locks, conflict handling, history, and live updates.
  Retain existing column visibility controls and draft protection where applicable.
  New interface text belongs in `translations.json`, in Romanian and English;
  Romanian remains the default. Preserve the user's existing translations.
- Expected size is moderate: about four columns and 200–300 rows per sheet,
  initially two or three sheets/collections. Do not introduce a large-sheet
  architecture or spreadsheet calculation engine for this request.

Import and formatting:

- Headers are in the first row. Import only columns with headers; ignore all data
  in columns without a header. Preserve the original headed-column order and
  included-row order. Preserve blank cells within a row, but skip any row with
  no data in any headed column, even if an unheaded column contains data.
- Abort import if the selected worksheet contains **any merged cells**.
- Import cell contents as formatted text, retaining supported rich-text/font
  formatting, text, labels, spacing, and line breaks. **Ignore cell backgrounds
  for new plain-table imports**; preserve existing etymon import behavior.
- Carry formulas over as literal text and flag them during import review so the
  user can eliminate them upstream. Show worksheet/cell coordinates for useful
  warnings. Do not evaluate formulas or silently discard them. A formula warning
  does not itself abort import; merged cells do.
- The user says these inputs contain no dates or decimals. Do not add numeric or
  date calculation requirements. **All plain-table Excel export cells, including
  headers and formula-looking strings, must be written as actual text**, without
  formula evaluation or automatic numeric conversion.

Rows, columns, sorting, and search:

- Users can append rows at the bottom without choosing a row category, and append
  columns at the right by providing a header. Arbitrary row/column insertion and
  manual row reordering are outside this request.
- Columns can also be renamed, reordered, and permanently deleted. Column order
  is stored/shared and reflected in exports. Keep cell identities stable when
  headers or positions change.
- Provide simple ascending/descending sort by a column and a way back to stored
  order. Sorting is a browser view operation and must not change database row
  order. **Exports use the underlying database data/order, never the current
  browser sort or search-filtered subset.**
- Search hides nonmatching rows. Retain their underlying relative order unless
  the user has applied a view sort. Regex, diacritics, highlighting, and scrolling
  to the first matching cell must also work in plain tables.
- Row deletion remains recoverable through existing Trash behavior. Permanent
  column deletion is the explicit exception described below.

Permanent column deletion — explicitly accepted by the user:

- Show a clear confirmation warning that deletion and its data are unrecoverable.
  Do not retain deleted columns in Trash or add a column restore/archive feature.
- Delete the column and all its cells, **including cells in trashed rows**.
  Remove that column's edit history; the user explicitly accepts losing it.
- Scrub its old contents from retained row/deletion/history snapshots as needed
  while preserving unrelated history. A later row restore must not resurrect the
  column or its values. Do not leave deleted contents accessible in history views.
- If the collection retains a workbook template, remove the targeted column's
  retained data there too, so it cannot survive in that collection's stored
  template or reappear in exports. Preserve unrelated workbook sheets/parts.
- Keep only a minimal column-deletion audit event (column name, editor, timestamp),
  with no deleted cell contents. Use transactional mutations, revision checks,
  and existing concurrency rules to prevent stale writes or restores bringing
  the data back.
- Do not modify original external Excel files, external backups, or other
  collections. This is application-level removal in the affected collection,
  not a request to erase external copies or perform storage-level secure erasure.

Implementation direction and defaults discussed:

- Select the type explicitly when creating/importing a collection; existing
  collections remain etymon tables through a non-destructive migration. Keep
  one selected worksheet per collection and separate collection SQLite files.
  Store canonical type metadata in the collection database. The exact new schema
  and migration version still need designing; current collection schema is 7,
  catalog schema 2, and access schema 2.
- Share the existing infrastructure with type-specific import, display, and
  structural operations. Use stable row/column/cell IDs and independent plain-row
  order; avoid disguising a plain table as a single dummy etymon. Existing
  `row_metadata`/history assumptions about etymon numbers and row types need
  inspection before extending storage, Trash, history, and export.
- Existing authenticated editors may manage plain rows/columns. For structural
  column changes, use the collection-rename safety pattern: block while any cell
  editor/lease is active **in that collection**. Edit mode alone, or an editor in
  a different collection, should not block the change. Protect stale submissions
  and drafts and propagate structural updates to other browsers.
- Require nonblank headers for new/renamed columns and reject duplicate headed
  names on import or rename/append. This does not change the explicit rule that
  unheaded import columns are ignored. Case-insensitive text sorting is a
  reasonable default; exact locale/numeric collation was not specified.
- Preserve both existing export modes: full-workbook export for one collection
  and combined export with one sheet per selected collection, including mixed
  etymon/plain selections. New/renamed/reordered/deleted columns and appended rows
  must be reflected. Preserve unrelated workbook sheets in single-collection
  export. Original workbook files remain untouched.
- Keep the existing administration access rules and HTML/no-JavaScript fallback
  for collection creation/import and lifecycle management. The plain editing
  workspace can reuse its existing JavaScript requirements.

Suggested implementation and verification path:

1. Inspect storage/import/export and the existing tests before choosing the schema.
   Relevant files include `lexicon_db.py`, `collection_catalog.py`,
   `extract_sheet.py`, `df_search.py`, `main.py`, `cell_editing.py`, `admin.py`,
   `admin_imports.py`, `admin_data.py`, `manage_collections.py`, `excel_export.py`,
   `excel_rows.py`, `excel_merge.py`, `static/app.js`, templates, and translations.
2. Implement migration/type-aware storage and imports, then plain display/search,
   row/column management, history/Trash/live-update handling, and both exports.
   Avoid breaking existing etymon paths while generalizing assumptions.
3. Verify import boundaries (first column, unheaded columns, blanks, merges,
   formulas, rich text without backgrounds), stable identities and column order,
   view sort versus stored/export order, search and scrolling, literal-text Excel
   output, and single/mixed collection exports. Check deletion purges cells,
   history/snapshots, trashed-row contents, and retained templates; exercise stale
   writes/restores, editor locks, attribution, and live structural refreshes.
   Run appropriate existing etymon regressions and bilingual/admin fallback checks.
4. Test only with disposable databases/workbooks; never modify real credentials,
   databases, or original workbooks. Update README, HANDOFF, deployment notes if
   requirements change, and add manual tasks without altering existing acceptance
   marks. Do not represent automated checks as user acceptance.

**Copy into the next chat**

> Continue Parallel Words in `/home/hartular/Lingv/XLDB`. Read README.md and
> HANDOFF.md, especially the 2026-11-25 plain-table milestone and the original
> agreed requirements. Plain tables and schema-8 migration are implemented in the
> working tree alongside etymon tables, including permanent column deletion with
> cell/history/snapshot/template cleanup. Preserve current changes, translations,
> `paste_this.txt`, and existing manual acceptance marks. Tests use disposable
> data only; real local/remote collections have not been modified by this work.
> Read DEPLOYMENT.md before deployment. User acceptance remains pending for
> 90 of 108 tasks, including T99–T106 plain-table and T107–T108 import-correction checks.

**Implemented application reference (before plain-table work)**

> Continue XLDB in `/home/hartular/Lingv/XLDB`. Read README.md and HANDOFF.md
> first; read DEPLOYMENT.md before deployment work. The app is branded Parallel
> Words and uses Flask + htmx + Tabulator + Quill, served by Waitress.
> MANUAL_TESTING.md marks T01–T16 and T81–T82 complete; preserve those user marks.
> The other 80 of 98 tasks, including admin T60–T80, language T85–T90, naming
> T91–T93, and search T94–T98, remain pending. Automated Python checks passed (270 tests), along with browser/scrollbar/JS checks recorded
> below; these are not user manual acceptance results. Do not check off
> tasks or assume the latest build is verified in the user's Excel/remote setup.
> A catalog lists collections; each has a separate SQLite file, workbook
> template, column/row definitions, content, and recoverable Trash. Collection
> URLs and edit/delete tokens carry collection identity. The header selects a
> collection. Local administration uses manage_collections.py create (optionally
> --workbook and --sheet), register, and list. main.py defaults to
> data/catalog.sqlite3; --catalog selects another catalog. --database retains
> single-file operation/export. Schemas 4/5/6 upgrade to schema 7 without reimport;
> versions 1–3 still require reimport into a fresh collection.
> Column names/order, title priority, initial-entry column, row type names/order,
> marker roles, addability, and default colors are stored in each collection DB.
> Imported text, rich formatting, and exact label spelling/spacing must survive.
> Search ignores case, with independent Match diacritics and Regex checkboxes,
> both off by default. Diacritics off selects nodiacritics_plaintext and normalizes
> query literals with the shared normalizer; on selects plaintext_content. The
> submitted effective query appears in the input. SEARCH_SHOW_NOTICES defaults
> to False in config.py, hiding successful-search explanations; True restores
> them after restart. Errors always display. The short translated hint sits
> beside the two checkboxes; preserve the user's translation edits.
> Search/result navigation scrolls to the first highlighted cell in the applied
> filters, revealing hidden targets without changing saved visibility. Live updates
> and editor-close restoration retain scroll; keyboard focus is preserved.
> Regex selection and highlights share one matcher. Ligatures are grouped before
> repetition and positive sets can expand to alternations; ambiguous negated
> ligature sets/combining marks/middle-dot contexts show translated inline errors.
> Switches survive navigation, language changes and live updates per collection.
> Background refresh preserves unsent controls; Clear resets both switches.
> regex==2026.11.9 adds Unicode timed matching; install requirements.txt after pull.
> Default cumulative regex budget is one second including highlights, configurable
> by SEARCH_REGEX_TIMEOUT_SECONDS (max five seconds). Invalid or slow patterns
> retain the last valid saved search. See README for supported syntax/limits.
> The regex/cosmetic/scrolling changes required no database migration or new
> Nginx settings; this is not a deployment claim for future plain-table work. Search controls
> stay visible in Edit mode. Double-click opens Quill; Close/Ctrl+Enter saves,
> Cancel/Escape discards. Typography offers font size and whole-cell spacing.
> The editor suppresses language suggestions and preserves table scroll position.
> Add row/Add etymon ask for initial text in the configured column (French by
> default), prefilled with selected [To be added]. New rows scroll into view.
> Delete row/Delete etymon require typing DELETE and move items to Trash.
> Local admins recover with trash.py DATABASE list/restore ID. Full-workbook
> single-collection Excel export updates only the selected sheet, keeping
> other sheets and unrelated workbook parts. Export Excel now opens a picker
> defaulting to the current collection; multiple selections create a new .xlsx
> with one worksheet per collection, named after the collections. The source workbook is untouched.
> Browsing and export are public. Edit mode requires a self-declared name and
> shared global edit password in a Who is editing? dialog. manage_access.py
> set-edit-password configures it with hidden prompts; no password means no edits.
> Access data defaults to access.sqlite3 beside the catalog; --auth-database
> overrides it. Global browser-session login covers all collections/tabs, retains
> login in Search mode, and offers Change editor/Sign out. Every content write
> checks authorization. Password resets and Sign out revoke grants; stale drafts
> cannot be credited to a replacement editor. Per-collection edit_history records
> UTC times, names, permanent targets, and before/after snapshots transactionally.
> history.py DATABASE [--etymon N] [--json] reads it locally. Credentials have
> role/scope fields; separate global editor and administrator access is implemented.
> Collection-specific credentials remain future work. Quill opening acquires an exclusive cell
> lease. Other editors/tabs cannot edit that cell or delete its row/etymon;
> denials name the owner. Other cells in the same row/etymon show inline notices.
> Heartbeats every 30 seconds keep the lock even without typing; five minutes
> without contact expires it. Close/Cancel release it. Lost locks preserve a
> selectable draft, disabling typing/save. One edit_history row starts active
> and ends saved/cancelled/unchanged/expired/revoked; actual saves update the
> original record atomically with content. history.py --sessions includes activity.
> Active locks are enforced by a partial unique index and SQLite transactions.
> Visible tabs check committed content versions every five seconds, refreshing
> content/navigation without a reload and preserving layout, scroll, and searches.
> Open editors/dialogs postpone updates with a notice; drafts and locks survive.
> Schema 7 adds dataset.content_revision and transactional content-table triggers.
> LIVE_REFRESH_SECONDS controls polling. The user reports the remote systemd
> setup now works from /opt/ParallelRomanceDB; full manual acceptance is pending.
> MANUAL_TESTING.md provides 98 user acceptance tasks plus an isolated-test setup.
> /admin/ implements the approved plain-HTML design: local set-admin-password
> bootstrap/reset, independent administrator browser-session login, global password
> management, collection-scoped Trash preview/recovery, filtered history/activity,
> and active editors. It works without JavaScript; POSTs require admin CSRF, and
> restoration confirmations bind the collection/item and current form context.
> Admin → Collections creates empty collections and imports an uploaded .xlsx/.xlsm
> worksheet into a uniquely named collection. The complete workbook is retained.
> Collections Trash hides/restores whole collections without deleting files or IDs;
> names remain reserved, active cell editors block removal, and confirmation tokens
> bind the target/action/revision/login (plus content version for removal).
> Catalog schema 2 adds deletion state and create/delete/restore audit events.
> Uploads default to 25 MiB compressed/100 MiB expanded, with archive/cell/grid
> bounds; pending uploads are private, login-bound, expire after 30 minutes,
> and are cleaned on subsequent import requests. See config.py and DEPLOYMENT.md.
> Nginx needs client_max_body_size 26m for the default; no remote changes were made.
> Access schema 2 adds secret-free password-change audit metadata, preserving
> credentials/grants. Collection schema stays 7. Password changes revoke only
> their own role. The first admin password must be set locally; none was chosen
> or installed by the coding agent. See ADMIN_DESIGN.md and README.md.
> Pages now default to Romanian. Română / English in every page header saves
> a separate one-year browser preference and works without JS. translations.json
> contains editable ro/en display values under stable English message keys;
> preserve keys/placeholders, restart the server, and reload pages after editing.
> i18n.py handles server messages and cookie selection; static/i18n.js handles
> browser labels/validation and request headers. Open pages keep their language
> across another tab's preference change. Language navigation retains the current
> applied search/filters/etymon and blocks while a cell draft is open. Actual
> workbook/collection text and attribution are never translated. New-entry
> placeholder is [De completat] in Romanian, [To be added] in English; DELETE
> remains literal. CLI tools stay English. No schema change or deployment.
> Import names now default to the selected worksheet, with (1), (2), etc. to
> avoid names in active collections or Collections Trash. Optional admin.js follows
> worksheet changes while keeping custom names. The ordinary Suggest name form
> also works without JS. Admin → Collections → Rename collection changes a name
> only while there are no open cell editors in that collection; Edit mode alone
> is allowed. Signed revision-bound forms reject stale submissions. The catalog
> rename holds the collection SQLite write lock through its catalog commit,
> preserving IDs, bookmarks, files, data, history and preferences. Existing
> lifecycle_revision/collection_events support rename without a schema change.
> Public changes responses include collection_name so open tabs refresh renamed
> headings. The main header now shows a larger collection name only, without
> workbook filename/source suffixes; single-database mode uses its sheet name.
> Inspect Git status and preserve existing changes. The agreed plain-table
> implementation is pending, as specified above.

**First-match scrolling (2026-11-15)**

`main.py` adds `first_match` (row identity and content field, or null) to the
workspace payload. It chooses the first highlighted cell in displayed row/column
order that satisfies the applied label and column filters; highlights in other
cells never take priority. Empty/error/zero-length-only searches have no target.
`static/app.js` reveals this target after a submitted search, initial display of
saved results, or selecting another matching etymon. It scrolls the table viewport
in both directions to the first mark's first text fragment, including a match deep
inside a tall cell. Frozen identifiers stay visible; keyboard focus and page
scroll stay unchanged. Hidden targets are shown under the existing updating guard,
so the chooser reflects their visibility without rewriting saved layout settings.
Live refresh, saved editor positions, and new-row focus take precedence over
search scrolling. The JavaScript HTML fallback also handles target scrolling.
No schema, dependency, translation, credential, workbook, or real database changes.

Continuation after the usage-limit interruption fixed a newline escape in the
new disposable browser fixture. Focused Python verification passed 44 tests
(search, live updates, localization). Browser checks passed all three new scrolling
groups, five existing search/layout groups, and eight live-update groups (16
total). Four i18n helper tests, six scrollbar tests, JavaScript syntax checks,
and desktop screenshot review passed. All data used for checks was disposable.
`tests/test_search_scroll_browser.js` covers wide/tall results, filtered targets,
hidden columns, focus, etymon navigation, regex searches, live scroll preservation,
saved visibility, and the HTML fallback. T98 was expanded but left pending; all
existing acceptance checkbox marks remain intact. Earlier full-suite counts
refer to the previous milestone, not a rerun for this change.

**Diacritic and regex search (2026-11-13)**

Implemented the approved two-switch design. Both switches default off; search
remains case-insensitive. `search_query.py` owns the effective query, normalization,
validation, Unicode regex matching, cumulative timeout, and highlight spans.
`lexicon_db.py` selects the original or normalized stored column. Literal matching
keeps its SQL path; regex rows are filtered by exact column/label choices before
matching. `df_search.py` exposes the same `diacritics`/`regex` options, preserving
its historical case-sensitive default and input-frame immutability.

Regex literals and escaped Unicode characters normalize while syntax, group
names/references, and Unicode properties remain intact. `œ+` becomes `(?:oe)+`;
`[éœx]+` becomes `(?:[ex]|oe)+`. Negated ligature classes and structurally ambiguous
normalization are rejected with editable ro/en catalog messages. Bounded patterns,
group depth, counted repetitions, range expansion, total matching time, and
highlight count prevent runaway work. Matching uses the pinned `regex` package,
Unicode full case folding, and `concurrent=True`; no per-row fresh full timeout.

The same effective matcher maps highlights back to original rich text, including
ligatures, decomposed accents, HTML entities, and formatting runs. Anchors use
the stored plaintext while preserving outer spaces in imported HTML. Zero-length
matches select cells but receive no empty marks. Matching errors show an inline
message and no partial results. Highlighting errors clear all marks and retain
complete results with a warning; neither failure replaces saved valid criteria.
The query input shows normalization only after submission. Search state includes
both switches per collection and in language/live URLs. Background refresh keeps
unsent text and checkbox state; draft navigation guards stay in place. Both
languages and ordinary HTML forms are covered. No stored workbook text, schema,
real databases, credentials, or remote installation were changed.

Verification: `tests/test_regex_search.py` adds 18 self-contained tests; its latest
focused run with the six existing highlight tests passed (24 total). Four focused
Chromium search groups passed, including plain HTML, mobile fit, language and
collection persistence, rich-text highlights, inline errors, applied-vs-unsent
live state, and draft protection. All eight existing live-update browser groups
passed. Four i18n helper tests, six scrollbar tests, and JavaScript syntax checks
passed. The full suite passed 270 tests in 153.933 seconds. A final refinement
for escaped non-ASCII literals passed the 34-test search/highlighting/localization
subset. The initial disposable full
run used the wrong historical workbook; its fixture-only failures were resolved
by restoring `e3112e5:db/example.xlsx` into the snapshot, never the live workspace.
The snapshot is `/tmp/xldb-regex-full-254pxq9q`; legacy fixture recovery now uses
Git history because the earlier temporary checkouts were removed.

Deployment: install `.venv/bin/python -m pip install -r requirements.txt` and
restart. No database or Nginx changes for this feature. Pending manual tasks
T94–T98 were added; all existing user checkbox marks were preserved (18 complete,
80 pending out of 98). Automated checks do not complete acceptance tasks.

**Search hint and optional success notices (2026-11-13)**

The user's shortened search hint now appears beside the two checkboxes, wrapping
at narrow widths. `translations.json` was preserved unchanged for this follow-up,
including the user's shorter Romanian checkbox label. `SEARCH_SHOW_NOTICES = False`
in config.py suppresses successful-search explanations in full HTML and htmx/live
payloads; changing it to True and restarting restores them. Normalized queries
still appear in the input; errors always remain visible. Existing request tests
cover the default and enabled configurations, and browser checks cover hidden
success notices and visible errors. Prior full-suite results above predate this
small follow-up. Verification passed 28 focused Python tests, four search browser
groups, and JavaScript syntax checks. Desktop and mobile screenshot review
confirmed the hint placement. No user acceptance checkbox marks were changed.

**Permanent search clear and bulk column visibility (2026-11-13)**

The query input has an always-visible × with translated Clear search text label.
It clears only query input text, emits the usual input event, and refocuses the
input, preserving filters, switches, and applied results until Search. JavaScript
reveals the custom button and suppresses the duplicate native clear; without JS,
the native search control remains available (with explicit visible opacity).
All columns / Toate coloanele is the first display-column checkbox. It shows or
hides every content column, leaving frozen identifiers visible, and tracks
individual visibility through syncColumnChooser, including saved layouts and
live updates. Opening a cell draft blocks bulk layout changes. The existing
All columns translation was reused; only Clear search text was added to the
catalog, preserving all prior edits. Manual checks T94/T98 were expanded without
changing any user checkbox marks. Verification passed 28 focused Python tests,
five Chromium search/layout groups (including bulk visibility persistence and
draft protection), four translation helper tests, six scrollbar tests, and
JavaScript syntax checks. Desktop/mobile screenshots were reviewed.

**Collection naming improvements (2026-11-09)**

The user requested worksheet-based import names, renaming blocked during editing,
and a more prominent collection name without the original workbook filename.
All three are implemented. Active editing means an open cell editor/lease;
merely selecting Edit mode does not block a rename. No unrelated changes were
made to the existing workbook moves/deletions or user checklist marks.

CollectionCatalog.suggested_name uses the trimmed selected worksheet name and
appends (1), (2), etc. until unused, including names in Collections Trash. It
limits suggestions to valid collection-name length and leaves original sheet
names untouched. Import review computes suggestions for each exact worksheet.
static/admin.js follows changes while the name is still automatic, preserving
custom names. The plain HTML action=suggest button refreshes the name without
consuming the upload. A hidden default_name also allows a plain HTML import to
follow a newly selected worksheet at submission, with fresh collision checks;
custom names and failed submissions retain their entered values. JSON is escaped
with tojson and read into a Map, supporting unusual names such as __proto__.

Admin → Collections links to GET/POST /admin/collections/<id>/rename. The form
binds collection, rename action, lifecycle revision, and administrator CSRF
context. Renaming rejects duplicates (including Trash), invalid names, stale
forms, and open cell editors. GET explains and disables the action while editing;
POST checks again. Catalog.rename expires old leases and holds the collection
write transaction through the catalog name/revision/event commit, excluding a
concurrent lease from another SQLite connection. Unchanged names are a no-op.
It preserves IDs, database paths, content, workbook metadata/template, history,
Trash and preferences. There is no new schema version or CLI command.

The main header shows the collection name at 24px on desktop / 20px on narrow
screens, with a full-name tooltip and truncation. The workbook/source label is
kept as metadata in the payload, but removed from the displayed name and its
accessibility label. Single-database mode uses the worksheet name for public,
admin, and export display. Browser titles include the collection name. The
lightweight changes response adds collection_name; the browser refreshes when
that changes even if the content revision is unchanged, following existing draft/
dialog/scroll protections. Combined export tab names follow current catalog names;
original full-workbook exports and source files remain intact.

Verification: all 252 Python tests passed in the disposable snapshot
/tmp/xldb-collection-names-check-9_mmfc0f, using only the legacy test fixture copied
there. The nine focused tests also passed directly in the workspace, covering
suggestions, plain HTML import defaults, duplicates, snapshots/preferences/audit,
identity persistence, active/expired leases, stale forms, roles/CSRF, and concurrent
SQLite lease exclusion. Three browser groups passed for plain HTML imports and
rename/live headings; JS suggestions/custom names/unusual titles; active editor
restrictions, cancellation, Romanian labels, and mobile layout. A screenshot is
/tmp/xldb-collection-name-mobile.png. Four translation helper tests, six scrollbar
tests, JS syntax checks and git diff --check passed. Broader historical browser
suites were not rerun. No deployment or real data/credential changes. New manual
T91–T93 remain unchecked; existing T01–T16 and T81–T82 checks were preserved.

**Romanian / English interface (2026-11-08)**

Romanian is the default regardless of Accept-Language. All main, export, empty,
error, and administrator pages offer an ordinary Română / English link pair.
The choice persists for one year in the HttpOnly/SameSite=Lax ui_language cookie,
with Secure following SESSION_COOKIE_SECURE. DEFAULT_UI_LANGUAGE is ro in
config.py. The validated /language/<code>?next=... endpoint permits local return
paths only; rejected hosts also receive a localized error without building URLs
through their unavailable routing adapter.

translations.json stores both display values for each stable English msgid.
Named placeholders must be retained; plain text only, escaped by templates or
assigned through textContent. Restart/reload to apply catalog edits. i18n.py
translates explicit UI messages at their source, with English outside requests
for command-line tools. Imported content, labels/headings, names, snapshot data,
and stored attribution are never run through a general replacement pass.
An entries(empty_form=...) argument localizes only the generated missing-form
caption; DB/history callers retain the English fallback. The suggested text for
a new entry follows the interface language. DELETE remains the required token.

static/i18n.js provides browser translation lookup and localized native validity
messages, clearing custom validity on input/form reset. A marked InterfaceError
keeps application messages while native network/JSON failures use a translated
fallback. app.js/cell_editor.js translate dynamic counts, notices, confirmations,
login/create/delete dialogs, Tabulator identifying headers, and Quill toolbar,
typography and generated color picker controls. Shared JSON translations are
escaped with tojson, and the executable helper stays external under the CSP.
Admin forms retain their JavaScript-independent operation. Language navigation
blocks active/opening cell editors and mutations. Main-page language links track
the current applied query/filters/display/etymon. X-Interface-Language on htmx
and fetch requests pins responses to the open page's language if another tab
changes the cookie. Cache variation includes Cookie and that header.

Romanian administrator timestamps use dd.mm.yyyy with Europe/Bucharest UTC
offsets. Actions and outcomes are translated only for display; machine values
remain unchanged in forms/queries/history. Friendly localized import errors
retain application validation messages but omit raw third-party diagnostics.
Longer controls wrap on narrow screens. Existing English regression fixtures
explicitly select en; new tests prove the real Romanian default with TESTING on.

Verification: full Python suite passed 243 tests in the disposable snapshot
/tmp/xldb-localization-check-n8jz81kq using the legacy fixture copied there only.
The ten focused localization tests also passed directly in the workspace.
Four dependency-free translation helper tests, six scrollbar tests, and
JavaScript syntax checks passed. The localization
browser suite passed all three groups: JS-disabled export/admin and remembered
choice; Romanian login/validation/network failure/grid/Quill/draft safety/mobile; htmx and
cross-tab language consistency with retained searches. One intermediate browser
run hit a navigation timeout; an earlier run exposed header overflow, which was
fixed before the passing run. A mobile screenshot is /tmp/xldb-language-ro-mobile.png.
The broader historical browser suites were not rerun for localization.
Real credentials/databases/workbooks were untouched. No remote deployment.
T85–T90 were added unchecked; T81/T82 user checkbox marks were preserved.

**Multi-collection Excel export (2026-11-08)**

The user requested multiple selected collections as worksheets in one Excel file,
with only the current collection selected by default. Export Excel now opens a
native dialog, repopulated from the current workspace each time; Download Excel
submits a normal public GET, closes the dialog, and preserves the current view.
Cancel/Escape does nothing to content. Opening/active editors and pending writes
block export; the open dialog defers automatic refreshes. Without JavaScript,
the link opens the same collection-selection form as a plain HTML page.

The existing scoped /export URL still downloads the current full workbook by
default. `?choose=1` opens options; `selection=1&collection=ID&collection=ID`
downloads explicit selections. Empty selection fails with a form error; unknown
or removed selections fail without silently omitting a collection. Catalog order
controls sheet order, and duplicate IDs cannot duplicate worksheets. One selected
collection (including another collection selected on its own) retains the
existing full-workbook/no-op byte-for-byte export, filename, and directory.

Multiple collections produce a fresh .xlsx in exports/combined/ beneath the
catalog or --export-dir, with a unique Parallel_Words_<local timestamp>.xlsx name.
Only each selected collection's own sheet is included. Tabs use collection names,
made valid/unique within Excel's 31-character limit, without renaming collections
or touching cell text/labels. excel_merge.py combines source worksheet packages
and relationship closures, merges/remaps styles and custom formats, inlines shared
strings with exact whitespace, and resolves source theme/indexed colors. Related
comments, drawings, charts, tables, row/column dimensions, and formatting survive.
Date serials using the 1904 system are normalized to the output's 1900 system.

Static formulas, chart references, hyperlinks, and sheet-local defined names
follow the new tab names. References between selected sheets from the same
original template follow their target's new name. Omitted sheet references become
#REF!, described in the picker. Table names are made workbook-unique. The output
does not merge VBA macros. External workbook links, workbook-global cell metadata,
or formulas that cannot be safely renamed require separate single exports and
produce a form error. Sources/databases are never modified by export.

Verification: 233 Python tests passed in the disposable source snapshot
`/tmp/xldb-multi-export-check-wvfh2dts`; the nine focused export tests passed
again after final style/date/reference refinements. Six scrollbar tests and
JavaScript syntax checks passed. The focused export browser suite passed both
JavaScript-disabled download and JavaScript dialog/mobile/default/reset/cancel
checks. Desktop/HTML and mobile screenshots were reviewed. The broader
collection navigation browser suite encountered browser navigation/evaluation
timeouts. The editor suite passed its first seven groups (including the new
export-dialog guard), then hit an expired/noneditable draft during later
empty-cell checks. These incomplete broader runs are not counted as passes.

Focused tests cover source fidelity, rich text/blank lines, comments, styles and
custom number formats, conditional formatting, themes, charts/tables, date systems,
shared strings/prefixed XML, formula remapping, saved edits/additions/Trash,
selection/defaults/public routes, and non-overwriting filenames. Identical styles
and number formats are reused across collections. Manual T81–T84 were added and
remain pending. Existing user files/credentials and all previous uncommitted work
were preserved; no remote deployment, commit, or push occurred.

**Collection management milestone (2026-11-07)**

The user requested empty creation, worksheet upload/import, and collection removal
in administration, and explicitly chose recoverable Collections Trash. The new
Collections navigation item covers all three. Ordinary HTML forms work with
JavaScript disabled and retain the existing admin login/CSRF protections.

Catalog schema 1 upgrades additively to 2: collections gain deleted_at/deleted_by
and a lifecycle revision; collection_events records create/delete/restore with
admin name and UTC time, atomically with the catalog change. Names/UUIDs/paths
remain reserved while removed. Collection/access schema versions remain 7/2.
No files are moved/deleted for collection removal. Original workbook bytes,
content/formatting, row Trash, edit history, IDs, and browser preferences survive
restoration. All public/content-admin routes reject removed collections. Removing
the last one leaves the public empty state and administration functional.

Removal confirmation requires DELETE and a signed collection/action/lifecycle/
admin-context/content-version token; restoration binds the same fields except
content version. Active (nonexpired/nonrevoked) leases block removal. Catalog
lifecycle guards cover selected collection requests through response construction
and preference writes, so removal waits for in-flight requests. Use the documented
single process. CLI create/import/register still work, with attributed catalog
events; CLI listing excludes removed collections.

admin_imports.py stages files privately in imports/<random-token>/ beside the
catalog. Uploads are bound to the current admin form context, and a shared lock
prevents concurrent consumption/cleanup. Success/Cancel remove the upload; stale
uploads expire after 30 minutes and are cleaned on a later upload/import request.
There are at most ten pending globally. The worksheet chooser uses exact titles;
failed validation/name collisions leave the wizard retryable without partial
collection databases. Uploaded names become source labels; no source file is
rewritten. The complete original archive is retained, including other sheets.

Upload-specific body limit: 25 MiB plus 64 KiB multipart overhead; ordinary
requests remain 64 KiB. Waitress allows the larger body; Nginx documentation now
uses 26m. Defaults also bound expanded ZIP data to 100 MiB, members to 2,000,
populated cells to 500,000, and selected sheet grids to 2,000,000 cells. Browser
imports support at most 100,000 rows and 256 columns. Streaming Expat rejects
DTD/entity declarations before openpyxl, including UTF-16/nonstandard XML part
extensions. Actual worksheet bounds are checked even when dimension metadata is
missing or incorrect. Encrypted/duplicate ZIP entries and invalid coordinates
are rejected.
Single-database mode explains that management needs --catalog.

Verification: 224 Python tests passed in a disposable source snapshot, followed
by a 14-test focused pass after the final sparse-sheet bounds check. All 52
browser groups across six suites passed, including eleven administration groups
with JavaScript disabled, plus six scrollbar tests and JavaScript syntax checks.
Desktop/mobile screenshots of Collections and restoration were reviewed.
An initial parallel browser run closed Chromium during the editor suite and
expired a six-second test lease during the departure check. The editor, lease,
and live-update suites subsequently passed when run sequentially.

README/DEPLOYMENT/ADMIN_DESIGN describe these flows and limits. MANUAL_TESTING
adds T73–T80, all pending. Existing user credentials, databases, and workbooks
were untouched. No remote deployment, commit, or push was performed.

**Working administration milestone (2026-11-07)**

The user approved implementing the preview. `admin.py` registers a blueprint at
/admin; /admin redirects to /admin/. `templates/admin/` and static/admin.css use
ordinary HTML forms with POST/303 redirects, no client scripts or Quill/htmx.
The main header/empty landing page link to administration; an open or opening
editor/pending operation blocks the header link to prevent draft loss.

`manage_access.py set-admin-password` bootstraps or resets the global admin
credential locally, with hidden prompts. Use --database to match a custom access
file. No password was generated or installed in the user's access database.
Before bootstrap, admin login returns a local-setup explanation without a public
registration form. Admin login requires a name and separate password and has its
own role-aware throttling. A separately revocable admin_session cookie reference
coexists with editor_session. Roles and global scope are checked explicitly;
admin login does not grant editing, editor login does not grant administration,
and admin sign-out does not revoke an independent editor grant.

Access schema 2 adds admin_events, preserving all existing credentials/grants.
The old session table name remains editor_sessions, with role-aware resolvers.
Password changes require current admin password and repeated new password, check
credential revision/grant again inside the write transaction, revoke only that
role's grants, and insert secret-free audit metadata atomically. Changing admin
password signs out the initiating administrator too. A failure of audit insertion
rolls back the credential/grant change. Raw passwords/hashes never enter audits.
The editor API and lease validator still accept only global editor grants.

Every admin POST requires an active admin grant and admin_csrf. CSRF rotates on
admin login/logout/admin-password reset, rejecting previous-login forms. Recovery
confirmation tokens bind collection UUID, Trash ID, and current admin form nonce;
cross-item/collection/context submissions fail. Admin responses are no-store and
inherit the existing CSP/frame/cookie protections. Return URLs are restricted to
local /admin/ paths. Names, cell text, HTML formatting and JSON snapshots are
escaped; bearer tokens, identity/lease hashes are not passed to view templates.

`admin_data.py` reads collection-local Trash/history using bounded SQL filters
before pagination (50 events/items per page). Trash previews show at most 200
cells with full counts; restored entries use deletion snapshots. Restore reuses
store.restore_trash(actor=admin), preserves IDs/formatting, handles parent-first
recovery and duplicate/stale submissions, and emits existing history/version
updates in the same transaction. There is no purge/forced-lock/revert action.
History supports editor, etymon, action, outcome, and local date ranges, with
DST-correct UTC bounds. Activity is distinguished from saved content. Active
editors reuse existing lease records/cleanup, with configurable heartbeat/expiry
settings displayed and a manual Refresh link. Collection selection never saves
public browser preferences; single-file and empty-catalog modes are supported.

Verification: all 210 Python tests, six Node scrollbar tests, JavaScript syntax
checks, and 48 browser groups across six suites passed. The seven new admin
groups run with JavaScript disabled alongside a real editor. Working desktop/
mobile screenshots were reviewed. An existing editor-browser test now explicitly
waits for Quill after its asynchronous double-click before trying to cancel;
without that wait it could test an editor that had not yet opened.

README/DEPLOYMENT/ADMIN_DESIGN describe setup and use; MANUAL_TESTING now has
72 tasks, including the admin flows. The original static design preview is kept
unchanged. Tests use disposable databases/workbooks/servers. No deployment,
commit/push, or modifications to real credentials/workbooks/collections occurred.

**Manual acceptance checklist and admin design (2026-11-07)**

The user requested a list of manual testing tasks for implemented functionality
and a design for administration at /admin. MANUAL_TESTING.md includes a separate
test catalog/access-file setup, independent Ana/Bob browser sessions, 59 tasks
with expected results, a short first pass, and CLI recovery/history/password
commands for the existing app. It includes Excel desktop and remote HTTPS checks
which local automated tests cannot substitute for.

ADMIN_DESIGN.md specifies ordinary HTML forms/pages for a protected overview,
global editor/admin password management, collection-scoped Trash preview/recovery,
saved history and editing activity, and active editors. A separate global admin
credential/grant, local bootstrap/reset, role checks, CSRF, attribution, bounded
SQL filtering/pagination, and parent-first Trash recovery are part of the proposed
implementation. Password-change effects on admin versus editor grants are explicit.
The first release excludes permanent purge, forced lock takeover, history revert,
personal accounts, and workbook upload/collection administration.

design/admin/index.html plus style.css is a local static preview: all navigation
uses section anchors, examples are invented, forms are inactive, no scripts or
network/database connections are included. This is a design deliverable, not
a running /admin route. README links both documents and the preview. No runtime
code, credentials, databases, or user workbooks were changed by this task.
The preview was checked in Chromium at desktop/mobile sizes with JavaScript
disabled: anchor navigation, native restoration disclosure, inactive forms,
and page width passed; screenshots were visually reviewed. All 59 task IDs and
document links were checked, and git diff --check passed. Runtime test results
below are from the preceding implementation; no runtime changes required reruns.

**Automatic content refresh milestone (2026-11-07)**

User approved five-second lightweight version checks and automatic workspace
refreshes, deferred while editing. `LIVE_REFRESH_SECONDS` is validated as a
positive integer. Public scoped GET /changes returns only a committed version
marker with no-store. Payload includes content_version, refresh_ms, urls.changes.
Unscoped /changes is 404 in catalog mode. All existing authentication/CSRF/lease
rules for writes remain enforced.

Schema 7 upgrades normalized 4/5/6 files additively. dataset.content_revision
starts at zero on upgrade; triggers on cells, row_metadata, etymons,
column_definitions, row_types, and dataset.initial_column_id advance it within
the content transaction. Activity/history/heartbeat changes are excluded. This
also handles CLI recovery and direct definition administration while serving.
Versions combine collection UUID and counter, persist across reopen, and are
read from the same transaction as rendered content. Do not replace this with
MAX(edit_history.id): an earlier opened editor can complete after a newer one.

Visible browsers poll the version, fetching an htmx workspace only on change.
Hidden tabs skip checks; visibility/online events check immediately. Requests
are bounded by ten-second timeouts and retry automatically. `live=1` workspace
GETs use explicit applied criteria/selection/plaintext/edit-mode from this tab,
with detached preferences, preventing background requests from overwriting a
same-profile tab's preferences. Missing/deleted selected etymons fall back to the
first remaining search match or no results. Filter definitions removed since the
last view are dropped from the background search rather than returning 400.

Frontend checks editorOpening/editing, pending mutations/navigation/renders,
and all open dialogs before swapping. A generation and workspace reference
also discard stale GET responses after navigation, including an editor opened
while the response was in flight. htmx.swap preserves the grid; rendering restores
current column widths/visibility explicitly (Tabulator redraw can reset widths),
saved row heights, both grid offsets, sidebar scroll and window position. Applied
search/display and selection survive; search draft inputs/open filter menus are
left alone. A separate live-update notice reports deferred changes/offline retries
without overwriting editor/network conflict messages. Closing a draft/dialog
schedules a pending check; saving already fetches fresh workspace data. Empty
collections continue polling and notice later creation/recovery.

Concurrent target/cell reads now use the store connection lock as well; polling
exposed an unsynchronized cell_key lookup that could return SQLite API errors
under concurrent heartbeat/save/check requests. A cross-thread regression test
ensures these reads wait for another request’s transaction.

No deployment, commit, or push was performed; user workbooks and databases were
not changed by development work. Tests use temporary files/servers.

**Cell editing lifecycle milestone (2026-11-07)**

The user approved named same-cell exclusion, row/etymon deletion protection,
non-blocking same-row/etymon notices, and reuse of the locking record for saved
history. A contact is a background heartbeat, not typing/mouse activity.
Defaults are EDIT_HEARTBEAT_SECONDS=30 and EDIT_LEASE_SECONDS=300. These require
positive integers with heartbeat shorter than lease. An editor can stay open
indefinitely while contacts succeed; offline/sleep/crash leads to expiry.

Schema 6 extends edit_history with status, started_at, last_seen_at, expires_at,
finished_at, and lease_hash. Existing schema 4/5 records upgrade without
reimport, retaining their IDs/content/history and backfilling finished_at from
occurred_at for historical completed events. Unknown historical start times
remain NULL. Old schemas 1–3 are still rejected unchanged.

`begin_cell_edit` starts one active save_cell record with original content and
an opaque per-editor lease. A partial unique index on row_id,column_id WHERE
status='active' enforces one holder across connections. Save checks the original
revision/generation and owner/lease, writes the cell, and updates that exact
history ID to saved with new content/finish time. It never inserts a duplicate
save history event. Cancel/unchanged Close complete the record without changing
cell content, formatting, fill, revision, or spacing. Expired/revoked records
remain activity, not changes. Local Python writes still make instantaneous
completed events and cannot overwrite a currently leased cell.

Expired/revoked leases are reaped before acquisitions/writes/deletions/history
reads. AccessControl.session_active checks stored identity hashes so a revoked
login cannot block another valid user. Acquisition and deletion run under
BEGIN IMMEDIATE and recheck current state, so racing requests cannot both win.
Even the same logged-in browser needs a separate lease per tab/editor; names
are never ownership keys. A stale lease cannot save, renew, or release a newer
holder. Deletion checks stable row IDs (history labels remain exact snapshots).

Scoped POST /cell/start, /cell/heartbeat, /cell/finish routes require CSRF/login.
Start/save require Edit mode; heartbeat/cancel may finish an existing editor
if another tab switches the shared preference to Search. Save requires both the
original signed target token and acquired lease. Heartbeat retains the signed
identity/restart guard; finish can release after a process restart. No public
history or lock-override endpoint is exposed. Payload URLs are edit_start,
edit_heartbeat, edit_finish in addition to the prior scoped actions.

Frontend acquisition precedes Quill creation and blocks navigation while pending.
Warnings name peers editing other cells in the row/etymon and refresh on contacts.
Timers use monotonic elapsed time plus a conservative server lease duration,
avoiding client/server clock skew. Visibility resume contacts the server; an
expired/revoked lease freezes the draft but keeps it visible/selectable. Save
is disabled, Cancel stays available. Network failure retains the draft and
retries contacts until the deadline; it never silently reacquires a lost lock.
Pagehide requests a best-effort cancellation, with expiry as fallback.
Escape cancels even when disabling Quill has moved focus to the document body. Close/
Cancel wait for release (up to five seconds if offline), then restore scrolling.

`history.py` and `store.edit_history()` show saved changes by completion time.
`--sessions` / include_sessions=True includes active/cancelled/unchanged/expired/
revoked records, with full times/snapshots in JSON. No-op Close now records an
unchanged session, not a changed cell. Older tests/helpers acquire a lease before
HTTP saves; they do not bypass locking. Tests use temporary databases/workbooks;
no existing user data was opened or deployed by this work.

**Authentication milestone (2026-11-07)**

The user approved authentication and attribution first, with live editing
coordination deferred. A login lasts for the browser session, across collections,
with no remember-me option. Names are self-declared; no personal accounts or
uniqueness rules are intended. Switching to Search mode retains authentication.

Set the password locally with `.venv/bin/python manage_access.py set-edit-password`.
For custom paths use `--database PATH` on that command and `--auth-database PATH`
on main.py. The defaults align at access.sqlite3 beside the catalog (or single
collection DB). Until configured, all content writes are denied. Passwords are
hidden prompts and stored as Werkzeug scrypt hashes; never ask the user to send
a password in chat, put it in source, or pass it as a shell argument. New access
files are mode 0600. Existing user files were not opened/migrated by development
checks; tests use temporary files. No remote deployment, commit, or push occurred.

**Collection milestone (2026-11-06)**

The user chose one SQLite file per collection instead of multiple sets of tables
inside one file, and asked to put column and row names in the database before
adding access control. They explicitly allowed workbook reimport and a fresh
normalized schema. Versions 1–3 still require workbook reimport; the subsequent
authentication milestone adds an additive schema-4-to-5 history migration. No source workbook or existing user database was modified by this
implementation. No commit, push, or remote deployment was performed.

Default commands (from the project directory):

```bash
.venv/bin/python manage_collections.py create "Gastronomy" --workbook db/exemple.xlsx --sheet "Sheet1"
.venv/bin/python manage_collections.py create "Fashion"
.venv/bin/python manage_collections.py list
.venv/bin/python manage_access.py set-edit-password
.venv/bin/python main.py
```

Use the actual worksheet name or omit `--sheet` for the first worksheet. Both
commands accept `--catalog PATH`. Catalogs store absolute collection paths.
Moving backups to a different directory requires updating these paths or
registering the collection files in a new catalog. Browser administration,
uploads, collection deletion/renaming, and definition-editing UI are not part
of this step.

**Storage and identity**

`collection_catalog.py` owns a schema-2 catalog (additive upgrade from schema 1):

- `collections`: collection UUID, display name, absolute DB path, UTC creation time,
  deletion time/name, and lifecycle revision.
- `collection_events`: create/delete/restore actions, collection UUID, actor, UTC time.
- `browser_preferences`: browser ID + collection ID -> JSON search, selected
  etymon, plaintext, and edit-mode preferences.
- `catalog_metadata`: catalog schema version.

New collection files live under `collections/<UUID>.sqlite3` beside the catalog.
They can start empty or import one sheet, retaining the entire source workbook.
An empty collection has a real header-only Excel template and can immediately
add/export its first etymon. Empty catalogs show an explanatory landing page.
Registration accepts normalized schema-4/5/6/7 collections (upgrading 4/5/6) and rejects duplicate
names/IDs/paths. Unknown collection URLs return 404; missing collection files
return an error and never create a fallback database.

`lexicon_db.py` owns a schema-7 collection:

- `dataset`: UUID, schema version, source labels/path, sheet name, full workbook
  bytes, `initial_column_id` (French by default), and `content_revision`.
- `column_definitions`: stable integer ID, exact name, display order, nullable
  physical Excel column, original heading (`source_name`), nullable title priority.
- `row_types`: stable ID, default label, display order, etymon-marker flag,
  addability, default background. Exactly one marker is seeded. Unknown source
  labels get their own non-addable types. Spelling variants of standard types
  share a type, while each actual row retains its exact original label.
- `etymons`: stable number and nullable original marker row, including marker-only
  sections without content. Numbers remain reserved after deletion.
- `row_metadata`: stable ID, etymon/type IDs, exact label/number, sheet/source/style
  positions, saved fill, Trash reference, and edit generation.
- `cells`: stable ID, row/column IDs, HTML, plaintext, normalized search text,
  fill, revision, and whole-cell line height.
- `cell_records`: joined read view exposing the familiar DataFrame field names.
- `trash`: deletion kind, etymon, exact label/number, title, UTC deletion/recovery times.
- `edit_history`: action, UTC timestamp, server-resolved editor name and hashed
  session ID, etymon/row/column/cell IDs, exact label/number/column name, Trash ID,
  and before/after JSON content snapshots. Saves, additions, deletions, and local
  recovery insert their history in the same write transaction. Failed writes
  produce no saved change; failed history completion rolls back the content write.
  Cell editors reuse one row from active through completion, with lifecycle
  status, start/last-contact/expiry/finish timestamps, and a hashed lease token.

Foreign keys are enabled. Runtime behavior reads the definitions, including
ordering, entry-title priority, initial-text column, row defaults, and protection
of marker rows. Renaming a column definition updates its Excel heading without
changing cell IDs. Changing a row type's default label affects future rows;
original row labels remain exact. Initial physical Excel layout is preserved;
changing display order changes the site order only. Missing standard columns
remain visible as empty definitions until content needs an Excel column.

`ROW_BACKGROUND_COLORS` in config.py seeds new collections only. Existing
collections use their persisted row type defaults; existing rows keep saved
fills. Defaults sampled from the original workbook: marker #D9E2F3, basic
#F7CAAC, extensions #FEF2CB, specialized #B7E1CD.

SQL searches use literal `instr` and Python Unicode uppercase normalization;
there is no SQL wildcard interpretation. Only the selected etymon becomes a
detached DataFrame for `get_etimon`. `to_dataframe()` is a snapshot, not writable
live storage. Its attrs carry definitions, type mappings, row/column positions,
label fills, empty-cell backgrounds, and saved line spacing. Raw DataFrame helper
calls still have default constant ordering for compatibility.

**Requests, browser state, and editing**

Catalog requests use `/collections/<UUID>/` plus `/mode`, `/cell`, `/rows`,
`/etymons`, `/trash`, `/export` beneath that prefix. Unscoped mutation/export
routes return 404 in catalog mode. Root redirects to the first collection.
`g.lexicon_store` selects storage from the explicit URL on every request.
Cell tokens carry collection UUID, row ID, column ID, revision, generation,
and the identity of the login that opened the draft;
delete tokens also carry collection identity. Cross-collection tokens are
rejected even when integer IDs happen to coincide. CSRF is browser-session-bound.

The catalog holds browser preferences separately per collection. The signed
cookie holds opaque browser/login identifiers and a CSRF token, not an ever-growing map of
collection preferences. A stable `FLASK_SECRET_KEY` preserves these identities
across restart. Different tabs can work in different collections; tabs in the
same browser profile showing the same collection still share saved preferences.
Layout preferences live in localStorage and use collection UUID keys.

The collection selector performs full navigation so bookmarks, refresh, and
browser Back retain the correct collection URL. Within a collection, htmx keeps
its existing fragment updates. The frontend receives scoped URLs, filter choices,
and initial column from the server. An open editor or pending write blocks
switching. Header links, forms, filters, labels, menus, and export targets stay
consistent with the current payload.

Quill saves validated Delta operations through server-generated HTML, never
arbitrary supplied HTML. No-op Close preserves original HTML. Rich formatting,
whitespace, font sizes, whole-cell line spacing, and imported fills persist.
The editor starts with the cell's computed line height, immediately focuses the
contents, and suppresses spellcheck/autocomplete/autocorrection/capitalization/
writing suggestions. Empty cells retain their imported/inherited fill after
saving. Close/Cancel preserve both scroll offsets; added rows scroll into view.
Search controls remain visible in both Search and Edit modes.

Adding rows uses the DB type's addability/default fill and next reserved number
within the etymon/type. Initial text is required and defaults to `[To be added]`.
Adding an etymon uses the DB marker type and next reserved global number.
Deletion asks “Are you really, really sure?” and requires DELETE. Content,
formatting, revisions, IDs, and positions remain stored for local recovery.
Local commands: `trash.py DATABASE list` and `trash.py DATABASE restore ID`.
Restore the containing etymon before a separately trashed row. Browsers notice
local recovery through their next background change check.

Optimistic conflicts prevent stale saves/deletes. Every content mutation now
requires a global editor grant as well as Edit mode and CSRF. There are no
personal accounts or per-collection policies yet. Use one application process: editor-token signing
includes a process-specific random salt. Restart invalidates open editor tokens
independently of the stable cookie secret.

**Access storage and UI**

`access_control.py` owns a separate schema-2 access database with:

- `credentials`: password hash, revision, role (`editor`/`admin`), scope type
  (`global`/`collection`), scope ID, and UTC update time. Only the global editor
  and global administrator credentials are accepted by separate policies;
  collection scopes fail closed.
- `editor_sessions`: SHA-256 of a random bearer token, credential ID/revision,
  self-declared name, UTC creation time. The raw token stays in Flask's signed
  HttpOnly/SameSite cookie, never in history, HTML payloads, or localStorage.
- `admin_events`: password-change actor/time/role/scope/revision, without secrets.
- `access_metadata`: storage version; schema 1 upgrades additively to 2.

Credential setup/reset deletes existing grants for that role only. Every request resolves its grant
against the current DB/revision; explicit Sign out revokes the grant on the server.
Cookie lifetime is a browser session (`session.permanent=False`), with no Expires/
Max-Age. Browser session restoration can restore cookies; Sign out explicitly
ends access even if an old cookie is restored. Stable FLASK_SECRET_KEY + access
DB retain a live browser login over server restart, while editor tokens expire.
Abandoned auth records are not editing leases and do not block anyone.

`POST /auth/login` and `/auth/logout` require the browser CSRF token. Login uses
validated names (1–120 chars, no control characters) and bounded passwords;
failed attempts are limited to ten per client IP/five minutes/process. Do not
trust forwarded addresses beyond the existing explicit Waitress proxy settings.
`AccessControl.can_edit` and `can_admin` are the role policy hooks;
collection-specific permissions remain future work. Test apps use in-memory access storage unless explicitly configured;
there is no authentication bypass in testing mode. Regression clients sign in
through the real endpoint using `tests/auth_helpers.py`.

The frontend reads an `auth` payload alongside scoped collection URLs. Edit mode
opens the login dialog when needed; it is enabled only after successful login.
Change editor replaces the grant only on successful submission; Cancel retains
the existing identity. Sign out/Change editor require closing any open draft.
Other tabs can retain stale controls but cannot save under a revoked/replacement
grant. Rejected drafts stay open for copying. The header uses textContent for
names. Draft/delete tokens bind the grant's hash so changing identity cannot
misattribute a draft opened earlier. Add row/etymon requests also require the
opening grant hash in X-Editor-Session; stale creation dialogs cannot be credited
to the new editor.

History is private local administration: `history.py DATABASE [--etymon N]
[--limit N] [--json]` or `store.edit_history()`. Local Python/CLI writes without
an HTTP actor are named Local administrator. Imports/earlier edits are not
backfilled with invented authors. There is no public history/revert endpoint;
Excel remains content-only. Password hashes and login records are never exported.

**Excel contracts**

Source imports still require row 1 headings, column A labels, and section labels
beginning `ETIMON/`; blanks inherit the preceding label. Alternate workbook
layout/marker mapping is future work, even though runtime marker roles are now
stored in the DB. Preserve exact imported text, label names, spacing, formatting,
and source files. `to_replace.py` is never applied automatically.

`excel_export.py` snapshots SQLite atomically, then patches the original archive.
No-op export returns original workbook bytes exactly. Normal exports retain the
whole workbook, including unrelated ZIP parts, extra sheets, and macros. Inserted
and deleted rows adjust formulas/ranges/layout references; original label-only
marker positions determine section boundaries. Newly created cells receive full
border outlines even when a donor row has missing borders. Removed references
become #REF!, ranges shrink, and rows are physically omitted from export.

Edited text is inline Excel rich text: explicit fonts/sizes/colors/bold/italic/
underline/strike/script, whitespace preserved on all runs, including newline-only
runs. Unformatted edited text uses the editor default, 9 pt Segoe UI and #253b35,
rather than inheriting the original Excel font. Leading '=' entered in Quill
remains text; original formulas remain formulas. CSS line spacing and per-run
background highlights have no exact Excel equivalent; row height makes room and
SQLite retains the app settings. Prior Excel repair warnings were fixed and the
user confirmed exports work. Avoid whole-workbook reserialization in normal
export and avoid deepcopy of XML trees with parent links (past RecursionError).

Catalog exports go to `exports/<UUID>/` beside the catalog or beneath
`--export-dir`. Single-file mode uses `exports/` beside its DB. Filenames use
Europe/Bucharest timestamps with microseconds and UTC offset; collisions never
overwrite existing exports. `main.py --database DATABASE --export` exports
without serving. `overwrite_sheet(store,path,sheet_name=...)` is explicit Python
functionality, never used by the website; unsupported advanced workbook features
may be affected by that helper's openpyxl conversion.

**Verification and environment**

User manual acceptance: **T01–T16 and T81–T82 checked; 90 of 108 tasks pending**,
including all administrator, localization, collection-name, and new search-mode tasks. The checks below are agent-run and do
not change user acceptance status.

Latest full Python verification: 315 tests passed in the disposable snapshot
`/tmp/xldb-import-trash-full-_c_kepyx`, using the project's Python at
`/home/hartular/Lingv/XLDB/.venv/bin/python`. After the final escaped-Unicode
literal refinement, the focused search/highlighting/localization subset passed
34 tests. The legacy `db/example.xlsx` fixture was recovered read-only from
`e3112e5:db/example.xlsx` in Git history into the snapshot. It is absent from
current HEAD/live workspace; do not restore it over the user's workbook or touch
real databases. Earlier temporary checkouts have been removed. Copy current
source/tests into a disposable snapshot before further checks. Self-contained
collection/admin/search suites run directly in the workspace.
The regex change passed four focused Chromium search groups, all eight existing
live-update browser groups, four translation helper tests, six scrollbar tests,
JavaScript syntax checks, and pip dependency validation. See its milestone for
behavior, limits, deployment, and acceptance details.
Four translation helper tests, six scrollbar tests, JavaScript syntax checks,
and three focused collection-name browser groups passed for the naming change.
The previous localization change passed three focused browser groups. The previous export change passed its
two focused export browser groups. The preceding
collection-management milestone passed sixteen editor, five collection, six
authentication, six lease, eight live-update, and eleven JavaScript-disabled
admin browser groups. These broader suites were not all rerun for multi-export;
see the multi-export milestone above for current browser results/limitations.
Browser checks include
simultaneous edits from two tabs in different collections, scoped search/forms/
export/Trash, renamed headings and row types, initial-column metadata, empty
collection creation, editor navigation guards, and browser Back. Optional suites
are `tests/test_cell_editor_browser.js`, `tests/test_collections_browser.js`,
`tests/test_authentication_browser.js`, `tests/test_edit_sessions_browser.js`,
`tests/test_live_updates_browser.js` (eight automatic-refresh groups), and
`tests/test_admin_browser.js` (eleven administration groups including collection management).
`tests/test_exports_browser.js` adds focused HTML/dialog multi-export checks.
`tests/test_localization_browser.js` covers Romanian/English with and without JS.
`tests/test_collection_names_browser.js` covers imports, rename restrictions, and headings.
`tests/test_regex_search_browser.js` covers search modes, normalization, live state, and plain HTML.
`tests/test_search_scroll_browser.js` covers first-match positioning, hidden/tall
cells, filtered navigation, live scroll preservation, and the HTML fallback.
Playwright is outside the project at `/tmp/xldb-browser/node_modules`; its
browser installation is `/tmp/xldb-browser/browsers`. Use NODE_PATH and
PLAYWRIGHT_BROWSERS_PATH accordingly. Browser servers/databases are temporary.

The user reports remote editing works and previously diagnosed HTTP download
warnings in Chrome. The remote machine uses Ubuntu 24.04 ARM64 and Nginx;
capibara.hopto.org already has a Let's Encrypt certificate on 443. Port 8080 was
plain Waitress HTTP, so https://...:8080 cannot work without a TLS listener.
Do not replace an existing site's configuration without checking it. This
milestone's catalog/schema/authentication/admin changes were tested locally by
the agent; installation and verification of the latest build on that machine
have not been confirmed by the user. Existing schema-4/5/6 collections upgrade
without reimport; schemas 1–3 still require a fresh collection import. Deploy the
access DB/password setup as documented, with its directory writable by the service.

**Next work, when requested**

The plain-table implementation is recorded near the top of this handoff.
Next work is user acceptance, investigating any reported failures, and deployment
only when requested. The existing MANUAL_TESTING.md acceptance pass remains pending,
including T60–T80 for administration, T83–T84 for export, T85–T90 for language,
T91–T93 for collection names, T94–T98 for search, and T99–T106 for plain tables. Preserve existing
checkboxes and help with reported failures when asked; do not infer completion.

Authentication, attribution, live cell coordination, automatic content refresh,
and HTML administration (global passwords, Trash/recovery, history, active editors)
are implemented, including collection creation/import and recoverable Collections
Trash. Collection-specific passwords, permanent collection/etymon purge,
personal accounts, and history revert remain outside the approved scope.
The explicitly approved permanent plain-column deletion and its history cleanup
are the narrow exception. Do not add the other features without a new request.
The team prefers shared passwords and self-declared names over personal accounts.
