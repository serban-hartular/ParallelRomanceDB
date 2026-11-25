"""Preview or apply consistent colors and Times New Roman to etymon collections.

No Excel import, schema migration, credential changes, or text changes occur.
The default is a read-only preview. Stop the app before using --apply, then
restart it afterward so cached empty-cell backgrounds are discarded.
"""

import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from html import escape, unescape
from html.parser import HTMLParser
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sqlite3
from xml.dom import minidom
from xml.parsers.expat import ExpatError
from zipfile import BadZipFile, ZipFile


BLUE, RED, BLACK = '#0000FF', '#FF0000', '#000000'
FONT_FAMILY = 'Times New Roman'
WORDS = re.compile(r"[^\W\d_]+(?:[’'-][^\W\d_]+)*", re.UNICODE)
ATTRIBUTES = re.compile(r'''(\s+)([\w:-]+)(\s*=\s*)("[^"]*"|'[^']*'|[^\s>]+)''')


def warning_prefix(text):
    """Look only in the initial sequence of uppercase words (Unicode aware).

    Leading spaces/quotes and punctuation between words are allowed. The first
    non-uppercase word ends the sequence. NEPRELUATĂ/NEPRELUATE also qualify.
    """
    end = 0
    for word in WORDS.finditer(text):
        if any(char.isalnum() for char in text[end:word.start()]):
            return False
        value = word.group()
        if not value.isupper():
            return False
        if value.startswith('NEPRELUAT'):
            return True
        end = word.end()
    return False


def font_color(text, is_etymon):
    return BLUE if warning_prefix(text) else RED if is_etymon else BLACK


def _declarations(style):
    """Split CSS declarations without splitting quoted font names/functions."""
    start, quote, depth, escaped = 0, None, 0, False
    for index, char in enumerate(style):
        if escaped:
            escaped = False
        elif char == '\\':
            escaped = True
        elif quote:
            if char == quote:
                quote = None
        elif char in ('"', "'"):
            quote = char
        elif char == '(':
            depth += 1
        elif char == ')':
            depth = max(0, depth - 1)
        elif char == ';' and not depth:
            yield style[start:index]
            start = index + 1
    yield style[start:]


def _style(style, foreground, background, *, root=False):
    parts, found = [], set()
    formatting = {'color': foreground, 'background-color': background, 'font-family': FONT_FAMILY}
    for declaration in _declarations(style):
        name, separator, value = declaration.partition(':')
        key = name.strip().lower()
        if separator and key in ('color', 'background', 'background-color', 'font-family'):
            key = 'background-color' if key == 'background' else key
            if key not in found and formatting[key]:
                parts.append(f'{key}: {formatting[key]}')
            found.add(key)
        elif declaration.strip():
            parts.append(declaration.strip())
    if root:
        for key, value in formatting.items():
            if key not in found and value:
                parts.append(f'{key}: {value}')
    return '; '.join(parts)


class _ColorHTML(HTMLParser):
    """Edit opening tags only; leave text, entities, and other markup intact."""

    def __init__(self, source, foreground, background):
        super().__init__(convert_charrefs=False)
        self.source, self.foreground, self.background = source, foreground, background
        self.offsets = [0]
        self.offsets.extend(match.end() for match in re.finditer('\n', source))
        self.edits = []
        self.depth = 0
        self.top = []
        self.outside_text = False
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        if self.depth == 0:
            self.top.append(tag)
        root = self.depth == 0 and tag == 'div'
        raw = self.get_starttag_text()
        line, column = self.getpos()
        start = self.offsets[line - 1] + column
        has_style = False

        def replace(match):
            nonlocal has_style
            name = match[2].lower()
            value = match[4]
            value = unescape(value[1:-1] if value[:1] in ('"', "'") else value)
            if name == 'style':
                has_style = True
                value = _style(value, self.foreground, self.background, root=root)
            elif name == 'color' and tag == 'font':
                value = self.foreground
            elif name == 'face' and tag == 'font':
                value = FONT_FAMILY
            elif name == 'bgcolor':
                value = self.background
            else:
                return match[0]
            return f'{match[1]}{match[2]}{match[3]}"{escape(value, quote=True)}"'

        updated = ATTRIBUTES.sub(replace, raw)
        if root and not has_style:
            updated = updated[:-1] + f' style="{_style("", self.foreground, self.background, root=True)}">'
        self.edits.append((start, start + len(raw), updated))
        if tag not in ('br', 'hr', 'img', 'input', 'wbr', 'meta', 'link'):
            self.depth += 1

    def handle_endtag(self, tag):
        if tag not in ('br', 'hr', 'img', 'input', 'wbr', 'meta', 'link'):
            self.depth = max(0, self.depth - 1)

    def handle_data(self, data):
        if self.depth == 0 and data.strip():
            self.outside_text = True

    def handle_entityref(self, name):
        if self.depth == 0:
            self.outside_text = True

    handle_charref = handle_entityref


