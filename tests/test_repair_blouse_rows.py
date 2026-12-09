"""Targeted repair checks; all databases/workbooks are generated and disposable."""

from contextlib import closing, redirect_stdout, redirect_stderr
from copy import copy
from io import BytesIO, StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from check_etymon_rows import audit_database
from collection_catalog import CollectionCatalog
from excel_export import workbook_bytes
from history_diff import comparison
from lexicon_db import LexiconDB, EditConflict
from normalize_formatting import parse_runs
from repair_blouse_rows import repair_database, recolor_content, main, BLACK, BLUE


def characters(html):
    return [(char, style) for text, style in parse_runs(html, BLACK) for char in text]


class BlouseRepairTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / 'original.xlsx'
        book = Workbook(); sheet = book.active; sheet.title = 'Fashion'
        sheet.append(['Label', 'LIMBA FRANCEZĂ', 'LIMBA ROMÂNĂ', 'Notes'])
        sheet.append(['ETIMON/', 'ALPHA', 'alfa'])
        sheet.append(['SENSURI DE BAZĂ', 'Unrelated definition'])
        sheet.append(['ETIMON/', 'BLOUSE, substantif', 'bluză'])
        for n in range(2, 8):
            sheet.append([None, f'Definition {n}', f'Definiția {n}' if n < 7 else None])
        sheet.append(['SENSURI SPECIALIZATE', 'Specialized meaning'])
        sheet.append(['ETIMON/', 'TRASHED', 'gunoi'])
        sheet.append(['SENSURI DE BAZĂ', 'Old meaning'])
        for row in sheet.iter_rows(min_row=4, max_row=10):
            for cell in row:
                cell.fill = PatternFill('solid', fgColor='D9E2F3')
                cell.font = Font(name='Times New Roman', size=12, color='FF0000')
        book.create_sheet('Untouched')['A1'] = 'Other worksheet'
        book.save(self.source); book.close()
        self.source_bytes = self.source.read_bytes()
        self.path = self.root / 'collection.sqlite3'
        self.store = LexiconDB(self.path, self.source)
        self.addCleanup(self.store.close)
        self.db = self.store.connection
        self.db.execute("UPDATE row_types SET default_background='#F1C2A3' WHERE name='SENSURI DE BAZĂ'")
        self.db.execute("UPDATE row_types SET default_background='#F2E3B4' WHERE name LIKE 'EXTENSII SEMANTICE%'")
        self.store.save_cell((1, 'SENSURI DE BAZĂ', 1, 'LIMBA FRANCEZĂ'), 0, [{'insert': 'Existing edit\n'}])
        self.store.delete_etymon(3)
        self.before_rows = self.rows()
        self.first = next(r for r in self.before_rows if r['etimon_number'] == 2 and r['label_number'] == 1)
        self.targets = [r for r in self.before_rows if r['etimon_number'] == 2 and 2 <= r['label_number'] <= 7]
        # Mixed emphasis, scripts, fonts, whitespace, highlights and blue overrides.
        html = ('<div style="font-family: Times New Roman; font-size: 17pt; color:#f00; background-color:#D9E2F3">'
                '  Șară &amp; œ <b>bold</b><i>italic</i><u>under</u><sup>2</sup><sub>3</sub><br/>'
                '<span style="color:blue; background-color:#ffff00">NEPRELUAT încă</span> '
                '<span style="color:rgb(120, 10, 30)">red</span>  </div>')
        for row in self.targets:
            self.db.execute('UPDATE cells SET content=?,line_height=1.6 WHERE row_id=?', (html, row['id']))
        self.before_cells = self.cells()

    def rows(self):
        return [dict(r) for r in self.db.execute('SELECT * FROM row_metadata ORDER BY id')]

    def cells(self):
        return [dict(c) for c in self.db.execute('SELECT * FROM cells ORDER BY id')]

    def dump(self):
        return list(self.db.iterdump())

    def test_preview_is_read_only_and_exact_plan(self):
        before = self.path.read_bytes()
        result = repair_database(self.path)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse(result['applied']); self.assertIsNone(result['backup'])
        self.assertEqual(result['etymon'], 2)
        self.assertEqual([a['label_number'] for b, a in result['rows']], [1, 2, 1, 2, 3, 4])
        self.assertEqual([a['background_color'] for b, a in result['rows']], ['#F1C2A3'] * 2 + ['#F2E3B4'] * 4)
        self.assertEqual(len(result['cells']), 11)
        self.assertEqual(list(self.root.glob('*backup*')), [])

    def test_apply_preserves_identity_text_formatting_other_rows_history_trash_and_original(self):
        old_history = [dict(h) for h in self.db.execute('SELECT * FROM edit_history ORDER BY id')]
        old_trash = [dict(t) for t in self.db.execute('SELECT * FROM trash')]
        dataset = dict(self.db.execute('SELECT * FROM dataset').fetchone())
        result = repair_database(self.path, apply=True)
        targeted = {r['id'] for r in self.targets}
        for old, new in zip(self.before_rows, self.rows()):
            if old['id'] not in targeted:
                self.assertEqual(old, new)  # Includes N=1 and specialized/trashed/unrelated rows.
            else:
                self.assertEqual(new['generation'], old['generation'] + 1)
                for key in ('id', 'etimon_number', 'sheet_row', 'source_row', 'style_row', 'trash_id'):
                    self.assertEqual(old[key], new[key])
        for old, new in zip(self.before_cells, self.cells()):
            if old['row_id'] not in targeted:
                self.assertEqual(old, new)
            else:
                self.assertEqual(new['revision'], old['revision'] + 1)
                for key in ('id', 'row_id', 'column_id', 'plaintext_content', 'nodiacritics_plaintext', 'line_height'):
                    self.assertEqual(old[key], new[key])
                self.assertIn('font-size: 17pt', new['content'])
                self.assertIn('  Șară &amp; œ ', new['content'])
                original, changed = characters(old['content']), characters(new['content'])
                self.assertEqual(len(original), len(changed))
                for (a, style_a), (b, style_b) in zip(original, changed):
                    self.assertEqual(a, b)
                    self.assertEqual(style_b, {**style_a, 'color': BLUE if style_a['color'] == BLUE else BLACK})
        history = [dict(h) for h in self.db.execute('SELECT * FROM edit_history ORDER BY id')]
        self.assertEqual(history[:-1], old_history)
        event = history[-1]
        self.assertEqual((event['action'], event['editor_name'], event['etimon_number']), ('normalize_formatting', 'BLOUSE row repair', 2))
        before, after = json.loads(event['before_json']), json.loads(event['after_json'])
        self.assertEqual(len(before['rows']), 6); self.assertEqual(len(after['cells']), 11)
        diff = comparison(before, after)
        self.assertTrue(all(not cell['text_changed'] and cell['formatting_changed'] for cell in diff['cells']))
        self.assertEqual([dict(t) for t in self.db.execute('SELECT * FROM trash')], old_trash)
        self.assertEqual(self.source.read_bytes(), self.source_bytes)
        self.assertEqual(audit_database(self.path)['findings'], [])
        self.assertGreater(self.db.execute('SELECT content_revision FROM dataset').fetchone()[0], dataset['content_revision'])
        backup = Path(result['backup'])
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        with closing(sqlite3.connect(backup)) as saved:
            self.assertEqual(saved.execute('SELECT COUNT(*) FROM row_metadata WHERE etimon_number=2 AND row_type_id=(SELECT id FROM row_types WHERE is_etymon=1)').fetchone()[0], 7)
            self.assertEqual(saved.execute('SELECT workbook FROM dataset').fetchone()[0], dataset['workbook'])
            self.assertEqual(saved.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

    def test_browser_empty_cells_template_and_clean_export_use_new_backgrounds(self):
        original_template = self.db.execute('SELECT workbook FROM dataset').fetchone()[0]
        result = repair_database(self.path, apply=True)
        self.store._empty_backgrounds = None
        backgrounds = self.store._original_empty_backgrounds()
        for before, after in result['rows']:
            key = (2, after['label'], after['label_number'], 'Notes')
            self.assertEqual(backgrounds[key], after['background_color'])
        template = self.db.execute('SELECT workbook FROM dataset').fetchone()[0]
        with ZipFile(BytesIO(original_template)) as old, ZipFile(BytesIO(template)) as new:
            for name in old.namelist():
                if name not in ('xl/styles.xml', 'xl/worksheets/sheet1.xml'):
                    self.assertEqual(old.read(name), new.read(name))
        old = load_workbook(BytesIO(original_template)); new = load_workbook(BytesIO(template))
        self.addCleanup(old.close); self.addCleanup(new.close)
        for cell in old['Fashion'][self.first['source_row']]:
            other = new['Fashion'][cell.coordinate]
            self.assertEqual(cell.value, other.value)
            self.assertEqual(copy(cell.font), copy(other.font)); self.assertEqual(copy(cell.fill), copy(other.fill))
        for before, after in result['rows']:
            for cell in new['Fashion'][before['source_row']]:
                self.assertEqual(cell.fill.fgColor.rgb, 'FF' + after['background_color'][1:])
        exported = load_workbook(BytesIO(workbook_bytes(self.store)), rich_text=True)
        self.addCleanup(exported.close)
        labels = [str(c.value) for row in exported.active for c in row[:1]]
        self.assertEqual(sum('EXTENSII SEMANTICE' in value for value in labels), 4)
        self.assertEqual(sum('ETIMON/' in value for value in labels), 2)

    def test_second_apply_is_a_noop(self):
        repair_database(self.path, apply=True)
        before = self.path.read_bytes(); backups = list(self.root.glob('*backup*'))
        result = repair_database(self.path, apply=True)
        self.assertTrue(result['already_repaired'])
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.root.glob('*backup*')), backups)

    def test_wrong_headword_id_numbering_or_count_are_rejected_without_writes(self):
        before = self.dump()
        with self.assertRaisesRegex(ValueError, 'BLOUSE headword'):
            repair_database(self.path, apply=True, etymon=1)
        self.assertEqual(self.dump(), before)
        row = self.targets[-1]
        self.db.execute('UPDATE row_metadata SET label_number=99 WHERE id=?', (row['id'],))
        before = self.dump()
        with self.assertRaisesRegex(ValueError, 'seven consecutive'):
            repair_database(self.path, apply=True)
        self.assertEqual(self.dump(), before)
        self.assertEqual(list(self.root.glob('*backup*')), [])

    def test_destination_collision_including_trash_or_alias_is_rejected(self):
        basic = self.db.execute("SELECT id FROM row_types WHERE name='SENSURI DE BAZĂ'").fetchone()[0]
        trash = self.db.execute("SELECT id FROM trash LIMIT 1").fetchone()[0]
        self.db.execute('''INSERT INTO row_metadata(etimon_number,row_type_id,label,label_number,sheet_row,trash_id)
                           VALUES (2,?,'Alias for basic senses',1,99,?)''', (basic, trash))
        before = self.dump()
        with self.assertRaisesRegex(ValueError, 'already occupied'):
            repair_database(self.path, apply=True)
        self.assertEqual(self.dump(), before)

    def test_unknown_html_causes_no_partial_repair(self):
        target = self.targets[-1]['id']
        self.db.execute("UPDATE cells SET content='<table><tr><td>Keep me</td></tr></table>' WHERE row_id=?", (target,))
        before = self.dump()
        with self.assertRaisesRegex(ValueError, 'Unsupported HTML'):
            repair_database(self.path, apply=True)
        self.assertEqual(self.dump(), before)
        self.assertEqual(list(self.root.glob('*backup*')), [])

    def test_failed_history_insert_rolls_back_every_update(self):
        self.db.execute("""CREATE TRIGGER reject_repair BEFORE INSERT ON edit_history
                           BEGIN SELECT RAISE(ABORT,'History failure'); END""")
        before = self.dump()
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'History failure'):
            repair_database(self.path, apply=True)
        self.assertEqual(self.dump(), before)
        self.assertEqual(len(list(self.root.glob('*backup*'))), 1)

    def test_failed_backup_prevents_all_changes(self):
        before = self.dump()
        with patch('repair_blouse_rows.backup_database', side_effect=OSError('Backup failure')):
            with self.assertRaisesRegex(OSError, 'Backup failure'):
                repair_database(self.path, apply=True)
        self.assertEqual(self.dump(), before)

    def test_active_editor_blocks_apply_but_not_preview_and_stale_generation_cannot_save(self):
        row = self.targets[0]
        key = (2, row['label'], row['label_number'], 'LIMBA FRANCEZĂ')
        cell = self.store.cell(key)
        actor = {'name': 'Test editor', 'session_id': 'disposable-session'}
        self.store.begin_cell_edit(key, cell['revision'], cell['generation'], actor)
        repair_database(self.path)
        before = self.dump()
        with self.assertRaisesRegex(ValueError, 'editor is active'):
            repair_database(self.path, apply=True)
        self.assertEqual(self.dump(), before)
        self.db.execute("UPDATE edit_history SET expires_at='2000-01-01T00:00:00+00:00' WHERE status='active'")
        result = repair_database(self.path, apply=True)
        after = result['rows'][0][1]
        new_key = (2, after['label'], after['label_number'], 'LIMBA FRANCEZĂ')
        with self.assertRaises(EditConflict):
            self.store.save_cell(new_key, cell['revision'], [{'insert': 'stale draft\n'}], generation=cell['generation'])

    def test_schema_seven_and_committed_wal_backup(self):
        self.db.execute('ALTER TABLE dataset DROP COLUMN collection_type')
        self.db.execute('UPDATE dataset SET schema_version=7')
        self.store.close()
        writer = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(writer.close)
        writer.execute('PRAGMA journal_mode=WAL').fetchall()
        writer.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchall()
        writer.execute("UPDATE cells SET plaintext_content='Committed WAL change' WHERE row_id=?", (self.targets[0]['id'],))
        result = repair_database(self.path, apply=True)
        for path in (self.path, Path(result['backup'])):
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute('SELECT schema_version FROM dataset').fetchone()[0], 7)
                self.assertEqual(db.execute('SELECT plaintext_content FROM cells WHERE row_id=? LIMIT 1', (self.targets[0]['id'],)).fetchone()[0], 'Committed WAL change')
                self.assertNotIn('collection_type', [c[1] for c in db.execute('PRAGMA table_info(dataset)')])

    def test_catalog_cli_defaults_to_preview_and_can_apply(self):
        catalog = CollectionCatalog(self.root / 'catalog.sqlite3'); self.addCleanup(catalog.close)
        catalog.register('MODA_test', self.path)
        args = ['--catalog', str(catalog.path)]
        before = self.path.read_bytes()
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main(args), 0)
        self.assertIn('DRY RUN', output.getvalue()); self.assertIn('No data changed', output.getvalue())
        self.assertEqual(self.path.read_bytes(), before)
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main([*args, '--apply']), 0)
        self.assertIn('Backup:', output.getvalue())
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            main([*args, '--collection', 'Wrong name'])
        self.assertEqual(error.exception.code, 1)


class SelectiveRecolorTests(unittest.TestCase):
    def test_blue_inheritance_legacy_attributes_and_other_formats(self):
        for source in ('<div color="blue">blue <span style="color:red">red</span></div>',
                       '<div style="color:rgb(0,0,255)">blue <span style="color:#00f">blue</span></div>',
                       '<font color="#00f" face="Times New Roman" size="3">blue</font>',
                       '<p style="color:red">red</p><p style="color:blue">blue</p>',
                       '<div/>', '<div>text<br/>more\ntext&#160; </div>'):
            with self.subTest(source=source):
                result = recolor_content(source, '#ABCDEF')
                before, after = characters(source), characters(result)
                self.assertEqual(len(before), len(after))
                for (a, style_a), (b, style_b) in zip(before, after):
                    self.assertEqual(a, b)
                    self.assertEqual(style_b, {**style_a, 'color': BLUE if style_a['color'] == BLUE else BLACK})


if __name__ == '__main__':
    unittest.main()
