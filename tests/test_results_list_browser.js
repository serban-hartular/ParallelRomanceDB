/* Results-list scrolling and unambiguous selection. Disposable workbook/catalog. */
'use strict';
const assert = require('node:assert/strict');
const {spawn, execFileSync} = require('node:child_process');
const {once} = require('node:events');
const {mkdtempSync, rmSync} = require('node:fs');
const {tmpdir} = require('node:os');
const path = require('node:path');
const readline = require('node:readline');
const {chromium} = require('playwright');
const root = path.resolve(__dirname, '..');
const directory = mkdtempSync(path.join(tmpdir(), 'xldb-results-list-'));
const python = process.env.XLDB_PYTHON || path.join(root, '.venv/bin/python');
const source = `
import json,sys
from pathlib import Path
from openpyxl import Workbook
from collection_catalog import CollectionCatalog
from main import create_app
from waitress import create_server
root=Path(sys.argv[1]);book=Workbook();sheet=book.active
sheet.append(['Label','LIMBA FRANCEZĂ','LIMBA ROMÂNĂ'])
for n in range(1,71):
 name={1:'ASPIC',8:'SOUFFLE',42:'GELEE'}.get(n,f'{"Exemple" if n<42 else "Term"} {n:02}')
 sheet.append(['ETIMON/',name,f'corespondent {n}'])
 sheet.append(['SENSURI DE BAZĂ',f'shared search sample {n}',f'definition {n}'])
book.save(root/'fixture.xlsx');book.close()
catalog=CollectionCatalog(root/'catalog.sqlite3')
entry=catalog.create('Etymon list',root/'fixture.xlsx');catalog.close()
app=create_app(catalog_path=root/'catalog.sqlite3',test_config={'DEFAULT_UI_LANGUAGE':'en','LIVE_REFRESH_SECONDS':1})
app.extensions['access_control'].set_edit_password('temporary browser password')
server=create_server(app,host='127.0.0.1',port=0)
print(json.dumps({'port':server.effective_port,'id':entry['id'],'database':entry['database_path']}),flush=True)
server.run()
`;
const server = spawn(python, ['-u','-c',source,directory], {cwd:root,stdio:['ignore','pipe','inherit']});
async function waitFor(predicate, message) {
  const until=Date.now()+25000;
  while (!(await predicate())) {
    if(Date.now()>until)throw new Error(`Timed out: ${message}`);
    await new Promise(resolve=>setTimeout(resolve,50));
  }
}
const payload = page=>page.locator('.workspace-data').evaluate(el=>JSON.parse(el.textContent));
async function settled(page) {
  await waitFor(()=>page.evaluate(()=>(!!document.querySelector('.grid-active, .detail-panel .empty-state')
    || (typeof Tabulator==='undefined' && !!document.querySelector('.table-fallback')))
    && !document.querySelector('[aria-busy="true"]')), 'workspace settled');
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
}
const viewport=page=>page.locator('#results-viewport');
const top=page=>viewport(page).evaluate(el=>el.scrollTop);
const link=(page,id)=>page.locator(`.etimon-link[data-etimon-id="${id}"]`);
async function selection(page,id,name) {
  await waitFor(async()=>(await payload(page)).etimon===id, `etymon ${id}`);
  await settled(page);
  assert.equal(await page.locator('.etimon-link.is-selected').count(),1);
  assert.equal(await page.locator('.etimon-link[aria-current="true"]').count(),1);
  assert.equal(await link(page,id).getAttribute('aria-current'),'true');
  assert.equal(await page.locator('#etimon-detail').getAttribute('data-etimon-id'),String(id));
  assert.ok((await page.locator('#detail-heading').innerText()).includes(name));
  assert.ok((await payload(page)).rows[0].content_0.includes(name));
  assert.ok((await page.title()).includes(name));
}
async function expectTop(page,expected) {
  await settled(page);
  assert.ok(Math.abs((await top(page))-expected)<3,`List scroll: expected ${expected}, got ${await top(page)}`);
  const rail=page.locator('.results-scroll-frame [role="scrollbar"]');
  assert.ok(Math.abs(Number(await rail.getAttribute('aria-valuenow'))-(await top(page)))<=1,
    'The visible scrollbar must follow the restored list position');
}
async function visibleSelection(page,id) {
  assert.equal(await link(page,id).evaluate(el=>{
    const r=el.getBoundingClientRect(),v=el.closest('#results-viewport').getBoundingClientRect();
    return r.top>=v.top-2&&r.bottom<=v.bottom+2;
  }),true, `Selected etymon ${id} should be visible`);
}
async function positionAt(page,id) {
  await viewport(page).evaluate((el,id)=>{
    const row=el.querySelector(`[data-etimon-id="${id}"]`);
    const r=row.getBoundingClientRect(),v=el.getBoundingClientRect();
    el.scrollTop+=r.top-v.top-el.clientHeight/2;
  },id);
  return top(page);
}
async function main() {
  let browser;
  try {
    const lines=readline.createInterface({input:server.stdout});
    const [line]=await Promise.race([once(lines,'line'),once(server,'exit').then(()=>{throw new Error('Test server exited');})]);
    const {port,id,database}=JSON.parse(line),url=`http://127.0.0.1:${port}/collections/${id}/`;
    browser=await chromium.launch({headless:true});
    const context=await browser.newContext({viewport:{width:1280,height:800}});
    context.setDefaultTimeout(25000);
    const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
    await page.goto(url);await selection(page,1,'ASPIC');
    const names=await page.locator('.etimon-link .result-text strong').allTextContents();
    assert.equal(names.length,70);
    assert.deepEqual(names,[...names].sort((a,b)=>a.toLowerCase()<b.toLowerCase()?-1:a.toLowerCase()>b.toLowerCase()?1:0));
    const before=await positionAt(page,42);assert.ok(before>800);
    await link(page,42).click();await selection(page,42,'GELEE');await expectTop(page,before);
    await visibleSelection(page,42);
    await link(page,43).hover();
    assert.equal(await link(page,43).locator('.result-arrow').evaluate(el=>getComputedStyle(el).opacity),'0');
    assert.equal(await link(page,42).locator('.result-arrow').evaluate(el=>getComputedStyle(el).opacity),'1');
    console.log('ok - Selecting GELEE preserves the list offset; only GELEE is marked selected and has a visible arrow');

    for (const [selector,n,name] of [['.next-etymon',8,'SOUFFLE'],['.previous-etymon',42,'GELEE']]) {
      await page.locator(selector).focus();await page.keyboard.press('Enter');
      await selection(page,n,name);await expectTop(page,before);
    }
    await page.locator('[data-toggle-results]').click();await page.locator('[data-toggle-results]').click();
    await expectTop(page,before);
    await page.locator('.display-options a').filter({hasText:'Plain text'}).click();
    await waitFor(async()=>(await payload(page)).plaintext, 'plain text display');
    await selection(page,42,'GELEE');await expectTop(page,before);
    await page.locator('.display-options a').filter({hasText:'Formatted'}).click();
    await waitFor(async()=>!(await payload(page)).plaintext, 'formatted display');await expectTop(page,before);
    console.log('ok - Keyboard previous/next, collapsing the list, and display switches retain list position and selection');

    await page.locator('[data-toggle-edit]').click();
    await page.locator('#editor-name').fill('List tester');
    await page.locator('#editor-password').fill('temporary browser password');
    await page.locator('#editor-login-form button[type=submit]').click();
    await waitFor(async()=>(await payload(page)).edit_mode, 'edit mode');await expectTop(page,before);
    const version=(await payload(page)).content_version;
    await page.locator('.tabulator-row .tabulator-cell[tabulator-field="content_1"]').first().dblclick();
    await page.locator('.ql-editor').fill('saved Romanian correspondence');
    await page.getByRole('button',{name:'Close',exact:true}).click();
    await waitFor(async()=>(await payload(page)).content_version!==version, 'saved cell');
    await selection(page,42,'GELEE');await expectTop(page,before);

    // A user can deliberately browse elsewhere in the list while reading GELEE.
    // A live update must not pull the list back to the selected item.
    const browsed=await positionAt(page,64);
    const oldVersion=(await payload(page)).content_version;
    execFileSync(python,['-c',`
import sys
from lexicon_db import LexiconDB
store=LexiconDB(sys.argv[1]); key=(42,'ETIMON/',1,'LIMBA FRANCEZĂ')
store.save_cell(key,store.cell(key)['revision'],[{'insert':'GELEE updated by peer\\n'}]);store.close()
`,database],{cwd:root});
    await waitFor(async()=>(await payload(page)).content_version!==oldVersion, 'live update');
    await selection(page,42,'GELEE updated by peer');await expectTop(page,browsed);
    console.log('ok - Saving a cell and peer live updates retain selection and a deliberately scrolled-away list');

    await page.reload();await selection(page,42,'GELEE updated by peer');await visibleSelection(page,42);
    // Navigation along the main next link eventually leaves the current
    // list viewport: reveal the new selection with the smallest necessary scroll.
    await page.locator('[data-toggle-results]').click();
    await page.locator('.next-etymon').click();await selection(page,8,'SOUFFLE');
    for(let n=43;n<=57;n++) {
      await page.locator('.next-etymon').click();await selection(page,n,`Term ${n}`);
    }
    await page.locator('[data-toggle-results]').click();await settled(page);await visibleSelection(page,57);
    console.log('ok - Reload reveals the saved selection; navigation while collapsed reveals the new item when reopened');

    await page.locator('#query').fill('shared search sample');await page.locator('.search-button').click();
    await waitFor(async()=>(await payload(page)).criteria.query==='shared search sample', 'new search');
    await selection(page,1,'ASPIC');await expectTop(page,0);
    const filtered=await positionAt(page,42);
    await link(page,42).click();await selection(page,42,'GELEE updated by peer');await expectTop(page,filtered);
    await page.locator('#query').fill('SOUFFLE');await page.locator('.search-button').click();
    await selection(page,8,'SOUFFLE');await expectTop(page,0);
    assert.equal(await page.locator('.etimon-link').count(),1);
    await page.locator('#query').fill('no such word');await page.locator('.search-button').click();
    await waitFor(async()=>(await payload(page)).etimon===null,'empty results');await settled(page);
    assert.equal(await page.locator('.etimon-link.is-selected').count(),0);
    await page.locator('.clear-link').click();await selection(page,1,'ASPIC');await expectTop(page,0);
    console.log('ok - Filtered-list navigation preserves position; new searches, no matches, and Clear reset selection correctly');

    const fallback=await context.newPage();fallback.on('pageerror',e=>errors.push(e.message));
    await fallback.route('**/vendor/tabulator.min.js',route=>route.abort());
    await fallback.goto(url);await fallback.locator('#results-viewport').waitFor();
    const fallbackTop=await positionAt(fallback,42);
    await link(fallback,42).click();await waitFor(async()=>(await payload(fallback)).etimon===42,'fallback selection');
    await expectTop(fallback,fallbackTop);await visibleSelection(fallback,42);
    assert.equal(await link(fallback,42).getAttribute('aria-current'),'true');
    assert.deepEqual(errors,[]);
    console.log('ok - The HTML table fallback also preserves list position and the actual selected item');
  } finally {
    if(browser)await browser.close();
    if(server.exitCode===null){const exited=once(server,'exit');server.kill();await exited;}
    rmSync(directory,{recursive:true,force:true});
  }
}
main().catch(e=>{console.error(e);process.exitCode=1;});
