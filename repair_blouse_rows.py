"""Preview/apply the specific BLOUSE seven-marker-row correction.

N=1 is unchanged; N=2,3 become basic senses 1,2; N=4..7 become semantic
extensions 1..4. Stop the application before --apply. No schema migration.
"""

import argparse
from contextlib import closing
from datetime import datetime, timezone
from html import escape, unescape
from html.parser import HTMLParser
from io import BytesIO
import os
from pathlib import Path
import re
import sqlite3
from xml.dom import minidom
from xml.parsers.expat import ExpatError
from zipfile import ZipFile, BadZipFile

from check_etymon_rows import read_database
from normalize_etymon_colors import _connect, _declarations, ATTRIBUTES, _children, _element, _column
from normalize_formatting import Document, color, _history, _validate
from text_normalization import remove_diacritics


BLACK, BLUE = '#000000', '#0000FF'
REPAIR = 'BLOUSE seven-marker rows v1'


def kind(label):
    return ' '.join(remove_diacritics(label).upper().split())


class Recolor(HTMLParser):
    """Change opening-tag colors only; retain text/entities and other markup."""

    def __init__(self, source, background):
        super().__init__(convert_charrefs=False)
        self.source, self.background = source, background
        self.offsets = [0] + [m.end() for m in re.finditer('\n', source)]
        self.depth, self.edits = 0, []
        self.feed(source)

    def style(self, source, *, outer, fallback=BLACK):
        result, found = [], set()
        for token in _declarations(source):
            name, separator, value = token.partition(':')
            name = name.strip().lower()
            if separator and name == 'color':
                # Preserve pure blue whether written as #00f, rgb(), or 'blue'.
                value = re.sub(r'\s*!important\s*$', '', value.strip(), flags=re.I)
                result.append('color: ' + (BLUE if color(value) == BLUE else BLACK))
                found.add('color')
            elif separator and outer and name in ('background', 'background-color'):
                result.append('background-color: ' + self.background)
                found.add('background')
            else:
                result.append(token)
        if outer:
            if 'color' not in found:
                result.append('color: ' + fallback)
            if 'background' not in found:
                result.append('background-color: ' + self.background)
        return ';'.join(result)

    def handle_starttag(self, tag, attrs):
        outer = self.depth == 0 and tag in ('div', 'p')
        foreground = dict(attrs).get('color')
        fallback = BLUE if foreground and color(foreground) == BLUE else BLACK
        raw = self.get_starttag_text()
        line, column = self.getpos()
        start = self.offsets[line - 1] + column
        has_style = False

        def replace(match):
            nonlocal has_style
            name = match[2].lower()
            value = unescape(match[4][1:-1] if match[4][:1] in ('"', "'") else match[4])
            if name == 'style':
                value = self.style(value, outer=outer, fallback=fallback)
                has_style = True
            elif name == 'color':
                value = BLUE if color(value) == BLUE else BLACK
            elif name == 'bgcolor' and outer:
                value = self.background
            else:
                return match[0]
            return f'{match[1]}{match[2]}{match[3]}"{escape(value, quote=True)}"'

        updated = ATTRIBUTES.sub(replace, raw)
        if outer and not has_style:
            suffix = '/>' if updated.endswith('/>') else '>'
            updated = updated[:-len(suffix)] + f' style="color: {fallback}; background-color: {self.background}"' + suffix
        self.edits.append((start, start + len(raw), updated))
        if tag != 'br':
            self.depth += 1

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag != 'br':
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag != 'br':
            self.depth -= 1


def recolor_content(source, background):
    if not source:
        return source
    document = Document(source)  # Reject unfamiliar/malformed markup atomically.
    parser = Recolor(source, background)
    result = source
    for start, end, updated in reversed(parser.edits):
        result = result[:start] + updated + result[end:]
    children = document.root['children']
    if len(children) != 1 or not isinstance(children[0], dict) or children[0]['tag'] not in ('div', 'p'):
        result = f'<div style="color: {BLACK}; background-color: {background}">' + result + '</div>'
    return result


