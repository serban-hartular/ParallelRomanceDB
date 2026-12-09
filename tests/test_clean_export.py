"""Clean XLSX content, sizing and limits, using disposable collections only."""

from copy import copy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.cell.rich_text import CellRichText
from openpyxl.styles import Alignment, Font

from excel_clean import RichHTML
from excel_export import workbook_bytes, combined_workbook_bytes, export_timestamped, overwrite_sheet
from lexicon_db import LexiconDB
from normalize_formatting import normalize_database


class CleanExportTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(); self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / 'source.xlsx'
        book = Workbook(); sheet = book.active; sheet.title = 'Terms'
        sheet.append(['Label', 'LIMBA FRANCEZĂ', 'Notes'])
        sheet.append(['ETIMON/', 'Zulu', '=B3'])
        sheet.append(['SENSURI DE BAZĂ', 'old sense'])
        sheet.append(['ETIMON/', 'alpha', 'NEPRELUAT încă'])
        sheet['C4'].font = Font(name='Times New Roman', size=12, color='0000FF')
        sheet['B2'].alignment = Alignment(horizontal='center')
        sheet.column_dimensions['B'].width = 250
        sheet.row_dimensions[2].height = 409
        book.create_sheet('Not selected')['A1'] = 'OMITTED SECRET'
        book.save(self.source); book.close()
        self.original = self.source.read_bytes()
        self.store = LexiconDB(self.root / 'data.sqlite3', self.source)
        self.addCleanup(self.store.close)

    def book(self, payload=None):
        book = load_workbook(BytesIO(payload or workbook_bytes(self.store)), rich_text=True)
        self.addCleanup(book.close)
        return book

    def test_no_template_dependency_even_for_unedited_cells(self):
        snapshot = self.store.export_snapshot()
        snapshot['dataset']['workbook'] = b'not an XLSX archive'
        book = self.book(workbook_bytes(self.store, snapshot=snapshot))
        self.assertEqual(book.sheetnames, ['Terms'])
        self.assertEqual(book.active['B2'].value, 'alpha')
        self.assertEqual(book.active['C2'].font.color.rgb, 'FF0000FF')
        self.assertEqual(book.active['C3'].value, None)

    def test_cleanup_fonts_and_blue_notices_reach_every_exported_cell(self):
        normalize_database(self.root / 'data.sqlite3', apply=True)
        sheet = self.book().active
        self.assertEqual(sheet['C2'].value, 'NEPRELUAT încă')
        self.assertEqual(sheet['C2'].font.color.rgb, 'FF0000FF')
        for row in sheet:
            for cell in row:
                self.assertEqual(cell.font.name, 'Times New Roman')
                self.assertEqual(cell.font.sz, 12)
                self.assertEqual(cell.alignment.horizontal, 'left')
                self.assertEqual(cell.alignment.vertical, 'top')
                self.assertTrue(cell.alignment.wrap_text)
                self.assertFalse(cell.alignment.shrink_to_fit)

    def test_rich_emphasis_scripts_colors_resets_and_whitespace(self):
        text = ' ș\u0326\t\u00a0\n\n'
        html = '<div style="font-family: Times New Roman; font-size:12pt; color:#00f"><b>' + text + '</b><span style="font-weight:normal; color:rgb(255,0,0)"><u>red</u></span><i><s>strike</s></i><sup>2</sup><sub>3</sub></div>'
        snapshot = self.store.export_snapshot()
        record = next(c for c in snapshot['cells'] if c['plaintext_content'] == 'old sense')
        record['content'] = html
        sheet = self.book(workbook_bytes(self.store, snapshot=snapshot)).active
        value = sheet['B4'].value
        self.assertIsInstance(value, CellRichText)
        self.assertEqual(str(value), text + 'redstrike23')
        self.assertTrue(value[0].font.b)
        self.assertFalse(value[1].font.b)
        self.assertEqual(value[1].font.color.rgb, 'FFFF0000')
        self.assertEqual(value[1].font.u, 'single')
        self.assertTrue(value[2].font.strike)
        self.assertTrue(value[2].font.i)
        self.assertEqual(value[3].font.vertAlign, 'superscript')
        self.assertEqual(value[4].font.vertAlign, 'subscript')

    def test_paragraph_alignment_does_not_change_left_export_or_newlines(self):
        document = RichHTML('<div><p style="text-align:right">one</p><p><br></p><p class="ql-align-justify">two<br>three</p></div>')
        self.assertEqual(str(CellRichText(document.parts)), 'one\n\ntwo\nthree')

    def test_carriage_returns_and_blank_lines_survive_xml_serialization(self):
        snapshot = self.store.export_snapshot()
        record = next(c for c in snapshot['cells'] if c['plaintext_content'] == 'old sense')
        text = 'left\r\n\r\n\t right\u00a0'
        record['content'] = '<div><b>' + text + '</b><i>end</i></div>'
        sheet = self.book(workbook_bytes(self.store, snapshot=snapshot)).active
        self.assertEqual(str(sheet['B4'].value), text + 'end')

    def test_long_text_kept_in_one_cell_with_bounded_sizing_without_length_warnings(self):
        key = (1, 'SENSURI DE BAZĂ', 1, 'LIMBA FRANCEZĂ')
        text = 'șarpe și șarlotă ' * 400
        self.store.save_cell(key, 0, [{'insert': text + '\n'}])
        sheet = self.book().active
        self.assertEqual(sheet.max_row, 4)
        self.assertEqual(sheet['B4'].value, text)
        self.assertEqual(sheet.row_dimensions[4].height, 120)
        self.assertIsNone(sheet['B4'].comment)
        self.assertIsNone(sheet['B2'].comment)
        self.assertEqual(sheet.column_dimensions['B'].width, 35)
        self.assertLess(sheet.row_dimensions[2].height, sheet.row_dimensions[4].height)

    def test_rich_runs_wrap_together_and_explicit_newlines_increase_height(self):
        snapshot = self.store.export_snapshot()
        record = next(c for c in snapshot['cells'] if c['plaintext_content'] == 'old sense')
        record['content'] = '<div>' + ''.join('<span style="color:' + ('#f00' if i % 2 else '#00f') + '">' + 'a' * 50 + '</span>' for i in range(20)) + '</div>'
        sheet = self.book(workbook_bytes(self.store, snapshot=snapshot)).active
        self.assertEqual(sheet.row_dimensions[4].height, 120)
        self.assertIsNone(sheet['B4'].comment)
        self.assertEqual(len(str(sheet['B4'].value)), 1000)
        record['content'] = '<div>one\ntwo\nthree\nfour</div>'
        shorter = self.book(workbook_bytes(self.store, snapshot=snapshot)).active
        self.assertGreater(shorter.row_dimensions[4].height, shorter.row_dimensions[2].height)

    def test_hard_limits_fail_without_creating_export_file(self):
        for text in ('x' * 32768, '\n' * 254, '😀' * 16384):
            with self.subTest(length=len(text)):
                snapshot = self.store.export_snapshot()
                record = next(c for c in snapshot['cells'] if c['plaintext_content'] == 'old sense')
                record['content'] = '<div>' + text + '</div>'
                with patch.object(self.store, 'export_snapshot', return_value=snapshot):
                    with self.assertRaisesRegex(ValueError, 'no text was truncated'):
                        export_timestamped(self.store, self.root / 'exports')
        self.assertFalse((self.root / 'exports').exists())

    def test_formula_looking_values_blank_but_stored_text_unchanged(self):
        key = (1, 'SENSURI DE BAZĂ', 1, 'LIMBA FRANCEZĂ')
        self.store.save_cell(key, 0, [{'insert': '  =SUM(A1:A2)\n'}])
        before = self.store.export_snapshot()
        payload = workbook_bytes(self.store)
        sheet = self.book(payload).active
        self.assertIsNone(sheet['B4'].value)
        with ZipFile(BytesIO(payload)) as archive:
            self.assertNotIn(b'<f>', archive.read('xl/worksheets/sheet1.xml'))
        self.assertEqual(self.store.export_snapshot(), before)
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_inline_highlights_not_mistaken_for_whole_cell_background(self):
        snapshot = self.store.export_snapshot()
        record = next(c for c in snapshot['cells'] if c['plaintext_content'] == 'old sense')
        record['background_color'] = '#AABBCC'
        record['content'] = '<div><span style="background-color:#ff0">highlight</span></div>'
        cell = self.book(workbook_bytes(self.store, snapshot=snapshot)).active['B4']
        self.assertEqual(cell.fill.fgColor.rgb, 'FFAABBCC')
        self.assertIn('background highlights', cell.comment.text)
        self.assertEqual(cell.value, 'highlight')

    def test_combined_and_single_have_the_same_saved_content_and_formatting(self):
        other = LexiconDB(self.root / 'other.sqlite3', collection_type='plain', create_empty=True)
        self.addCleanup(other.close)
        other.append_plain_row('0012')
        book = self.book(combined_workbook_bytes([('Etymon', self.store), ('Plain', other)]))
        self.assertEqual(book.sheetnames, ['Etymon', 'Plain'])
        self.assertEqual(book['Etymon'].freeze_panes, 'A2')
        self.assertEqual(book['Plain'].freeze_panes, 'A2')
        self.assertEqual(book['Plain']['A2'].value, '0012')
        self.assertEqual(book['Plain'].column_dimensions['A'].width, 18)
        self.assertEqual(book['Etymon'].column_dimensions['B'].width, 9)
        for sheet in book:
            for row in sheet:
                for cell in row:
                    for edge in ('left', 'right', 'top', 'bottom'):
                        side = getattr(cell.border, edge)
                        self.assertEqual(side.style, 'thin')
                        self.assertEqual(side.color.rgb, 'FF000000')
        single = self.book().active
        for row in single:
            for cell in row:
                combined = book['Etymon'][cell.coordinate]
                self.assertEqual(str(combined.value), str(cell.value))
                self.assertEqual(copy(combined.font), copy(cell.font))
                self.assertEqual(copy(combined.fill), copy(cell.fill))
                self.assertEqual(copy(combined.border), copy(cell.border))
                self.assertEqual(copy(combined.alignment), copy(cell.alignment))

    def test_xlsm_source_name_still_produces_clean_xlsx(self):
        self.store.connection.execute("UPDATE dataset SET source_name='old.xlsm'")
        self.store.metadata['source_name'] = 'old.xlsm'
        path = export_timestamped(self.store, self.root / 'exports')
        self.assertEqual(path.suffix, '.xlsx')
        self.assertEqual(self.book(path.read_bytes()).sheetnames, ['Terms'])

    def test_explicit_overwrite_handles_sanitized_source_sheet_names(self):
        self.store.connection.execute("UPDATE dataset SET sheet_name='History'")
        self.store.metadata['sheet_name'] = 'History'
        target = self.root / 'overwrite.xlsx'
        book = Workbook(); book.active.title = 'History'
        book.create_sheet('Keep')['A1'] = 'unchanged'
        book.save(target); book.close()
        overwrite_sheet(self.store, target)
        book = load_workbook(target); self.addCleanup(book.close)
        self.assertEqual(book['History']['B2'].value, 'alpha')
        self.assertEqual(book['Keep']['A1'].value, 'unchanged')


if __name__ == '__main__':
    unittest.main()
