"""Plain collections and irreversible column removal; all data is disposable."""

from contextlib import closing, redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import RLock
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.comments import Comment
from openpyxl.styles import PatternFill

import admin_data
from collection_catalog import CollectionCatalog
from excel_export import workbook_bytes, combined_workbook_bytes, _worksheet_part
from extract_sheet import excel_to_dataframe
from lexicon_db import LexiconDB, EditConflict, EditBusy
from main import create_app
from manage_collections import main as manage_collections
from normalize_etymon_colors import normalize_database
from plain_table import read_plain
from search_query import SearchQuery
from tests.auth_helpers import authenticate, save_edit
from tests.test_admin import Inputs
from tests.test_flask_app import Page


class PlainTableTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(); self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root/'source.xlsx'
        book = Workbook(); sheet = book.active; sheet.title = 'Notes'
        sheet.append(['Cuvânt', None, 'Observații', 'Reference'])
        sheet.append(['café','ignored secret','  line one\nline two  ', '77G'])
        sheet.append([None,'ignored-only row'])
        sheet.append(['pantalone',None,'=SUM(A1:A2)', '0012'])
        sheet.append([None,None,'only a note'])
        sheet['A2'].value = CellRichText('ca', TextBlock(InlineFont(b=True,color='0000FF'), 'fé'))
        sheet['A2'].fill = PatternFill('solid',fgColor='FF0000')
        sheet['C2'].fill = PatternFill('solid',fgColor='00FF00')
        sheet['C2'].comment = Comment('DELETED_COMMENT_SECRET','Original author')
        book.create_sheet('Unrelated')['A1'] = 'Unrelated original'
        book['Unrelated']['A1'].comment = Comment('Retained other-sheet comment','Other author')
        book.save(self.source); book.close()
        self.original = self.source.read_bytes()
        self.store = LexiconDB(self.root/'plain.sqlite3',self.source,collection_type='plain')
        self.addCleanup(self.store.close)

    def change(self, operation, **values):
        return self.store.change_plain_columns(operation,self.store.structure_version(),**values)

    def test_import_boundaries_formatting_and_true_plain_identity(self):
        self.assertEqual([c['name'] for c in self.store.column_definitions()],['Cuvânt','Observații','Reference'])
        rows, cells = self.store.plain_rows()
        self.assertEqual([r['source_row'] for r in rows],[2,4,5])
        self.assertTrue(all(r['etimon_number'] is None and r['row_type_id'] is None for r in rows))
        self.assertEqual(self.store.row_types(),[])
        self.assertEqual(self.store.connection.execute('SELECT count(*) FROM etymons').fetchone()[0],0)
        key = (None,'',1,'Cuvânt')
        cell = self.store.cell(key)
        self.assertEqual(cell['plaintext_content'],'café')
        self.assertIn('font-weight: bold',cell['content'])
        self.assertNotIn('background',cell['content'])
        self.assertTrue(all(c['background_color'] == '' for c in cells.values()))
        self.assertEqual(self.store.cell((None,'',3,'Cuvânt'))['plaintext_content'],'')
        self.assertEqual(read_plain(self.source)['warnings'],['Notes!C4: =SUM(A1:A2)'])
        self.assertEqual(self.source.read_bytes(),self.original)

    def test_merged_duplicate_and_headerless_imports_abort_without_partial_files(self):
        for case in ('merge','duplicate','headerless'):
            with self.subTest(case=case):
                book = Workbook(); sheet = book.active
                sheet.append(['Word','Note']);sheet.append(['a','b'])
                if case == 'merge': sheet.merge_cells('C9:D9')
                if case == 'duplicate': sheet['B1']='Word'
                if case == 'headerless': sheet['A1']=None;sheet['B1']=None
                source = self.root/f'{case}.xlsx'; book.save(source);book.close()
                path = self.root/f'{case}.sqlite3'
                with self.assertRaises(ValueError): LexiconDB(path,source,collection_type='plain')
                self.assertFalse(path.exists())

    def test_all_export_cells_use_saved_text_and_only_selected_sheet(self):
        payload = workbook_bytes(self.store)
        with ZipFile(BytesIO(payload)) as result:
            package=b''.join(result.read(n) for n in result.namelist())
            self.assertNotIn(b'ignored secret',package)
            self.assertNotIn(b'DELETED_COMMENT_SECRET',package)
            self.assertNotIn(b'Unrelated original',package)
        book = load_workbook(BytesIO(payload),rich_text=True,data_only=False)
        self.addCleanup(book.close)
        sheet = book['Notes']
        self.assertEqual(book.sheetnames,['Notes'])
        self.assertEqual(tuple(map(str,list(sheet.values)[0])),('Cuvânt','Observații','Reference'))
        self.assertIsNone(sheet['B3'].value)
        self.assertEqual(sheet['C3'].value,'0012')
        self.assertEqual(sheet['C2'].value,'77G')
        for row in sheet:
            for cell in row:
                self.assertNotEqual(cell.data_type,'f')
                self.assertEqual(cell.fill.fgColor.rgb,'FFFFFFFF')
                self.assertEqual(cell.alignment.horizontal,'left')
        self.assertTrue(any(isinstance(v,TextBlock) and v.font.b for v in sheet['A2'].value))

    def test_search_normalization_regex_column_filters_and_row_order(self):
        rows,_ = self.store.plain_rows(SearchQuery('cafe'))
        self.assertEqual([r['label_number'] for r in rows],[1])
        self.assertEqual(self.store.plain_rows(SearchQuery('cafe',diacritics=True))[0],[])
        self.assertEqual(len(self.store.plain_rows(SearchQuery('CAFÉ|pantalone',regex=True))[0]),2)
        self.assertEqual(self.store.plain_rows(SearchQuery('cafe'),['Observații'])[0],[])
        self.assertEqual([r['label_number'] for r in self.store.plain_rows(SearchQuery('note|pantalone',regex=True))[0]],[2,3])

    def test_stable_identities_rename_reorder_append_and_row_restore(self):
        columns = self.store.column_definitions(); identifier = columns[0]['id']
        before = self.store.cell((None,'',1,'Cuvânt'))
        self.change('rename',column_id=identifier,name='Word')
        after = self.store.cell((None,'',1,'Word'))
        self.assertEqual((before['id'],before['column_id'],before['row_id']), (after['id'],after['column_id'],after['row_id']))
        order = [c['id'] for c in reversed(self.store.column_definitions())]
        self.change('reorder',order=order)
        result = self.store.append_plain_row('new bottom row')
        self.assertEqual(result['label_number'],4)
        self.assertEqual(self.store.cell((None,'',4,'Reference'))['plaintext_content'],'new bottom row')
        self.change('append',name='New column')
        trash = self.store.delete_row(None,'',4)
        self.store.restore_trash(trash)
        self.assertEqual(self.store.cell((None,'',4,'Reference'))['plaintext_content'],'new bottom row')
        book = load_workbook(BytesIO(workbook_bytes(self.store)));self.addCleanup(book.close)
        self.assertEqual(list(book['Notes'].values)[0],('Reference','Observații','Word','New column'))
        self.assertEqual(list(book['Notes'].values)[-1][0],'new bottom row')

    def test_permanent_delete_purges_active_trashed_history_snapshots_and_template(self):
        column = self.store.column_definitions()[1]
        key = (None,'',2,'Observații')
        self.store.save_cell(key,0,[{'insert':'UNIQUE_DELETED_CONTENT\n'}])
        self.store.append_plain_row('retained new row')
        trash = self.store.delete_row(None,'',2)
        unrelated = self.store.cell((None,'',1,'Cuvânt'))
        self.store.save_cell((None,'',1,'Cuvânt'),unrelated['revision'],[{'insert':'retained edit\n'}])
        history_id = self.store.edit_history()[0]['id']
        self.change('delete',column_id=column['id'],actor={'name':'Column editor'})
        self.assertEqual(self.store.connection.execute('SELECT count(*) FROM cells WHERE column_id=?',(column['id'],)).fetchone()[0],0)
        history = self.store.edit_history(include_sessions=True)
        self.assertNotIn('UNIQUE_DELETED_CONTENT',json.dumps(history))
        self.assertNotIn('line one',json.dumps(history))
        self.assertNotIn('=SUM',json.dumps(history))
        self.assertTrue(any(h['id']==history_id for h in history))
        audit = next(h for h in history if h['action']=='delete_column')
        self.assertEqual(audit['column_name'],'Observații');self.assertEqual(audit['editor_name'],'Column editor')
        self.assertIsNone(audit['before_json']);self.assertIsNone(audit['after_json'])
        self.store.restore_trash(trash)
        self.assertIsNone(self.store.cell(key)['column_id'])
        self.assertNotIn('UNIQUE_DELETED_CONTENT',json.dumps(admin_data.trash_detail(self.store,trash)))
        template = self.store.connection.execute('SELECT workbook FROM dataset').fetchone()[0]
        for payload in (template,workbook_bytes(self.store)):
            with ZipFile(BytesIO(payload)) as archive:
                all_parts = b''.join(archive.read(n) for n in archive.namelist())
                self.assertNotIn(b'UNIQUE_DELETED_CONTENT',all_parts)
                self.assertNotIn(b'line one',all_parts)
                self.assertNotIn(b'=SUM',all_parts)
        self.assertEqual(self.source.read_bytes(),self.original)
        self.assertEqual(self.store.connection.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_deleted_column_id_is_never_reused_and_stale_tokens_are_rejected(self):
        column = self.store.column_definitions()[-1]
        cell = self.store.cell((None,'',1,column['name']))
        old_version = self.store.structure_version()
        self.change('delete',column_id=column['id'])
        self.change('append',name=column['name'])
        self.assertGreater(self.store.column_definitions()[-1]['id'],column['id'])
        with self.assertRaises(EditConflict): self.store.cell_key(cell['row_id'],cell['column_id'])
        with self.assertRaises(EditConflict): self.store.change_plain_columns('append',old_version,name='stale')

    def test_deletion_scrubs_new_row_and_restore_snapshots_and_column_audits(self):
        self.change('append',name='Temporary')
        column=self.store.column_definitions()[-1]
        self.change('rename',column_id=column['id'],name='Temporary renamed')
        self.store.append_plain_row('APPENDED_SECRET')
        first=self.store.column_definitions()[0]
        trash=self.store.delete_row(None,'',4)
        self.store.restore_trash(trash)
        self.change('delete',column_id=first['id'])
        events=self.store.edit_history()
        self.assertTrue(any(e['action']=='add_row' for e in events))
        self.assertTrue(any(e['action']=='restore_trash' for e in events))
        self.assertNotIn('APPENDED_SECRET',json.dumps(events))
        self.change('delete',column_id=column['id'])
        self.assertFalse(any(e['action'] in ('append_column','rename_column') for e in self.store.edit_history()))

    def test_shared_strings_comments_and_old_template_are_purged_but_other_sheet_survives(self):
        # Supply shared strings as Excel often does, rather than openpyxl's
        # inline strings. One unused string is shared by the selected sheet;
        # another belongs to an unrelated sheet and must remain intact.
        ns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
        payload=BytesIO()
        with ZipFile(BytesIO(self.original)) as archive, ZipFile(payload,'w') as output:
            selected=_worksheet_part(archive,'Notes');other=_worksheet_part(archive,'Unrelated')
            for member in archive.infolist():
                data=archive.read(member.filename)
                if member.filename in (selected,other):
                    sheet=ET.fromstring(data)
                    cell=next(c for c in sheet.iter(f'{{{ns}}}c') if c.get('r')==('C2' if member.filename==selected else 'A1'))
                    for child in list(cell):cell.remove(child)
                    cell.set('t','s');ET.SubElement(cell,f'{{{ns}}}v').text='0' if member.filename==selected else '1'
                    data=ET.tostring(sheet)
                if member.filename=='[Content_Types].xml':
                    types=ET.fromstring(data)
                    ET.SubElement(types,'{http://schemas.openxmlformats.org/package/2006/content-types}Override',
                        PartName='/xl/sharedStrings.xml',ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml')
                    data=ET.tostring(types)
                output.writestr(member,data)
            output.writestr('xl/sharedStrings.xml',f'<sst xmlns="{ns}" count="2" uniqueCount="2"><si><t>SHARED_SECRET</t></si><si><t>Unrelated original</t></si></sst>')
        path=self.root/'shared.xlsx';path.write_bytes(payload.getvalue())
        store=LexiconDB(self.root/'shared.sqlite3',path,collection_type='plain');self.addCleanup(store.close)
        self.assertEqual(store.cell((None,'',1,'Observații'))['plaintext_content'],'SHARED_SECRET')
        # Even a retained original template must be cleaned at deletion time.
        store.connection.execute('UPDATE dataset SET workbook=?',(payload.getvalue(),))
        identifier=next(c['id'] for c in store.column_definitions() if c['name']=='Observații')
        store.change_plain_columns('delete',store.structure_version(),column_id=identifier)
        template=store.connection.execute('SELECT workbook FROM dataset').fetchone()[0]
        for data in (template,workbook_bytes(store)):
            with ZipFile(BytesIO(data)) as archive:
                self.assertNotIn(b'SHARED_SECRET',b''.join(archive.read(n) for n in archive.namelist()))
            book=load_workbook(BytesIO(data))
            if data == template:
                self.assertEqual(book['Unrelated']['A1'].value, 'Unrelated original')
            else:
                self.assertEqual(book.sheetnames, ['Notes'])
                self.assertEqual(book['Notes']['A2'].value, 'café')
            book.close()

    def test_active_edit_blocks_every_column_operation_across_connections(self):
        peer = LexiconDB(self.store.path);self.addCleanup(peer.close)
        key = (None,'',1,'Cuvânt'); cell = self.store.cell(key)
        actor = {'name':'Other editor','session_id':'lease-test'}
        edit = peer.begin_cell_edit(key,cell['revision'],cell['generation'],actor)
        for operation in ('append','rename','reorder','delete'):
            with self.subTest(operation=operation), self.assertRaises(EditBusy):
                self.change(operation,name='new',column_id=cell['column_id'],order=[c['id'] for c in self.store.column_definitions()])
        peer.finish_cell_edit(edit['lease'],actor,'cancelled')
        self.change('rename',column_id=cell['column_id'],name='Changed')
        with self.assertRaises(EditConflict):
            peer.begin_cell_edit((None,'',1,'Changed'),cell['revision'],cell['generation'],actor)

    def test_column_deletion_is_atomic_on_template_or_database_failure(self):
        column = self.store.column_definitions()[1]
        before = self.store.export_snapshot(); history = self.store.edit_history();version=self.store.content_version()
        with patch('plain_table.plain_workbook_bytes',side_effect=ValueError('template failure')):
            with self.assertRaisesRegex(ValueError,'template failure'): self.change('delete',column_id=column['id'])
        self.assertEqual(self.store.export_snapshot(),before)
        self.assertEqual(self.store.edit_history(),history)
        self.assertEqual(self.store.content_version(),version)
        self.store.connection.execute("CREATE TRIGGER reject_column_delete BEFORE DELETE ON column_definitions BEGIN SELECT RAISE(ABORT,'test failure'); END")
        with self.assertRaises(sqlite3.IntegrityError): self.change('delete',column_id=column['id'])
        self.assertEqual(self.store.export_snapshot(),before)

    def test_empty_create_column_validation_and_last_column_deletion(self):
        empty = LexiconDB(':memory:',create_empty=True,collection_type='plain');self.addCleanup(empty.close)
        for name in ('',' ','a\x00b'):
            with self.assertRaises(ValueError): empty.change_plain_columns('append',0,name=name)
        with self.assertRaises(ValueError): empty.change_plain_columns('append',0,name='Cuvânt')
        identifier = empty.column_definitions()[0]['id']
        empty.change_plain_columns('delete',0,column_id=identifier)
        with self.assertRaises(ValueError): empty.append_plain_row('text')
        empty.change_plain_columns('append',1,name='New')
        empty.append_plain_row('restored workflow')
        self.assertEqual(len(empty.plain_rows()[0]),1)

    def test_mixed_export_uses_database_order_and_cleanup_rejects_plain(self):
        etymon = LexiconDB(':memory:',create_empty=True);self.addCleanup(etymon.close)
        etymon.add_etymon('etymon word')
        payload = combined_workbook_bytes([('Plain',self.store),('Etymon',etymon)])
        book = load_workbook(BytesIO(payload));self.addCleanup(book.close)
        self.assertEqual(book.sheetnames,['Plain','Etymon'])
        self.assertEqual(book['Plain']['A2'].value,'café')
        self.assertIsNone(book['Plain']['B3'].value)
        self.assertNotEqual(book['Plain']['B3'].data_type,'f')
        with self.assertRaisesRegex(ValueError,'not an etymon'): normalize_database(Path(self.store.path))

    def test_cli_plain_import_reports_formula_coordinates_and_can_reopen_without_source(self):
        output, warnings = StringIO(), StringIO()
        path=self.root/'cli-catalog.sqlite3'
        with redirect_stdout(output),redirect_stderr(warnings):
            self.assertEqual(manage_collections(['--catalog',str(path),'create','CLI notes','--type','plain','--workbook',str(self.source)]),0)
        self.assertIn('Notes!C4: =SUM(A1:A2)',warnings.getvalue())
        catalog=CollectionCatalog(path);self.addCleanup(catalog.close)
        entry=catalog.collections()[0]
        self.source.unlink()
        app=create_app(database_path=entry['database_path'],test_config={'TESTING':True})
        self.addCleanup(app.extensions['lexicon_store'].close)
        self.addCleanup(app.extensions['access_control'].close)
        self.assertEqual(Page(app.test_client().get('/')).payload['collection_type'],'plain')

    def test_schema_seven_upgrade_preserves_real_old_constraints_and_records(self):
        path = self.root/'legacy.sqlite3'
        book=Workbook();book.active.append(['Label','LIMBA FRANCEZĂ']);book.active.append(['ETIMON/ CORESPONDENTE ROMANICE','retained'])
        buffer=BytesIO();book.save(buffer);book.close()
        old=LexiconDB.__new__(LexiconDB);old._lock=RLock()
        old.connection=sqlite3.connect(path,isolation_level=None);old.connection.row_factory=sqlite3.Row
        from config import ROW_BACKGROUND_COLORS
        old._initialize(excel_to_dataframe(BytesIO(buffer.getvalue())),buffer.getvalue(),'legacy.xlsx','',ROW_BACKGROUND_COLORS,None)
        old.connection.execute('ALTER TABLE dataset ADD COLUMN content_revision INTEGER NOT NULL DEFAULT 0')
        old.connection.execute('UPDATE dataset SET schema_version=7')
        before = [tuple(r) for r in old.connection.execute('SELECT * FROM cells')]
        identity=old.connection.execute('SELECT id FROM dataset').fetchone()[0];old.connection.close()
        # A failure after copying tables must leave the entire old schema intact.
        with patch.object(LexiconDB,'_history_indexes',side_effect=sqlite3.OperationalError('index failure')):
            with self.assertRaisesRegex(sqlite3.OperationalError,'index failure'):
                LexiconDB(path)
        with closing(sqlite3.connect(path)) as original:
            self.assertEqual(original.execute('SELECT schema_version FROM dataset').fetchone()[0],7)
            self.assertNotIn('collection_type',{r[1] for r in original.execute('PRAGMA table_info(dataset)')})
            self.assertFalse(original.execute("SELECT name FROM sqlite_master WHERE name LIKE '%_new'").fetchall())
        migrated=LexiconDB(path);self.addCleanup(migrated.close)
        self.assertFalse(migrated.is_plain);self.assertEqual(migrated.metadata['schema_version'],8)
        self.assertEqual(migrated.metadata['id'],identity)
        self.assertEqual([tuple(r) for r in migrated.connection.execute('SELECT * FROM cells')],before)
        book=load_workbook(BytesIO(workbook_bytes(migrated)));self.addCleanup(book.close)
        self.assertEqual(book.active['B2'].value,'retained')
        self.assertEqual(migrated.connection.execute('PRAGMA foreign_key_check').fetchall(),[])
        migrated.save_cell((1,'ETIMON/ CORESPONDENTE ROMANICE',1,'LIMBA FRANCEZĂ'),0,[{'insert':'still editable\n'}])


class PlainHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Password hashing is shared; each test still creates isolated storage.
        from werkzeug.security import generate_password_hash
        cls.password = 'temporary plain table password'
        cls.password_hash = generate_password_hash(cls.password)

    def setUp(self):
        directory=TemporaryDirectory();self.addCleanup(directory.cleanup);self.root=Path(directory.name)
        catalog=CollectionCatalog(self.root/'catalog.sqlite3')
        entry=catalog.create('Notes',collection_type='plain');store=catalog.store(entry['id'])
        store.append_plain_row('café');store.append_plain_row('berretta');catalog.close()
        self.app=create_app(catalog_path=self.root/'catalog.sqlite3',test_config={'TESTING':True,'SECRET_KEY':'plain-http','DEFAULT_UI_LANGUAGE':'en'})
        self.catalog=self.app.extensions['collection_catalog'];self.addCleanup(self.catalog.close)
        self.access=self.app.extensions['access_control'];self.addCleanup(self.access.close)
        self.client=self.app.test_client();self.url=f"/collections/{entry['id']}/";self.store=self.catalog.store(entry['id'])
        with patch('access_control.generate_password_hash',return_value=self.password_hash):
            self.access.set_edit_password(self.password);self.access.set_admin_password(self.password)
        self.payload=Page(self.client.get(self.url)).payload

    def edit(self):
        self.client.post('/auth/login',json={'name':'Ana','password':self.password},headers={'X-CSRF-Token':self.payload['csrf']})
        self.headers={'X-CSRF-Token':self.payload['csrf']}
        self.client.post(self.payload['urls']['mode'],json={'edit_mode':True},headers=self.headers)
        self.payload=Page(self.client.get(self.url)).payload
        self.headers['X-Editor-Session']=self.payload['auth']['identity']

    def test_workspace_search_html_fallback_and_language(self):
        self.assertEqual(self.payload['collection_type'],'plain')
        self.assertEqual(len(self.payload['rows']),2)
        searched=Page(self.client.get(self.url+'?search=1&q=cafe')).payload
        self.assertEqual(len(searched['rows']),1)
        self.assertIn('<mark',next(iter(searched['rows'][0]['highlights'].values())))
        self.assertIsNotNone(searched['first_match'])
        self.assertEqual(len(Page(self.client.get(self.url+'?search=1&q=^ber.*a$&regex=1')).payload['rows']),1)
        response=self.client.get(self.url+'?reset=1',headers={'X-Interface-Language':'ro'})
        self.assertIn('Rânduri în colecție:',response.text)
        self.assertIn('class="etimon-table"',response.text)
        self.assertNotIn('id="results-panel"',response.text)

    def test_auth_csrf_lease_attribution_and_stale_column_forms(self):
        path=self.payload['urls']['columns']
        self.assertEqual(self.client.post(path,json={},headers={'X-CSRF-Token':self.payload['csrf']}).status_code,401)
        self.edit()
        body={'operation':'append','name':'Notes','version':self.payload['structure_version'],'content_version':self.payload['content_version']}
        self.assertEqual(self.client.post(path,json=body).status_code,403)
        self.assertEqual(self.client.post(path,json=body,headers={**self.headers,'X-Editor-Session':'stale'}).status_code,409)
        self.assertEqual(self.client.post(path,json=body,headers=self.headers).status_code,200)
        self.assertEqual(self.client.post(path,json=body,headers=self.headers).status_code,409)
        self.assertEqual(self.client.post(self.payload['urls']['rows'],json={'text':'stale row','version':body['version']},headers=self.headers).status_code,409)
        self.assertEqual(self.client.post(self.payload['urls']['rows'],json={'text':'valid row','version':body['version']+1},headers=self.headers).status_code,201)
        self.payload=Page(self.client.get(self.url)).payload
        field=self.payload['columns'][0]['field']
        self.assertEqual(save_edit(self.client,self.payload,[{'insert':'saved word\n'}],field=field).status_code,200)
        history=self.store.edit_history()
        self.assertEqual(history[0]['editor_name'],'Ana')
        stale={'operation':'delete','column_id':self.payload['columns'][0]['id'],'version':self.payload['structure_version'],
               'content_version':self.payload['content_version'],'confirmation':'DELETE'}
        self.assertEqual(self.client.post(path,json=stale,headers=self.headers).status_code,409)

    def test_row_deletion_restore_and_live_structure_version(self):
        self.edit();before=self.payload['content_version']
        response=self.client.post(self.payload['urls']['trash'],json={'token':self.payload['rows'][0]['delete_token'],'confirmation':'DELETE'},headers=self.headers)
        self.assertEqual(response.status_code,200)
        trash=response.json['trash_id'];self.assertEqual(len(Page(self.client.get(self.url)).payload['rows']),1)
        self.store.restore_trash(trash)
        self.assertEqual(len(Page(self.client.get(self.url)).payload['rows']),2)
        self.assertNotEqual(self.client.get(self.payload['urls']['changes']).json['version'],before)
        self.assertFalse(admin_data.trash_detail(self.store,trash)['parent_deleted'])

    def test_admin_restores_last_plain_row_after_column_deletion_without_resurrection(self):
        self.edit()
        for row in self.payload['rows']:
            self.store.delete_row(None,'',row['label_number'])
        column=self.store.column_definitions()[0]
        self.store.change_plain_columns('delete',0,column_id=column['id'])
        self.store.change_plain_columns('append',1,name='Replacement')
        csrf=Inputs(self.client.get('/admin/login')).values['csrf_token']
        self.client.post('/admin/login',data={'csrf_token':csrf,'name':'Admin','password':self.password})
        with self.client.session_transaction() as state:csrf=state['admin_csrf']
        item=self.store.list_trash()[0]
        restore=f"/admin/collections/{self.store.metadata['id']}/trash/{item['id']}/restore"
        response=self.client.get(restore)
        self.assertEqual(response.status_code,200)
        self.assertNotIn('etymon</',response.text)
        self.assertNotIn('None ·',response.text)
        target=Inputs(response).values['target']
        response=self.client.post(restore,data={'csrf_token':csrf,'target':target})
        self.assertEqual(response.status_code,303)
        self.assertEqual(len(self.store.plain_rows()[0]),1)
        self.assertEqual(self.store.plain_rows()[1],{})

    def test_admin_no_js_create_and_nonblocking_formula_review(self):
        csrf=Inputs(self.client.get('/admin/login')).values['csrf_token']
        response=self.client.post('/admin/login',data={'csrf_token':csrf,'name':'Administrator','password':self.password})
        self.assertEqual(response.status_code,303)
        with self.client.session_transaction() as state: csrf=state['admin_csrf']
        response=self.client.post('/admin/collections/new',data={'csrf_token':csrf,'name':'New plain','collection_type':'plain'})
        self.assertEqual(response.status_code,303)
        new=next(e for e in self.catalog.collections() if e['name']=='New plain')
        self.assertTrue(self.catalog.store(new['id']).is_plain)
        book=Workbook();book.active.title='Formulas';book.active.append(['Word','Note']);book.active.append(['text','=1+1'])
        later=book.create_sheet('Later');later.append(['Word','Note']);later.append(['other','=2+2'])
        output=BytesIO();book.save(output);book.close()
        response=self.client.post('/admin/collections/import',data={'csrf_token':csrf,'workbook':(BytesIO(output.getvalue()),'formula.xlsx')})
        self.assertEqual(response.status_code,303);review=response.location
        form={'csrf_token':csrf,'sheet':'Formulas','name':'Imported plain','collection_type':'plain','action':'import'}
        response=self.client.get(review)
        self.assertIn('Later!B2: =2+2',response.text)
        self.assertIn('Formulas!B2: =1+1',response.text)
        response=self.client.post(review,data={**form,'action':'review'})
        self.assertEqual(response.status_code,200)
        self.assertIn('Formulas!B2: =1+1',response.text)
        self.assertFalse(any(e['name']=='Imported plain' for e in self.catalog.collections()))
        response=self.client.post(review,data=form)
        self.assertEqual(response.status_code,303)
        entry=next(e for e in self.catalog.collections() if e['name']=='Imported plain')
        self.assertTrue(self.catalog.store(entry['id']).is_plain)
        for suffix in ('trash','history','editors'):
            self.assertEqual(self.client.get(f"/admin/collections/{entry['id']}/{suffix}").status_code,200)


if __name__ == '__main__':
    unittest.main()
