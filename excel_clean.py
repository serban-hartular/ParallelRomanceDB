"""Fresh worksheets from SQLite snapshots; never read imported workbook blobs."""

from copy import copy
from html.parser import HTMLParser
from io import BytesIO
import math
import re
import unicodedata
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

from openpyxl import Workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from excel_merge import sheet_titles
from i18n import gettext as _


DEFAULT_FONT = Font(name='Times New Roman', sz=12, color='FF000000')
THIN_BLACK = Side(style='thin', color='FF000000')
TABLE_BORDER = Border(left=THIN_BLACK, right=THIN_BLACK, top=THIN_BLACK, bottom=THIN_BLACK)
# Keep exported tables scannable. Users can enlarge a row in Excel when needed;
# this is an export default, not Excel's own maximum of 409 points.
MAX_HEIGHT = 120
# (minimum width, maximum width, scale applied to the text-width estimate)
WIDTH_POLICY = {'etymon': (9, 35, 0.5), 'plain': (18, 70, 1)}
BLOCKS = {'p', 'div', 'li', 'blockquote', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
VOID = {'br', 'hr', 'img', 'input', 'meta', 'link', 'wbr'}
NAMED_COLORS = dict(zip(
    'black silver gray white maroon red purple fuchsia green lime olive yellow navy blue teal aqua orange'.split(),
    '000000 C0C0C0 808080 FFFFFF 800000 FF0000 800080 FF00FF 008000 00FF00 808000 FFFF00 000080 0000FF 008080 00FFFF FFA500'.split()))


def rgb(value):
    value = value.strip().lower()
    if value in NAMED_COLORS:
        return 'FF' + NAMED_COLORS[value]
    if re.fullmatch(r'#[0-9a-f]{3}', value):
        return 'FF' + ''.join(c * 2 for c in value[1:]).upper()
    if re.fullmatch(r'#[0-9a-f]{6}', value):
        return 'FF' + value[1:].upper()
    match = re.fullmatch(r'rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)', value)
    if match and all(int(c) <= 255 for c in match.groups()):
        return 'FF' + ''.join(f'{int(c):02X}' for c in match.groups())
    return None


def declarations(source):
    # Saved editor/import CSS uses simple declarations. Quoted font-family
    # lists may contain semicolons, so do not split inside quotes/functions.
    from normalize_etymon_colors import _declarations
    result = {}
    for token in _declarations(source):
        key, separator, value = token.partition(':')
        if separator:
            result[key.strip().lower()] = re.sub(r'\s*!important\s*$', '', value.strip(), flags=re.I)
    return result


def inline_font(font):
    return InlineFont(rFont=font.name, sz=font.sz, b=font.b, i=font.i,
                      color=copy(font.color), u=font.u, strike=font.strike,
                      vertAlign=font.vertAlign)


def cell_font(font):
    return Font(name=font.rFont, sz=font.sz, b=font.b, i=font.i,
                color=copy(font.color), u=font.u, strike=font.strike,
                vertAlign=font.vertAlign)


class RichHTML(HTMLParser):
    """Decode saved HTML as text/font runs, never as workbook instructions."""

    def __init__(self, source, base_font=DEFAULT_FONT):
        super().__init__(convert_charrefs=True)
        self.root = {'tag': 'root', 'attrs': {}, 'children': []}
        self.stack = [self.root]
        self.background = None
        self.highlights = False
        self.font = inline_font(base_font)
        self.feed(source)
        self.close()
        self.parts = self.render(self.root, self.font, outer=True)

    def handle_starttag(self, tag, attrs):
        node = {'tag': tag, 'attrs': dict(attrs), 'children': []}
        self.stack[-1]['children'].append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index]['tag'] == tag:
                del self.stack[index:]
                break

    def handle_data(self, text):
        self.stack[-1]['children'].append(text)

    def style(self, node, inherited, outer):
        font = copy(inherited)
        tag, attrs = node['tag'], node['attrs']
        styles = declarations(attrs.get('style', ''))
        if tag in ('b', 'strong'): font.b = True
        if tag in ('i', 'em'): font.i = True
        if tag == 'u': font.u = 'single'
        if tag in ('s', 'strike', 'del'): font.strike = True
        if tag in ('sup', 'sub'):
            font.vertAlign = 'superscript' if tag == 'sup' else 'subscript'
        family = styles.get('font-family', attrs.get('face', ''))
        if family:
            font.rFont = family.split(',')[0].strip(' \"\'')
        size = styles.get('font-size', '')
        if re.fullmatch(r'\d+(?:\.\d+)?(?:pt|px)', size):
            font.sz = float(size[:-2]) * (0.75 if size.endswith('px') else 1)
        # Excel itself scales superscripts/subscripts; keeping the base size
        # avoids applying the browser's 'smaller' scaling twice.
        if 'font-weight' in styles:
            weight = styles['font-weight'].lower()
            font.b = weight == 'bold' or weight.isdigit() and int(weight) >= 600
        if 'font-style' in styles:
            font.i = styles['font-style'].lower() in ('italic', 'oblique')
        decorations = styles.get('text-decoration-line', styles.get('text-decoration'))
        if decorations is not None:
            font.u = ('double' if styles.get('text-decoration-style') == 'double' else 'single') if 'underline' in decorations else None
            font.strike = 'line-through' in decorations
        if 'vertical-align' in styles:
            font.vertAlign = {'super': 'superscript', 'sub': 'subscript'}.get(styles['vertical-align'])
        color = rgb(styles.get('color', attrs.get('color', '')))
        if color:
            font.color = color
        background = rgb(styles.get('background-color', styles.get('background', attrs.get('bgcolor', ''))))
        if outer:
            self.font = copy(font)
            self.background = background
        elif background or tag == 'mark':
            self.highlights = True
        return font

    def render(self, node, inherited, *, outer=False):
        if node['tag'] in ('script', 'style'):
            return []
        font = self.style(node, inherited, outer) if node['tag'] != 'root' else inherited
        if node['tag'] == 'br':
            return [TextBlock(copy(font), '\n')]
        children = node['children']
        if node['tag'] in BLOCKS and len(children) == 1 and isinstance(children[0], dict) and children[0]['tag'] == 'br':
            return []  # Empty paragraph placeholder, not a stored text newline.
        parts, previous_block = [], False
        for index, child in enumerate(children):
            block = isinstance(child, dict) and child['tag'] in BLOCKS
            if index and (block or previous_block):
                parts.append(TextBlock(copy(font), '\n'))
            if isinstance(child, str):
                if child:
                    parts.append(TextBlock(copy(font), child))
            else:
                parts.extend(self.render(child, font, outer=node['tag'] == 'root' and len(children) == 1))
            previous_block = block
        return parts


