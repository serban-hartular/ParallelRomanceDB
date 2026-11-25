/* Plain-table workspace, sorting, locks, structural refresh, and HTML imports. */
'use strict';
const assert = require('node:assert/strict');
const {spawn,spawnSync} = require('node:child_process');
const {once} = require('node:events');
const {mkdtempSync,rmSync} = require('node:fs');
const {tmpdir} = require('node:os');
const path = require('node:path');
const readline = require('node:readline');
const {chromium} = require('playwright');
const root=path.resolve(__dirname,'..'), directory=mkdtempSync(path.join(tmpdir(),'xldb-plain-browser-'));
const python=process.env.XLDB_PYTHON||path.join(root,'.venv/bin/python');
const source=`
import json,sys
from pathlib import Path
from openpyxl import Workbook
from collection_catalog import CollectionCatalog
from main import create_app
from waitress import create_server
root=Path(sys.argv[1]);book=Workbook();sheet=book.active;sheet.title='Notes'
sheet.append(['Cuvânt','Observații','Reference'])
sheet.append(['pantalone','first note','77G'])
sheet.append(['café','second note','=1+1'])
sheet.append(['berretta','third note','0012'])
book.create_sheet('Other')['A1']='unrelated'
source=root/'source.xlsx';book.save(source);book.close()
catalog=CollectionCatalog(root/'catalog.sqlite3');entry=catalog.create('Plain notes',source,collection_type='plain')
other=catalog.create('Etymons');catalog.store(other['id']).add_etymon('etymon word');catalog.close()
app=create_app(catalog_path=root/'catalog.sqlite3',test_config={'DEFAULT_UI_LANGUAGE':'en','LIVE_REFRESH_SECONDS':1})
app.extensions['access_control'].set_edit_password('temporary editor password')
app.extensions['access_control'].set_admin_password('temporary admin password')
server=create_server(app,host='127.0.0.1',port=0)
print(json.dumps({'port':server.effective_port,'id':entry['id'],'other':other['id'],'workbook':str(source)}),flush=True)
server.run()
`;
const server=spawn(python,['-u','-c',source,directory],{cwd:root,stdio:['ignore','pipe','inherit']});
async function payload(page){return page.locator('.workspace-data').evaluate(node=>JSON.parse(node.textContent));}
async function words(page,field){return page.locator(`.tabulator-row .tabulator-cell[tabulator-field="${field}"] .grid-content`).allTextContents();}
async function ready(page){await page.locator('.grid-active').waitFor();await page.waitForFunction(()=>document.querySelectorAll('.tabulator-row').length>0);}
async function columns(page,operation,values={}){
  await page.locator('[data-manage-columns]').click();
  const form=page.locator('#column-form');await form.locator('[name=operation]').selectOption(operation);
  if(values.id) await form.locator('[name=column_id]').selectOption(String(values.id));
  if(values.name) await form.locator('[name=name]').fill(values.name);
  if(values.position!==undefined) await form.locator('[name=position]').selectOption(String(values.position));
  if(operation==='delete')await form.locator('[name=confirmation]').fill('DELETE');
  await form.getByRole('button',{name:'Apply',exact:true}).click();
}
async function main(){
  let browser;
  try{
    const lines=readline.createInterface({input:server.stdout});
    const [line]=await Promise.race([once(lines,'line'),once(server,'exit').then(()=>{throw new Error('Test server exited');})]);
    const {port,id,other,workbook}=JSON.parse(line),base=`http://127.0.0.1:${port}`,url=`${base}/collections/${id}/`;
    browser=await chromium.launch({headless:true});
    const context=await browser.newContext({viewport:{width:1450,height:950}});context.setDefaultTimeout(20000);
    const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
    await page.goto(url);await ready(page);
    const initial=await payload(page),field=initial.columns[0].field;
    assert.equal(await page.locator('#results-panel').count(),0);
    assert.deepEqual(await words(page,field),['pantalone','café','berretta']);
    await page.locator('[data-plain-sort]').selectOption(field);
    await page.waitForFunction(field=>document.querySelector(`.tabulator-row .tabulator-cell[tabulator-field="${field}"] .grid-content`).textContent==='berretta',field);
    await page.locator('[data-sort-direction]').selectOption('desc');
    assert.deepEqual(await words(page,field),['pantalone','café','berretta']);
    await page.locator('[data-plain-sort]').selectOption('');
    const download=page.waitForEvent('download');await page.evaluate(url=>{const a=document.createElement('a');a.href=url;document.body.append(a);a.click();a.remove();},url+'export');
    const file=await download;const saved=path.join(directory,'export.xlsx');await file.saveAs(saved);
    const checked=spawnSync(python,['-c',`from openpyxl import load_workbook; import sys; b=load_workbook(sys.argv[1]); s=b['Notes']; assert [s.cell(i,1).value for i in range(2,5)]==['pantalone','café','berretta']; assert s['C3'].value=='=1+1' and s['C3'].data_type=='s'; assert b['Other']['A1'].value=='unrelated'`,saved],{cwd:root,encoding:'utf8'});
    assert.equal(checked.status,0,checked.stderr);
    await page.goto(url);await ready(page);
    await page.locator('#query').fill('cafe|berretta');await page.locator('[name=regex]').check();
    await page.locator('.search-button').click();
    await page.waitForFunction(()=>JSON.parse(document.querySelector('.workspace-data').textContent).rows.length===2);
    await page.waitForFunction(()=>document.querySelectorAll('.tabulator-row mark.search-highlight').length===2);
    assert.equal(await page.locator('.tabulator-row mark.search-highlight').count(),2);
    await page.locator('.clear-link').click();await page.waitForFunction(()=>JSON.parse(document.querySelector('.workspace-data').textContent).rows.length===3);
    console.log('ok - Plain grid, view sorting/stored order, filtered regex highlights, and full text-only export');

    await page.locator('[data-toggle-edit]').click();
    await page.locator('#editor-name').fill('Ana');await page.locator('#editor-password').fill('temporary editor password');
    await page.locator('#editor-login-form button[type=submit]').click();
    await page.locator('[data-manage-columns]').waitFor();
    await page.locator(`.tabulator-cell[tabulator-field="${field}"]`).first().dblclick();
    await page.locator('.ql-editor').fill('saved first column');
    await page.locator('[data-manage-columns]').click();assert.equal(await page.locator('#column-dialog').isVisible(),false);
    await page.getByRole('button',{name:'Close',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('.tabulator-row .grid-content').textContent==='saved first column');
    await page.locator('[data-add-row]').click();await page.locator('#create-entry-text').fill('appended row');
    await page.locator('#create-entry-form button[type=submit]').click();
    await page.waitForFunction(()=>JSON.parse(document.querySelector('.workspace-data').textContent).rows.length===4);
    console.log('ok - First column rich-text editing, draft protection, and ordinary bottom-row append');

    const viewerContext=await browser.newContext({viewport:{width:1450,height:950}});viewerContext.setDefaultTimeout(20000);
    const viewer=await viewerContext.newPage();viewer.on('pageerror',e=>errors.push(e.message));await viewer.goto(url);await ready(viewer);
    await viewer.locator('[data-plain-sort]').selectOption(field);
    await columns(page,'append',{name:'Added'});await page.locator('#column-dialog').waitFor({state:'hidden'});
    await viewer.locator('.tabulator-col-title').filter({hasText:'Added'}).waitFor();
    const added=(await payload(page)).columns.find(c=>c.title==='Added');
    await columns(page,'rename',{id:added.id,name:'Renamed'});await page.locator('#column-dialog').waitFor({state:'hidden'});
    await columns(page,'reorder',{id:added.id,position:0});await page.locator('#column-dialog').waitFor({state:'hidden'});
    await page.waitForFunction(()=>JSON.parse(document.querySelector('.workspace-data').textContent).columns[0].title==='Renamed');
    await viewer.waitForFunction(()=>JSON.parse(document.querySelector('.workspace-data').textContent).columns[0].title==='Renamed');
    assert.equal(await viewer.locator('[data-plain-sort]').inputValue(),field);
    console.log('ok - Column append/rename/reorder share stable identities and refresh other sorted browsers');

    const peer=await context.newPage();peer.on('pageerror',e=>errors.push(e.message));await peer.goto(url);await ready(peer);
    await peer.locator(`.tabulator-cell[tabulator-field="${field}"]`).first().dblclick();await peer.locator('.ql-editor').waitFor();
    await columns(page,'append',{name:'Blocked'});
    await page.locator('.column-error').filter({hasText:'Close all cell editors'}).waitFor();
    await page.locator('[data-cancel-columns]').click();
    await peer.getByRole('button',{name:'Cancel',exact:true}).click();
    await page.locator('[data-manage-columns]').click();
    await page.locator('#column-form [name=name]').fill('Stale');
    await peer.locator(`.tabulator-cell[tabulator-field="${field}"]`).first().dblclick();await peer.locator('.ql-editor').fill('new content while form open');
    await peer.getByRole('button',{name:'Close',exact:true}).click();
    await peer.waitForFunction(field=>JSON.parse(document.querySelector('.workspace-data').textContent).rows[0][field].includes('new content while form open'),field);
    await page.locator('#column-form button[type=submit]').click();
    await page.locator('.column-error').filter({hasText:'content changed'}).waitFor();await page.locator('[data-cancel-columns]').click();
    await page.reload();await ready(page);
    console.log('ok - Collection-wide leases and stale structural forms block unsafe changes');

    await page.locator('.delete-row').last().click();await page.locator('#delete-entry-confirmation').fill('DELETE');
    await page.locator('#delete-entry-form button[type=submit]').click();
    await page.waitForFunction(()=>JSON.parse(document.querySelector('.workspace-data').textContent).rows.length===3);
    const target=(await payload(page)).columns.find(c=>c.title==='Observații');
    await columns(page,'delete',{id:target.id});await page.locator('#column-dialog').waitFor({state:'hidden'});
    await viewer.waitForFunction(()=>!JSON.parse(document.querySelector('.workspace-data').textContent).columns.some(c=>c.title==='Observații'));
    const restored=spawnSync(python,['-c',`import sys; from collection_catalog import CollectionCatalog; c=CollectionCatalog(sys.argv[1]); s=c.store(sys.argv[2]); s.restore_trash(s.list_trash()[0]['id']); assert all(x['name']!='Observații' for x in s.column_definitions()); c.close()`,path.join(directory,'catalog.sqlite3'),id],{cwd:root,encoding:'utf8'});
    assert.equal(restored.status,0,restored.stderr);
    await viewer.waitForFunction(()=>JSON.parse(document.querySelector('.workspace-data').textContent).rows.length===4);
    console.log('ok - Recoverable row deletion and permanent column deletion remain consistent through live refresh and restore');

    const htmlContext=await browser.newContext({javaScriptEnabled:false});const html=await htmlContext.newPage();
    await html.goto(base+'/admin/login');await html.getByLabel('Administrator name',{exact:true}).fill('Elena');
    await html.getByLabel('Administrator password',{exact:true}).fill('temporary admin password');
    await html.getByRole('button',{name:'Sign in',exact:true}).click();
    await html.goto(base+'/admin/collections/import');await html.getByLabel('Excel workbook',{exact:true}).setInputFiles(workbook);
    await html.getByRole('button',{name:'Upload and choose worksheet',exact:true}).click();
    await html.getByLabel('Table type',{exact:true}).selectOption('plain');
    await html.getByLabel('Collection name',{exact:true}).fill('HTML plain import');
    await html.getByRole('button',{name:'Review worksheet',exact:true}).click();
    assert.ok((await html.locator('body').textContent()).includes('Notes!C3: =1+1'));
    await html.getByRole('button',{name:'Import worksheet',exact:true}).click();
    await html.getByRole('heading',{name:'HTML plain import',exact:true}).waitFor();
    await html.getByRole('link',{name:'Open collection ↗',exact:true}).click();
    assert.equal(await html.locator('.etimon-table tbody tr').count(),3);
    await html.getByRole('link',{name:'Română',exact:true}).click();assert.ok((await html.locator('body').textContent()).includes('Rânduri în colecție:'));
    assert.deepEqual(errors,[]);
    console.log('ok - JavaScript-free plain import review, nonblocking formula warnings, fallback rendering, and Romanian interface');
  } finally {
    if(browser)await browser.close();if(server.exitCode===null){server.kill('SIGTERM');await once(server,'exit');}rmSync(directory,{recursive:true,force:true});
  }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
