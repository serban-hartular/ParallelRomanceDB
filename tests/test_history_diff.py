"""History diffs are read-only, escaped, Unicode/whitespace-aware HTML views."""

from html.parser import HTMLParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from werkzeug.security import generate_password_hash

from collection_catalog import CollectionCatalog
from history_diff import comparison, text_diff, visible_text
from main import create_app
from normalize_formatting import normalize_database
from tests.test_admin import Inputs


class Parsed(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.text = ''
        self.feed(str(source))

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, text):
        self.text += text


class DiffTests(unittest.TestCase):
    def test_insert_delete_replace_and_unchanged_fragments_are_escaped(self):
        before, after = text_diff('café <script>old</script>', 'café <script>new</script>')
        self.assertIn('<del class="history-removed">old</del>', before)
        self.assertIn('<ins class="history-added">new</ins>', after)
        self.assertNotIn('<script>', before)
        self.assertNotIn('<script>', after)
        self.assertEqual(Parsed(before).text, 'café <script>old</script>')
        self.assertEqual(Parsed(after).text, 'café <script>new</script>')
        self.assertEqual(text_diff('Șț & œ', 'Șț & œ'), ('Șț &amp; œ', 'Șț &amp; œ'))
        self.assertEqual(text_diff('', 'new')[0], '')
        self.assertEqual(text_diff('old', '')[1], '')

    def test_whitespace_is_visible_counted_underlined_and_struck(self):
        before, after = text_diff('definition' + ' ' * 448 + 'translation', 'definition\ntranslation')
        self.assertIn('⟦448 × ·⟧', before)
        self.assertIn('Spaces: 448', before)
        self.assertIn('<del class="history-removed">', before)
        self.assertIn('<ins class="history-added">', after)
        self.assertIn('↵', after)
        self.assertIn('Line breaks: 1', after)
        for text, marker in [(' ', '·'), ('\t', '⇥'), ('\r', '␍'), ('\u00a0', '⍽'), ('\u202f', '⍽'), ('\u2009', '␠')]:
            with self.subTest(text=repr(text)):
                result, _ = text_diff('a' + text + 'b', 'ab')
                self.assertIn(marker, result)
        before, after = text_diff('  word  ', 'word')
        self.assertEqual(before.count('Spaces: 2'), 4)  # title plus aria-label, twice
        self.assertNotIn('<ins', after)

    def test_graphemes_keep_combining_diacritics_together(self):
        before, after = text_diff('e\u0301cole', 'ecole')
        self.assertIn('>e\u0301</del>', before)
        self.assertIn('>e</ins>', after)

    def test_html_text_extraction_preserves_outer_whitespace_and_paragraphs(self):
        self.assertEqual(visible_text(dict(content='<div>  A&amp;B  </div>', plaintext_content='A&B')), '  A&B  ')
        self.assertEqual(visible_text(dict(content='<p>A</p><p><br></p><p>B</p>')), 'A\n\nB')
        self.assertEqual(visible_text(dict(content='<div>A<br/>B</div>')), 'A\nB')
        self.assertEqual(visible_text(dict(content='<div><b>Ș</b><i>ț</i></div>')), 'Șț')
        self.assertEqual(visible_text(dict(plaintext_content='legacy text')), 'legacy text')

    def test_permanent_ids_match_cells_across_reordered_snapshots(self):
        a = dict(id=1, row_id=10, column_id=20, content='A', plaintext_content='A')
        b = dict(id=2, row_id=11, column_id=20, content='B', plaintext_content='B')
        result = comparison(dict(cells=[a, b]), dict(cells=[b, {**a, 'content': 'edited'}]))
        self.assertEqual(result['cells'][0]['after']['id'], 1)
        self.assertTrue(result['cells'][0]['text_changed'])
        self.assertFalse(result['cells'][1]['text_changed'])
        missing = {**a, 'id': None, 'content': '', 'plaintext_content': ''}
        self.assertEqual(len(comparison(missing, a)['cells']), 1)

    def test_formatting_metadata_headers_additions_and_deletions(self):
        before = dict(id=1, content='<b>A</b>', plaintext_content='A', line_height=2)
        after = {**before, 'content': '<i>A</i>', 'line_height': None}
        result = comparison(before, after)
        cell = result['cells'][0]
        self.assertFalse(cell['text_changed'])
        self.assertTrue(cell['formatting_changed'])
        self.assertIn('history-removed', cell['before_html'])
        self.assertIn('history-added', cell['after_html'])
        self.assertIn('history-added', cell['after_spacing'])
        self.assertIn('history-added', comparison(None, after)['cells'][0]['after_text'])
        self.assertIn('history-removed', comparison(before, None)['cells'][0]['before_text'])
        self.assertIn('history-added', comparison({'background_color': '#FFFFFF'}, {'background_color': '#D9E2F3'})['after_json'])
        header = dict(id=7, name='Heading', header_html='<b>Heading</b>')
        self.assertEqual(len(comparison(header, {**header, 'header_html': '<i>Heading</i>'})['cells']), 1)

    def test_large_repetitive_changes_keep_all_text_without_expensive_matching(self):
        old = 'same word ' * 13000 + 'old'
        new = 'same word ' * 13000 + 'new'
        before, after = text_diff(old, new)
        self.assertEqual(Parsed(before).text, old)
        self.assertEqual(Parsed(after).text, new)
        self.assertIn('history-removed', before)
        self.assertIn('history-added', after)


class HistoryViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password = 'disposable history password'
        cls.password_hash = generate_password_hash(cls.password)

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.catalog = CollectionCatalog(self.root / 'catalog.sqlite3')
        self.addCleanup(self.catalog.close)
        self.entry = self.catalog.create('History sample', collection_type='plain')
        self.store = self.catalog.store(self.entry['id'])
        self.store.append_plain_row('  definition' + ' ' * 448 + 'translation  ')
        self.store.connection.execute('UPDATE cells SET plaintext_content=trim(plaintext_content)')
        normalize_database(self.entry['database_path'], apply=True, editor_name='Cleanup tester')
        self.event = self.store.connection.execute("SELECT id FROM edit_history WHERE action='save_cell' ORDER BY id DESC LIMIT 1").fetchone()[0]
        self.app = create_app(catalog_path=self.root / 'catalog.sqlite3', test_config={'TESTING': True, 'DEFAULT_UI_LANGUAGE': 'en'})
        self.addCleanup(self.app.extensions['collection_catalog'].close)
        self.access = self.app.extensions['access_control']
        self.addCleanup(self.access.close)
        with patch('access_control.generate_password_hash', return_value=self.password_hash):
            self.access.set_admin_password(self.password)
        self.client = self.app.test_client()
        initial = self.client.get('/admin/login')
        token = Inputs(initial).values['csrf_token']
        self.assertEqual(self.client.post('/admin/login', data={'csrf_token': token, 'name': 'Reviewer', 'password': self.password}).status_code, 303)
        self.url = f"/admin/collections/{self.entry['id']}/history/{self.event}"

    def test_actual_cleanup_event_diff_includes_trimmed_html_spaces_and_keeps_history(self):
        before = [tuple(r) for r in self.store.connection.execute('SELECT * FROM edit_history ORDER BY id')]
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        text = response.get_data(as_text=True)
        self.assertIn('⟦448 × ·⟧', text)
        self.assertIn('Spaces: 2', text)
        self.assertIn('↵', text)
        self.assertIn('history-removed', text)
        self.assertIn('history-added', text)
        self.assertIn('Formatting (HTML as text)', text)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual([tuple(r) for r in self.store.connection.execute('SELECT * FROM edit_history ORDER BY id')], before)

    def test_metadata_cleanup_events_and_romanian_are_readable(self):
        event = self.store.connection.execute("SELECT id FROM edit_history WHERE action='normalize_formatting' ORDER BY id DESC LIMIT 1").fetchone()[0]
        url = f"/admin/collections/{self.entry['id']}/history/{event}"
        response = self.client.get(url, headers={'X-Interface-Language': 'ro'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('Curățarea formatării', response.text)
        self.assertIn('Modificările sunt roșii', response.text)
        self.assertIn('history-added', response.text)
        self.assertEqual(self.client.get(self.url, headers={'X-Interface-Language': 'ro'}).status_code, 200)
        self.assertIn('Spații: 448', self.client.get(self.url, headers={'X-Interface-Language': 'ro'}).text)

    def test_unsaved_sessions_are_not_rendered_as_deletions(self):
        self.store.connection.execute("UPDATE edit_history SET status='cancelled',after_json=NULL WHERE id=?", (self.event,))
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('No change saved.', response.text)
        self.assertNotIn('history-removed', response.text)
        self.assertNotIn('history-diff-legend', response.text)

    def test_history_remains_private_and_stored_markup_is_never_executed(self):
        fresh = self.app.test_client()
        self.assertEqual(fresh.get(self.url).status_code, 302)
        snapshot = dict(id=1, content='<div>&lt;script&gt;alert(1)&lt;/script&gt;</div>', plaintext_content='<script>alert(1)</script>')
        self.store.connection.execute('UPDATE edit_history SET before_json=?,after_json=? WHERE id=?',
                                      (json.dumps(snapshot), json.dumps({**snapshot, 'content': '<b>safe</b>', 'plaintext_content': 'safe'}), self.event))
        response = self.client.get(self.url)
        self.assertNotIn('<script>', response.text)
        self.assertNotIn('<b>safe</b>', response.text)
        self.assertIn('&lt;', response.text)


if __name__ == '__main__':
    unittest.main()
