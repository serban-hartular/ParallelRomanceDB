"""Read-only layout review and type-mismatch recovery on disposable uploads."""

from io import BytesIO
import unittest

from openpyxl import Workbook

from lexicon_db import LexiconDB
from tests.test_admin import Inputs
import tests.test_admin_collections as helpers


class ImportReviewTests(unittest.TestCase):
    login, csrf, post = helpers.AdminCollectionTests.login, helpers.AdminCollectionTests.csrf, helpers.AdminCollectionTests.post
    upload = helpers.AdminCollectionTests.upload

    def setUp(self):
        helpers.AdminCollectionTests.setUp(self)

    def workbook(self, rows, *, second=None):
        book=Workbook();book.active.title='Notes'
        for row in rows:book.active.append(row)
        if second is not None:
            sheet=book.create_sheet('Valid etymons')
            for row in second:sheet.append(row)
        output=BytesIO();book.save(output);book.close()
        return output.getvalue()

    def test_label_only_plain_sheet_alerts_in_both_review_and_import_then_retries_as_plain(self):
        original=self.workbook([['Cuvânt'],['pantalone'],['berretta']])
        response,_=self.upload(original);path=response.location
        files=set((self.root/'collections').iterdir());count=len(self.catalog.collections())
        body={'name':'Editorial notes','sheet':'Notes','collection_type':'etymon'}
        for action in ('review','import'):
            result=self.post(path,{**body,'action':action})
            self.assertEqual(result.status_code,400,result.text)
            self.assertIn('no ETIMON/ marker in column A',result.text)
            self.assertIn('first populated row is 2',result.text)
            self.assertIn('select Plain table',result.text)
            self.assertIn('value="etymon" selected',result.text)
            self.assertEqual(Inputs(result).values['name'],'Editorial notes')
            self.assertEqual(set((self.root/'collections').iterdir()),files)
        body['collection_type']='plain'
        review=self.post(path,{**body,'action':'review'})
        self.assertEqual(review.status_code,200)
        self.assertIn('layout is valid for the selected table type',review.text)
        self.assertEqual(len(self.catalog.collections()),count)
        imported=self.post(path,{**body,'action':'import'})
        self.assertEqual(imported.status_code,303,imported.text)
        entry=next(e for e in self.catalog.collections() if e['name']=='Editorial notes')
        store=self.catalog.store(entry['id'])
        self.assertTrue(store.is_plain)
        self.assertEqual([c['plaintext_content'] for c in store.plain_rows()[1].values()],['pantalone','berretta'])

    def test_diagnostics_match_import_and_include_cells_or_rows(self):
        cases=[
            ([['Label','French'],['Note','too early'],['ETIMON/','head']], 'Row 2'),
            ([['Label','French','French'],['ETIMON/','head','other']], 'B1 and C1'),
            ([['Label','French',None],['ETIMON/','head','unheaded']], 'C2'),
        ]
        for rows,diagnostic in cases:
            with self.subTest(diagnostic=diagnostic):
                response,_=self.upload(self.workbook(rows));path=response.location
                before=set((self.root/'collections').iterdir())
                for action in ('review','import'):
                    result=self.post(path,{'sheet':'Notes','name':'Invalid','collection_type':'etymon','action':action})
                    self.assertEqual(result.status_code,400,result.text)
                    self.assertIn(diagnostic,result.text)
                    self.assertIn('select Plain table',result.text)
                    self.assertEqual(set((self.root/'collections').iterdir()),before)

    def test_empty_and_marker_only_sheets_are_valid_and_review_does_not_consume_upload(self):
        for rows in ([],[['Label','French']],[['Label','French'],['  eTiMoN / variant  ']]):
            with self.subTest(rows=rows):
                response,_=self.upload(self.workbook(rows));path=response.location
                count=len(self.catalog.collections());before=set((self.root/'collections').iterdir())
                result=self.post(path,{'sheet':'Notes','name':'Reviewed','collection_type':'etymon','action':'review'})
                self.assertEqual(result.status_code,200,result.text)
                self.assertIn('No collection has been created yet',result.text)
                self.assertEqual(set((self.root/'collections').iterdir()),before)
                self.assertEqual(len(self.catalog.collections()),count)
                self.assertEqual(self.client.get(path).status_code,200)

    def test_changing_worksheet_rechecks_layout_and_romanian_errors_keep_the_choice(self):
        original=self.workbook([['Cuvânt'],['pantalone']],second=[['Label','French'],['ETIMON/','head']])
        response,_=self.upload(original);path=response.location
        body={'sheet':'Notes','name':'Choice','collection_type':'etymon','action':'review','csrf_token':self.csrf()}
        result=self.client.post(path,data=body,headers={'X-Interface-Language':'ro'})
        self.assertEqual(result.status_code,400)
        self.assertIn('selectați Tabel simplu',result.text)
        self.assertIn('value="etymon" selected',result.text)
        body['sheet']='Valid etymons'
        result=self.post(path,body)
        self.assertEqual(result.status_code,200,result.text)
        body['action']='import'
        result=self.post(path,body)
        self.assertEqual(result.status_code,303,result.text)

    def test_direct_etymon_import_rejects_label_only_data_without_partial_database(self):
        source=self.root/'label-only.xlsx';source.write_bytes(self.workbook([['Cuvânt'],['pantalone']]))
        original=source.read_bytes();database=self.root/'invalid.sqlite3'
        with self.assertRaisesRegex(ValueError,'no ETIMON/ marker'):
            LexiconDB(database,source)
        self.assertFalse(database.exists())
        self.assertEqual(source.read_bytes(),original)


if __name__=='__main__':
    unittest.main()