def ordered_rows(snapshot):
    rows = [r for r in snapshot['rows'] if r.get('trash_id') is None]
    if snapshot['dataset'].get('collection_type') == 'plain':
        return rows
    types = {t['id']: t for t in snapshot['row_types']}
    marker = next(t for t in types.values() if t['is_etymon'])
    groups = {}
    for row in rows:
        groups.setdefault(row['etimon_number'], []).append(row)
    result = []
    for number in snapshot['etymon_order']:
        section = groups.get(number, [])
        if not any(types[r['row_type_id']]['is_etymon'] for r in section):
            result.append({'id': None, 'etimon_number': number, 'label': marker['name'],
                           'row_type_id': marker['id'], 'background_color': marker['default_background']})
        result.extend(section)
    return result


def text_units(text, font):
    """Conservative font-independent width estimate in normal-font characters."""
    result = 0
    for c in text:
        if c == '\t': result += 4
        elif unicodedata.combining(c) or unicodedata.category(c) in ('Cf', 'Mn', 'Me'): pass
        elif unicodedata.east_asian_width(c) in ('W', 'F'): result += 2
        elif c in 'MW@%': result += 1.4
        else: result += 1
    return result * (font.sz or 12) / 12 * (1.07 if font.b else 1)


def estimated_height(value, width, spacing=1.6):
    # Leave space for cell padding and for words that wrap before the edge.
    capacity = max(1, (width - 2) * 0.85)
    lines, occupied, size = 1, 0, 12
    for part in value:
        font = part.font
        size = max(size, font.sz or 12)
        for token in re.split('(\n)', part.text):
            if token == '\n':
                lines += 1
                occupied = 0
            elif token:
                occupied += text_units(token, font)
                if occupied > capacity:
                    extra = max(0, math.ceil(occupied / capacity) - 1)
                    lines += extra
                    occupied -= extra * capacity
    return lines * size * spacing + 5


