"""Formatting cleanup uses generated workbooks/databases only, never real data."""

from contextlib import closing, redirect_stdout, redirect_stderr
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from io import BytesIO, StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import RLock
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from collection_catalog import CollectionCatalog
from config import ROW_BACKGROUND_COLORS
from extract_sheet import excel_to_dataframe
from lexicon_db import LexiconDB, EditConflict
from main import create_app
from normalize_formatting import normalize_html, normalize_database, main, html_report, review_url, website_base, write_report


class Text(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.value = ''
        self.feed(source)

    def handle_data(self, text):
        self.value += text


class FormattingTests(unittest.TestCase):
    def normalize(self, source, **kwargs):
        return normalize_html(source, background='#D9E2F3', **kwargs)

    def test_whitespace_across_runs_keeps_emphasis_scripts_and_unicode(self):
        source = ('<div style="font-family: Arial; font-size: 8pt; line-height: 3; letter-spacing: 4px">'
                  '  Știință &amp; œ<b>      </b><i>              traducere  </i>\n   '
                  '<u>l·l</u><sup>2</sup><sub>j</sub><s>old</s>  </div>')
        result = self.normalize(source)
        self.assertEqual(result['plaintext_content'], 'Știință & œ\ntraducere\nl·l2jold')
        self.assertEqual(Text(result['content']).value, result['plaintext_content'])
        for value in ('Times New Roman', '12pt', 'font-style: italic', 'underline', 'line-through',
                      'vertical-align: super', 'vertical-align: sub'):
            self.assertIn(value, result['content'])
        for value in ('Arial', '8pt', 'letter-spacing', 'line-height:'):
            self.assertNotIn(value, result['content'])
        self.assertEqual(result['whitespace']['space_runs_replaced'], 1)
        self.assertEqual(self.normalize(result['content'])['content'], result['content'])

    def test_plaintext_keeps_blank_lines_tabs_nbsp_and_short_spaces(self):
        source = '  A\u00a0B\tC  D\n\n  E         F  '
        result = self.normalize(source)
        self.assertEqual(result['plaintext_content'], 'A\u00a0B\tC  D\n\nE         F')
        flag = next(f for f in result['flags'] if f['kind'] == 'ambiguous_spaces')
        self.assertEqual(flag['runs'][0]['length'], 9)
        self.assertEqual(self.normalize('      ')['content'], '')
        self.assertEqual(self.normalize('')['content'], '')
        self.assertEqual(self.normalize('\n  \n')['plaintext_content'], '\n\n')

    def test_foreground_preserved_inline_background_kept_cell_fill_replaced(self):
        result = self.normalize('<div style="background: yellow; color: #d9e2f3">invisible '
                                '<span style="color: rgb(0, 0, 255); background-color: #ff0">blue</span></div>', is_etymon=True)
        self.assertIn('color: #D9E2F3', result['content'])
        self.assertIn('background-color: #D9E2F3', result['content'])
        self.assertIn('color: #0000FF; background-color: #FFFF00', result['content'])
        self.assertEqual(sum(f['kind'] == 'invisible_color' for f in result['flags']), 1)
        self.assertIn('color: #FF0000', self.normalize('bare', is_etymon=True)['content'])
        self.assertNotIn('color: #0000FF', self.normalize('NEPRELUAT', is_etymon=True)['content'])

    def test_explicit_resets_and_double_underline_survive(self):
        source = '<b><i>A<span style="font-weight: normal; font-style: normal">B</span>C</i></b><u style="text-decoration-style: double">D</u>'
        result = self.normalize(source)
        self.assertIn('>A</span>B<span', result['content'])
        self.assertIn('text-decoration-style: double', result['content'])
        self.assertEqual(result['plaintext_content'], 'ABCD')

    def test_paragraphs_line_breaks_and_uniform_alignment(self):
        self.assertEqual(self.normalize('<div><p>A</p><p>B</p></div>')['plaintext_content'], 'A\nB')
        self.assertEqual(self.normalize('<p>A</p><p></p><p>B</p>')['plaintext_content'], 'A\n\nB')
        self.assertEqual(self.normalize('A<br/>B')['plaintext_content'], 'A\nB')
        result = self.normalize('<div style="text-align: justify"><b>A</b> B</div>')
        self.assertIn('text-align: justify', result['content'])
        self.assertEqual(self.normalize(result['content'])['content'], result['content'])
        with self.assertRaises(ValueError):
            self.normalize('<p style="text-align: right">A</p><p>B</p>')

    def test_formulas_only_flagged_and_long_text_not_truncated(self):
        result = self.normalize('<b>  =</b><i>B3</i>')
        self.assertEqual(result['plaintext_content'], '=B3')
        self.assertIn('excel_expression', [f['kind'] for f in result['flags']])
        result = self.normalize('x' * 32768)
        self.assertEqual(len(result['plaintext_content']), 32768)
        self.assertIn('excel_limit', [f['kind'] for f in result['flags']])

    def test_unknown_markup_or_meaningful_css_is_rejected(self):
        for source in ('<script>alert(1)</script>', '<a href="https://example.test">link</a>',
                       '<span style="display:none">hidden</span>', '<b>unclosed',
                       '<span style="text-decoration: overline">linguistic mark</span>',
                       '<span style="color:var(--red)">red</span>'):
            with self.subTest(source=source), self.assertRaises(ValueError):
                self.normalize(source)


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.source = self.root / 'source.xlsx'
        book = Workbook()
        sheet = book.active
        sheet.title = 'Terms'
        sheet.append(['Label', 'LIMBA FRANCEZĂ', 'LIMBA ROMÂNĂ'])
        sheet.append(['ETIMON/', '  Zèbre' + ' ' * 448 + 'traducere  ', None])
        sheet.append(['SENSURI DE BAZĂ', '  sense\n  line  ', '=B2'])
        for row in sheet:
            for cell in row:
                cell.font = Font(name='Arial', size=10, color='FFD9E2F3')
                cell.fill = PatternFill('solid', fgColor='FFFF00')
        sheet.row_dimensions[2].height = 31
        sheet.column_dimensions['B'].width = 38
        book.create_sheet('Unrelated')['A1'] = '=Terms!B2'
        book.save(self.source)
        book.close()
        with ZipFile(self.source, 'a') as z:
            z.writestr('customXml/keep.xml', '<keep/>')
        self.original = self.source.read_bytes()
        self.path = self.root / 'terms.sqlite3'
        self.store = LexiconDB(self.path, self.source)
        self.addCleanup(self.store.close)

    def test_preview_apply_backup_history_search_idempotence_and_template_parts(self):
        before_bytes = self.path.read_bytes()
        before = self.store.export_snapshot()
        preview = normalize_database(self.path)
        self.assertEqual(self.path.read_bytes(), before_bytes)
        self.assertEqual(preview['backup'], None)
        self.assertGreater(preview['changed_cells'], 0)
        report = normalize_database(self.path, apply=True, editor_name='Cleanup operator')
        cells = self.store.export_snapshot()['cells']
        self.assertEqual([c['id'] for c in cells], [c['id'] for c in before['cells']])
        self.assertEqual(cells[0]['plaintext_content'], 'Zèbre\ntraducere')
        self.assertEqual(cells[0]['nodiacritics_plaintext'], 'Zebre\ntraducere')
        self.assertTrue(all(c['line_height'] is None for c in cells))
        self.assertTrue(all(c['revision'] == old['revision'] + 1 for c, old in zip(cells, before['cells'])))
        self.assertEqual(self.store.cell((1, 'ETIMON/', 1, 'LIMBA FRANCEZĂ'))['plaintext_content'], 'Zèbre\ntraducere')
        history = self.store.edit_history()
        self.assertTrue(all(h['editor_name'] == 'Cleanup operator' for h in history))
        cell_events = [h for h in history if h['action'] == 'save_cell']
        self.assertEqual(len(cell_events), report['changed_cells'])
        self.assertEqual(json.loads(cell_events[-1]['before_json']), before['cells'][0])
        backup_path = Path(report['backup'])
        self.assertEqual(backup_path.stat().st_mode & 0o777, 0o600)
        with closing(sqlite3.connect(backup_path)) as backup:
            self.assertEqual(backup.execute('SELECT content FROM cells ORDER BY id LIMIT 1').fetchone()[0], before['cells'][0]['content'])
        template = self.store.export_snapshot()['dataset']['workbook']
        with ZipFile(BytesIO(template)) as result, ZipFile(BytesIO(self.original)) as original:
            for part in original.namelist():
                if part not in ('xl/worksheets/sheet1.xml', 'xl/styles.xml'):
                    self.assertEqual(result.read(part), original.read(part), part)
        book = load_workbook(BytesIO(template))
        self.addCleanup(book.close)
        self.assertEqual(book['Terms']['C2'].fill.fgColor.rgb, 'FFD9E2F3')
        self.assertEqual(book['Terms']['B3'].fill.fgColor.rgb, 'FFF7CAAC')
        self.assertEqual(book['Terms']['B2'].font.color.rgb, 'FFD9E2F3')
        self.assertEqual(book['Unrelated']['A1'].value, '=Terms!B2')
        self.assertEqual(self.source.read_bytes(), self.original)
        current = self.path.read_bytes()
        repeated = normalize_database(self.path, apply=True)
        self.assertEqual((repeated['changed_cells'], repeated['changed_rows'], repeated['changed_headers'], repeated['template_changed'], repeated['backup']), (0, 0, 0, False, None))
        self.assertEqual(self.path.read_bytes(), current)
        self.assertEqual(repeated['flags'], report['flags'])

    def test_apply_refuses_live_editor_but_preview_is_available(self):
        now = datetime.now(timezone.utc)
        self.store.connection.execute('''INSERT INTO edit_history
            (action,editor_name,occurred_at,etimon_number,status,expires_at) VALUES ('save_cell','Editor',?,1,'active',?)''',
            (now.isoformat(), (now + timedelta(minutes=5)).isoformat()))
        self.assertGreater(normalize_database(self.path)['changed_cells'], 0)
        original = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'editor is active'):
            normalize_database(self.path, apply=True)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse(list(self.root.glob('*formatting-backup*')))

    def test_backup_failure_and_history_failure_roll_back(self):
        original = self.path.read_bytes()
        with patch('normalize_formatting.backup_database', side_effect=OSError('backup failed')):
            with self.assertRaises(OSError):
                normalize_database(self.path, apply=True)
        self.assertEqual(self.path.read_bytes(), original)
        with patch('normalize_formatting._history', side_effect=RuntimeError('history failed')):
            with self.assertRaises(RuntimeError):
                normalize_database(self.path, apply=True)
        self.assertEqual(self.path.read_bytes(), original)

    def test_wal_backup_includes_committed_changes(self):
        self.store.connection.execute('PRAGMA journal_mode=WAL')
        self.store.connection.execute('PRAGMA wal_autocheckpoint=0')
        self.store.connection.execute("UPDATE cells SET content='<b>WAL edit</b>',plaintext_content='WAL edit' WHERE id=1")
        report = normalize_database(self.path, apply=True)
        with closing(sqlite3.connect(report['backup'])) as backup:
            self.assertEqual(backup.execute('SELECT content FROM cells WHERE id=1').fetchone()[0], '<b>WAL edit</b>')

    def test_trash_normalizes_retained_rows_without_rewriting_old_history(self):
        self.store.delete_row(1, 'SENSURI DE BAZĂ', 1)
        old_history = self.store.edit_history()
        report = normalize_database(self.path, apply=True)
        self.assertGreater(report['changed_cells'], 0)
        for old in old_history:
            self.assertEqual(next(h for h in self.store.edit_history() if h['id'] == old['id']), old)
        trashed = next(r for r in self.store.export_snapshot()['rows'] if r['trash_id'])
        self.assertEqual(trashed['background_color'], '#F7CAAC')
        detail = next(d for d in report['details'] if d['row_id'] == trashed['id'])
        self.assertIn('/trash/', review_url(report, detail, 'https://example.test/'))
        self.store.restore_trash(trashed['trash_id'])
        restored = self.store.cell((1, 'SENSURI DE BAZĂ', 1, 'LIMBA FRANCEZĂ'))
        self.assertEqual(restored['plaintext_content'], 'sense\nline')
        self.assertEqual(restored['background_color'], '#F7CAAC')

    def test_stale_draft_rejected_without_changing_titles_ids_or_manual_layout(self):
        key = (1, 'ETIMON/', 1, 'LIMBA FRANCEZĂ')
        before = self.store.cell(key)
        metadata = self.store.export_snapshot()
        normalize_database(self.path, apply=True)
        with self.assertRaises(EditConflict):
            self.store.save_cell(key, before['revision'], [{'insert': 'stale\n'}], generation=before['generation'])
        after = self.store.export_snapshot()
        self.assertEqual(after['columns'], metadata['columns'])
        self.assertEqual(after['etymons'], metadata['etymons'])
        self.assertEqual(list(after['etymon_order']), list(metadata['etymon_order']))
        book = load_workbook(BytesIO(after['dataset']['workbook']))
        self.addCleanup(book.close)
        self.assertEqual(book['Terms'].row_dimensions[2].height, 31)
        self.assertEqual(book['Terms'].column_dimensions['B'].width, 38)

    def test_unsupported_cell_retained_and_flags_make_readable_browser_report(self):
        bad = '<a href="https://example.test">keep link</a>'
        self.store.connection.execute('UPDATE cells SET content=? WHERE id=1', (bad,))
        report = normalize_database(self.path, apply=True)
        self.assertEqual(self.store.connection.execute('SELECT content FROM cells WHERE id=1').fetchone()[0], bad)
        self.assertEqual(report['skipped_cells'], 1)
        self.assertIn('unsupported_formatting', report['flags'])
        source = html_report([report], 'https://example.test/prefix/')
        self.assertNotIn('<a href="https://example.test">keep link</a>', source)
        self.assertIn('Open in website', source)
        self.assertIn('Foreground preserved', source)
        self.assertIn('plaintext=0', source)
        destination = self.root / 'report.html'
        write_report(destination, [report])
        self.assertEqual(destination.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            write_report(destination, [report])

    def test_rejects_missing_noncollection_old_schema_and_invalid_name(self):
        missing = self.root / 'missing.sqlite3'
        with self.assertRaises(sqlite3.OperationalError):
            normalize_database(missing, apply=True)
        self.assertFalse(missing.exists())
        for apply in (False, True):
            with self.assertRaises(sqlite3.Error):
                normalize_database(self.root / 'not-a-collection.sqlite3', apply=apply)
        with self.assertRaises(ValueError):
            normalize_database(self.path, editor_name=' ')
        self.store.connection.execute('UPDATE dataset SET schema_version=3')
        original = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'No migrations'):
            normalize_database(self.path, apply=True)
        self.assertEqual(self.path.read_bytes(), original)

    def test_real_schema_seven_is_cleaned_without_migration(self):
        legacy_path = self.root / 'legacy.sqlite3'
        old = LexiconDB.__new__(LexiconDB)
        old._lock = RLock()
        old.connection = sqlite3.connect(legacy_path, isolation_level=None)
        old.connection.row_factory = sqlite3.Row
        old._initialize(excel_to_dataframe(self.source), self.original, 'source.xlsx', '', ROW_BACKGROUND_COLORS, None)
        old.connection.execute('ALTER TABLE dataset ADD COLUMN content_revision INTEGER NOT NULL DEFAULT 0')
        old.connection.execute('UPDATE dataset SET schema_version=7')
        old.connection.close()
        report = normalize_database(legacy_path, apply=True)
        self.assertGreater(report['changed_cells'], 0)
        with closing(sqlite3.connect(legacy_path)) as db:
            self.assertEqual(db.execute('SELECT schema_version FROM dataset').fetchone()[0], 7)
            self.assertNotIn('collection_type', {r[1] for r in db.execute('PRAGMA table_info(dataset)')})
            self.assertTrue(db.execute('SELECT count(*) FROM edit_history').fetchone()[0])


