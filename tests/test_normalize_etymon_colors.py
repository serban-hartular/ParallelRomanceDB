"""Color cleanup must preserve content and export, and be safe to preview/repeat."""

from contextlib import closing, redirect_stdout
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from io import BytesIO, StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.dom import minidom
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.styles import Font, PatternFill

from collection_catalog import CollectionCatalog
from config import ROW_BACKGROUND_COLORS
from df_search import LABEL_ORDER
from excel_export import workbook_bytes
from lexicon_db import EditConflict, LexiconDB
from normalize_etymon_colors import BLACK, BLUE, RED, FONT_FAMILY, font_color, main, normalize_database, recolor_html


class Text(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.parts = []
        self.feed(html)

    def handle_data(self, value):
        self.parts.append(value)


class PrefixTests(unittest.TestCase):
    def test_initial_uppercase_words_only_and_unicode(self):
        for value in ('TERMEN NEPRELUAT DIN FRANCEZĂ. rest', 'SENS NEPRELUAT',
                      '  „ALT TERMEN NEPRELUATĂ”: continuare', 'NEPRELUATE',
                      'TERMEN\nNEPRELUAT DIN ITALIANĂ', 'TERMEN: NEPRELUAT'):
            with self.subTest(value=value):
                self.assertEqual(font_color(value, True), BLUE)
                self.assertEqual(font_color(value, False), BLUE)
        for value in ('termen NEPRELUAT', 'TERMEN acceptat NEPRELUAT',
                      'TERMEN NEPRELUATe', 'termen nepreluat', 'TERMEN PRELUAT', '', 'café',
                      '123 TERMEN NEPRELUAT', 'TERMEN 123 NEPRELUAT'):
            with self.subTest(value=value):
                self.assertEqual(font_color(value, True), RED)
                self.assertEqual(font_color(value, False), BLACK)

    def test_html_preserves_text_noncolor_styles_entities_and_markup(self):
        html = ('<div style="white-space: pre-wrap; line-height: 2; background-color: #fff; color: #fff">'
                '  A&amp;B\n<span style="font-family: &quot;Color; test&quot;; font-weight: bold; '
                'font-size: 17pt; color: white !important; background: #eee; vertical-align: super">'
                'ȘȚ&lt;C&gt;</span><i>italic</i><font color="white" face="Arial">last</font>  </div>')
        result = recolor_html(html, BLUE, '#D9E2F3')
        self.assertEqual(Text(result).parts, Text(html).parts)
        for fragment in ('line-height: 2', 'font-family: Times New Roman',
                         'font-weight: bold', 'font-size: 17pt', 'vertical-align: super', '<i>italic</i>'):
            self.assertIn(fragment, result)
        self.assertNotIn('white !important', result)
        self.assertNotIn('#eee', result)
        self.assertNotIn('Color; test', result)
        self.assertIn('<font color="#0000FF" face="Times New Roman">', result)
        self.assertEqual(recolor_html(result, BLUE, '#D9E2F3'), result)
        for fragment in (' bare &amp; text ', '<b>A</b><br/> B', '&#x0219;'):
            normalized = recolor_html(fragment, BLACK, '')
            self.assertEqual(Text(normalized).parts, Text(fragment).parts)
            self.assertEqual(recolor_html(normalized, BLACK, ''), normalized)


class CleanupTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / 'source.xlsx'
        self.database = self.root / 'collection.sqlite3'
        book = Workbook()
        sheet = book.active
        sheet.title = 'Lexicon'
        sheet.append(['Label', 'LIMBA FRANCEZĂ', 'LIMBA ROMÂNĂ', 'Notes'])
        sheet.append([LABEL_ORDER[0], '  café & etimon\n second line  ', 'TERMEN NEPRELUAT DIN FRANCEZĂ'])
        sheet.append([LABEL_ORDER[1], 'SENS NEPRELUAT\nObservații', 'unchanged sense'])
        sheet.append([LABEL_ORDER[2], 'TERMEN acceptat NEPRELUAT', None, 'TERMEN NEPRELUATĂ'])
        sheet.append([LABEL_ORDER[3], '  other\ttext  ', None, '=1+2'])
        sheet['B2'] = CellRichText('  café & ', TextBlock(InlineFont(rFont='Calibri', scheme='minor', b=True, i=True, u='double',
                                                 color='FFFFFFFF', vertAlign='superscript', sz=16), 'etimon'), '\n second line  ')
        for row in sheet:
            for cell in row:
                cell.font = Font(name='Arial', scheme='minor', sz=12, color='FFFFFFFF')
                cell.fill = PatternFill('solid', fgColor='FFFFFF')
        sheet.row_dimensions[2].height = 52
        sheet.column_dimensions['B'].width = 31
        other = book.create_sheet('Other')
        other['A1'] = 'untouched sheet'
        other['B1'] = '=Lexicon!B2'
        book.save(self.source)
        book.close()
        with ZipFile(self.source, 'a') as archive:
            archive.writestr('customXml/keep.xml', '<keep/>')
        self.original_source = self.source.read_bytes()
        self.store = LexiconDB(self.database, self.source)
        self.addCleanup(self.store.close)

    def contents(self):
        return [tuple(row) for row in self.store.connection.execute(
            'SELECT id,row_id,column_id,plaintext_content,nodiacritics_plaintext,line_height FROM cells ORDER BY id')]

    def test_dry_run_is_read_only_and_missing_paths_are_not_created(self):
        original = self.database.read_bytes()
        snapshot = self.store.export_snapshot()
        report = normalize_database(self.database)
        self.assertGreater(report['changed_cells'], 0)
        self.assertTrue(report['template_changed'])
        self.assertEqual(self.database.read_bytes(), original)
        self.assertEqual(self.store.export_snapshot(), snapshot)
        self.assertFalse(list(self.root.glob('*colors-backup*')))
        missing = self.root / 'missing.sqlite3'
        with self.assertRaises(sqlite3.OperationalError):
            normalize_database(missing, apply=True)
        self.assertFalse(missing.exists())

    def test_apply_preserves_text_formatting_history_and_makes_a_restorable_backup(self):
        before = self.contents()
        old = {row['id']: dict(row) for row in self.store.connection.execute('SELECT * FROM cell_records')}
        version = self.store.content_version()
        report = normalize_database(self.database, apply=True, editor_name='Color cleanup')
        self.assertEqual(self.contents(), before)
        self.assertNotEqual(self.store.content_version(), version)
        for cell in self.store.connection.execute('SELECT * FROM cell_records'):
            expected = font_color(cell['plaintext_content'], cell['is_etymon'])
            self.assertIn(f'color: {expected}', cell['content'])
            self.assertIn(f'font-family: {FONT_FAMILY}', cell['content'])
            self.assertNotIn('font-family: Arial', cell['content'])
            self.assertNotIn('font-family: Calibri', cell['content'])
            self.assertEqual(cell['background_color'], ROW_BACKGROUND_COLORS[cell['label']])
            self.assertEqual(cell['revision'], old[cell['id']]['revision'] + 1)
            self.assertEqual(Text(cell['content']).parts, Text(old[cell['id']]['content']).parts)
        for row in self.store.connection.execute('SELECT * FROM row_metadata'):
            self.assertEqual(row['background_color'], ROW_BACKGROUND_COLORS[row['label']])
        history = self.store.edit_history()
        self.assertEqual(len(history), report['changed_cells'])
        self.assertTrue(all(event['editor_name'] == 'Color cleanup' and event['status'] == 'saved' for event in history))
        for event in history:
            self.assertEqual(json.loads(event['before_json']), old[event['cell_id']])
            self.assertIn('content', json.loads(event['after_json']))
        backup = LexiconDB(report['backup'])
        self.addCleanup(backup.close)
        self.assertEqual(backup.export_snapshot()['dataset']['workbook'], self.original_source)
        self.assertEqual(backup.edit_history(), [])
        self.assertEqual(self.source.read_bytes(), self.original_source)
        self.assertEqual(Path(report['backup']).stat().st_mode & 0o777, 0o600)
        current = self.database.read_bytes()
        repeat = normalize_database(self.database, apply=True)
        self.assertEqual((repeat['changed_cells'], repeat['changed_rows'], repeat['template_changed'], repeat['backup']), (0, 0, False, None))
        self.assertEqual(self.database.read_bytes(), current)

    def test_export_colors_blank_cells_and_other_workbook_parts(self):
        normalize_database(self.database, apply=True)
        payload = workbook_bytes(self.store)
        with ZipFile(BytesIO(payload)) as exported, ZipFile(self.source) as original:
            for member in original.namelist():
                if member not in ('xl/styles.xml', 'xl/worksheets/sheet1.xml'):
                    self.assertEqual(exported.read(member), original.read(member), member)
        book = load_workbook(BytesIO(payload), rich_text=True)
        self.addCleanup(book.close)
        sheet = book['Lexicon']
        for row in sheet:
            for cell in row:
                self.assertEqual(cell.font.name, FONT_FAMILY, cell.coordinate)
                self.assertIsNone(cell.font.scheme, cell.coordinate)
                if isinstance(cell.value, CellRichText):
                    for run in cell.value:
                        if isinstance(run, TextBlock):
                            self.assertEqual(run.font.rFont, FONT_FAMILY, cell.coordinate)
                            self.assertIsNone(run.font.scheme, cell.coordinate)
        for number, label in enumerate(LABEL_ORDER, 2):
            for row in sheet.iter_rows(min_row=number, max_row=number, min_col=1, max_col=4):
                for cell in row:
                    self.assertEqual(cell.fill.fgColor.rgb, 'FF' + ROW_BACKGROUND_COLORS[label][1:])
        self.assertEqual(sheet['A2'].font.color.rgb, 'FFFF0000')
        self.assertEqual(sheet['B2'].value[1].font.color.rgb, 'FFFF0000')
        self.assertTrue(sheet['B2'].value[1].font.b)
        self.assertTrue(sheet['B2'].value[1].font.i)
        self.assertEqual(sheet['B2'].value[1].font.u, 'double')
        self.assertEqual(sheet['B2'].value[1].font.vertAlign, 'superscript')
        self.assertEqual(sheet['B2'].value[1].font.sz, 16)
        self.assertEqual(sheet['C2'].value[0].font.color.rgb, 'FF0000FF')
        self.assertEqual(sheet['C3'].value[0].font.color.rgb, 'FF000000')
        self.assertEqual(sheet['D5'].data_type, 's')
        self.assertEqual(str(sheet['D5'].value), '=1+2')
        self.assertEqual(sheet.row_dimensions[2].height, 52)
        self.assertEqual(sheet.column_dimensions['B'].width, 31)
        reopened = LexiconDB(self.database)
        self.addCleanup(reopened.close)
        backgrounds = reopened.to_dataframe().attrs['empty_cell_backgrounds']
        self.assertEqual(backgrounds[(1, LABEL_ORDER[2], 1, 'LIMBA ROMÂNĂ')], ROW_BACKGROUND_COLORS[LABEL_ORDER[2]])

    def test_added_rows_trashed_rows_and_stale_tokens(self):
        self.store.add_row(1, LABEL_ORDER[1], 'SENS NEPRELUAT nou')
        key = (1, LABEL_ORDER[1], 2, 'LIMBA FRANCEZĂ')
        old = self.store.cell(key)
        trash_id = self.store.delete_row(1, LABEL_ORDER[3], 1)
        self.assertTrue(self.store.connection.execute('SELECT 1 FROM row_metadata WHERE trash_id IS NOT NULL').fetchone())
        normalize_database(self.database, apply=True)
        with self.assertRaises(EditConflict):
            self.store.save_cell(key, old['revision'], [{'insert': 'stale\n'}], generation=old['generation'])
        deleted = self.store.connection.execute('''SELECT c.* FROM cells c JOIN row_metadata r ON r.id=c.row_id
            WHERE r.trash_id IS NOT NULL LIMIT 1''').fetchone()
        self.assertIn('color: #000000', deleted['content'])
        report = normalize_database(self.database)
        self.assertEqual(report['changed_cells'], 0)
        book = load_workbook(BytesIO(workbook_bytes(self.store)), rich_text=True)
        self.addCleanup(book.close)
        added = next(cell for row in book.active for cell in row if cell.value and str(cell.value) == 'SENS NEPRELUAT nou')
        self.assertEqual(added.value[0].font.color.rgb, 'FF0000FF')
        self.assertEqual(added.value[0].font.rFont, FONT_FAMILY)
        self.store.restore_trash(trash_id)
        restored = self.store.cell((1, LABEL_ORDER[3], 1, 'LIMBA FRANCEZĂ'))
        self.assertIn('color: #000000', restored['content'])
        restored_book = load_workbook(BytesIO(workbook_bytes(self.store)), rich_text=True)
        self.addCleanup(restored_book.close)
        restored_cell = next(cell for row in restored_book.active for cell in row if cell.value and str(cell.value) == '  other\ttext  ')
        self.assertEqual(restored_cell.value[0].font.color.rgb, 'FF000000')
        self.assertEqual(restored_cell.value[0].font.rFont, FONT_FAMILY)
        self.assertEqual(restored_cell.fill.fgColor.rgb, 'FFB7E1CD')

    def test_active_editor_and_bad_schema_refused_without_writes(self):
        key = (1, LABEL_ORDER[0], 1, 'LIMBA FRANCEZĂ')
        current = self.store.cell(key)
        actor = {'name': 'Researcher', 'session_id': 'test-session'}
        self.store.begin_cell_edit(key, current['revision'], current['generation'], actor)
        original = self.database.read_bytes()
        with self.assertRaisesRegex(ValueError, 'editor is active'):
            normalize_database(self.database, apply=True)
        self.assertEqual(self.database.read_bytes(), original)
        self.assertFalse(list(self.root.glob('*colors-backup*')))
        self.store.connection.execute("UPDATE edit_history SET expires_at=? WHERE status='active'",
                                      ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),))
        self.store.connection.execute('UPDATE dataset SET schema_version=9')
        original = self.database.read_bytes()
        with self.assertRaisesRegex(ValueError, 'schema-7'):
            normalize_database(self.database, apply=True)
        self.assertEqual(self.database.read_bytes(), original)

    def test_failure_after_writes_rolls_back_and_leaves_backup(self):
        original = self.store.export_snapshot()
        self.store.connection.execute("""CREATE TRIGGER reject_cleanup BEFORE UPDATE ON row_metadata
            BEGIN SELECT RAISE(ABORT,'test failure'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'test failure'):
            normalize_database(self.database, apply=True)
        self.assertEqual(self.store.export_snapshot(), original)
        self.assertEqual(self.store.edit_history(), [])
        self.assertEqual(len(list(self.root.glob('*colors-backup*'))), 1)

    def test_backup_failure_prevents_any_data_changes(self):
        original = self.database.read_bytes()
        with patch('normalize_etymon_colors._backup', side_effect=OSError('backup failed')):
            with self.assertRaisesRegex(OSError, 'backup failed'):
                normalize_database(self.database, apply=True)
        self.assertEqual(self.database.read_bytes(), original)

    def test_rerun_updates_font_even_when_all_colors_are_already_correct(self):
        normalize_database(self.database, apply=True)
        key = (1, LABEL_ORDER[0], 1, 'LIMBA FRANCEZĂ')
        current = self.store.cell(key)
        self.store.connection.execute('UPDATE cells SET content=? WHERE id=?',
                                      (current['content'].replace(FONT_FAMILY, 'Arial'), current['id']))
        preview = normalize_database(self.database)
        self.assertEqual(preview['changed_cells'], 1)
        self.assertFalse(preview['template_changed'])
        report = normalize_database(self.database, apply=True)
        self.assertTrue(Path(report['backup']).is_file())
        self.assertEqual(self.store.cell(key)['content'], current['content'])
        self.assertEqual(self.store.cell(key)['plaintext_content'], current['plaintext_content'])
        self.assertEqual(self.store.cell(key)['revision'], current['revision'] + 1)

    def test_wal_backup_includes_committed_edits_not_just_the_main_file(self):
        self.store.connection.execute('PRAGMA journal_mode=WAL')
        key = (1, LABEL_ORDER[0], 1, 'LIMBA FRANCEZĂ')
        self.store.save_cell(key, 0, [{'insert': 'New committed text\n'}])
        old = self.store.cell(key)
        report = normalize_database(self.database, apply=True)
        backup = LexiconDB(report['backup'])
        self.addCleanup(backup.close)
        self.assertEqual(backup.cell(key), old)
        self.assertEqual(self.store.cell(key)['plaintext_content'], old['plaintext_content'])

    def test_shared_rich_strings_are_recolored_per_cell_without_changing_other_sheets(self):
        # Real Excel commonly uses shared strings; openpyxl test fixtures use
        # inline strings. Make B2 share a rich string with Other!A2.
        template = self.store.export_snapshot()['dataset']['workbook']
        output = BytesIO()
        with ZipFile(BytesIO(template)) as archive:
            main_sheet = minidom.parseString(archive.read('xl/worksheets/sheet1.xml'))
            ns = main_sheet.documentElement.namespaceURI
            cell = next(item for item in main_sheet.getElementsByTagNameNS(ns, 'c') if item.getAttribute('r') == 'B2')
            inline = cell.getElementsByTagNameNS(ns, 'is')[0]
            shared = minidom.parseString(f'<sst xmlns="{ns}" count="2" uniqueCount="1"><si/></sst>')
            si = shared.getElementsByTagNameNS(ns, 'si')[0]
            for child in inline.childNodes:
                si.appendChild(shared.importNode(child, True))
            cell.removeChild(inline)
            cell.setAttribute('t', 's')
            value = main_sheet.createElementNS(ns, 'v')
            value.appendChild(main_sheet.createTextNode('0'))
            cell.appendChild(value)
            other = minidom.parseString(archive.read('xl/worksheets/sheet2.xml'))
            row = other.createElementNS(ns, 'row')
            row.setAttribute('r', '2')
            row.appendChild(other.importNode(cell, True))
            row.firstChild.setAttribute('r', 'A2')
            other.getElementsByTagNameNS(ns, 'sheetData')[0].appendChild(row)
            relations = minidom.parseString(archive.read('xl/_rels/workbook.xml.rels'))
            relation = relations.createElement('Relationship')
            for key, value in [('Id', 'rIdShared'),
                               ('Type', 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings'),
                               ('Target', 'sharedStrings.xml')]:
                relation.setAttribute(key, value)
            relations.documentElement.appendChild(relation)
            types = minidom.parseString(archive.read('[Content_Types].xml'))
            override = types.createElement('Override')
            override.setAttribute('PartName', '/xl/sharedStrings.xml')
            override.setAttribute('ContentType', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml')
            types.documentElement.appendChild(override)
            replacements = {'xl/worksheets/sheet1.xml': main_sheet.toxml(encoding='utf-8'),
                            'xl/worksheets/sheet2.xml': other.toxml(encoding='utf-8'),
                            'xl/_rels/workbook.xml.rels': relations.toxml(encoding='utf-8'),
                            '[Content_Types].xml': types.toxml(encoding='utf-8')}
            with ZipFile(output, 'w') as result:
                for member in archive.infolist():
                    result.writestr(member, replacements.get(member.filename, archive.read(member.filename)))
                result.writestr('xl/sharedStrings.xml', shared.toxml(encoding='utf-8'))
        self.store.connection.execute('UPDATE dataset SET workbook=?', (output.getvalue(),))
        normalize_database(self.database, apply=True)
        payload = workbook_bytes(self.store)
        book = load_workbook(BytesIO(payload), rich_text=True)
        self.addCleanup(book.close)
        self.assertEqual(str(book['Lexicon']['B2'].value), str(book['Other']['A2'].value))
        self.assertEqual(book['Lexicon']['B2'].value[1].font.color.rgb, 'FFFF0000')
        self.assertEqual(book['Lexicon']['B2'].value[1].font.rFont, FONT_FAMILY)
        self.assertEqual(book['Other']['A2'].value[1].font.color.rgb, 'FFFFFFFF')
        self.assertEqual(book['Other']['A2'].value[1].font.rFont, 'Calibri')
        with ZipFile(BytesIO(payload)) as result, ZipFile(BytesIO(output.getvalue())) as original:
            for part in ('xl/sharedStrings.xml', 'xl/worksheets/sheet2.xml'):
                self.assertEqual(result.read(part), original.read(part))
        self.assertFalse(normalize_database(self.database)['template_changed'])

    def test_catalog_selection_is_explicit_active_only_and_does_not_modify_catalog(self):
        catalog_path = self.root / 'catalog.sqlite3'
        catalog = CollectionCatalog(catalog_path)
        self.addCleanup(catalog.close)
        first = catalog.register('Test collection', self.database)
        other = catalog.create('Other collection', self.source)
        removed = catalog.create('In Collections Trash', self.source)
        catalog.move_to_trash(removed['id'], 0)
        original = catalog_path.read_bytes()
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main(['--catalog', str(catalog_path), '--collection', 'Test collection', '--details']), 0)
        self.assertIn('DRY RUN', output.getvalue())
        self.assertNotIn(other['database_path'], output.getvalue())
        with redirect_stdout(StringIO()) as output:
            main(['--catalog', str(catalog_path), '--all'])
        self.assertIn(other['database_path'], output.getvalue())
        self.assertNotIn(removed['database_path'], output.getvalue())
        self.assertEqual(catalog_path.read_bytes(), original)
        with redirect_stdout(StringIO()):
            self.assertEqual(main([str(self.database), str(self.database), '--apply']), 0)
        self.assertEqual(len(list(self.root.glob('*colors-backup*'))), 1)


if __name__ == '__main__':
    unittest.main()