def populate(sheet, snapshot):
    plain = snapshot['dataset'].get('collection_type') == 'plain'
    minimum_width, maximum_width, width_scale = WIDTH_POLICY['plain' if plain else 'etymon']
    columns = sorted(snapshot['columns'], key=lambda c: (c.get('display_order', c['sheet_column']), c['id'])) if plain else sorted(snapshot['columns'], key=lambda c: c['sheet_column'])
    rows = ordered_rows(snapshot)
    count = len(columns) + (0 if plain else 1)
    if count > 16384 or len(rows) + 1 > 1048576:
        raise ValueError(_('The selected collection exceeds Excel worksheet row or column limits.'))
    cells = {(c['row_id'], c['column_id']): c for c in snapshot['cells']}
    types = {t['id']: t for t in snapshot.get('row_types', [])}
    widths, heights, values = {}, {}, {}

    def add(number, column, html='', text='', background='', fallback=DEFAULT_FONT, spacing=1.6):
        parsed = RichHTML(html, fallback)
        value = CellRichText(parsed.parts if html else [TextBlock(inline_font(fallback), text)] if text else [])
        text = str(value)
        if text.lstrip().startswith('='):
            value, text = CellRichText(), ''
        # Validate before openpyxl can silently truncate a plain string. Count
        # UTF-16 units conservatively for supplementary Unicode characters.
        if len(text.encode('utf-16-le')) // 2 > 32767 or text.count('\n') > 253:
            raise ValueError(_('Cell {cell} in worksheet {sheet} exceeds Excel text or line-break limits; no text was truncated.', cell=f'{get_column_letter(column)}{number}', sheet=sheet.title))
        cell = sheet.cell(number, column)
        cell.font = cell_font(parsed.font)
        if value and all(part.font == value[0].font for part in value):
            cell.font = cell_font(value[0].font)
            cell.value = text
        else:
            cell.value = value if value else ''
        cell.data_type = 's'
        cell.number_format = '@'
        cell.alignment = Alignment(horizontal='left', vertical='top', wrap_text=True, shrink_to_fit=False)
        cell.border = TABLE_BORDER
        fill = rgb(background) or parsed.background or 'FFFFFFFF'
        cell.fill = PatternFill('solid', fgColor=fill)
        messages = []
        if parsed.highlights:
            messages.append(_('Excel cannot reproduce background highlights within a cell; the saved highlights remain in Parallel Words.'))
        if messages:
            cell.comment = Comment('\n'.join(messages), 'Parallel Words')
        longest = 0
        # A long paragraph can widen its column up to the cap, never to hundreds
        # of characters. Short columns remain compact.
        if value:
            line_widths, current = [], 0
            for part in value:
                segments = part.text.split('\n')
                for index, segment in enumerate(segments):
                    if index:
                        line_widths.append(current); current = 0
                    current += text_units(segment, part.font)
            line_widths.append(current)
            longest = max(line_widths)
        widths[column] = max(widths.get(column, minimum_width), min(maximum_width, (longest + 3) * width_scale))
        values[(number, column)] = (value, spacing)

    offset = 0 if plain else 1
    if not plain:
        add(1, 1, text='Label')
    for index, column in enumerate(columns, 1 + offset):
        add(1, index, column.get('header_html') or '', column['name'])
    for number, row in enumerate(rows, 2):
        row_fill = row.get('background_color') or types.get(row.get('row_type_id'), {}).get('default_background', '')
        if not plain:
            label_font = copy(DEFAULT_FONT)
            if types[row['row_type_id']]['is_etymon']:
                label_font.color = 'FFFF0000'
            add(number, 1, text=row['label'], background=row_fill, fallback=label_font)
        for index, column in enumerate(columns, 1 + offset):
            record = cells.get((row['id'], column['id']), {})
            fallback = copy(DEFAULT_FONT)
            if not plain and types[row['row_type_id']]['is_etymon']:
                fallback.color = 'FFFF0000'
            add(number, index, record.get('content', ''), record.get('plaintext_content', ''),
                record.get('background_color') or row_fill, fallback,
                record.get('line_height') or 1.6)
    for column, width in widths.items():
        sheet.column_dimensions[get_column_letter(column)].width = width
    for (number, column), (value, spacing) in values.items():
        height = estimated_height(value, widths[column], spacing)
        heights[number] = max(heights.get(number, 24.2), height)
    for number, height in heights.items():
        sheet.row_dimensions[number].height = min(MAX_HEIGHT, height)
    sheet.freeze_panes = 'A2'
    sheet.print_title_rows = '1:1'


def snapshots_workbook_bytes(collections):
    from excel_export import _rich_text_tree
    collections = list(collections)
    book = Workbook()
    book.remove(book.active)
    # Normal style controls implicit fonts and Excel's column width units.
    book._fonts[0] = copy(DEFAULT_FONT)
    book._named_styles[0].font = copy(DEFAULT_FONT)
    try:
        for title, (_, snapshot) in zip(sheet_titles([n for n, _ in collections]), collections):
            populate(book.create_sheet(title), snapshot)
        output = BytesIO()
        book.save(output)
        # openpyxl omits explicit rich-run resets and xml:space on whitespace-
        # only runs. Apply the same existing preservation helper to fresh cells.
        fixed = BytesIO()
        namespace = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
        with ZipFile(BytesIO(output.getvalue())) as source, ZipFile(fixed, 'w', compression=ZIP_DEFLATED) as target:
            for member in source.infolist():
                payload = source.read(member.filename)
                match = re.fullmatch(r'xl/worksheets/sheet(\d+)\.xml', member.filename)
                if match:
                    sheet = book.worksheets[int(match[1]) - 1]
                    root = ET.fromstring(payload)
                    for node in root.iter(f'{{{namespace}}}c'):
                        cell = sheet[node.get('r')]
                        if isinstance(cell.value, CellRichText):
                            original = node.find(f'{{{namespace}}}is')
                            if original is not None:
                                node.remove(original)
                            tree = _rich_text_tree(cell.value)
                            for item in tree.iter():
                                item.tag = f'{{{namespace}}}' + item.tag.rsplit('}', 1)[-1]
                            node.append(tree)
                    payload = ET.tostring(root, encoding='utf-8', xml_declaration=True).replace(b'\r', b'&#13;')
                target.writestr(member, payload)
        return fixed.getvalue()
    finally:
        book.close()