def recolor_html(source, foreground, background):
    if not source:
        return source
    parser = _ColorHTML(source, foreground, background)
    result = source
    for start, end, updated in reversed(parser.edits):
        result = result[:start] + updated + result[end:]
    if parser.top != ['div'] or parser.outside_text:
        result = f'<div style="{_style("", foreground, background, root=True)}">{result}</div>'
    return result


def _children(node, name):
    return [item for item in node.childNodes if item.nodeType == item.ELEMENT_NODE and item.localName == name]


def _element(document, name):
    root = document.documentElement
    return document.createElementNS(root.namespaceURI, f'{root.prefix}:{name}' if root.prefix else name)


def _column(number):
    value = ''
    while number:
        number, remainder = divmod(number - 1, 26)
        value = chr(65 + remainder) + value
    return value


def recolor_template(template, title, rows, columns, cells):
    """Patch styles/selected-sheet XML only; preserve unrelated ZIP members.

    The saved template supplies fills for missing cells and row labels. Export
    patches rich text for modified content cells separately, using their revision.
    Original source workbook files and other worksheets are never rewritten.
    """
    from excel_export import _worksheet_part

    with ZipFile(BytesIO(template)) as archive:
        part = _worksheet_part(archive, title)
        sheet = minidom.parseString(archive.read(part))
        styles = minidom.parseString(archive.read('xl/styles.xml'))
        root = styles.documentElement
        fonts, fills, formats = (_children(root, name)[0] for name in ('fonts', 'fills', 'cellXfs'))
        font_list, fill_list, format_list = (_children(node, name) for node, name in
                                            ((fonts, 'font'), (fills, 'fill'), (formats, 'xf')))
        style_cache = {}
        shared = None
        data = _children(sheet.documentElement, 'sheetData')[0]
        source_rows = {int(row.getAttribute('r')): row for row in _children(data, 'row')}
        by_key = {(cell['row_id'], cell['column_id']): cell for cell in cells}
        changed = False

        def append_unique(parent, items, item):
            signature = item.toxml()
            existing = next((index for index, other in enumerate(items) if other.toxml() == signature), None)
            if existing is not None:
                return existing
            parent.appendChild(item)
            items.append(item)
            parent.setAttribute('count', str(len(items)))
            return len(items) - 1

        def color_node(parent, color):
            old = _children(parent, 'color')
            if old and len(old[0].attributes) == 1 and old[0].getAttribute('rgb') == 'FF' + color[1:]:
                return False
            node = _element(parent.ownerDocument, 'color')
            node.setAttribute('rgb', 'FF' + color[1:])
            if old:
                parent.replaceChild(node, old[0])
            else:
                parent.appendChild(node)
            return True

        def font_node(parent, *, rich=False):
            name = 'rFont' if rich else 'name'
            nodes = _children(parent, name)
            updated = False
            if not nodes:
                nodes = [_element(parent.ownerDocument, name)]
                parent.insertBefore(nodes[0], parent.firstChild)
                updated = True
            if nodes[0].getAttribute('val') != FONT_FAMILY:
                nodes[0].setAttribute('val', FONT_FAMILY)
                updated = True
            # A theme's major/minor scheme can override the explicit typeface.
            for scheme in _children(parent, 'scheme'):
                parent.removeChild(scheme)
                updated = True
            return updated

        def style_id(base, foreground, background):
            key = base, foreground, background
            if key not in style_cache:
                updated = format_list[base].cloneNode(True)
                font = font_list[int(updated.getAttribute('fontId') or 0)].cloneNode(True)
                font_node(font)
                if foreground is not None:
                    color_node(font, foreground)
                updated.setAttribute('fontId', str(append_unique(fonts, font_list, font)))
                if background:
                    fill = _element(styles, 'fill')
                    pattern = _element(styles, 'patternFill')
                    pattern.setAttribute('patternType', 'solid')
                    fg = _element(styles, 'fgColor')
                    fg.setAttribute('rgb', 'FF' + background[1:])
                    pattern.appendChild(fg)
                    fill.appendChild(pattern)
                    updated.setAttribute('fillId', str(append_unique(fills, fill_list, fill)))
                elif background is not None:
                    updated.setAttribute('fillId', '0')
                updated.setAttribute('applyFont', '1')
                if background is not None:
                    updated.setAttribute('applyFill', '1')
                style_cache[key] = append_unique(formats, format_list, updated)
            return style_cache[key]

        def normalize_runs(cell, foreground=None):
            nonlocal shared, changed
            # A shared rich string can override the cell font. Clone just this
            # cell's string, leaving other sheets' uses of it unchanged.
            if cell.getAttribute('t') == 's':
                if shared is None:
                    shared = _children(minidom.parseString(archive.read('xl/sharedStrings.xml')).documentElement, 'si')
                value = _children(cell, 'v')[0]
                item = shared[int(value.firstChild.data)]
                if _children(item, 'r'):
                    inline = _element(sheet, 'is')
                    for child in item.childNodes:
                        inline.appendChild(sheet.importNode(child, True))
                    cell.removeChild(value)
                    cell.appendChild(inline)
                    cell.setAttribute('t', 'inlineStr')
                    changed = True
            for inline in _children(cell, 'is'):
                for run in _children(inline, 'r'):
                    properties = _children(run, 'rPr')
                    if not properties:
                        properties = [_element(sheet, 'rPr')]
                        run.insertBefore(properties[0], run.firstChild)
                    changed = font_node(properties[0], rich=True) or changed
                    if foreground is not None:
                        changed = color_node(properties[0], foreground) or changed

        for row in rows:
            if row['source_row'] is None:
                continue  # App-created rows get their fills from row_metadata during export.
            number = row['source_row']
            if number not in source_rows:
                raise ValueError(f'Saved template is missing source row {number}.')
            node = source_rows[number]
            existing = {cell.getAttribute('r'): cell for cell in _children(node, 'c')}
            targets = [(1, RED if row['is_etymon'] else BLACK)]
            for column in columns:
                if column['sheet_column'] is not None:
                    cell = by_key.get((row['id'], column['id']))
                    targets.append((column['sheet_column'], font_color(cell['plaintext_content'] if cell else '', row['is_etymon'])))
            for column, foreground in sorted(targets):
                address = f'{_column(column)}{number}'
                cell = existing.get(address)
                if cell is None:
                    cell = _element(sheet, 'c')
                    cell.setAttribute('r', address)
                    following = next((item for item in _children(node, 'c')
                                      if (len(re.match('[A-Z]+', item.getAttribute('r'))[0]), item.getAttribute('r')) >
                                      (len(_column(column)), address)), None)
                    node.insertBefore(cell, following)
                    changed = True
                new_id = style_id(int(cell.getAttribute('s') or 0), foreground, row['default_background'])
                if cell.getAttribute('s') != str(new_id):
                    cell.setAttribute('s', str(new_id))
                    changed = True
                normalize_runs(cell, foreground)
        # Include worksheet headers and label-only rows in the font-family
        # change, preserving their existing colors and all other formatting.
        for row in _children(data, 'row'):
            for cell in _children(row, 'c'):
                new_id = style_id(int(cell.getAttribute('s') or 0), None, None)
                if cell.getAttribute('s') != str(new_id):
                    cell.setAttribute('s', str(new_id))
                    changed = True
                normalize_runs(cell)
        if not changed:
            return template
        output = BytesIO()
        with ZipFile(output, 'w') as result:
            result.comment = archive.comment
            for member in archive.infolist():
                payload = (sheet.toxml(encoding='utf-8') if member.filename == part else
                           styles.toxml(encoding='utf-8') if member.filename == 'xl/styles.xml' else
                           archive.read(member.filename))
                result.writestr(member, payload)
        return output.getvalue()


