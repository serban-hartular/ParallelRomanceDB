"""Read-only audit for etymons with multiple etymon-category rows.

Run against collection DB paths or --catalog PATH --all/--collection NAME.
No app startup, schema migration, repair, or workbook import is performed.
The server can remain running; each collection is read in a SQLite snapshot.
"""

import argparse
from collections import defaultdict
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import quote, urlencode, urlsplit


@contextmanager
def read_database(path):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError(f'Database does not exist: {path}')
    # Do not use immutable=1: the running server may have committed WAL data.
    connection = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute('PRAGMA query_only=ON')
        connection.execute('BEGIN')
        yield connection
    finally:
        connection.close()


def targets(args):
    if args.database:
        if args.catalog or args.all or args.collection:
            raise ValueError('Use database paths OR --catalog with --all/--collection.')
        return [{'path': path, 'name': None, 'id': None}
                for path in dict.fromkeys(p.resolve() for p in args.database)]
    if not args.catalog or bool(args.all) == bool(args.collection):
        raise ValueError('Provide database path(s), or --catalog PATH with --all or --collection NAME_OR_ID.')
    with read_database(args.catalog) as db:
        fields = {r['name'] for r in db.execute('PRAGMA table_info(collections)')}
        if not {'id', 'name', 'database_path'} <= fields:
            raise ValueError(f'Not a collection catalog: {args.catalog}')
        condition = ' WHERE deleted_at IS NULL' if 'deleted_at' in fields else ''
        entries = [dict(r) for r in db.execute('SELECT id,name,database_path FROM collections' + condition + ' ORDER BY name,id')]
    selected = entries if args.all else []
    for selector in args.collection or []:
        matches = [e for e in entries if selector in (e['id'], e['name'])]
        if len(matches) != 1:
            raise ValueError(f'Expected one active collection matching {selector!r}; found {len(matches)}.')
        if matches[0] not in selected:
            selected.append(matches[0])
    # An empty catalog is a successful audit with nothing to inspect.
    return [{'path': Path(e['database_path']).resolve(), 'name': e['name'], 'id': e['id']} for e in selected]


def website_base(value):
    if value is None:
        return None
    parts = urlsplit(value)
    if (parts.scheme not in ('http', 'https') or not parts.netloc or
            parts.username is not None or parts.password is not None or
            parts.query or parts.fragment or any(ord(c) < 33 for c in value)):
        raise ValueError('--base-url must be an HTTP(S) website URL without credentials, query, or fragment.')
    return value.rstrip('/') + '/'


def preview(text):
    text = re.sub(r'\s+', ' ', text).strip()
    return text if len(text) <= 120 else text[:119] + '…'