def template_fills(template, title, rows, columns):
    """Only targeted empty-cell fills; no fonts/text/labels/other sheets changed."""
    from excel_export import _worksheet_part
    with ZipFile(BytesIO(template)) as archive:
        part = _worksheet_part(archive, title)
        sheet = minidom.parseString(archive.read(part))
        styles = minidom.parseString(archive.read('xl/styles.xml'))
        fills = _children(styles.documentElement, 'fills')[0]
        formats = _children(styles.documentElement, 'cellXfs')[0]
        fill_items, format_items = _children(fills, 'fill'), _children(formats, 'xf')
        signatures = {'fill': {n.toxml(): i for i, n in enumerate(fill_items)},
                      'xf': {n.toxml(): i for i, n in enumerate(format_items)}}

        def append(parent, items, node, key):
            text = node.toxml()
            if text not in signatures[key]:
                signatures[key][text] = len(items)
                items.append(node); parent.appendChild(node)
                parent.setAttribute('count', str(len(items)))
            return signatures[key][text]

        source_rows = {int(r.getAttribute('r')): r for r in _children(_children(sheet.documentElement, 'sheetData')[0], 'row')}
        cache = {}
        for row in rows:
            if row['source_row'] is None:
                continue
            number, background = row['source_row'], row['background_color']
            if number not in source_rows:
                raise ValueError(f'Saved template is missing source row {number}.')
            node = source_rows[number]
            cells = {c.getAttribute('r'): c for c in _children(node, 'c')}
            for column in sorted({1} | {c['sheet_column'] for c in columns if c['sheet_column'] is not None}):
                address = f'{_column(column)}{number}'
                cell = cells.get(address)
                if cell is None:
                    cell = _element(sheet, 'c'); cell.setAttribute('r', address)
                    following = next((c for c in _children(node, 'c')
                        if (len(re.match('[A-Z]+', c.getAttribute('r'))[0]), c.getAttribute('r')) >
                           (len(_column(column)), address)), None)
                    node.insertBefore(cell, following)
                original = int(cell.getAttribute('s') or 0)
                key = original, background
                if key not in cache:
                    fill = _element(styles, 'fill'); pattern = _element(styles, 'patternFill')
                    pattern.setAttribute('patternType', 'solid')
                    foreground = _element(styles, 'fgColor'); foreground.setAttribute('rgb', 'FF' + background[1:])
                    pattern.appendChild(foreground); fill.appendChild(pattern)
                    xf = format_items[original].cloneNode(True)
                    xf.setAttribute('fillId', str(append(fills, fill_items, fill, 'fill')))
                    xf.setAttribute('applyFill', '1')
                    cache[key] = append(formats, format_items, xf, 'xf')
                cell.setAttribute('s', str(cache[key]))
        output = BytesIO()
        with ZipFile(output, 'w') as destination:
            destination.comment = archive.comment
            for member in archive.infolist():
                payload = sheet.toxml(encoding='utf-8') if member.filename == part else styles.toxml(encoding='utf-8') if member.filename == 'xl/styles.xml' else archive.read(member.filename)
                destination.writestr(member, payload)
        return output.getvalue()


def backup_database(path, directory):
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    target = directory / f'{path.name}.blouse-rows-backup-{stamp}.sqlite3'
    descriptor = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    try:
        with closing(_connect(path)) as source, closing(sqlite3.connect(target)) as destination:
            source.backup(destination)
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return target


