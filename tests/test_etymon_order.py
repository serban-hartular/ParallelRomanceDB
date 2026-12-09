"""Alphabetical browsing/export using disposable workbooks and databases only."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font
from openpyxl.worksheet.datavalidation import DataValidation

from excel_export import workbook_bytes, combined_workbook_bytes
from lexicon_db import LexiconDB
from main import create_app
from tests.test_flask_app import Page


class EtymonOrderTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / 'unsorted.xlsx'
        book = Workbook()
        sheet = book.active
        sheet.title = 'Terms'
        sheet.append(['Label', 'LIMBA FRANCEZĂ', 'LIMBA ROMÂNĂ', 'Notes'])
        sheet.append(['ETIMON/', 'zèbre', None, '=B6'])
        sheet.append(['SENSURI DE BAZĂ', 'sense zèbre'])
        sheet.append(['SENSURI SPECIALIZATE'])  # Label-only and blank rows move too.
        sheet.append([None, None])
        for name, romanian in [('alpha', None), ('Beta', None), ('ALPHA', None),
                               (None, 'aardvark'), (None, None)]:
            sheet.append(['ETIMON/', name, romanian])
            sheet.append(['SENSURI DE BAZĂ', 'shared sense'])
        sheet['B3'].font = Font(name='Times New Roman', size=17, italic=True)
        sheet['B2'].comment = Comment('stays with zèbre', 'Test')
        sheet.row_dimensions[3].height = 57
        sheet.merge_cells('C2:C3')
        sheet.freeze_panes = 'B2'
        sheet.print_area = 'A1:D15'
        validation = DataValidation(type='custom', formula1='B2<>""')
        validation.add('B2:B7')
        sheet.add_data_validation(validation)
        peer = book.create_sheet('Peers')
        peer.append(['Label', 'LIMBA FRANCEZĂ', 'Notes'])
        peer.append(['ETIMON/', 'Zulu', "='Terms'!$B$2"])
        peer.append(['ETIMON/', 'alpha', '=B2'])
        peer['D1'] = '=SUM(Terms!B2:B7)'
        book.save(self.source)
        book.close()
        with ZipFile(self.source, 'a') as archive:
            archive.writestr('customXml/keep.xml', '<keep/>')
        self.original = self.source.read_bytes()
        self.database = self.root / 'terms.sqlite3'
        self.store = LexiconDB(self.database, self.source, 'Terms')
        self.addCleanup(self.store.close)

    def book(self, payload):
        book = load_workbook(BytesIO(payload), rich_text=True)
        self.addCleanup(book.close)
        return book

    def test_titles_search_modes_filters_and_page_navigation_share_the_same_order(self):
        expected = [5, 2, 4, 3, 1, 6]
        self.assertEqual(list(self.store.entries()), expected)
        self.assertEqual(list(self.store.entries(empty_form='AAA placeholder')), expected)
        for regex in (False, True):
            self.assertEqual(list(self.store.matching_numbers('', regex=regex)), expected)
            self.assertEqual(self.store.matching_numbers('shared', ('SENSURI DE BAZĂ',),
                             ('LIMBA FRANCEZĂ',), regex=regex), (5, 2, 4, 3, 6))
        app = create_app(self.source, database_path=self.database,
                         test_config={'TESTING': True, 'DEFAULT_UI_LANGUAGE': 'en'})
        self.addCleanup(app.extensions['lexicon_store'].close)
        client = app.test_client()
        page = Page(client.get('/'))
        self.assertEqual(page.matches, expected)
        self.assertEqual(page.selected, 5)
        response = client.get('/?etimon=4')
        self.assertEqual(Page(response).selected, 4)
        self.assertIn('Previous etymon: alpha', response.text)
        self.assertIn('Next etymon: Beta', response.text)
        page = Page(client.get('/?search=1&q=shared'))
        self.assertEqual(page.matches, [5, 2, 4, 3, 6])
        self.assertEqual(page.selected, 5)

    def test_export_moves_complete_sections_and_preserves_styles_and_references(self):
        before = self.store.export_snapshot()
        payload = workbook_bytes(self.store)
        book = self.book(payload)
        sheet = book['Terms']
        self.assertEqual([sheet.cell(row, 2).value or sheet.cell(row, 3).value
                          for row in (2, 4, 6, 8, 10, 14)],
                         ['aardvark', 'alpha', 'ALPHA', 'Beta', 'zèbre', None])
        self.assertEqual(sheet['B11'].value, 'sense zèbre')
        self.assertEqual(sheet['A12'].value, 'SENSURI SPECIALIZATE')
        self.assertIsNone(sheet['B13'].value)
        self.assertEqual(sheet['B11'].font.sz, 17)
        self.assertTrue(sheet['B11'].font.italic)
        self.assertEqual(sheet.row_dimensions[11].height, 57)
        self.assertEqual(sheet['B10'].comment.text, 'stays with zèbre')
        self.assertEqual(str(sheet.merged_cells), 'C10:C11')
        self.assertEqual(sheet['D10'].value, '=B4')
        self.assertEqual(book['Peers']['C2'].value, "='Terms'!$B$10")
        # A partial cross-section range follows precisely the same cells.
        self.assertEqual(book['Peers']['D1'].value, '=SUM((Terms!B4:B5,Terms!B10:B13))')
        self.assertEqual(str(sheet.data_validations.dataValidation[0].sqref), 'B4:B5 B10:B13')
        self.assertEqual(sheet.data_validations.dataValidation[0].formula1, 'B10<>""')
        self.assertEqual(sheet.freeze_panes, 'B2')
        self.assertIn('$A$1:$D$15', str(sheet.print_area))
        with ZipFile(BytesIO(payload)) as archive:
            self.assertEqual(archive.read('customXml/keep.xml'), b'<keep/>')
            with ZipFile(BytesIO(self.original)) as original:
                self.assertEqual(archive.read('xl/styles.xml'), original.read('xl/styles.xml'))
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(self.store.export_snapshot(), before)
        # Reimporting an already alphabetized export requires no further changes.
        path = self.root / 'sorted.xlsx'
        path.write_bytes(payload)
        reopened = LexiconDB(self.root / 'reimport.sqlite3', path, 'Terms')
        self.addCleanup(reopened.close)
        self.assertEqual(workbook_bytes(reopened), payload)

    def test_edits_additions_trash_and_restore_recompute_order_without_changing_ids(self):
        key = (1, 'ETIMON/', 1, 'LIMBA FRANCEZĂ')
        identity = self.store.cell(key)['id']
        self.store.save_cell(key, 0, [{'insert': 'Abacus\n'}])
        added = self.store.add_etymon('bANANA')['etimon']
        self.store.add_row(added, 'SENSURI DE BAZĂ', 'banana sense')
        trash = self.store.delete_etymon(2)
        self.store.delete_row(3, 'SENSURI DE BAZĂ', 1)
        expected = [5, 1, 4, added, 3, 6]
        self.assertEqual(list(self.store.entries()), expected)
        book = self.book(workbook_bytes(self.store))
        self.assertEqual([str(row[1].value or row[2].value or '') for row in book['Terms']
                          if row[0].value == 'ETIMON/'],
                         ['aardvark', 'Abacus', 'ALPHA', 'bANANA', 'Beta', ''])
        self.assertEqual(self.store.cell(key)['id'], identity)
        self.assertEqual(self.store.add_etymon('Zulu')['etimon'], added + 1)
        self.store.restore_trash(trash)
        self.assertEqual(list(self.store.entries()), [5, 1, 2, 4, added, 3, added + 1, 6])

    def test_combined_exports_sort_both_sheets_and_their_cross_references(self):
        peer = LexiconDB(self.root / 'peers.sqlite3', self.source, 'Peers')
        self.addCleanup(peer.close)
        book = self.book(combined_workbook_bytes([('Main', self.store), ('Other', peer)]))
        self.assertEqual(book.sheetnames, ['Main', 'Other'])
        self.assertEqual(book['Other']['B2'].value, 'alpha')
        self.assertEqual(book['Other']['B3'].value, 'Zulu')
        self.assertEqual(book['Other']['C2'].value, '=B3')
        self.assertEqual(book['Other']['C3'].value, "='Main'!$B$10")
        self.assertEqual(book['Other']['D1'].value, "=SUM(('Main'!B4:B5,'Main'!B10:B13))")

    def test_unicode_casefold_ties_keep_original_ids(self):
        for number, name in [(1, 'Straße'), (3, 'STRASSE')]:
            self.store.save_cell((number, 'ETIMON/', 1, 'LIMBA FRANCEZĂ'), 0, [{'insert': name + '\n'}])
        self.assertEqual(list(self.store.entries()), [5, 2, 4, 1, 3, 6])
        sheet = self.book(workbook_bytes(self.store))['Terms']
        self.assertEqual([str(row[1].value or row[2].value or '') for row in sheet if row[0].value == 'ETIMON/'],
                         ['aardvark', 'alpha', 'ALPHA', 'Straße', 'STRASSE', ''])

    def test_shared_formulas_expand_before_their_rows_or_references_move(self):
        namespace = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
        def q(name):
            return '{' + namespace + '}' + name
        output = BytesIO()
        with ZipFile(BytesIO(self.original)) as archive, ZipFile(output, 'w') as rewritten:
            for member in archive.infolist():
                payload = archive.read(member.filename)
                if member.filename in ('xl/worksheets/sheet1.xml', 'xl/worksheets/sheet2.xml'):
                    sheet = ET.fromstring(payload)
                    column = 'D' if member.filename.endswith('sheet1.xml') else 'C'
                    for number in (2, 3):
                        row = sheet.find(f'{q("sheetData")}/{q("row")}[@r="{number}"]')
                        cell = row.find(f'{q("c")}[@r="{column}{number}"]')
                        if cell is None:
                            cell = ET.SubElement(row, q('c'), r=f'{column}{number}')
                        cell.clear()
                        cell.set('r', f'{column}{number}')
                        formula = ET.SubElement(cell, q('f'), t='shared', si='0')
                        if number == 2:
                            formula.set('ref', f'{column}2:{column}3')
                            formula.text = 'B2' if column == 'D' else 'Terms!B2'
                    payload = ET.tostring(sheet)
                rewritten.writestr(member, payload)
        source = self.root / 'shared.xlsx'
        source.write_bytes(output.getvalue())
        store = LexiconDB(self.root / 'shared.sqlite3', source, 'Terms')
        self.addCleanup(store.close)
        book = self.book(workbook_bytes(store))
        self.assertEqual(book['Terms']['D10'].value, '=B10')
        self.assertEqual(book['Terms']['D11'].value, '=B11')
        self.assertEqual(book['Peers']['C2'].value, '=Terms!B10')
        self.assertEqual(book['Peers']['C3'].value, '=Terms!B11')

    def test_cross_section_merges_and_arrays_report_an_error_without_losing_data(self):
        namespace = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
        for kind in ('merge', 'array'):
            with self.subTest(kind=kind):
                output = BytesIO()
                with ZipFile(BytesIO(self.original)) as archive, ZipFile(output, 'w') as rewritten:
                    for member in archive.infolist():
                        payload = archive.read(member.filename)
                        if member.filename == 'xl/worksheets/sheet1.xml':
                            sheet = ET.fromstring(payload)
                            if kind == 'merge':
                                sheet.find(f'{{{namespace}}}mergeCells/{{{namespace}}}mergeCell').set('ref', 'C2:C7')
                            else:
                                formula = sheet.find(f'.//{{{namespace}}}f')
                                formula.set('t', 'array')
                                formula.set('ref', 'D2:D7')
                            payload = ET.tostring(sheet)
                        rewritten.writestr(member, payload)
                snapshot = self.store.export_snapshot()
                snapshot['dataset']['workbook'] = output.getvalue()
                with self.assertRaisesRegex(ValueError, 'spanning etymon sections'):
                    workbook_bytes(self.store, snapshot=snapshot)
                app = create_app(self.source, database_path=self.database,
                                 test_config={'TESTING': True, 'DEFAULT_UI_LANGUAGE': 'ro',
                                              'EXPORT_DIRECTORY': str(self.root / 'exports')})
                self.addCleanup(app.extensions['lexicon_store'].close)
                with patch.object(LexiconDB, 'export_snapshot', return_value=snapshot):
                    response = app.test_client().get('/export')
                self.assertEqual(response.status_code, 400)
                self.assertIn('celule îmbinate sau formule matriceale', response.text)
                self.assertFalse(list((self.root / 'exports').glob('*')))
        self.assertEqual(self.source.read_bytes(), self.original)


if __name__ == '__main__':
    unittest.main()