class PlainAndCLITests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.catalog = CollectionCatalog(self.root / 'catalog.sqlite3')
        self.addCleanup(self.catalog.close)
        self.entry = self.catalog.create('Plain', collection_type='plain')
        self.store = self.catalog.store(self.entry['id'])
        self.store.append_plain_row('  αβ' + ' ' * 30 + 'șț  ')

    def test_plain_headers_white_background_and_search_browser_link(self):
        name = self.store.column_definitions()[0]['name']
        self.store.connection.execute('UPDATE column_definitions SET header_html=?',
                                      (f'<b style="font-family: Arial; font-size: 10pt">{name}</b>',))
        report = normalize_database(self.entry['database_path'], apply=True)
        self.assertEqual(report['changed_headers'], 1)
        self.assertEqual(self.store.column_definitions()[0]['name'], name)
        row, = self.store.connection.execute('SELECT * FROM row_metadata').fetchall()
        self.assertEqual(row['background_color'], '#FFFFFF')
        cell = self.store.connection.execute('SELECT * FROM cells').fetchone()
        self.assertEqual(cell['plaintext_content'], 'αβ\nșț')
        self.assertEqual(cell['background_color'], '#FFFFFF')
        self.assertIn('font-size: 12pt', cell['content'])
        self.assertEqual(normalize_database(self.entry['database_path'], apply=True)['backup'], None)
        url = review_url(report, report['details'][0], 'https://example.test/')
        self.assertIn('search=1', url)
        app = create_app(catalog_path=self.root / 'catalog.sqlite3', test_config={'TESTING': True})
        self.addCleanup(app.extensions['collection_catalog'].close)
        response = app.test_client().get(url.removeprefix('https://example.test'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('αβ', response.text)

    def test_cli_catalog_scope_report_and_prevalidation(self):
        removed = self.catalog.create('Removed', collection_type='plain')
        self.catalog.connection.execute('UPDATE collections SET deleted_at=? WHERE id=?', ('2026-01-01', removed['id']))
        report_path = self.root / 'preview.html'
        args = ['--catalog', str(self.root / 'catalog.sqlite3'), '--all', '--report', str(report_path), '--base-url', 'https://example.test/']
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main(args), 0)
        self.assertIn('Plain', output.getvalue())
        self.assertNotIn('DRY RUN: Removed', output.getvalue())
        self.assertTrue(report_path.exists())
        original = Path(self.entry['database_path']).read_bytes()
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            main([*args, '--apply'])
        self.assertEqual(Path(self.entry['database_path']).read_bytes(), original)
        invalid = self.root / 'invalid.sqlite3'
        with closing(sqlite3.connect(invalid)) as db:
            db.execute('CREATE TABLE other (id INTEGER)')
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            main([self.entry['database_path'], str(invalid), '--apply'])
        self.assertEqual(Path(self.entry['database_path']).read_bytes(), original)

    def test_report_and_website_inputs_are_safe(self):
        for url in ('javascript:alert(1)', 'https://user:secret@example.test/', 'https://example.test/?x=1', 'https://example.test/#x'):
            with self.assertRaises(ValueError):
                website_base(url)
        self.assertEqual(website_base('https://example.test/prefix'), 'https://example.test/prefix/')
        report = normalize_database(self.entry['database_path'])
        report['collection_name'] = '<script>alert(1)</script>'
        html = html_report([report])
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)


if __name__ == '__main__':
    unittest.main()
