"""Preview/apply formatting cleanup to schema-7/8 Parallel Words collections.

Run the default read-only preview while browsing, review its HTML report, then
close editors and stop the app before --apply. Original workbooks, credentials,
old history and Trash snapshots are never rewritten. The Excel exporter and
editor defaults are separate work: this command changes existing collections.
"""

import argparse
from bisect import bisect_right
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from html import escape
from html.parser import HTMLParser
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import quote, urlencode, urlsplit
from xml.dom import minidom
from xml.parsers.expat import ExpatError
from zipfile import BadZipFile, ZipFile

from normalize_etymon_colors import _connect, _declarations, _targets, _column, _children, _element
from text_normalization import remove_diacritics


FONT = 'Times New Roman'
SIZE = 12
SPACE_BREAK = 20
SPACE_REVIEW = 8
NAMED_COLORS = dict(zip(
    'black silver gray white maroon red purple fuchsia green lime olive yellow navy blue teal aqua orange'.split(),
    '#000000 #C0C0C0 #808080 #FFFFFF #800000 #FF0000 #800080 #FF00FF #008000 #00FF00 #808000 #FFFF00 #000080 #0000FF #008080 #00FFFF #FFA500'.split()))


def color(value):
    """Resolve the simple, static colors supported by saved cell formatting."""
    value = value.strip()
    if value.lower() in NAMED_COLORS:
        return NAMED_COLORS[value.lower()]
    if re.fullmatch(r'#[\da-fA-F]{3}', value):
        return '#' + ''.join(c * 2 for c in value[1:]).upper()
    if re.fullmatch(r'#[\da-fA-F]{6}', value):
        return value.upper()
    match = re.fullmatch(r'rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)', value)
    if match and all(int(v) <= 255 for v in match.groups()):
        return '#' + ''.join(f'{int(v):02X}' for v in match.groups())
    raise ValueError(f'Unsupported color {value!r}; retain this cell for manual review.')


class UnsupportedHTML(ValueError):
    pass


class Document(HTMLParser):
    """Small strict tree; unknown markup is flagged, never silently discarded."""

    allowed = {'div', 'p', 'span', 'font', 'b', 'strong', 'i', 'em', 'u', 's', 'strike',
               'del', 'sup', 'sub', 'br', 'mark'}

    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.root = {'tag': 'root', 'attrs': {}, 'children': []}
        self.stack = [self.root]
        self.feed(source)
        self.close()
        if len(self.stack) != 1:
            raise UnsupportedHTML('Unclosed HTML element; retain this cell for manual review.')

    def handle_starttag(self, tag, attrs):
        if tag not in self.allowed:
            raise UnsupportedHTML(f'Unsupported HTML element {tag!r}; retain this cell for manual review.')
        if any(name not in ('style', 'class', 'color', 'face', 'size', 'align', 'bgcolor') for name, _ in attrs):
            raise UnsupportedHTML('Unsupported HTML attribute; retain this cell for manual review.')
        node = {'tag': tag, 'attrs': dict(attrs), 'children': []}
        self.stack[-1]['children'].append(node)
        if tag != 'br':
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag != 'br':
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag == 'br':
            return
        if len(self.stack) < 2 or self.stack[-1]['tag'] != tag:
            raise UnsupportedHTML('Mismatched HTML elements; retain this cell for manual review.')
        self.stack.pop()

    def handle_data(self, text):
        self.stack[-1]['children'].append(text)

    def handle_comment(self, data):
        raise UnsupportedHTML('HTML comments require manual review.')

    def handle_decl(self, decl):
        raise UnsupportedHTML('HTML declarations require manual review.')


def _append(runs, text, style):
    if text:
        if runs and runs[-1][1] == style:
            runs[-1] = (runs[-1][0] + text, style)
        else:
            runs.append((text, style.copy()))


