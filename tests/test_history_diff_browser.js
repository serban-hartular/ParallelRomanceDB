/* Saved history changes remain readable without JavaScript, in both languages. */
'use strict';
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { mkdtempSync, rmSync } = require('node:fs');
const { tmpdir } = require('node:os');
const path = require('node:path');
const readline = require('node:readline');
const { chromium } = require('playwright');

const root = path.resolve(__dirname, '..');
const directory = mkdtempSync(path.join(tmpdir(), 'xldb-history-diff-'));
const python = process.env.XLDB_PYTHON || path.join(root, '.venv/bin/python');
const password = 'disposable history browser password';
const source = `
import json,sys
from pathlib import Path
from collection_catalog import CollectionCatalog
from df_search import LABEL_ORDER
from main import create_app
from normalize_formatting import normalize_database
from waitress import create_server
root=Path(sys.argv[1]);catalog=CollectionCatalog(root/'catalog.sqlite3')
a=catalog.create('Etymon history');s=catalog.store(a['id']);s.add_etymon('Headword')
s.add_row(1,LABEL_ORDER[1],'  definition'+(' '*448)+'translation  ')
s.connection.execute('UPDATE cells SET plaintext_content=trim(plaintext_content)')
normalize_database(a['database_path'],apply=True)
event=s.connection.execute("SELECT id FROM edit_history WHERE action='save_cell' AND cell_id=2 ORDER BY id DESC LIMIT 1").fetchone()[0]
b=catalog.create('Plain history',collection_type='plain');p=catalog.store(b['id']);p.append_plain_row('same text')
p.connection.execute('UPDATE cells SET content=?',('<div style="font-family: Arial; font-size: 10pt">same text</div>',))
normalize_database(b['database_path'],apply=True)
format_event=p.connection.execute("SELECT id FROM edit_history WHERE action='save_cell' ORDER BY id DESC LIMIT 1").fetchone()[0]
metadata_event=p.connection.execute("SELECT id FROM edit_history WHERE action='normalize_formatting' ORDER BY id DESC LIMIT 1").fetchone()[0]
catalog.close()
app=create_app(catalog_path=root/'catalog.sqlite3',test_config={'TESTING':True,'DEFAULT_UI_LANGUAGE':'en'})
app.extensions['access_control'].set_admin_password(${JSON.stringify(password)})
server=create_server(app,host='127.0.0.1',port=0)
print(json.dumps({'port':server.effective_port,'a':a,'b':b,'event':event,'format_event':format_event,'metadata_event':metadata_event}),flush=True)
server.run()
`;
const server = spawn(python, ['-u', '-c', source, directory], { cwd: root, stdio: ['ignore', 'pipe', 'inherit'], env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' } });

(async () => {
  let browser;
  try {
    const lines = readline.createInterface({ input: server.stdout });
    const [line] = await Promise.race([once(lines, 'line'), once(server, 'exit').then(() => { throw new Error('Fixture server exited'); })]);
    const info = JSON.parse(line), base = `http://127.0.0.1:${info.port}`;
    browser = await chromium.launch({ headless: true });
    for (const viewport of [{ width: 1440, height: 1000 }, { width: 390, height: 844 }]) {
      const context = await browser.newContext({ javaScriptEnabled: false, viewport });
      const page = await context.newPage();
      const history = (entry, event) => `/admin/collections/${entry.id}/history/${event}`;
      await page.goto(base + history(info.a, info.event));
      assert.equal(new URL(page.url()).pathname, '/admin/login');
      await page.getByLabel('Administrator name', { exact: true }).fill('Reviewer');
      await page.getByLabel('Administrator password', { exact: true }).fill(password);
      await page.getByRole('button', { name: 'Sign in', exact: true }).click();
      await page.locator('.history-diff-legend').waitFor();
      const before = page.locator('.history-text-diff').first();
      const after = page.locator('.history-text-diff').last();
      assert.match(await before.innerText(), /⟦448 × ·⟧/);
      assert.match(await after.innerText(), /↵/);
      assert(await before.locator('[title="Spaces: 2"]').count() >= 1);
      const removed = await before.locator('del').first().evaluate(e => ({ color: getComputedStyle(e).color, decoration: getComputedStyle(e).textDecorationLine }));
      const added = await after.locator('ins').first().evaluate(e => ({ color: getComputedStyle(e).color, decoration: getComputedStyle(e).textDecorationLine }));
      assert.equal(removed.color, 'rgb(176, 0, 32)');
      assert.equal(added.color, 'rgb(176, 0, 32)');
      assert.equal(removed.decoration, 'line-through');
      assert.equal(added.decoration, 'underline');
      assert.equal(await page.locator('.comparison script').count(), 0);
      assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth + 1));
      await page.screenshot({ path: `/tmp/xldb-history-diff-${viewport.width}.png`, fullPage: true });
      console.log(`ok - ${viewport.width}px: red added/removed text and visible counted whitespace, without JavaScript`);

      await page.goto(base + history(info.b, info.format_event));
      assert(await page.getByText('Formatting changed; text is unchanged.', { exact: true }).count() >= 1);
      await page.getByText('Formatting (HTML as text)', { exact: true }).first().click();
      assert(await page.locator('.history-format-diff del').first().isVisible());
      await page.getByText('Formatting (HTML as text)', { exact: true }).last().click();
      assert(await page.locator('.history-format-diff ins').last().isVisible());
      assert.match(await page.locator('.history-format-diff').last().innerText(), /Times[· ]New[· ]Roman/);
      await page.goto(base + history(info.b, info.metadata_event));
      await page.getByText('Snapshot details', { exact: true }).last().click();
      assert(await page.locator('.comparison > div').last().locator('.snapshot ins').first().isVisible());
      await page.goto(`${base}/admin/collections/${info.b.id}/history?action=normalize_formatting`);
      assert(await page.getByRole('option', { name: 'Formatting cleanup', exact: true }).evaluate(option => option.selected));
      console.log(`ok - ${viewport.width}px: formatting-only and metadata diffs, and cleanup history filter`);

      await page.goto(`${base}/language/ro?next=${encodeURIComponent(history(info.a, info.event))}`);
      assert.match(await page.locator('.history-diff-legend').innerText(), /Modificările sunt roșii/);
      assert(await page.locator('[title="Spații: 448"]').count() >= 1);
      console.log(`ok - ${viewport.width}px: Romanian legend and whitespace labels`);
      await context.close();
    }
  } finally {
    if (browser) await browser.close();
    server.kill('SIGTERM');
    rmSync(directory, { recursive: true, force: true });
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
