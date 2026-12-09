"""Read-only marker audit against generated workbooks/databases only."""

from contextlib import redirect_stdout, redirect_stderr
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlsplit

from openpyxl import Workbook

from check_etymon_rows import audit_database, main, read_database, website_base
from collection_catalog import CollectionCatalog
from lexicon_db import LexiconDB
from main import create_app
from tests.test_flask_app import Page


class EtymonRowAuditTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(); self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / 'inherited.xlsx'
        book = Workbook(); sheet = book.active; sheet.title = 'Fashion'
        sheet.append(['Label', 'LIMBA FRANCEZĂ', 'LIMBA ROMÂNĂ'])
        sheet.append(['ETIMON/', 'BLOUSE, substantif', 'bluză'])
        sheet.append([None, 'Definition one', 'Definiția unu'])
        sheet.append([None, 'Definition two'])
        sheet.append(['SENSURI DE BAZĂ', 'Properly labeled definition'])
        sheet.append(['ETIMON/', 'VALID', 'valid'])
        sheet.append(['SENSURI DE BAZĂ', 'Another definition'])
        sheet.append(['ETIMON/'])  # Valid marker-only import, no stored data row.
        book.save(self.source); book.close()
        self.path = self.root / 'collection #1.sqlite3'
        self.store = LexiconDB(self.path, self.source)
        self.addCleanup(self.store.close)

    def test_inherited_marker_rows_count_rows_not_language_cells(self):
        report = audit_database(self.path)
        self.assertEqual(report['etymons'], 3)
        self.assertEqual(report['implicit_empty_markers'], 1)
        self.assertEqual(len(report['findings']), 1)
        finding = report['findings'][0]
        self.assertEqual((finding['etymon'], finding['title'], finding['marker_rows']), (1, 'BLOUSE', 3))
        self.assertEqual([r['source_row'] for r in finding['rows']], [2, 3, 4])
        self.assertEqual([len(r['cells']) for r in finding['rows']], [2, 2, 1])
        self.assertEqual(finding['rows'][1]['cells'][1]['preview'], 'Definiția unu')

    def test_read_only_no_file_creation_or_schema_history_data_changes(self):
        before = sha256(self.path.read_bytes()).hexdigest()
        schema = self.store.connection.execute('SELECT sql FROM sqlite_master ORDER BY name').fetchall()
        history = self.store.edit_history()
        audit_database(self.path)
        self.assertEqual(sha256(self.path.read_bytes()).hexdigest(), before)
        self.assertEqual(self.store.connection.execute('SELECT sql FROM sqlite_master ORDER BY name').fetchall(), schema)
        self.assertEqual(self.store.edit_history(), history)
        with read_database(self.path) as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute('UPDATE cells SET revision=revision+1')
        missing = self.root / 'missing.sqlite3'
        with self.assertRaisesRegex(ValueError, 'does not exist'):
            audit_database(missing)
        self.assertFalse(missing.exists())

    def test_schema_seven_and_renamed_marker_type_do_not_trigger_migration(self):
        self.store.connection.execute("UPDATE row_types SET name='ENTRY' WHERE is_etymon=1")
        self.store.connection.execute('ALTER TABLE dataset DROP COLUMN collection_type')
        self.store.connection.execute('UPDATE dataset SET schema_version=7')
        before = self.path.read_bytes()
        self.assertEqual(audit_database(self.path)['findings'][0]['marker_rows'], 3)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.store.connection.execute('SELECT schema_version FROM dataset').fetchone()[0], 7)

    def test_whole_etymon_and_row_trash_are_excluded(self):
        row = self.store.connection.execute('SELECT id FROM row_metadata WHERE etimon_number=1 AND label_number=3').fetchone()[0]
        trash = self.store.connection.execute("INSERT INTO trash(kind,etimon_number,label,label_number,title,deleted_at) VALUES ('row',1,'ETIMON/',3,'old row','2026-12-09')").lastrowid
        self.store.connection.execute('UPDATE row_metadata SET trash_id=? WHERE id=?', (trash, row))
        self.assertEqual(audit_database(self.path)['findings'][0]['marker_rows'], 2)
        self.store.delete_etymon(1)
        report = audit_database(self.path)
        self.assertEqual(report['etymons'], 2)
        self.assertEqual(report['findings'], [])

    def test_committed_wal_changes_are_seen_without_modifying_database(self):
        self.store.close()
        writer = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(writer.close)
        writer.execute('PRAGMA journal_mode=WAL').fetchall()
        writer.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchall()
        writer.execute('''INSERT INTO row_metadata
            (etimon_number,row_type_id,label,label_number,sheet_row)
            SELECT 1,id,'ETIMON/',99,99 FROM row_types WHERE is_etymon=1''')
        self.assertTrue(Path(str(self.path) + '-wal').exists())
        before = self.path.read_bytes()
        self.assertEqual(audit_database(self.path)['findings'][0]['marker_rows'], 4)
        self.assertEqual(self.path.read_bytes(), before)

    def test_missing_marker_without_an_imported_empty_heading_is_reported(self):
        self.store.connection.execute('UPDATE etymons SET source_row=NULL WHERE id=2')
        self.store.connection.execute('''UPDATE row_metadata SET row_type_id=
            (SELECT id FROM row_types WHERE is_etymon=0 LIMIT 1)
            WHERE etimon_number=2 AND row_type_id=(SELECT id FROM row_types WHERE is_etymon=1)''')
        findings = audit_database(self.path)['findings']
        missing = next(f for f in findings if f['etymon'] == 2)
        self.assertEqual(missing['kind'], 'missing_etymon_row')
        self.assertEqual(missing['marker_rows'], 0)

    def catalog(self):
        catalog = CollectionCatalog(self.root / 'catalog.sqlite3')
        self.addCleanup(catalog.close)
        entry = catalog.register('MODA_test', self.path)
        plain = catalog.create('Simple', collection_type='plain')
        removed = catalog.create('Removed')
        catalog.move_to_trash(removed['id'], 0)
        return catalog, entry, plain

    def test_catalog_scope_plain_skip_and_actual_browser_link(self):
        catalog, entry, plain = self.catalog()
        output = StringIO()
        with redirect_stdout(output):
            code = main(['--catalog', str(catalog.path), '--all', '--json', '--base-url', 'https://capibara.hopto.org:8080/'])
        self.assertEqual(code, 0)
        report = json.loads(output.getvalue())
        self.assertEqual({c['collection'] for c in report['collections']}, {'MODA_test', 'Simple'})
        self.assertEqual(report['errors'], [])
        checked = next(c for c in report['collections'] if c['status'] == 'checked')
        url = urlsplit(checked['findings'][0]['url'])
        self.assertEqual(url.path, f"/collections/{entry['id']}/")
        app = create_app(catalog_path=catalog.path, test_config={'TESTING': True, 'DEFAULT_UI_LANGUAGE': 'en'})
        self.addCleanup(app.extensions['collection_catalog'].close)
        self.addCleanup(app.extensions['access_control'].close)
        response = app.test_client().get(url.path + '?' + url.query)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Page(response).selected, 1)
        self.assertIn('BLOUSE', response.text)
        with redirect_stdout(StringIO()) as selected:
            self.assertEqual(main(['--catalog', str(catalog.path), '--collection', entry['id'], '--collection', 'MODA_test', '--json']), 0)
        self.assertEqual(len(json.loads(selected.getvalue())['collections']), 1)

    def test_invalid_selection_and_missing_catalog_targets_do_not_look_clean(self):
        catalog, entry, plain = self.catalog()
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as failure:
            main(['--catalog', str(catalog.path), '--collection', 'typo'])
        self.assertEqual(failure.exception.code, 2)
        catalog.connection.execute('UPDATE collections SET database_path=? WHERE id=?', (str(self.root / 'missing.sqlite3'), plain['id']))
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main(['--catalog', str(catalog.path), '--all', '--json']), 2)
        report = json.loads(output.getvalue())
        self.assertEqual(len(report['collections']), 1)
        self.assertEqual(len(report['collections'][0]['findings']), 1)
        self.assertEqual(report['errors'][0]['collection'], 'Simple')

    def test_cli_standalone_reports_locations_and_preserves_bytes(self):
        script = Path(__file__).resolve().parents[1] / 'check_etymon_rows.py'
        before = self.path.read_bytes()
        command = subprocess.run([sys.executable, '-I', str(script), str(self.path)], capture_output=True, text=True, check=True)
        self.assertIn('BLOUSE', command.stdout)
        self.assertIn('original worksheet row 3', command.stdout)
        self.assertIn('Row ID', command.stdout)
        self.assertIn('No data changed', command.stdout)
        self.assertEqual(self.path.read_bytes(), before)

    def test_unsupported_schema_and_invalid_urls_are_rejected(self):
        self.store.connection.execute('UPDATE dataset SET schema_version=6')
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'no migration'):
            audit_database(self.path)
        self.assertEqual(self.path.read_bytes(), before)
        for value in ('javascript:alert(1)', 'https://user:secret@example.com/', 'https://example.com/?x=1', 'https://example.com/#fragment'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                website_base(value)
        self.assertEqual(website_base('https://example.com/app'), 'https://example.com/app/')


if __name__ == '__main__':
    unittest.main()