def _run_style(node, inherited, *, outer=False):
    style = inherited.copy()
    tag, attrs = node['tag'], node['attrs']
    if tag in ('b', 'strong'):
        style['bold'] = True
    if tag in ('i', 'em'):
        style['italic'] = True
    if tag == 'u':
        style['underline'] = True
    if tag in ('s', 'strike', 'del'):
        style['strike'] = True
    if tag in ('sup', 'sub'):
        style['script'] = 'super' if tag == 'sup' else 'sub'
    if tag == 'mark':
        style['background'] = '#FFFF00'
    if attrs.get('color'):
        style['color'] = color(attrs['color'])
    if attrs.get('bgcolor') and not outer and tag not in ('div', 'p'):
        style['background'] = color(attrs['bgcolor'])
    alignment = attrs.get('align')
    for token in attrs.get('class', '').split():
        if token.startswith('ql-align-'):
            alignment = token[9:]
        else:
            raise UnsupportedHTML(f'Unknown HTML class {token!r}; retain this cell for manual review.')
    for declaration in _declarations(attrs.get('style', '')):
        name, separator, value = declaration.partition(':')
        if not separator:
            continue
        name, value = name.strip().lower(), value.strip()
        value = re.sub(r'\s*!important\s*$', '', value, flags=re.I)
        if name == 'color':
            style['color'] = color(value)
        elif name == 'font-weight':
            if value.lower() not in ('normal', 'bold', '400', '500', '600', '700', '800', '900'):
                raise UnsupportedHTML(f'Unsupported font weight {value!r}.')
            style['bold'] = value.lower() == 'bold' or value.isdigit() and int(value) >= 600
        elif name == 'font-style':
            if value.lower() not in ('normal', 'italic', 'oblique'):
                raise UnsupportedHTML(f'Unsupported font style {value!r}.')
            style['italic'] = value.lower() != 'normal'
        elif name in ('text-decoration', 'text-decoration-line'):
            allowed = {'none', 'underline', 'line-through'}
            if name == 'text-decoration':
                allowed |= {'solid', 'double', 'dotted', 'dashed', 'wavy'}
            if set(value.split()) - allowed:
                raise UnsupportedHTML(f'Unsupported text decoration {value!r}.')
            style['underline'] = 'underline' in value
            style['strike'] = 'line-through' in value
            if name == 'text-decoration':
                style['underline_style'] = next((v for v in value.split() if v in ('solid', 'double', 'dotted', 'dashed', 'wavy')), 'solid')
        elif name == 'text-decoration-style':
            if value not in ('solid', 'double', 'dotted', 'dashed', 'wavy'):
                raise UnsupportedHTML(f'Unsupported underline style {value!r}.')
            style['underline_style'] = value
        elif name == 'vertical-align':
            if value not in ('baseline', 'super', 'sub'):
                raise UnsupportedHTML(f'Unsupported vertical alignment {value!r}.')
            style['script'] = None if value == 'baseline' else value
        elif name in ('background', 'background-color') and not outer and tag not in ('div', 'p'):
            style['background'] = None if value.lower() == 'transparent' else color(value)
        elif name == 'text-align':
            alignment = value
        elif name not in ('background', 'background-color', 'font-family', 'font-size', 'line-height',
                           'letter-spacing', 'word-spacing', 'font-stretch', 'font-kerning',
                           'white-space', 'margin', 'margin-top', 'margin-bottom', 'margin-left',
                           'margin-right', 'padding', 'padding-top', 'padding-bottom', 'padding-left',
                           'padding-right', 'text-indent', 'width', 'height', 'max-width', 'min-width',
                           'max-height', 'min-height'):
            raise UnsupportedHTML(f'Unrecognized CSS property {name!r}; retain this cell for manual review.')
    if alignment is not None:
        if alignment not in ('left', 'right', 'center', 'justify'):
            raise UnsupportedHTML(f'Unsupported paragraph alignment {alignment!r}.')
        style['align'] = alignment
    return style


def parse_runs(source, default_color):
    root = Document(source).root
    base = dict(color=default_color, bold=False, italic=False, underline=False,
                underline_style='solid', strike=False, script=None, background=None, align='left')

    def walk(node, inherited, outer=False):
        if isinstance(node, str):
            return [(node, inherited.copy())] if node else []
        style = _run_style(node, inherited, outer=outer)
        if node['tag'] == 'br':
            return [('\n', style)]
        if node['tag'] in ('p', 'div') and len(node['children']) == 1 and isinstance(node['children'][0], dict) and node['children'][0]['tag'] == 'br':
            return []  # Empty paragraph placeholder; siblings supply the break.
        result = []
        previous_block = False
        for child in node['children']:
            block = isinstance(child, dict) and child['tag'] in ('div', 'p')
            # Sibling paragraphs supply one separator, including empty ones.
            # A single outer div is just the whole-cell wrapper.
            if result and (block or previous_block):
                _append(result, '\n', style)
            child_runs = walk(child, style, node['tag'] == 'root')
            if block and not child_runs:
                child_runs = [('', style.copy())]
            for text, child_style in child_runs:
                _append(result, text, child_style)
            if block and not result:
                result.append(('', style.copy()))
            previous_block = block
        return result

    return walk(root, base)


