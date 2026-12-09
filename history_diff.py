"""Escaped, bounded-cost history comparisons; never render saved HTML as markup."""

from difflib import SequenceMatcher
from html.parser import HTMLParser
import json
import re

from markupsafe import Markup, escape
import regex

from i18n import gettext as _


class _Text(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.root = ('root', [])
        self.stack = [self.root]
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        node = (tag, [])
        self.stack[-1][1].append(node)
        if tag not in ('br', 'img', 'hr', 'wbr', 'input', 'meta', 'link'):
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def handle_data(self, text):
        self.stack[-1][1].append(text)

    @staticmethod
    def text(node):
        if isinstance(node, str):
            return node
        tag, children = node
        if tag in ('script', 'style'):
            return ''
        if tag == 'br':
            return '\n'
        # An empty Quill paragraph's <br> is a placeholder, not a second break.
        if tag in ('p', 'div') and children == [('br', [])]:
            return ''
        parts, previous_block = [], False
        for child in children:
            block = not isinstance(child, str) and child[0] in ('p', 'div')
            if parts and (block or previous_block):
                parts.append('\n')
            parts.append(_Text.text(child))
            previous_block = block
        return ''.join(parts)


def visible_text(cell):
    """Use saved HTML to retain whitespace trimmed from old search snapshots."""
    content = cell.get('content')
    if isinstance(content, str) and content:
        parser = _Text(content)
        return parser.text(parser.root)
    return cell.get('plaintext_content') or ''


def _chunks(before, after):
    """Fine character/grapheme diffs for small edits; tokens/blocks for large ones."""
    if before == after:
        return [('equal', before, after)]
    if max(len(before), len(after)) <= 4096 and len(before) * len(after) <= 1_000_000:
        left, right = regex.findall(r'\X', before), regex.findall(r'\X', after)
    else:
        left, right = (re.findall(r'\s+|\w+|[^\w\s]+', value) for value in (before, after))
    if len(left) * len(right) > 1_000_000 or max(len(left), len(right)) > 12000:
        # Avoid quadratic behavior on very large/repetitive historical snapshots.
        # Preserve every character, highlighting only the differing middle block.
        start, end = 0, 0
        while start < min(len(left), len(right)) and left[start] == right[start]:
            start += 1
        while end < min(len(left), len(right)) - start and left[-end - 1] == right[-end - 1]:
            end += 1
        stop_left, stop_right = len(left) - end, len(right) - end
        return [('equal', ''.join(left[:start]), ''.join(right[:start])),
                ('replace', ''.join(left[start:stop_left]), ''.join(right[start:stop_right])),
                ('equal', ''.join(left[stop_left:]), ''.join(right[stop_right:]))]
    result = []
    for tag, a, b, c, d in SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
        old, new = ''.join(left[a:b]), ''.join(right[c:d])
        if tag == 'replace' and max(len(old), len(new)) <= 1024 and len(old) * len(new) <= 100_000:
            # A changed word still shows which letters/diacritics actually changed.
            x, y = regex.findall(r'\X', old), regex.findall(r'\X', new)
            result.extend((kind, ''.join(x[i:j]), ''.join(y[k:l]))
                          for kind, i, j, k, l in SequenceMatcher(None, x, y, autojunk=False).get_opcodes())
        else:
            result.append((tag, old, new))
    return result


def _changed_whitespace(text):
    """Visible markers make red underlining/strike-through meaningful for spaces."""
    output = []
    for value in re.split(r'(\s+)', text):
        if not value:
            continue
        if not value.isspace():
            output.append(escape(value))
            continue
        for match in re.finditer(r'(\s)\1*', value):
            run = match.group()
            character, count = run[0], len(run)
            markers = {
                ' ': ('·', _('Spaces: {count}', count=count)),
                '\t': ('⇥', _('Tabs: {count}', count=count)),
                '\r': ('␍', _('Carriage returns: {count}', count=count)),
                '\n': ('↵', _('Line breaks: {count}', count=count)),
                '\u00a0': ('⍽', _('Nonbreaking spaces: {count}', count=count)),
                '\u202f': ('⍽', _('Narrow nonbreaking spaces: {count}', count=count)),
            }
            symbol, label = markers.get(character, ('␠', _('Whitespace U+{code}: {count}', code=f'{ord(character):04X}', count=count)))
            # Long runs remain inspectable without hundreds of decorative dots.
            display = symbol * count if count <= 8 else f'⟦{count} × {symbol}⟧'
            output.append(Markup('<span class="diff-whitespace" title="{}" aria-label="{}">{}</span>').format(
                label, label, display))
            if character == '\n':
                output.append(Markup('\n') * min(count, 3))
    return Markup('').join(output)


def text_diff(before, after):
    """Return safe before/after HTML; caller supplies only strings, never markup."""
    left, right = [], []
    for tag, old, new in _chunks(before, after):
        if tag == 'equal':
            left.append(escape(old))
            right.append(escape(new))
        else:
            if old:
                left.append(Markup('<del class="history-removed">{}</del>').format(_changed_whitespace(old)))
            if new:
                right.append(Markup('<ins class="history-added">{}</ins>').format(_changed_whitespace(new)))
    return Markup('').join(left), Markup('').join(right)


def _cells(snapshot):
    if not isinstance(snapshot, dict):
        return []
    if isinstance(snapshot.get('cells'), list):
        return snapshot['cells']
    if 'content' in snapshot:
        return [snapshot]
    if 'header_html' in snapshot:
        return [{**snapshot, 'content': snapshot.get('header_html') or '',
                 'plaintext_content': snapshot.get('name', ''), 'column': snapshot.get('name', '')}]
    return []


def _key(cell):
    if cell.get('row_id') is not None and cell.get('column_id') is not None:
        return ('position', cell['row_id'], cell['column_id'])
    if cell.get('id') is not None:
        return ('id', cell['id'])
    return ('labels', cell.get('etimon_number'), cell.get('label'), cell.get('label_number'), cell.get('column'))


def comparison(before, after):
    """Pair cells by permanent identity, so insertions/order changes do not mispair."""
    left = {_key(cell): cell for cell in _cells(before)}
    right = {_key(cell): cell for cell in _cells(after)}
    cells = []
    for key in dict.fromkeys([*left, *right]):
        a, b = left.get(key), right.get(key)
        old, new = visible_text(a) if a else '', visible_text(b) if b else ''
        old_html, new_html = (a or {}).get('content') or '', (b or {}).get('content') or ''
        text_a, text_b = text_diff(old, new)
        html_a, html_b = text_diff(old_html, new_html)
        spacing_a, spacing_b = text_diff(str((a or {}).get('line_height') or _('Inherited')),
                                       str((b or {}).get('line_height') or _('Inherited')))
        cells.append(dict(before=a, after=b, before_text=text_a, after_text=text_b,
                          before_html=html_a, after_html=html_b, before_spacing=spacing_a, after_spacing=spacing_b,
                          text_changed=old != new, formatting_changed=old_html != new_html or
                          (a or {}).get('background_color') != (b or {}).get('background_color') or
                          (a or {}).get('line_height') != (b or {}).get('line_height')))
    old_json = json.dumps(before, ensure_ascii=False, indent=2, sort_keys=True) if before else ''
    new_json = json.dumps(after, ensure_ascii=False, indent=2, sort_keys=True) if after else ''
    json_a, json_b = text_diff(old_json, new_json)
    return dict(cells=cells, before_json=json_a, after_json=json_b)
