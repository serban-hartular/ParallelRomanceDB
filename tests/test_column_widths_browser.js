/* Column widths through saves, refreshes, navigation, and layout reset.
 * Uses only generated workbooks/databases in a temporary directory.
 * Requires Playwright + Chromium; see test_cell_editor_browser.js.
 */
'use strict';
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {mkdtempSync, rmSync} = require('node:fs');
const {tmpdir} = require('node:os');
const path = require('node:path');
const readline = require('node:readline');
const {chromium} = require('playwright');
const root = path.resolve(__dirname, '..');
const directory = mkdtempSync(path.join(tmpdir(), 'xldb-column-widths-'));
const source = `
import json,sys
from pathlib import Path
from openpyxl import Workbook
from collection_catalog import CollectionCatalog
from main import create_app
from waitress import create_server
root=Path(sys.argv[1]); book=Workbook(); sheet=book.active
sheet.append(['Word','Notes','Reference'])
sheet.append(['alpha','first note','one']); sheet.append(['beta','second note','two'])
source=root/'plain.xlsx'; book.save(source); book.close()
catalog=CollectionCatalog(root/'catalog.sqlite3')
plain=catalog.create('Plain',source,collection_type='plain')
etymon=catalog.create('Etymon'); store=catalog.store(etymon['id'])
store.add_etymon('alpha'); store.add_etymon('beta'); catalog.close()
app=create_app(catalog_path=root/'catalog.sqlite3',test_config={'DEFAULT_UI_LANGUAGE':'en','LIVE_REFRESH_SECONDS':1})
app.extensions['access_control'].set_edit_password('temporary browser password')
server=create_server(app,host='127.0.0.1',port=0)
print(json.dumps({'port':server.effective_port,'ids':[plain['id'],etymon['id']]}),flush=True)
server.run()
`;
const server = spawn(process.env.XLDB_PYTHON || path.join(root, '.venv/bin/python'), ['-u', '-c', source, directory], {
  cwd:root, stdio:['ignore','pipe','inherit'],
});
async function waitFor(predicate, description) {
  const deadline = Date.now() + 20000;
  while (!(await predicate())) {
    if (Date.now() > deadline) throw new Error(`Timed out: ${description}`);
    await new Promise(resolve => setTimeout(resolve, 50));
  }
}
const payload = page => page.locator('.workspace-data').evaluate(el => JSON.parse(el.textContent));
async function ready(page) {
  await page.locator('.grid-active').waitFor();
  await waitFor(() => page.evaluate(() => !document.querySelector('[aria-busy="true"]')), 'workspace settled');
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
}
const header = (page, field) => page.locator(`.tabulator-col[tabulator-field="${field}"]`);
const width = (page, field) => header(page, field).evaluate(el => el.getBoundingClientRect().width);
async function resize(page, field, delta) {
  const before = await width(page, field);
  const handle = page.locator(`.tabulator-col[tabulator-field="${field}"] + .tabulator-col-resize-handle`);
  const box = await handle.boundingBox();
  assert.ok(box, 'Resize handle must be visible');
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + delta, box.y + box.height / 2, {steps:10});
  await page.mouse.up();
  const after = await width(page, field);
  assert.ok(Math.abs(after - before - delta) < 2, `Resize: ${before} -> ${after}`);
  return after;
}
async function expectWidth(page, field, expected) {
  await ready(page);
  assert.ok(Math.abs(await width(page, field) - expected) < 2,
    `Expected ${field} width ${expected}, got ${await width(page, field)}`);
  const cell = page.locator(`.tabulator-row .tabulator-cell[tabulator-field="${field}"]`).first();
  assert.ok(Math.abs(await cell.evaluate(el => el.getBoundingClientRect().width) - expected) < 2,
    'Cell width must agree with its header');
}
async function enableEditing(page) {
  if ((await payload(page)).edit_mode) return;
  await page.locator('[data-toggle-edit]').click();
  if (await page.locator('#editor-login-dialog').isVisible()) {
    await page.locator('#editor-name').fill('Width tester');
    await page.locator('#editor-password').fill('temporary browser password');
    await page.locator('#editor-login-form button[type=submit]').click();
  }
  await waitFor(async () => (await payload(page)).edit_mode, 'Edit mode');
  await ready(page);
}
async function edit(page, field, text, cancel = false) {
  const version = (await payload(page)).content_version;
  await page.locator(`.tabulator-row .tabulator-cell[tabulator-field="${field}"]`).first().dblclick();
  await page.locator('.ql-editor').fill(text);
  await page.getByRole('button', {name:cancel ? 'Cancel' : 'Close', exact:true}).click();
  await page.locator('.cell-editor').waitFor({state:'detached'});
  if (!cancel) await waitFor(async () => (await payload(page)).content_version !== version, 'saved workspace');
  await ready(page);
}
async function main() {
  let browser;
  try {
    const lines = readline.createInterface({input:server.stdout});
    const [line] = await Promise.race([once(lines,'line'), once(server,'exit').then(() => {throw new Error('Server exited');})]);
    const {port, ids} = JSON.parse(line);
    browser = await chromium.launch({headless:true});
    const context = await browser.newContext({viewport:{width:1600,height:950}});
    context.setDefaultTimeout(20000);
    const page = await context.newPage(), errors = [];
    page.on('pageerror', e => errors.push(e.message));
    for (const id of ids) {
      const url = `http://127.0.0.1:${port}/collections/${id}/`;
      await page.goto(url); await ready(page); await enableEditing(page);
      const data = await payload(page), field = data.columns[1].field;
      const kind = data.collection_type || 'etymon';
      const original = await width(page, field), resized = await resize(page, field, 135);
      await edit(page, data.columns[0].field, `${kind} saved once`);
      await expectWidth(page, field, resized);
      await edit(page, data.columns[0].field, `${kind} saved twice`);
      await expectWidth(page, field, resized);
      await edit(page, data.columns[0].field, 'discarded draft', true);
      await expectWidth(page, field, resized);
      console.log(`ok - ${kind}: resized second column survives repeated saves and cancellation`);

      await page.locator('#query').fill('saved');
      await page.locator('.search-button').click();
      await waitFor(async () => (await payload(page)).criteria.query === 'saved', 'search');
      await expectWidth(page, field, resized);
      await page.locator('.clear-link').click();
      await waitFor(async () => (await payload(page)).criteria.query === '', 'clear search');
      await expectWidth(page, field, resized);
      if (kind === 'etymon') {
        await page.locator('[data-toggle-results]').click(); await expectWidth(page, field, resized);
        await page.locator('[data-toggle-results]').click(); await expectWidth(page, field, resized);
      }
      await page.reload(); await expectWidth(page, field, resized);
      console.log(`ok - ${kind}: widths survive search, layout redraws, and reload`);

      const peer = await context.newPage(); await peer.goto(url); await ready(peer);
      await enableEditing(peer);
      await edit(peer, data.columns[0].field, `${kind} peer save`);
      await waitFor(async () => (await payload(page)).content_version === (await payload(peer)).content_version, 'live refresh');
      await expectWidth(page, field, resized); await peer.close();
      await page.locator('[data-reset-layout]').click(); await expectWidth(page, field, original);
      await page.reload(); await expectWidth(page, field, original);
      console.log(`ok - ${kind}: live refresh preserves widths and Reset layout clears them`);
    }

    const temporary = await browser.newContext({viewport:{width:1600,height:950}});
    await temporary.addInitScript(() => {
      Storage.prototype.getItem = () => {throw new Error('Storage unavailable');};
      Storage.prototype.setItem = () => {throw new Error('Storage unavailable');};
    });
    const tab = await temporary.newPage(); tab.on('pageerror', e => errors.push(e.message));
    await tab.goto(`http://127.0.0.1:${port}/collections/${ids[0]}/`);
    await ready(tab); await enableEditing(tab);
    const columns = (await payload(tab)).columns, field = columns[1].field;
    const resized = await resize(tab, field, 110);
    await edit(tab, columns[0].field, 'save without browser storage');
    await expectWidth(tab, field, resized);
    assert.deepEqual(errors, []);
    console.log('ok - In-memory widths survive saving when browser storage is unavailable');
  } finally {
    if (browser) await browser.close();
    if (server.exitCode === null) {server.kill('SIGTERM'); await once(server,'exit');}
    rmSync(directory, {recursive:true, force:true});
  }
}
main().catch(error => {console.error(error); process.exitCode = 1;});