def _whitespace(runs):
    text = ''.join(t for t, _ in runs)
    starts, position = [], 0
    for t, _ in runs:
        starts.append(position)
        position += len(t)
    output, changes, ambiguous = [], Counter(), []

    def copy_slice(start, end):
        index = max(0, bisect_right(starts, start) - 1)
        while index < len(runs) and start < end:
            value, style = runs[index]
            stop = min(end, starts[index] + len(value))
            _append(output, value[start - starts[index]:stop - starts[index]], style)
            start = stop
            index += 1

    cursor = 0
    for match in re.finditer(' +', text):
        start, end = match.span()
        edge = start == 0 or end == len(text) or text[start - 1] in '\r\n' or text[end] in '\r\n'
        if edge or end - start >= SPACE_BREAK:
            copy_slice(cursor, start)
            if not edge:
                style = runs[max(0, bisect_right(starts, start) - 1)][1]
                _append(output, '\n', style)
            changes['padding_removed' if edge else 'space_runs_replaced'] += 1
            cursor = end
        elif end - start >= SPACE_REVIEW:
            ambiguous.append({'length': end - start, 'context': text[max(0, start - 45):min(len(text), end + 45)]})
    copy_slice(cursor, len(text))
    return output, dict(changes), ambiguous


def render_runs(runs, background, default_color):
    alignments = {style['align'] for text, style in runs if text}
    if len(alignments) > 1:
        raise UnsupportedHTML('Mixed paragraph alignment requires manual review; cell retained unchanged.')
    alignment = next(iter(alignments), 'left')
    root = f'white-space: pre-wrap; font-family: {FONT}; font-size: {SIZE}pt; color: {default_color}; background-color: {background}'
    if alignment != 'left':
        root += f'; text-align: {alignment}'
    parts = []
    for text, style in runs:
        declarations = []
        if style['color'] != default_color:
            declarations.append('color: ' + style['color'])
        if style['bold']:
            declarations.append('font-weight: bold')
        if style['italic']:
            declarations.append('font-style: italic')
        decorations = (['underline'] if style['underline'] else []) + (['line-through'] if style['strike'] else [])
        if decorations:
            declarations.append('text-decoration-line: ' + ' '.join(decorations))
        if style['underline'] and style['underline_style'] != 'solid':
            declarations.append('text-decoration-style: ' + style['underline_style'])
        if style['script']:
            declarations.extend(['vertical-align: ' + style['script'], 'font-size: smaller'])
        if style['background']:
            declarations.append('background-color: ' + style['background'])
        escaped = escape(text)
        parts.append(f'<span style="{"; ".join(declarations)}">{escaped}</span>' if declarations else escaped)
    return f'<div style="{root}">' + ''.join(parts) + '</div>' if parts else ''


def _contrast(foreground, background):
    def luminance(value):
        rgb = [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in rgb]
        return sum(v * w for v, w in zip(linear, (.2126, .7152, .0722)))
    a, b = sorted((luminance(foreground), luminance(background)))
    return (b + .05) / (a + .05)


def normalize_html(source, *, background, is_etymon=False, clean_whitespace=True):
    default = '#FF0000' if is_etymon else '#000000'
    runs = parse_runs(source, default)
    before_text = ''.join(t for t, _ in runs)
    if clean_whitespace:
        runs, whitespace, ambiguous = _whitespace(runs)
    else:
        whitespace, ambiguous = {}, []
    text = ''.join(t for t, _ in runs)
    flags = []
    if ambiguous:
        flags.append({'kind': 'ambiguous_spaces', 'message': 'Shorter internal space runs retained for review.', 'runs': ambiguous})
    checked = set()
    for value, style in runs:
        pair = style['color'], style['background'] or background
        if not value.strip() or pair in checked:
            continue
        checked.add(pair)
        contrast = _contrast(*pair)
        if contrast < 3:
            flags.append({'kind': 'invisible_color' if pair[0] == pair[1] else 'low_contrast',
                          'message': 'Foreground preserved; review against the resulting background.',
                          'foreground': pair[0], 'background': pair[1], 'contrast': round(contrast, 2)})
    if text.lstrip().startswith('='):
        flags.append({'kind': 'excel_expression', 'message': 'Begins with =. Stored text retained; blank output belongs to the future exporter.'})
    if len(text) > 32767 or text.count('\n') > 253:
        flags.append({'kind': 'excel_limit', 'message': 'Exceeds an Excel cell text/line-feed limit; no text was truncated.'})
    elif len(text) > 2000 or text.count('\n') >= 20 or any(len(line) > 250 for line in text.split('\n')):
        flags.append({'kind': 'long_cell', 'message': 'May exceed practical export display size (heuristic; exporter sizing is separate work).'})
    return {'content': render_runs(runs, background, default), 'plaintext_content': text,
            'before_text': before_text, 'flags': flags, 'whitespace': whitespace}


