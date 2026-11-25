"""Plain-sheet import, row/column operations, and text-only worksheet packages."""

from io import BytesIO
import json
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from cell_editing import render_delta
from extract_sheet import _cell_to_html, _color_resolver
from i18n import gettext as _
from text_normalization import remove_diacritics

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'


def header_name(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 200 or any((ord(c) < 32 and c not in '\t\r\n') or ord(c) == 127 for c in value):
        raise ValueError(_('Use a nonblank column header of at most 200 characters.'))
    return value


def read_plain(source, sheet_name=None):
    book = load_workbook(source, rich_text=True, data_only=False)
    try:
        sheet = book[sheet_name] if sheet_name else book.worksheets[0]
        if sheet.merged_cells.ranges:
            raise ValueError(_('Plain tables cannot contain merged cells: {sheet}.', sheet=sheet.title))
        resolve = _color_resolver(book)
        columns, names, warnings = [], set(), []
        for cell in sheet[1]:
            if cell.value is None or not str(cell.value).strip():
                continue
            name = header_name(str(cell.value))
            if name in names:
                raise ValueError(_('Duplicate column header: {name}.', name=name))
            names.add(name)
            columns.append({'name':name, 'sheet_column':cell.column, 'header_html':_cell_to_html(cell, resolve)})
        if not columns:
            raise ValueError(_('The plain table needs at least one headed column.'))
        rows = []
        for number in range(2, sheet.max_row + 1):
            cells = [sheet.cell(number, column['sheet_column']) for column in columns]
            if not any(cell.value is not None and str(cell.value) != '' for cell in cells):
                continue
            rows.append({'source_row':number, 'cells':[
                {'content':_cell_to_html(cell, resolve) if cell.value is not None else '',
                 'plaintext_content':str(cell.value) if cell.value is not None else ''}
                for cell in cells]})
        # Warn for formulas in headers and ignored/unheaded columns too.
        for row in sheet:
            for cell in row:
                if cell.data_type == 'f':
                    warnings.append(f'{sheet.title}!{cell.coordinate}: {cell.value}')
        return {'sheet_name':sheet.title, 'columns':columns, 'rows':rows, 'warnings':warnings}
    finally:
        book.close()


def formula_warnings(source, sheet_names):
    """Show every sheet's coordinates before an HTML import can be submitted.

    Reading formula XML avoids evaluating formulas or iterating huge empty
    worksheet grids. Shared-formula followers still receive coordinate warnings.
    """
    from excel_export import _worksheet_part
    warnings = []
    with ZipFile(source) as archive:
        for title in sheet_names:
            sheet = ET.fromstring(archive.read(_worksheet_part(archive,title)))
            for cell in sheet.iter(f'{{{NS}}}c'):
                formula = cell.find(f'{{{NS}}}f')
                if formula is not None:
                    expression = ': ='+formula.text if formula.text else ''
                    warnings.append(f"{title}!{cell.get('r')}{expression}")
    return warnings


def worksheet_xml(snapshot, *, empty=False, text_style=None):
    """All cells are inline text, including blanks and strings beginning '='."""
    from excel_export import html_to_rich_text, _rich_text_tree
    root = ET.Element('worksheet', xmlns=NS)
    columns = sorted(snapshot['columns'], key=lambda c:(c['display_order'],c['id']))
    rows = [] if empty else [r for r in snapshot['rows'] if r['trash_id'] is None]
    ET.SubElement(root, 'dimension', ref=f'A1:{get_column_letter(max(1,len(columns)))}{len(rows)+1}')
    widths = ET.SubElement(root, 'cols')
    for index in range(1,len(columns)+1):
        ET.SubElement(widths,'col',min=str(index),max=str(index),width='36',customWidth='1')
    data = ET.SubElement(root, 'sheetData')
    def add_row(number, values):
        node = ET.SubElement(data, 'row', r=str(number))
        lines = max((text.count('\n')+1 for text,html in values),default=1)
        if lines > 1:
            node.set('ht',str(min(409,lines*15+4)));node.set('customHeight','1')
        for index, (text, html) in enumerate(values, 1):
            cell = ET.SubElement(node, 'c', r=f'{get_column_letter(index)}{number}', t='inlineStr')
            if text_style is not None:
                cell.set('s',str(text_style))
            if html:
                value = html_to_rich_text(html)
                cell.append(_rich_text_tree(value))
            else:
                string = ET.SubElement(cell, 'is')
                ET.SubElement(string, 't', {'{http://www.w3.org/XML/1998/namespace}space':'preserve'}).text = text
    if not empty:
        add_row(1, [(c['name'], c.get('header_html') or '') for c in columns])
        cells = {(c['row_id'],c['column_id']):c for c in snapshot['cells']}
        for number, row in enumerate(rows, 2):
            add_row(number, [(cells.get((row['id'],c['id']),{}).get('plaintext_content',''),
                              cells.get((row['id'],c['id']),{}).get('content','')) for c in columns])
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def plain_workbook_bytes(snapshot, *, empty=False):
    from excel_export import _worksheet_part
    template = snapshot['dataset']['workbook']
    output = BytesIO()
    with ZipFile(BytesIO(template)) as source:
        part = _worksheet_part(source, snapshot['dataset']['sheet_name'])
        styles = ET.fromstring(source.read('xl/styles.xml'))
        formats = styles.find(f'{{{NS}}}cellXfs')
        text_style = next((i for i,style in enumerate(formats)
            if style.get('numFmtId')=='49' and style.get('fillId')=='0'
            and style.find(f'{{{NS}}}alignment') is not None
            and style.find(f'{{{NS}}}alignment').get('wrapText')=='1'),None)
        replacements = {}
        if text_style is None:
            text_style = len(formats)
            style = ET.SubElement(formats,f'{{{NS}}}xf',numFmtId='49',fontId='0',fillId='0',borderId='0',xfId='0',applyAlignment='1')
            ET.SubElement(style,f'{{{NS}}}alignment',wrapText='1',vertical='top')
            formats.set('count',str(len(formats)))
            replacements['xl/styles.xml'] = ET.tostring(styles,encoding='utf-8',xml_declaration=True)
        replacements[part] = worksheet_xml(snapshot, empty=empty,text_style=text_style)
        # Selected-sheet relationships may contain comments or external links.
        # The new sheet uses none of them. Remove exclusively owned parts while
        # keeping every dependency used by another worksheet/package component.
        import posixpath
        def relpath(name):
            folder, base = posixpath.split(name)
            return posixpath.join(folder, '_rels', base+'.rels')
        def targets(name):
            path = relpath(name)
            if path not in source.namelist():
                return []
            return [posixpath.normpath(r.attrib['Target'].lstrip('/') if r.attrib['Target'].startswith('/')
                    else posixpath.join(posixpath.dirname(name),r.attrib['Target']))
                    for r in ET.fromstring(source.read(path)) if r.attrib.get('TargetMode') != 'External']
        owned, queue = set(), list(targets(part))
        while queue:
            item = queue.pop()
            if item in owned:
                continue
            owned.add(item)
            queue.extend(targets(item))
        protected = set()
        for name in source.namelist():
            if name.endswith('.rels'):
                folder, base = posixpath.split(name)
                owner = posixpath.join(posixpath.dirname(folder),base[:-5])
                if owner != part and owner not in owned:
                    protected.update(targets(owner))
        queue = list(protected)
        while queue:
            owner = queue.pop()
            if owner == part:
                continue  # Its replacement deliberately has no relationships.
            for item in targets(owner):
                if item not in protected:
                    protected.add(item); queue.append(item)
        removed = (owned - protected) | {relpath(part)}
        removed |= {relpath(name) for name in list(removed)}
        # Formula cells are now text; their old calculation-chain entries must
        # not point at cells that have moved or disappeared.
        if 'xl/calcChain.xml' in source.namelist():
            workbook = ET.fromstring(source.read('xl/workbook.xml'))
            sheet_id = next(s.get('sheetId') for s in workbook.find(f'{{{NS}}}sheets')
                            if s.get('name') == snapshot['dataset']['sheet_name'])
            chain = ET.fromstring(source.read('xl/calcChain.xml'))
            current_sheet = None
            for node in list(chain):
                current_sheet = node.get('i',current_sheet)
                if current_sheet == sheet_id:
                    chain.remove(node)
                elif current_sheet is not None:
                    node.set('i',current_sheet)
            replacements['xl/calcChain.xml'] = ET.tostring(chain,encoding='utf-8',xml_declaration=True)
        # Shared strings belonging only to this sheet must not retain purged data.
        if 'xl/sharedStrings.xml' in source.namelist():
            used, references = set(), 0
            for name in source.namelist():
                if name.startswith('xl/worksheets/') and name.endswith('.xml') and name != part:
                    for cell in ET.fromstring(source.read(name)).iter(f'{{{NS}}}c'):
                        value = cell.find(f'{{{NS}}}v')
                        if cell.get('t') == 's' and value is not None:
                            used.add(int(value.text))
                            references += 1
            strings = ET.fromstring(source.read('xl/sharedStrings.xml'))
            for index, node in enumerate(strings):
                if index not in used:
                    node.clear(); ET.SubElement(node, f'{{{NS}}}t').text = ''
            strings.set('count',str(references))
            strings.set('uniqueCount',str(len(strings)))
            replacements['xl/sharedStrings.xml'] = ET.tostring(strings, encoding='utf-8', xml_declaration=True)
        # Remove content-type declarations for detached selected-sheet parts.
        types = ET.fromstring(source.read('[Content_Types].xml'))
        for node in list(types):
            if node.get('PartName','').lstrip('/') in removed:
                types.remove(node)
        replacements['[Content_Types].xml'] = ET.tostring(types, encoding='utf-8', xml_declaration=True)
        with ZipFile(output, 'w') as target:
            target.comment = source.comment
            for member in source.infolist():
                if member.filename not in removed:
                    target.writestr(member, replacements.get(member.filename, source.read(member.filename)))
    return output.getvalue()


class PlainTableMixin:
    @property
    def is_plain(self):
        return self.metadata.get('collection_type') == 'plain'

    def _initialize_plain(self, imported):
        with self.transaction(write=True):
            self.connection.execute('UPDATE dataset SET initial_column_id=NULL, collection_type=\'plain\'')
            self.connection.execute('DELETE FROM column_definitions')
            self.connection.execute('DELETE FROM row_types')
            column_ids = []
            for order, column in enumerate(imported['columns']):
                cursor = self.connection.execute('''INSERT INTO column_definitions
                    (name,display_order,sheet_column,source_name,header_html) VALUES (?,?,?,?,?)''',
                    (column['name'],order,column['sheet_column'],column['name'],column.get('header_html')))
                column_ids.append(cursor.lastrowid)
            for order, row in enumerate(imported['rows'], 2):
                cursor = self.connection.execute('''INSERT INTO row_metadata
                    (label,label_number,sheet_row,source_row) VALUES ('',?,?,?)''', (order-1,order,row['source_row']))
                for column_id, cell in zip(column_ids,row['cells']):
                    self.connection.execute('''INSERT INTO cells
                        (row_id,column_id,content,plaintext_content,nodiacritics_plaintext) VALUES (?,?,?,?,?)''',
                        (cursor.lastrowid,column_id,cell['content'],cell['plaintext_content'],remove_diacritics(cell['plaintext_content'])))
            # Plain templates retain no selected-sheet data, including shared
            # strings/comments/formula caches. Exports rebuild from SQLite.
            snapshot = self._plain_snapshot()
            self.connection.execute('UPDATE dataset SET workbook=?', (plain_workbook_bytes(snapshot, empty=True),))
        self.metadata['collection_type'] = 'plain'

    def _plain_snapshot(self):
        return {'dataset':dict(self.connection.execute('SELECT * FROM dataset').fetchone()),
                'columns':self.column_definitions(),
                'rows':[dict(r) for r in self.connection.execute('SELECT * FROM row_metadata ORDER BY sheet_row')],
                'cells':self._records()}

    def plain_rows(self, matcher=None, columns=()):
        rows = [dict(r) for r in self.connection.execute('SELECT * FROM row_metadata WHERE trash_id IS NULL ORDER BY sheet_row')]
        records = self._records()
        cells = {(c['row_id'],c['column_id']):c for c in records}
        if matcher and matcher.query:
            with matcher.scanning():
                matching = {c['row_id'] for c in records if (not columns or c['column'] in columns) and matcher.matches(c['plaintext_content'] if matcher.diacritics else c['nodiacritics_plaintext'])}
            rows = [r for r in rows if r['id'] in matching]
        return rows, cells

    def append_plain_row(self, text, *, structure_version=None, actor=None):
        from lexicon_db import EditConflict
        if not self.is_plain:
            raise ValueError(_('This operation requires a plain table.'))
        with self.transaction(write=True):
            if structure_version is not None and (type(structure_version) is not int or structure_version != self.structure_version()):
                raise EditConflict(_('The table columns changed. Reload and try again.'))
            columns = self.column_definitions()
            if not columns:
                raise ValueError(_('Add a column before adding a row.'))
            if not isinstance(text,str) or not text.strip():
                raise ValueError(_('Enter text before creating an entry.'))
            position = self.connection.execute('SELECT coalesce(max(sheet_row),1)+1 FROM row_metadata').fetchone()[0]
            number = self.connection.execute('SELECT coalesce(max(label_number),0)+1 FROM row_metadata').fetchone()[0]
            cursor = self.connection.execute("INSERT INTO row_metadata(label,label_number,sheet_row) VALUES ('',?,?)",(number,position))
            html, plain = render_delta([{'insert':text+'\n'}])
            self.connection.execute('''INSERT INTO cells(row_id,column_id,content,plaintext_content,nodiacritics_plaintext,revision)
                VALUES (?,?,?,?,?,1)''',(cursor.lastrowid,columns[0]['id'],html,plain,remove_diacritics(plain)))
            snapshot = self._row_snapshot(None,'',number)
            self._record_edit('add_row',actor,None,row=snapshot['rows'][0],after=snapshot)
            return {'etimon':None,'label':'','label_number':number}

    def structure_version(self):
        return self.connection.execute('SELECT structure_revision FROM dataset').fetchone()[0]

    def change_plain_columns(self, operation, version, *, column_id=None, name=None, order=None, expected_content=None, actor=None):
        from lexicon_db import EditBusy, EditConflict
        if not self.is_plain:
            raise ValueError(_('This operation requires a plain table.'))
        self.expire_edits()
        with self.transaction(write=True):
            self._expire_edits()
            if expected_content is not None and expected_content != self.content_version():
                raise EditConflict(_('The collection content changed. Reload and review the column change again.'))
            if type(version) is not int or version != self.structure_version():
                raise EditConflict(_('The table columns changed. Reload and try again.'))
            if self.connection.execute("SELECT 1 FROM edit_history WHERE status='active' LIMIT 1").fetchone():
                raise EditBusy(_('Close all cell editors in this collection before changing columns.'))
            columns = self.column_definitions()
            column = next((c for c in columns if c['id'] == column_id),None)
            if operation in ('rename','delete') and (type(column_id) is not int or column is None):
                raise EditConflict(_('The table columns changed. Reload and try again.'))
            if operation in ('append','rename'):
                name = header_name(name)
                if any(c['name'] == name and c['id'] != (column_id if operation=='rename' else None) for c in columns):
                    raise ValueError(_('Duplicate column header: {name}.',name=name))
            if operation == 'append':
                position = max((c['sheet_column'] or 0 for c in columns), default=0)+1
                cursor = self.connection.execute('''INSERT INTO column_definitions(name,display_order,sheet_column,source_name)
                    VALUES (?,?,?,?)''',(name,max((c['display_order'] for c in columns),default=-1)+1,position,name))
                column_id = cursor.lastrowid
            elif operation == 'rename':
                self.connection.execute('UPDATE column_definitions SET name=?,header_html=NULL WHERE id=?',(name,column_id))
            elif operation == 'reorder':
                if not isinstance(order,list) or any(type(i) is not int for i in order) or len(order)!=len(columns) or set(order)!={c['id'] for c in columns}:
                    raise ValueError(_('Choose each column exactly once.'))
                for index, identifier in enumerate(order):
                    self.connection.execute('UPDATE column_definitions SET display_order=? WHERE id=?',(index,identifier))
            elif operation == 'delete':
                # Remove cell-specific events, including completed/expired leases.
                self.connection.execute('DELETE FROM edit_history WHERE column_id=? OR cell_id IN (SELECT id FROM cells WHERE column_id=?)',(column_id,column_id))
                for event in self.connection.execute('SELECT id,before_json,after_json FROM edit_history').fetchall():
                    for field in ('before_json','after_json'):
                        if event[field]:
                            snapshot = json.loads(event[field])
                            if isinstance(snapshot,dict) and 'cells' in snapshot:
                                snapshot['cells'] = [c for c in snapshot['cells'] if c.get('column_id') != column_id]
                            self.connection.execute(f'UPDATE edit_history SET {field}=? WHERE id=?',(json.dumps(snapshot,ensure_ascii=False),event['id']))
                self.connection.execute('DELETE FROM cells WHERE column_id=?',(column_id,))
                self.connection.execute('DELETE FROM column_definitions WHERE id=?',(column_id,))
                # A row title may have been derived from the deleted column.
                self.connection.execute("UPDATE trash SET title=''")
                name = column['name']
                template = plain_workbook_bytes(self._plain_snapshot(), empty=True)
                self.connection.execute('UPDATE dataset SET workbook=?',(template,))
            else:
                raise ValueError(_('Unknown column operation.'))
            # Structural audit contains names/order only, never cell contents.
            self._record_edit(operation+'_column',actor,None,column_name=name,
                              column=column_id if operation in ('append','rename') else None)
            self.connection.execute('UPDATE dataset SET structure_revision=structure_revision+1,content_revision=content_revision+1')
            self.connection.execute('UPDATE row_metadata SET generation=generation+1')
            return self.structure_version()