def audit_database(path, *, name=None, collection_id=None, base_url=None):
    path = Path(path).resolve()
    with read_database(path) as db:
        tables = {r['name'] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'dataset' not in tables:
            raise ValueError(f'Not a collection database: {path}')
        fields = {r['name'] for r in db.execute('PRAGMA table_info(dataset)')}
        if not {'id', 'schema_version', 'sheet_name'} <= fields:
            raise ValueError(f'Collection dataset schema is incomplete: {path}')
        # The source workbook blob is not needed for this audit.
        selection = 'id,schema_version,sheet_name' + (',collection_type' if 'collection_type' in fields else '')
        metadata = db.execute('SELECT ' + selection + ' FROM dataset').fetchall()
        if len(metadata) != 1:
            raise ValueError(f'Expected one dataset record: {path}')
        dataset = dict(metadata[0])
        if dataset.get('schema_version') not in (7, 8):
            raise ValueError(f'Unsupported collection schema {dataset.get("schema_version")!r}: {path}; no migration performed.')
        result = {'collection': name or dataset['sheet_name'], 'collection_id': collection_id or dataset['id'],
                  'database': str(path), 'sheet': dataset['sheet_name'], 'status': 'checked',
                  'etymons': 0, 'implicit_empty_markers': 0, 'findings': []}
        if dataset.get('collection_type', 'etymon') == 'plain':
            result['status'] = 'skipped_plain'
            return result
        required = {'etymons', 'row_metadata', 'row_types', 'column_definitions', 'cells', 'trash'}
        if not required <= tables:
            raise ValueError(f'Collection schema is incomplete: {path}')
        markers = db.execute('SELECT id FROM row_types WHERE is_etymon=1').fetchall()
        if len(markers) != 1:
            raise ValueError(f'Expected exactly one etymon row-type definition: {path}')
        marker_type = markers[0]['id']
        etymons = [dict(r) for r in db.execute('''SELECT id,source_row FROM etymons e
            WHERE NOT EXISTS (SELECT 1 FROM trash t WHERE t.etimon_number=e.id
                AND t.kind='etymon' AND t.restored_at IS NULL) ORDER BY e.id''')]
        groups = defaultdict(list)
        for row in db.execute('''SELECT id,etimon_number,label,label_number,sheet_row,source_row
                FROM row_metadata WHERE row_type_id=? AND trash_id IS NULL ORDER BY sheet_row,id''', (marker_type,)):
            groups[row['etimon_number']].append(dict(row))
        columns = [dict(c) for c in db.execute('SELECT id,name,title_priority FROM column_definitions ORDER BY display_order,id')]
        column_names = {c['id']: c['name'] for c in columns}
        column_order = {c['id']: i for i, c in enumerate(columns)}
        title_columns = sorted((c for c in columns if c['title_priority'] is not None),
                               key=lambda c: (c['title_priority'], c['id']))
        result['etymons'] = len(etymons)
        for etymon in etymons:
            number = etymon['id']
            rows = groups[number]
            # An imported marker with no populated language cells has no stored
            # data row. Its source marker still exists in the etymons table.
            if not rows and etymon['source_row'] is not None:
                result['implicit_empty_markers'] += 1
                continue
            if len(rows) == 1:
                continue
            records = [dict(c) for c in db.execute('''SELECT c.id,c.row_id,c.column_id,c.plaintext_content
                FROM cells c JOIN row_metadata r ON r.id=c.row_id
                WHERE r.etimon_number=? AND r.row_type_id=? AND r.trash_id IS NULL
                ORDER BY r.label_number,c.id''', (number, marker_type))]
            form = 'No language form'
            for column in title_columns:
                candidate = next((c['plaintext_content'].strip() for c in records
                                  if c['column_id'] == column['id'] and c['plaintext_content'].strip()), '')
                if candidate:
                    first_line = next(line.strip() for line in candidate.splitlines() if line.strip())
                    form = re.split(r',|\s{2,}', first_line, maxsplit=1)[0].strip() or first_line
                    break
            finding = {'etymon': number, 'title': form, 'marker_rows': len(rows),
                       'kind': 'multiple_etymon_rows' if rows else 'missing_etymon_row', 'rows': rows}
            row_cells = defaultdict(list)
            for cell in records:
                if cell['plaintext_content'].strip():
                    row_cells[cell['row_id']].append(cell)
            for row in rows:
                row['cells'] = [{'id': c['id'], 'column': column_names[c['column_id']], 'preview': preview(c['plaintext_content'])}
                                for c in sorted(row_cells[row['id']], key=lambda c: column_order[c['column_id']])]
            if base_url:
                finding['url'] = (base_url + 'collections/' + quote(str(result['collection_id']), safe='') + '/?' +
                                  urlencode({'reset': 1, 'etimon': number, 'plaintext': 0}))
            result['findings'].append(finding)
        return result


def print_report(report):
    for collection in report['collections']:
        print(f"\n{collection['collection']} ({collection['collection_id']})")
        if collection['status'] == 'skipped_plain':
            print('  Skipped: plain table.')
            continue
        print(f"  {collection['etymons']} active etymon(s); {len(collection['findings'])} finding(s).")
        for finding in collection['findings']:
            print(f"  Etymon {finding['etymon']}: {json.dumps(finding['title'], ensure_ascii=False)} — {finding['marker_rows']} etymon rows")
            if finding.get('url'):
                print('    ' + finding['url'])
            for row in finding['rows']:
                source = f"original worksheet row {row['source_row']}" if row['source_row'] is not None else 'added in app'
                print(f"    Row ID {row['id']}, category #{row['label_number']}, stored sheet position {row['sheet_row']}; {source}")
                for cell in row['cells']:
                    print(f"      {cell['column']} (cell ID {cell['id']}): {json.dumps(cell['preview'], ensure_ascii=False)}")
        if collection['implicit_empty_markers']:
            print(f"  {collection['implicit_empty_markers']} empty imported marker(s) have no stored data row; accepted.")
    for error in report['errors']:
        print(f"ERROR: {error['collection']}: {error['message']}")
    findings = sum(len(c['findings']) for c in report['collections'])
    print(f"\nTotal: {findings} finding(s); {len(report['errors'])} error(s). No data changed.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path, nargs='*')
    parser.add_argument('--catalog', type=Path)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--all', action='store_true', help='All active catalog collections; plain tables are skipped.')
    selection.add_argument('--collection', action='append', help='Active collection name or UUID; repeatable.')
    parser.add_argument('--base-url', help='Website URL for browser links; no credentials required.')
    parser.add_argument('--json', action='store_true', help='Structured output instead of the terminal report.')
    args = parser.parse_args(argv)
    try:
        base_url = website_base(args.base_url)
        selected = targets(args)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(2, f'Error: {error}\n')
    report = {'collections': [], 'errors': []}
    for target in selected:
        try:
            report['collections'].append(audit_database(target['path'], name=target['name'],
                collection_id=target['id'], base_url=base_url))
        except (OSError, ValueError, sqlite3.Error, KeyError) as error:
            report['errors'].append({'collection': target['name'] or str(target['path']), 'message': str(error)})
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_report(report)
    # Findings are data to review, not a failed audit. A partial/failed audit must
    # be distinguishable from a clean report in shell scripts.
    return 2 if report['errors'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