def normalize_template_backgrounds(template, title, rows, columns):
    """Bridge the current browser's template-backed empty fills, without recoloring.

    Clone shared styles/fonts, patch only the selected worksheet and styles part.
    Keep formulas, rich strings, references and all unrelated ZIP parts intact.
    Saved HTML is authoritative for populated content; the next exporter will
    stop using this template altogether.
    """
    from excel_export import _worksheet_part

    with ZipFile(BytesIO(template)) as archive:
        part = _worksheet_part(archive, title)
        sheet = minidom.parseString(archive.read(part))
        styles = minidom.parseString(archive.read('xl/styles.xml'))
        root = styles.documentElement
        fonts, fills, formats = (_children(root, name)[0] for name in ('fonts', 'fills', 'cellXfs'))
        items = {name: _children(parent, tag) for name, parent, tag in
                 (('fonts', fonts, 'font'), ('fills', fills, 'fill'), ('formats', formats, 'xf'))}
        signatures = {name: {node.toxml(): i for i, node in enumerate(values)} for name, values in items.items()}
        parents = dict(fonts=fonts, fills=fills, formats=formats)
        changed, cache = False, {}

        def append(name, node):
            signature = node.toxml()
            if signature not in signatures[name]:
                signatures[name][signature] = len(items[name])
                items[name].append(node)
                parents[name].appendChild(node)
                parents[name].setAttribute('count', str(len(items[name])))
            return signatures[name][signature]

        def style_id(base, background):
            key = base, background
            if key not in cache:
                xf = items['formats'][base].cloneNode(True)
                font = items['fonts'][int(xf.getAttribute('fontId') or 0)].cloneNode(True)
                for tag, value in (('name', FONT), ('sz', str(SIZE))):
                    nodes = _children(font, tag)
                    if not nodes:
                        nodes = [_element(styles, tag)]
                        font.appendChild(nodes[0])
                    nodes[0].setAttribute('val', value)
                for node in _children(font, 'scheme'):
                    font.removeChild(node)
                xf.setAttribute('fontId', str(append('fonts', font)))
                xf.setAttribute('applyFont', '1')
                if background is not None:
                    fill = _element(styles, 'fill')
                    pattern = _element(styles, 'patternFill')
                    pattern.setAttribute('patternType', 'solid')
                    foreground = _element(styles, 'fgColor')
                    foreground.setAttribute('rgb', 'FF' + background[1:])
                    pattern.appendChild(foreground)
                    fill.appendChild(pattern)
                    xf.setAttribute('fillId', str(append('fills', fill)))
                    xf.setAttribute('applyFill', '1')
                cache[key] = append('formats', xf)
            return cache[key]

        data = _children(sheet.documentElement, 'sheetData')[0]
        source_rows = {int(row.getAttribute('r')): row for row in _children(data, 'row')}
        for row in rows:
            if row['source_row'] is None:
                continue
            number = row['source_row']
            if number not in source_rows:
                raise ValueError(f'Saved template is missing source row {number}.')
            node = source_rows[number]
            existing = {c.getAttribute('r'): c for c in _children(node, 'c')}
            physical = {1} | {c['sheet_column'] for c in columns if c['sheet_column'] is not None}
            for column in sorted(physical):
                address = f'{_column(column)}{number}'
                cell = existing.get(address)
                if cell is None:
                    cell = _element(sheet, 'c')
                    cell.setAttribute('r', address)
                    following = next((c for c in _children(node, 'c')
                                      if (len(re.match('[A-Z]+', c.getAttribute('r'))[0]), c.getAttribute('r')) >
                                      (len(_column(column)), address)), None)
                    node.insertBefore(cell, following)
                    changed = True
                identifier = style_id(int(cell.getAttribute('s') or 0), row['target_background'])
                if cell.getAttribute('s') != str(identifier):
                    cell.setAttribute('s', str(identifier))
                    changed = True
        # Header/label typography uses cloned base fonts; text and colors stay.
        for row in _children(data, 'row'):
            for cell in _children(row, 'c'):
                identifier = style_id(int(cell.getAttribute('s') or 0), None)
                if cell.getAttribute('s') != str(identifier):
                    cell.setAttribute('s', str(identifier))
                    changed = True
        if not changed:
            return template
        output = BytesIO()
        with ZipFile(output, 'w') as destination:
            destination.comment = archive.comment
            for member in archive.infolist():
                payload = (sheet.toxml(encoding='utf-8') if member.filename == part else
                           styles.toxml(encoding='utf-8') if member.filename == 'xl/styles.xml' else
                           archive.read(member.filename))
                destination.writestr(member, payload)
        return output.getvalue()