def _connect(path, *, write=False):
    connection = sqlite3.connect(path.resolve().as_uri() + ('?mode=rw' if write else '?mode=ro'),
                                 uri=True, isolation_level=None, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys=ON')
    return connection


def _validate(connection):
    metadata = connection.execute('SELECT * FROM dataset').fetchall()
    if len(metadata) != 1 or metadata[0]['schema_version'] not in (7,8):
        raise ValueError('Expected one schema-7/8 etymon collection. No migrations are performed.')
    if metadata[0]['schema_version'] == 8 and metadata[0]['collection_type'] != 'etymon':
        raise ValueError('This is not an etymon collection.')
    if not connection.execute('SELECT 1 FROM row_types WHERE is_etymon=1').fetchone():
        raise ValueError('This is not an etymon collection.')
    now = datetime.now(timezone.utc).isoformat()
    if connection.execute("SELECT 1 FROM edit_history WHERE status='active' AND (expires_at IS NULL OR expires_at>?) LIMIT 1", (now,)).fetchone():
        raise ValueError('A cell editor is active. Close/cancel editors and stop the app before applying.')
    return dict(metadata[0])


def _backup(path, directory):
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    destination = directory / f'{path.name}.colors-backup-{stamp}.sqlite3'
    descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(descriptor)
    try:
        # A separate reader can back up while our BEGIN IMMEDIATE excludes other
        # writers. Backing up the write connection itself would wait indefinitely.
        with closing(_connect(path)) as source, closing(sqlite3.connect(destination)) as target:
            source.backup(target)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return destination


def normalize_database(path, *, apply=False, backup_dir=None, editor_name='Local administrator'):
    """Atomic per database; include recoverably deleted rows, retain old history."""
    path = Path(path).resolve()
    with closing(_connect(path, write=apply)) as connection:
        connection.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
        try:
            metadata = _validate(connection)
            rows = [dict(row) for row in connection.execute('''SELECT r.*,t.is_etymon,t.default_background
                FROM row_metadata r JOIN row_types t ON t.id=r.row_type_id ORDER BY r.sheet_row''')]
            for row in rows:
                color = row['default_background']
                if color and not re.fullmatch(r'#[0-9A-Fa-f]{6}', color):
                    raise ValueError(f"Invalid default background for row type {row['row_type_id']}: {color!r}")
                row['default_background'] = color.upper()
            columns = [dict(row) for row in connection.execute('SELECT * FROM column_definitions ORDER BY display_order,id')]
            cells = [dict(cell) for cell in connection.execute('SELECT * FROM cell_records ORDER BY id')]
            row_by_id = {row['id']: row for row in rows}
            changes, counts = [], Counter()
            for before in cells:
                row = row_by_id[before['row_id']]
                foreground = font_color(before['plaintext_content'], row['is_etymon'])
                counts[foreground] += 1
                after = dict(before)
                after['content'] = recolor_html(before['content'], foreground, row['default_background'])
                after['background_color'] = row['default_background']
                if (after['content'], after['background_color']) != (before['content'], before['background_color']):
                    after['revision'] += 1
                    changes.append((before, after, foreground))
            template = recolor_template(metadata['workbook'], metadata['sheet_name'], rows, columns, cells)
            row_changes = [row for row in rows if row['background_color'] != row['default_background']]
            report = {'database': str(path), 'sheet': metadata['sheet_name'], 'cells': len(cells),
                      'changed_cells': len(changes), 'changed_rows': len(row_changes),
                      'template_changed': template != metadata['workbook'], 'colors': dict(counts),
                      'details': [{'etymon': before['etimon_number'], 'label': before['label'],
                                   'number': before['label_number'], 'column': before['column'],
                                   'font': color, 'background': after['background_color']}
                                  for before, after, color in changes], 'backup': None}
            if apply and (changes or row_changes or report['template_changed']):
                report['backup'] = str(_backup(path, Path(backup_dir) if backup_dir else path.parent))
                now = datetime.now(timezone.utc).isoformat()
                for before, after, _ in changes:
                    connection.execute('UPDATE cells SET content=?,background_color=?,revision=? WHERE id=?',
                                       (after['content'], after['background_color'], after['revision'], after['id']))
                    connection.execute('''INSERT INTO edit_history
                        (action,editor_name,occurred_at,finished_at,etimon_number,row_id,column_id,cell_id,
                         label,label_number,column_name,before_json,after_json)
                        VALUES ('save_cell',?,?,?,?,?,?,?,?,?,?,?,?)''',
                        (editor_name, now, now, before['etimon_number'], before['row_id'], before['column_id'],
                         before['id'], before['label'], before['label_number'], before['column'],
                         json.dumps(before, ensure_ascii=False), json.dumps(after, ensure_ascii=False)))
                affected = {before['row_id'] for before, _, _ in changes} | {row['id'] for row in row_changes}
                for identifier in affected:
                    row = row_by_id[identifier]
                    connection.execute('UPDATE row_metadata SET background_color=?,generation=generation+1 WHERE id=?',
                                       (row['default_background'], identifier))
                if report['template_changed']:
                    connection.execute('UPDATE dataset SET workbook=?,content_revision=content_revision+1', (template,))
                connection.commit()
            else:
                connection.rollback()
            return report
        except BaseException:
            connection.rollback()
            raise


def _targets(args):
    if args.database:
        if args.catalog or args.collection or args.all:
            raise ValueError('Use explicit database paths OR --catalog with --collection/--all.')
        return list(dict.fromkeys(path.resolve() for path in args.database))
    if not args.catalog or not (args.collection or args.all) or (args.collection and args.all):
        raise ValueError('Provide database path(s), or --catalog PATH with --collection NAME_OR_ID (repeatable) or --all.')
    with closing(_connect(args.catalog)) as catalog:
        entries = [dict(row) for row in catalog.execute('SELECT id,name,database_path FROM collections WHERE deleted_at IS NULL')]
    if args.all:
        selected = entries
    else:
        selected = []
        for value in args.collection:
            matches = [entry for entry in entries if entry['id'] == value or entry['name'] == value]
            if len(matches) != 1:
                raise ValueError(f'Expected one active collection matching {value!r}; found {len(matches)}.')
            selected.extend(matches)
    if not selected:
        raise ValueError('No active collections selected.')
    return list(dict.fromkeys(Path(entry['database_path']).resolve() for entry in selected))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path, nargs='*', help='Existing collection database(s), not a catalog/access database.')
    parser.add_argument('--catalog', type=Path)
    parser.add_argument('--collection', action='append', help='Active collection name or UUID; repeat for several collections.')
    parser.add_argument('--all', action='store_true', help='Select all active catalog collections (Collections Trash is excluded).')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true', help='Back up and commit changes. Stop/restart the app around this command.')
    mode.add_argument('--dry-run', action='store_true', help='Read-only preview (the default).')
    parser.add_argument('--backup-dir', type=Path, help='Backup directory; defaults to beside each database.')
    parser.add_argument('--editor-name', default='Local administrator', help='Attribution for cleanup cell edits.')
    parser.add_argument('--details', action='store_true', help='List each cell that would change, without printing its contents.')
    args = parser.parse_args(argv)
    try:
        if not args.editor_name.strip():
            raise ValueError('Editor name must not be blank.')
        paths = _targets(args)
        # Validate all selected collections before the first write. Each apply
        # rechecks inside its own write transaction; there is no cross-DB commit.
        reports = [normalize_database(path) for path in paths]
        for path, preview in zip(paths, reports):
            report = normalize_database(path, apply=True, backup_dir=args.backup_dir,
                                        editor_name=args.editor_name) if args.apply else preview
            print(f"{'APPLIED' if args.apply else 'DRY RUN'}: {path} ({report['sheet']})")
            print(f"  {report['changed_cells']}/{report['cells']} cells; {report['changed_rows']} row backgrounds; "
                  f"saved template: {'changes' if report['template_changed'] else 'unchanged'}")
            print('  Target font colors: ' + ', '.join(f'{color}={report["colors"].get(color, 0)}' for color in (BLUE, RED, BLACK)))
            print(f'  Font family: {FONT_FAMILY}')
            if report['backup']:
                print(f"  Backup: {report['backup']}")
            if args.details:
                for cell in report['details']:
                    print(f"  Etymon {cell['etymon']}, {cell['label']} #{cell['number']}, {cell['column']}: "
                          f"font {cell['font']}, background {cell['background'] or 'none'}")
        if args.apply:
            print('Finished. Restart the app and reload browser pages.')
        else:
            print('No databases changed. Stop the app, then repeat with --apply to back up and commit.')
    except (OSError, ValueError, sqlite3.Error, KeyError, BadZipFile, ExpatError) as error:
        parser.exit(1, f'Error: {error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