def plan(connection, metadata, etymon=None):
    if metadata['collection_type'] != 'etymon':
        raise ValueError('This repair requires an etymon collection.')
    types = [dict(t) for t in connection.execute('SELECT * FROM row_types')]
    marker = [t for t in types if t['is_etymon']]
    basic = [t for t in types if kind(t['name']) == 'SENSURI DE BAZA' and not t['is_etymon']]
    extensions = [t for t in types if kind(t['name']).startswith('EXTENSII SEMANTICE') and not t['is_etymon']]
    if any(len(group) != 1 for group in (marker, basic, extensions)):
        raise ValueError('Expected one marker, basic-senses and semantic-extensions category definition.')
    marker, basic, extensions = marker[0], basic[0], extensions[0]
    records = [dict(c) for c in connection.execute('''SELECT c.*,d.title_priority FROM cell_records c
        JOIN column_definitions d ON d.id=c.column_id JOIN row_metadata r ON r.id=c.row_id
        WHERE c.is_etymon=1 AND c.label_number=1 AND r.trash_id IS NULL AND d.title_priority IS NOT NULL
        ORDER BY c.etimon_number,d.title_priority,d.id,c.id''')]
    titles = {}
    for record in records:
        if record['etimon_number'] not in titles and record['plaintext_content'].strip():
            line = next(s.strip() for s in record['plaintext_content'].splitlines() if s.strip())
            titles[record['etimon_number']] = re.split(r',|\s{2,}', line, maxsplit=1)[0].strip()
    matches = [number for number, title in titles.items() if title.casefold() == 'blouse' and (etymon is None or number == etymon)]
    if len(matches) != 1:
        raise ValueError(f'Expected exactly one active BLOUSE headword; found {len(matches)}. No changes made.')
    number = matches[0]
    if connection.execute("SELECT 1 FROM trash WHERE etimon_number=? AND kind='etymon' AND restored_at IS NULL", (number,)).fetchone():
        raise ValueError('BLOUSE is in Trash.')
    rows = [dict(r) for r in connection.execute('SELECT * FROM row_metadata WHERE etimon_number=? AND trash_id IS NULL ORDER BY sheet_row,id', (number,))]
    markers = [r for r in rows if r['row_type_id'] == marker['id']]
    if not markers or markers[0]['label_number'] != 1:
        raise ValueError('Expected the BLOUSE marker at N=1.')
    first = markers[0]
    proposed = [(basic, 1), (basic, 2)] + [(extensions, i) for i in range(1, 5)]
    following = [r for r in rows if r['sheet_row'] > first['sheet_row']][:6]
    if len(markers) == 1 and len(following) == 6 and all(
            row['row_type_id'] == target['id'] and row['label'] == target['name'] and row['label_number'] == n
            for row, (target, n) in zip(following, proposed)):
        return {'etymon': number, 'already_repaired': True, 'rows': [], 'cells': [], 'workbook': metadata['workbook']}
    if len(markers) != 7 or [r['label_number'] for r in markers] != list(range(1, 8)) or following != markers[1:]:
        raise ValueError('Expected exactly seven consecutive active marker rows numbered N=1..7. No changes made.')
    changes, cells = [], []
    for before, (target, n) in zip(markers[1:], proposed):
        if connection.execute('''SELECT 1 FROM row_metadata WHERE etimon_number=?
                              AND (row_type_id=? OR label=?) AND label_number=?''',
                              (number, target['id'], target['name'], n)).fetchone():
            raise ValueError(f"Destination {target['name']} #{n} is already occupied (possibly in Trash).")
        if not target['default_background']:
            raise ValueError(f"Category {target['name']} has no configured background color.")
        background = color(target['default_background'])
        after = {**before, 'row_type_id': target['id'], 'label': target['name'], 'label_number': n,
                 'background_color': background, 'generation': before['generation'] + 1}
        changes.append((before, after))
        for record in connection.execute('SELECT * FROM cell_records WHERE row_id=? ORDER BY id', (before['id'],)):
            old = dict(record)
            new = {**old, 'row_type_id': target['id'], 'label': target['name'], 'label_number': n,
                   'is_etymon': 0, 'background_color': background, 'revision': old['revision'] + 1,
                   'content': recolor_content(old['content'], background)}
            cells.append((old, new))
    columns = [dict(c) for c in connection.execute('SELECT * FROM column_definitions')]
    workbook = template_fills(metadata['workbook'], metadata['sheet_name'], [after for before, after in changes], columns)
    return {'etymon': number, 'already_repaired': False, 'rows': changes, 'cells': cells, 'workbook': workbook}