def _validate(connection, *, apply):
    metadata = connection.execute('SELECT * FROM dataset').fetchall()
    if len(metadata) != 1 or metadata[0]['schema_version'] not in (7, 8):
        raise ValueError('Expected one schema-7/8 collection. No migrations are performed.')
    metadata = dict(metadata[0])
    kind = metadata.get('collection_type', 'etymon')
    if kind not in ('etymon', 'plain') or kind == 'plain' and metadata['schema_version'] != 8:
        raise ValueError('Unsupported collection type/schema combination.')
    now = datetime.now(timezone.utc).isoformat()
    if apply and connection.execute("SELECT 1 FROM edit_history WHERE status='active' AND (expires_at IS NULL OR expires_at>?) LIMIT 1", (now,)).fetchone():
        raise ValueError('A cell editor is active. Close/cancel editors and stop the app before applying.')
    metadata['collection_type'] = kind
    return metadata


def backup_database(path, directory):
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    destination = directory / f'{path.name}.formatting-backup-{stamp}.sqlite3'
    descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(descriptor)
    try:
        with closing(_connect(path)) as source, closing(sqlite3.connect(destination)) as target:
            source.backup(target)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return destination


def _history(connection, before, after, *, editor_name, now, action='save_cell'):
    connection.execute('''INSERT INTO edit_history
        (action,editor_name,occurred_at,finished_at,etimon_number,row_id,column_id,cell_id,
         label,label_number,column_name,trash_id,before_json,after_json)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (action, editor_name, now, now, before.get('etimon_number'), before.get('row_id'),
         before.get('column_id'), before.get('cell_id', before.get('id') if action == 'save_cell' else None),
         before.get('label'), before.get('label_number'), before.get('column'), before.get('trash_id'),
         json.dumps(before, ensure_ascii=False), json.dumps(after, ensure_ascii=False)))


def normalize_database(path, *, apply=False, backup_dir=None, editor_name='Local administrator', collection_name=None):
    """One read/write transaction per DB, no app startup, credentials or migrations."""
    path = Path(path).resolve()
    if not editor_name.strip() or len(editor_name) > 120 or any(ord(c) < 32 for c in editor_name):
        raise ValueError('Editor name must be 1–120 characters without control characters.')
    with closing(_connect(path, write=apply)) as connection:
        connection.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
        try:
            metadata = _validate(connection, apply=apply)
            plain = metadata['collection_type'] == 'plain'
            rows = [dict(r) for r in connection.execute('''SELECT r.*,coalesce(t.is_etymon,0) AS is_etymon,
                t.default_background FROM row_metadata r LEFT JOIN row_types t ON t.id=r.row_type_id ORDER BY r.sheet_row''')]
            columns = [dict(c) for c in connection.execute('SELECT * FROM column_definitions ORDER BY display_order,id')]
            for row in rows:
                if not plain and not row['default_background']:
                    raise ValueError(f"Row type {row['row_type_id']} has no saved default background; define it before cleanup.")
                row['target_background'] = '#FFFFFF' if plain else color(row['default_background'])
            row_by_id = {r['id']: r for r in rows}
            cells = [dict(c) for c in connection.execute('SELECT * FROM cell_records ORDER BY id')]
            changes, details, header_changes = [], [], []
            for before in cells:
                row = row_by_id[before['row_id']]
                detail = {k: before[k] for k in ('id', 'row_id', 'column_id', 'etimon_number', 'label', 'label_number', 'column')}
                detail.update(trash_id=row['trash_id'], before_text=before['plaintext_content'], flags=[])
                try:
                    result = normalize_html(before['content'], background=row['target_background'], is_etymon=row['is_etymon'])
                    after = dict(before)
                    after.update({k: result[k] for k in ('content', 'plaintext_content')})
                    after.update(nodiacritics_plaintext=remove_diacritics(result['plaintext_content']),
                                 background_color=row['target_background'], line_height=None)
                    fields = ('content', 'plaintext_content', 'nodiacritics_plaintext', 'background_color', 'line_height')
                    changed = any(before[k] != after[k] for k in fields)
                    detail.update(result, changed=changed, skipped=False)
                    if changed:
                        after['revision'] += 1
                        changes.append((before, after))
                except (UnsupportedHTML, ValueError) as error:
                    detail.update(changed=False, skipped=True, content='', whitespace={},
                                  flags=[{'kind': 'unsupported_formatting', 'message': str(error)}])
                details.append(detail)
            # Plain headings have rich HTML; exact names/IDs/order remain untouched.
            for column in columns:
                if column.get('header_html'):
                    try:
                        result = normalize_html(column['header_html'], background='#FFFFFF', clean_whitespace=False)
                        if result['plaintext_content'] != column['name']:
                            raise UnsupportedHTML('Heading HTML differs from its stored name; retain for review.')
                        if result['content'] != column['header_html']:
                            header_changes.append((column, {**column, 'header_html': result['content']}))
                        if result['flags']:
                            details.append(dict(id=None, row_id=None, column_id=column['id'], etimon_number=None,
                                label='Header', label_number=None, column=column['name'], trash_id=None,
                                changed=result['content'] != column['header_html'], skipped=False, **result))
                    except (UnsupportedHTML, ValueError) as error:
                        details.append(dict(id=None, row_id=None, column_id=column['id'], etimon_number=None,
                            label='Header', label_number=None, column=column['name'], trash_id=None,
                            before_text=column['name'], content='', changed=False, skipped=True, whitespace={},
                            flags=[{'kind': 'unsupported_formatting', 'message': str(error)}]))
            row_changes = [row for row in rows if row['background_color'] != row['target_background']]
            template = metadata['workbook'] if plain else normalize_template_backgrounds(metadata['workbook'], metadata['sheet_name'], rows, columns)
            report = dict(database=str(path), collection_id=metadata['id'],
                          collection_name=collection_name or metadata['sheet_name'], collection_type=metadata['collection_type'],
                          cells=len(cells), changed_cells=len(changes), changed_rows=len(row_changes),
                          changed_headers=len(header_changes), template_changed=template != metadata['workbook'],
                          flags=dict(Counter(f['kind'] for d in details for f in d['flags'])),
                          skipped_cells=sum(d['skipped'] for d in details), details=details, backup=None, applied=apply)
            if apply and (changes or row_changes or header_changes or report['template_changed']):
                report['backup'] = str(backup_database(path, Path(backup_dir) if backup_dir else path.parent))
                now = datetime.now(timezone.utc).isoformat()
                for before, after in changes:
                    connection.execute('''UPDATE cells SET content=?,plaintext_content=?,nodiacritics_plaintext=?,
                        background_color=?,line_height=NULL,revision=? WHERE id=?''',
                        (after['content'], after['plaintext_content'], after['nodiacritics_plaintext'],
                         after['background_color'], after['revision'], after['id']))
                    _history(connection, before, after, editor_name=editor_name, now=now)
                affected = {before['row_id'] for before, after in changes} | {r['id'] for r in row_changes}
                for identifier in affected:
                    row = row_by_id[identifier]
                    after = {**row, 'background_color': row['target_background'], 'generation': row['generation'] + 1}
                    connection.execute('UPDATE row_metadata SET background_color=?,generation=generation+1 WHERE id=?',
                                       (row['target_background'], identifier))
                    if row in row_changes:
                        _history(connection, {**row, 'row_id': identifier}, after,
                                 editor_name=editor_name, now=now, action='normalize_formatting')
                for before, after in header_changes:
                    connection.execute('UPDATE column_definitions SET header_html=? WHERE id=?', (after['header_html'], before['id']))
                    _history(connection, {**before, 'column_id': before['id'], 'column': before['name']}, after,
                             editor_name=editor_name, now=now, action='normalize_formatting')
                connection.execute('UPDATE dataset SET workbook=?,content_revision=content_revision+1', (template,))
                connection.commit()
            else:
                connection.rollback()
            return report
        except BaseException:
            connection.rollback()
            raise


def website_base(value):
    parts = urlsplit(value)
    if parts.scheme not in ('http', 'https') or not parts.netloc or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError('--base-url must be an http(s) website URL without credentials, query or fragment.')
    return value.rstrip('/') + '/'


def review_url(report, detail, base_url):
    """Use existing browser routes; label the location instead of promising a locator."""
    if not base_url:
        return None
    identifier = quote(report['collection_id'], safe='')
    if detail.get('trash_id'):
        return base_url + f"admin/collections/{identifier}/trash/{int(detail['trash_id'])}"
    path = base_url + f'collections/{identifier}/'
    if detail.get('etimon_number') is not None:
        return path + '?' + urlencode(dict(reset=1, etimon=detail['etimon_number'], plaintext=0))
    if detail.get('row_id') is not None:
        # A plain view has no exact-cell route yet. Search for a surviving word;
        # the report's stable row ID/number distinguishes repeated results.
        words = re.findall(r'[^\W\d_][\w’\'-]*', detail.get('plaintext_content', detail['before_text']), re.UNICODE)
        word = max(words, key=len, default='')[:80]
        return path + '?' + urlencode(dict(search=1, q=word, column=detail['column'], plaintext=0))
    return path + '?' + urlencode(dict(reset=1, plaintext=0))


def _location(detail):
    if detail.get('row_id') is None:
        return f"Header · {detail['column']} (column ID {detail['column_id']})"
    row = (f"Etymon {detail['etimon_number']} · {detail['label']} #{detail['label_number']}"
           if detail['etimon_number'] is not None else f"Plain row #{detail['label_number']}")
    return f"{row} · {detail['column']} · cell ID {detail['id']}, row ID {detail['row_id']}"


def html_report(reports, base_url=None):
    timestamp = datetime.now(timezone.utc).isoformat()
    parts = ['<!doctype html><html lang="en"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<title>Parallel Words formatting cleanup</title>',
             '<style>body{font:16px system-ui;margin:2rem auto;max-width:1100px;padding:0 1rem;color:#222;background:white}'
             'article{border:1px solid #bbb;padding:1rem;margin:1rem 0}pre,.sample{white-space:pre-wrap;overflow-wrap:anywhere;max-height:24rem;overflow:auto}'
             'summary{cursor:pointer}a{color:#0645ad}.flag{border-left:4px solid #bd7500;padding:.5rem}.swatch{display:inline-block;padding:.3rem;border:1px solid #555}'
             'h2{border-top:2px solid #999;padding-top:1rem}.sample div{margin:0}.meta{color:#555}</style>',
             '<h1>Parallel Words formatting cleanup</h1>',
             f'<p class="meta">Generated {escape(timestamp)}. All IDs refer to the inspected database snapshot.</p>',
             f'<p>Times New Roman {SIZE} pt. Ordinary spaces at cell/line edges are removed; internal runs of {SPACE_BREAK}+ spaces become one newline; '
             f'runs of {SPACE_REVIEW}–{SPACE_BREAK - 1} spaces are retained and flagged. Existing line breaks and nonbreaking spaces survive.</p>',
             '<p>Foreground colors are preserved. Contrast flags compare against the resulting cell/text background; ratios below 3 are flagged. '
             'Plain headings retain their exact names and whitespace. Content beginning with = is retained and flagged; this script does not change the exporter.</p>',
             '<p>Browser links open an etymon or search a plain table, not a guaranteed exact-cell location. Use the row/category/column and stable IDs below to identify duplicates. '
             'Links use normal browser navigation and may change its current search/selection. Trash links require administrator access. '
             'Without --base-url, locations are shown without links. Removed whole collections must first be restored to browse them.</p>']
    for report in reports:
        summary = (f"{report['changed_cells']}/{report['cells']} cells, {report['changed_rows']} row backgrounds, "
                   f"{report['changed_headers']} headings; {report['skipped_cells']} items skipped")
        parts += [f"<h2>{escape(report['collection_name'])}</h2>",
                  f"<p>{'APPLIED' if report['applied'] else 'READ-ONLY PREVIEW'}: {escape(summary)}.</p>",
                  f"<p class=meta>{escape(report['database'])}<br>Collection UUID: {escape(report['collection_id'])}</p>"]
        if report['backup']:
            parts.append(f"<p>Backup: {escape(report['backup'])}</p>")
        flagged = [d for d in report['details'] if d['flags']]
        unflagged = [d for d in report['details'] if not d['flags'] and d['changed']]

        def item(detail):
            url = review_url(report, detail, base_url)
            output = [f'<article><h3>{escape(_location(detail))}</h3>']
            if url:
                output.append(f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">Open in website</a>')
            output.append(f"<p>{'SKIPPED — unchanged cell' if detail['skipped'] else 'Change proposed/applied' if detail['changed'] else 'Already normalized; review flag remains'}.</p>")
            for flag in detail['flags']:
                output.append(f"<div class=flag><strong>{escape(flag['kind'])}</strong>: {escape(flag['message'])}")
                if 'foreground' in flag:
                    foreground, background = flag['foreground'], flag['background']
                    output.append(f'<p>Foreground {foreground}; background {background}; contrast {flag["contrast"]}:1. '
                                  f'<span class=swatch style="color:{foreground};background-color:{background}">Sample text</span></p>')
                for run in flag.get('runs', []):
                    output.append(f'<p>{run["length"]} spaces: <code>{escape(run["context"])}</code></p>')
                output.append('</div>')
            if detail['whitespace']:
                output.append('<p>Whitespace: ' + escape(json.dumps(detail['whitespace'])) + '</p>')
            output.append('<details><summary>Original text (readable even when its stored color is invisible)</summary><pre>' + escape(detail['before_text']) + '</pre></details>')
            if not detail['skipped']:
                # Only HTML generated by our strict allowlisted renderer is used.
                output.append('<details><summary>Resulting formatting</summary><div class=sample>' + detail['content'] + '</div></details>')
            output.append('</article>')
            return ''.join(output)

        parts += [item(d) for d in flagged]
        parts.append(f'<details><summary>Other changed cells ({len(unflagged)})</summary>')
        parts += [item(d) for d in unflagged]
        parts.append('</details>')
    parts.append('</html>')
    return '\n'.join(parts)


def write_report(path, reports, base_url=None):
    """Create a private report exclusively: never replace an existing file/DB."""
    with open(path, 'x', encoding='utf-8', opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
        stream.write(html_report(reports, base_url))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path, nargs='*')
    parser.add_argument('--catalog', type=Path)
    parser.add_argument('--collection', action='append', help='Active collection name/UUID; repeatable.')
    parser.add_argument('--all', action='store_true', help='All active collections, excluding Collections Trash.')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true', help='Read-only preview (default); app may remain running.')
    mode.add_argument('--apply', action='store_true', help='Stop app first. Back up and commit per collection.')
    parser.add_argument('--backup-dir', type=Path)
    parser.add_argument('--editor-name', default='Local administrator')
    parser.add_argument('--report', type=Path, help='Create a new private HTML report; existing files are never replaced.')
    parser.add_argument('--base-url', help='Website origin/prefix for browser review links.')
    parser.add_argument('--details', action='store_true', help='Also print unflagged changed-cell locations.')
    args = parser.parse_args(argv)
    try:
        base_url = website_base(args.base_url) if args.base_url else None
        paths = _targets(args)
        if args.report and args.report.exists():
            raise ValueError(f'Report already exists: {args.report}. Choose a new filename.')
        # Check report destination before making any database changes.
        if args.report:
            with open(args.report, 'x', opener=lambda name, flags: os.open(name, flags, 0o600)):
                pass
            args.report.unlink()
        names = {}
        if args.catalog:
            with closing(_connect(args.catalog)) as connection:
                names = {Path(r['database_path']).resolve(): r['name'] for r in connection.execute('SELECT name,database_path FROM collections')}
        # Validate/preview every selected collection before the first write.
        previews = [normalize_database(path, editor_name=args.editor_name, collection_name=names.get(path)) for path in paths]
        if args.apply:
            # Check every target for active editors before applying to the first.
            for path in paths:
                with closing(_connect(path)) as connection:
                    _validate(connection, apply=True)
        reports = []
        for path, preview in zip(paths, previews):
            report = normalize_database(path, apply=True, backup_dir=args.backup_dir,
                        editor_name=args.editor_name, collection_name=names.get(path)) if args.apply else preview
            reports.append(report)
            print(f"{'APPLIED' if args.apply else 'DRY RUN'}: {report['collection_name']} ({path})")
            print(f"  {report['changed_cells']}/{report['cells']} cells; {report['changed_rows']} row backgrounds; {report['changed_headers']} headings; template {'patched' if report['template_changed'] else 'unchanged'}")
            print('  Flags: ' + (', '.join(f'{key}={value}' for key, value in report['flags'].items()) or 'none'))
            if report['backup']:
                print('  Backup: ' + report['backup'])
            for detail in report['details']:
                if detail['flags'] or args.details and detail['changed']:
                    print('  ' + _location(detail) + ': ' + (', '.join(f['kind'] for f in detail['flags']) or 'formatting/whitespace'))
                    url = review_url(report, detail, base_url)
                    if url:
                        print('    ' + url)
        if args.report:
            write_report(args.report, reports, base_url)
            print('HTML report: ' + str(args.report.resolve()))
        print('Finished. Restart the app and reload browsers. Existing export behavior is unchanged.' if args.apply else
              'No databases changed. Review flags, close editors and stop the app before repeating with --apply and a new report filename.')
        return 0
    except (OSError, ValueError, sqlite3.Error, BadZipFile, ExpatError, KeyError) as error:
        parser.exit(1, f'Error: {error}\nEarlier collections may already have committed if --apply was used; retain all printed backups.\n')


if __name__ == '__main__':
    raise SystemExit(main())
