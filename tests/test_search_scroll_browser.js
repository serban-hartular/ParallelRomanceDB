/* First-match scrolling in wide/tall etymons. Disposable workbooks and databases. */
'use strict';
const assert=require('node:assert/strict');
const {spawn,execFileSync}=require('node:child_process');
const {once}=require('node:events');
const {mkdtempSync,rmSync}=require('node:fs');
const {tmpdir}=require('node:os');
const path=require('node:path');
const readline=require('node:readline');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'..'),directory=mkdtempSync(path.join(tmpdir(),'xldb-search-scroll-'));
const python=process.env.XLDB_PYTHON||path.join(root,'.venv/bin/python');
const source=`
import json,sys
from pathlib import Path
from openpyxl import Workbook
from openpyxl.cell.rich_text import CellRichText,TextBlock
from openpyxl.cell.text import InlineFont
from collection_catalog import CollectionCatalog
from df_search import COLUMN_ORDER,LABEL_ORDER
from main import create_app
from waitress import create_server
root=Path(sys.argv[1]);book=Workbook();sheet=book.active
sheet.append(['Label',*COLUMN_ORDER])
for number in (1,2):
 sheet.append(['ETIMON/',f'Head {number}'])
 for index in range(1,43):
  values=[LABEL_ORDER[1]]+['']*len(COLUMN_ORDER)
  values[1]=f'row {index}' if index!=3 else 'café decoy outside column filter'
  if number==1 and index==34:
   values[7]=CellRichText(['before the match\\n'*45,TextBlock(InlineFont(b=True),'café first')])
  if number==1 and index==37:values[7]='café later'
  if number==2 and index in (28,33):values[8]='café first' if index==28 else 'café later'
  sheet.append(values)
workbook=root/'fixture.xlsx';book.save(workbook);book.close()
catalog=CollectionCatalog(root/'catalog.sqlite3');entry=catalog.create('Scroll samples',workbook);catalog.close()
app=create_app(catalog_path=root/'catalog.sqlite3',test_config={'DEFAULT_UI_LANGUAGE':'en','LIVE_REFRESH_SECONDS':1})
server=create_server(app,host='127.0.0.1',port=0)
print(json.dumps({'port':server.effective_port,'id':entry['id'],'database':entry['database_path']}),flush=True)
server.run()
`;
const server=spawn(python,['-u','-c',source,directory],{cwd:root,stdio:['ignore','pipe','inherit']});
async function payload(page){return page.locator('.workspace-data').evaluate(node=>JSON.parse(node.textContent));}
async function matchVisible(page,etimon){
 await page.waitForFunction(etimon=>{
  const payload=JSON.parse(document.querySelector('.workspace-data').textContent);
  if(payload.etimon!==etimon||!payload.first_match)return false;
  const table=Tabulator.findTable('#etimon-grid')[0],target=payload.first_match;
  const mark=table.getRow(target.row).getCell(target.field).getElement().querySelector('mark');
  const rect=mark?.getClientRects()[0],viewport=document.querySelector('.tabulator-tableholder');
  if(!rect)return false;
  const bounds=viewport.getBoundingClientRect(),frozen=table.getColumns().filter(c=>c.isVisible()&&c.getDefinition().frozen).reduce((w,c)=>w+c.getWidth(),0);
  return viewport.scrollTop>400&&viewport.scrollLeft>500&&rect.top>=bounds.top-2&&rect.bottom<=bounds.top+viewport.clientHeight+2
   &&rect.left>=bounds.left+frozen-2&&rect.right<=bounds.left+viewport.clientWidth+2;
 },etimon);
}
async function main(){
 let browser;
 try{
  const lines=readline.createInterface({input:server.stdout});
  const [line]=await Promise.race([once(lines,'line'),once(server,'exit').then(()=>{throw new Error('Test server exited');})]);
  const {port,id,database}=JSON.parse(line),url=`http://127.0.0.1:${port}/collections/${id}/`;
  browser=await chromium.launch({headless:true});
  const context=await browser.newContext({viewport:{width:1100,height:760}});context.setDefaultTimeout(30000);
  const page=await context.newPage(),errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.goto(url);await page.locator('.grid-active').waitFor();
  await page.locator('.column-chooser summary').click();
  await page.locator('[data-grid-field=content_6]').uncheck();await page.locator('[data-grid-field=content_7]').uncheck();
  await page.locator('.column-chooser summary').click();
  await page.locator('[data-search-filter=column] summary').click();
  await page.locator('input[name=column][value="OBSERVAȚII"]').check();
  await page.locator('input[name=column][value="CONCLUZII"]').check();
  await page.locator('[data-search-filter=column] summary').click();
  await page.locator('#query').fill('café');await page.locator('#query').press('Enter');
  await matchVisible(page,1);
  assert.equal((await payload(page)).first_match.field,'content_6');
  assert.equal(await page.locator('#query').evaluate(node=>document.activeElement===node),true);
  assert.equal(await page.evaluate(()=>window.scrollX+window.scrollY),0);
  assert.equal(await page.locator('[data-grid-field=content_6]').isChecked(),true);
  assert.equal(await page.locator('[data-grid-field=content_7]').isChecked(),false);
  await page.screenshot({path:'/tmp/xldb-first-search-match.png',fullPage:true});
  console.log('ok - Search scrolls both axes to the first filtered match inside a tall cell, reveals a hidden column, and keeps focus');

  await page.locator('.etimon-link[data-etimon-id="2"]').click();await matchVisible(page,2);
  assert.equal((await payload(page)).first_match.field,'content_7');
  await page.locator('.previous-etymon').click();await matchVisible(page,1);
  await page.locator('input[name=regex]').check();
  await page.locator('#query').fill('caf[ée]');await page.locator('#query').press('Enter');await matchVisible(page,1);
  await page.locator('.etimon-link[data-etimon-id="2"]').click();await matchVisible(page,2);
  const version=(await payload(page)).content_version;
  await page.locator('.tabulator-tableholder').evaluate(node=>{node.scrollTop=130;node.scrollLeft=700;});
  const before=await page.locator('.tabulator-tableholder').evaluate(node=>({top:node.scrollTop,left:node.scrollLeft}));
  execFileSync(python,['-c',`
import sys
from lexicon_db import LexiconDB
store=LexiconDB(sys.argv[1]);key=(2,'ETIMON/',1,'LIMBA FRANCEZĂ')
store.save_cell(key,store.cell(key)['revision'],[{'insert':'Changed headword\\n'}]);store.close()
`,database],{cwd:root});
  await page.waitForFunction(version=>JSON.parse(document.querySelector('.workspace-data').textContent).content_version>version,version);
  await page.waitForFunction(before=>{
   const v=document.querySelector('.tabulator-tableholder');return Math.abs(v.scrollTop-before.top)<3&&Math.abs(v.scrollLeft-before.left)<3;
  },before);
  await page.locator('.clear-link').click();await page.waitForFunction(()=>document.querySelector('#query').value==='');
  await page.reload();await page.locator('.grid-active').waitFor();
  assert.equal(await page.locator('[data-grid-field=content_6]').isChecked(),false);
  assert.equal(await page.locator('[data-grid-field=content_7]').isChecked(),false);
  console.log('ok - Clicking results, previous navigation, and regex searches reveal matches; live updates keep scroll and saved hidden columns stay unchanged');

  const fallbackContext=await browser.newContext({viewport:{width:1100,height:760}});
  const fallback=await fallbackContext.newPage();fallbackContext.setDefaultTimeout(30000);
  await fallback.route('**/vendor/tabulator.min.js',route=>route.abort());
  const query=new URLSearchParams([['search','1'],['q','cafe'],['column','OBSERVAȚII'],['column','CONCLUZII']]);
  await fallback.goto(url+'?'+query);
  await fallback.waitForFunction(()=>{
   const p=JSON.parse(document.querySelector('.workspace-data').textContent),table=document.querySelector('.etimon-table');
   const r=p.rows.findIndex(row=>row.id===p.first_match?.row),c=p.columns.findIndex(column=>column.field===p.first_match?.field);
   const mark=table?.tBodies[0]?.rows[r]?.cells[c+2]?.querySelector('mark'),rect=mark?.getClientRects()[0];
   const v=document.querySelector('.table-fallback'),b=v.getBoundingClientRect();
   return rect&&v.scrollTop>400&&v.scrollLeft>500&&rect.top>=b.top+table.tHead.offsetHeight-2&&rect.bottom<=b.top+v.clientHeight+2;
  });
  assert.equal(await fallback.evaluate(()=>window.scrollX+window.scrollY),0);
  await fallbackContext.close();assert.deepEqual(errors,[]);await context.close();
  console.log('ok - The standard HTML table also scrolls to the filtered match when the interactive table is unavailable');
 }finally{
  if(browser)await browser.close();
  if(server.exitCode===null){const stopped=once(server,'exit');server.kill();await stopped;}
  rmSync(directory,{recursive:true,force:true});
 }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