def repair_database(path, *, apply=False, backup_dir=None, editor_name='BLOUSE row repair', etymon=None):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError(f'Database does not exist: {path}')
    if not editor_name.strip() or len(editor_name) > 120 or any(ord(c) < 32 for c in editor_name):
        raise ValueError('Editor name must be 1–120 characters without control characters.')
    with closing(_connect(path, write=apply)) as db:
        db.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
        try:
            metadata = _validate(db, apply=apply)
            result = plan(db, metadata, etymon)
            result.update(database=str(path), backup=None, applied=apply)
            if apply and not result['already_repaired']:
                result['backup'] = str(backup_database(path, Path(backup_dir) if backup_dir else path.parent))
                for before, after in result['rows']:
                    db.execute('''UPDATE row_metadata SET row_type_id=?,label=?,label_number=?,background_color=?,generation=? WHERE id=?''',
                        (after['row_type_id'], after['label'], after['label_number'], after['background_color'], after['generation'], after['id']))
                for before, after in result['cells']:
                    db.execute('UPDATE cells SET content=?,background_color=?,revision=? WHERE id=?',
                               (after['content'], after['background_color'], after['revision'], after['id']))
                before = {'repair': REPAIR, 'etimon_number': result['etymon'], 'rows': [r for r, _ in result['rows']], 'cells': [c for c, _ in result['cells']]}
                after = {'repair': REPAIR, 'etimon_number': result['etymon'], 'rows': [r for _, r in result['rows']], 'cells': [c for _, c in result['cells']]}
                _history(db, before, after, editor_name=editor_name, now=datetime.now(timezone.utc).isoformat(), action='normalize_formatting')
                db.execute('UPDATE dataset SET workbook=?,content_revision=content_revision+1', (result['workbook'],))
                db.commit()
            else:
                db.rollback()
            return result
        except BaseException:
            db.rollback()
            raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path, nargs='?')
    parser.add_argument('--catalog', type=Path)
    parser.add_argument('--collection', default='MODA_test', help='Active catalog collection name/UUID; default MODA_test.')
    parser.add_argument('--etymon', type=int, help='Optional additional ID check; BLOUSE title is always verified.')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true', help='Stop service first; back up and apply atomically.')
    mode.add_argument('--dry-run', action='store_true', help='Read-only preview (default).')
    parser.add_argument('--backup-dir', type=Path)
    parser.add_argument('--editor-name', default='BLOUSE row repair')
    args = parser.parse_args(argv)
    try:
        if bool(args.database) == bool(args.catalog):
            raise ValueError('Provide one database path OR --catalog PATH.')
        path = args.database
        if args.catalog:
            with read_database(args.catalog) as db:
                entries = db.execute('SELECT database_path FROM collections WHERE deleted_at IS NULL AND (id=? OR name=?)', (args.collection, args.collection)).fetchall()
                if len(entries) != 1:
                    raise ValueError('Expected exactly one matching active collection.')
                path = Path(entries[0]['database_path'])
        result = repair_database(path, apply=args.apply, backup_dir=args.backup_dir,
                                 editor_name=args.editor_name, etymon=args.etymon)
        print(f"{'APPLY' if args.apply else 'DRY RUN'}: {path}; BLOUSE etymon {result['etymon']}")
        if result['already_repaired']:
            print('Already has the requested row categories/numbers. No changes or backup made.')
        else:
            print('N=1 stays unchanged. Existing pure-blue text stays blue; other foregrounds become black.')
            for before, after in result['rows']:
                print(f"  Row ID {before['id']}: ETIMON/ N={before['label_number']} -> {after['label']} #{after['label_number']}; background {after['background_color']}")
            print(f"  {len(result['cells'])} existing cells; text and IDs retained.")
            if result['backup']:
                print('Backup: ' + result['backup'])
            print('Applied. Restart server and reload browsers. History editor: ' + args.editor_name if args.apply else
                  'No data changed. Close editors, stop server and take a backup before using --apply.')
        return 0
    except (OSError, ValueError, sqlite3.Error, KeyError, BadZipFile, ExpatError) as error:
        parser.exit(1, f'Error: {error}\n')


if __name__ == '__main__':
    raise SystemExit(main())
