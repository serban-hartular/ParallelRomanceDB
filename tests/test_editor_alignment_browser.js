/* Real Quill paste/alignment round trips. Temporary databases/workbooks only.
 * NODE_PATH=/path/to/node_modules node tests/test_editor_alignment_browser.js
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
const source = `
import json,sys
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font
from collection_catalog import CollectionCatalog
from main import create_app
from waitress import create_server
root=Path(sys.argv[1]); catalog=CollectionCatalog(root/'catalog.sqlite3'); ids=[]
for kind in ('etymon','plain'):
    book=Workbook(); sheet=book.active
    sheet.append(['Label','LIMBA FRANCEZĂ','LIMBA ROMÂNĂ','Legacy'] if kind=='etymon' else ['Word','Blank','Legacy'])
    sheet.append(['ETIMON/','alpha',None,'old font'] if kind=='etymon' else ['alpha',None,'old font'])
    sheet.cell(2,4 if kind=='etymon' else 3).font=Font(name='Arial',size=19,color='0000FF')
    original=root/(kind+'.xlsx'); book.save(original); book.close()
    ids.append(catalog.create(kind,original,collection_type=kind)['id'])
catalog.close()
app=create_app(catalog_path=root/'catalog.sqlite3',test_config={'DEFAULT_UI_LANGUAGE':'en','EDITOR_NORMALIZE_PASTED_FONT':sys.argv[2]=='true'})
app.extensions['access_control'].set_edit_password('disposable password')
server=create_server(app,host='127.0.0.1',port=0)
print(json.dumps({'port':server.effective_port,'ids':ids}),flush=True); server.run()
`;
async function waitFor(test, label) {
  const end = Date.now() + 20000;
  while (!(await test())) {
    if (Date.now() > end) throw new Error('Timed out: ' + label);
    await new Promise(resolve => setTimeout(resolve, 50));
  }
}
const payload = page => page.locator('.workspace-data').evaluate(el => JSON.parse(el.textContent));
function semantics(ops, color) {
  return ops.flatMap(op => [...op.insert].map(char => {
    const attributes = {...op.attributes};
    if (char === '\n') return [char, {align:attributes.align || 'left'}];
    const style = {font:'Times New Roman', size:'12pt', color,...attributes};
    style.color = style.color.toLowerCase();
    if (style.script) delete style.size;
    return [char, style];
  }));
}
async function ready(page) {
  await page.locator('.grid-active').waitFor();
  await waitFor(() => page.evaluate(() => !document.querySelector('[aria-busy="true"]')), 'settled');
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
}
async function run(browser, normalize) {
  const directory = mkdtempSync(path.join(tmpdir(), 'xldb-align-'));
  const server = spawn(path.join(root, '.venv/bin/python'), ['-u', '-c', source, directory, String(normalize)], {
    cwd:root, stdio:['ignore','pipe','inherit'],
  });
  let context;
  try {
    const lines = readline.createInterface({input:server.stdout});
    const info = await Promise.race([once(lines, 'line').then(([line]) => JSON.parse(line)),
      once(server, 'exit').then(([code]) => {throw new Error('Server exited: ' + code);})]);
    context = await browser.newContext({viewport:{width:1500,height:950}});
    const page = await context.newPage(); const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    for (const [index, id] of info.ids.entries()) {
      const kind = index === 0 ? 'etymon' : 'plain';
      await page.goto(`http://127.0.0.1:${info.port}/collections/${id}/`); await ready(page);
      await page.locator('[data-toggle-edit]').click();
      if (await page.locator('#editor-login-dialog').isVisible()) {
        await page.locator('#editor-name').fill('Browser tester');
        await page.locator('#editor-password').fill('disposable password');
        await page.locator('#editor-login-form button[type=submit]').click();
      }
      await waitFor(async () => (await payload(page)).edit_mode, 'Edit mode'); await ready(page);
      const initial = await payload(page); const field = initial.columns[1].field;
      assert.equal(initial.editor.normalize_pasted_font, normalize);
      const target = () => page.locator(`.tabulator-row .tabulator-cell[tabulator-field="${field}"]`).first();
      const editor = () => page.locator('.cell-editor .ql-container');
      const open = async () => {await target().dblclick(); await page.locator('.ql-editor').waitFor();};
      const close = async (save = true) => {
        const version = (await payload(page)).content_version;
        await page.getByRole('button',{name:save ? 'Close' : 'Cancel',exact:true}).click();
        await page.locator('.cell-editor').waitFor({state:'detached'});
        if (save) await waitFor(async () => (await payload(page)).content_version !== version, 'saved');
        await ready(page);
      };
      // Initial loading is separate from paste normalization; no-op is exact.
      const legacy = initial.columns.find(column => column.title === 'Legacy').field;
      const legacyBefore = initial.rows[0].editors[legacy].html;
      await page.locator(`.tabulator-row .tabulator-cell[tabulator-field="${legacy}"]`).first().dblclick();
      await page.locator('.ql-editor').waitFor();
      const legacyOps = await editor().evaluate(el => Quill.find(el).getContents().ops);
      assert.ok(legacyOps.some(op => op.attributes?.font === 'Arial' && op.attributes?.size === '19pt'), JSON.stringify(legacyOps));
      await page.getByRole('button',{name:'Close',exact:true}).click();
      await page.locator('.cell-editor').waitFor({state:'detached'});
      assert.equal((await payload(page)).rows[0].editors[legacy].html, legacyBefore);
      await open();
      // Boolean toggles must have no value attribute; an empty value is Quill's
      // reset control (used only by Align left), and reverses the active state.
      const formats = [['bold','Bold','Control+b'], ['italic','Italic','Control+i'],
        ['underline','Underline','Control+u'], ['strike','Strikethrough',null]];
      await editor().evaluate(el => {const q=Quill.find(el); q.setText('format check\n'); q.setSelection(0,6,'user');});
      for (const [format, label, shortcut] of formats) {
        const button = page.getByRole('button',{name:label,exact:true});
        assert.equal(await button.getAttribute('aria-pressed'), 'false', `${label}: initially inactive`);
        await button.click();
        assert.equal(await editor().evaluate((el, format) => Quill.find(el).getFormat(0,6)[format],format), true, `${label}: mouse enables`);
        assert.equal(await button.getAttribute('aria-pressed'), 'true');
        await page.mouse.move(0,0);
        await page.locator('.ql-editor').focus();
        assert.equal(await button.locator('.ql-stroke').first().evaluate(el => getComputedStyle(el).stroke), 'rgb(0, 102, 204)');
        if (format === 'bold') {
          assert.equal(await page.getByRole('button',{name:'Italic',exact:true}).getAttribute('aria-pressed'), 'false');
          assert.equal(await page.getByRole('button',{name:'Italic',exact:true}).locator('.ql-stroke').first().evaluate(el => getComputedStyle(el).stroke), 'rgb(68, 68, 68)');
          assert.equal(await page.getByRole('button',{name:'Align left',exact:true}).getAttribute('aria-pressed'), 'true');
        }
        await button.click();
        assert.equal(await button.getAttribute('aria-pressed'), 'false');
        assert.ok(!await editor().evaluate((el, format) => Quill.find(el).getFormat(0,6)[format],format), `${label}: mouse disables`);
        if (shortcut) {
          await page.locator('.ql-editor').focus();
          await page.keyboard.press(shortcut);
          assert.equal(await button.getAttribute('aria-pressed'), 'true', `${label}: shortcut enables`);
          await button.click();
          assert.equal(await button.getAttribute('aria-pressed'), 'false', `${label}: mouse undoes shortcut`);
        }
      }
      // A collapsed caret uses the same toggles for newly typed text.
      await editor().evaluate(el => {const q=Quill.find(el); q.setContents([{insert:'\n'}]); q.setSelection(0,0,'user');});
      await page.getByRole('button',{name:'Bold',exact:true}).click();
      await page.keyboard.type('bold');
      assert.ok(await editor().evaluate(el => Quill.find(el).getContents().ops.some(op => op.insert === 'bold' && op.attributes?.bold)));
      await page.getByRole('button',{name:'Bold',exact:true}).click();
      await page.keyboard.type('plain');
      assert.ok(await editor().evaluate(el => Quill.find(el).getContents().ops.some(op => op.insert.includes('plain') && !op.attributes?.bold)));
      await editor().evaluate(el => {const q=Quill.find(el); q.setContents([{insert:'\n'}]); q.setSelection(0,0,'user');});
      const baseline = await page.locator('.ql-editor').evaluate(el => {
        const s = getComputedStyle(el); return {font:s.fontFamily,size:s.fontSize,color:s.color,height:s.lineHeight};
      });
      assert.match(baseline.font, /Times New Roman/); assert.equal(baseline.size, '16px');
      assert.equal(baseline.color, kind === 'etymon' ? 'rgb(255, 0, 0)' : 'rgb(0, 0, 0)');
      assert.ok(Math.abs(parseFloat(baseline.height) / 16 - 1.6) < 0.01);
      assert.equal(await page.getByRole('button',{name:'Typography',exact:true}).count(), 0);
      // Quill's HTML clipboard encodes ordinary spaces as &nbsp;. Native copy
      // supplies the original characters in text/plain; paste must honor those
      // while retaining a genuinely nonbreaking space, tabs and repeated spaces.
      const copyText = 'Text mai lung care se tot lungeste si se lungeste si iar se lungeste si iar se lungeste si se lungeste...  \t10\u00a0kg';
      const clipboard = await editor().evaluate((el, text) => {
        const q=Quill.find(el); q.setText(text+'\n'); q.formatText(5,8,'bold',true,'user');
        q.setSelection(0,text.length,'user');
        const data=new DataTransfer();
        q.root.dispatchEvent(new ClipboardEvent('copy',{clipboardData:data,bubbles:true,cancelable:true}));
        return {text:data.getData('text/plain'),html:data.getData('text/html')};
      },copyText);
      assert.equal(clipboard.text,copyText);
      assert.ok(clipboard.html.includes('&nbsp;'));
      await editor().evaluate(el => {const q=Quill.find(el); q.setContents([{insert:'\n'}]); q.setSelection(0,0,'user');});
      await page.locator('.ql-editor').evaluate((el, clipboard) => {
        const data=new DataTransfer(); data.setData('text/plain',clipboard.text); data.setData('text/html',clipboard.html);
        el.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}));
      },clipboard);
      assert.equal(await editor().evaluate(el => Quill.find(el).getText()),copyText+'\n');
      assert.ok(await editor().evaluate(el => Quill.find(el).getContents().ops.some(op => op.attributes?.bold)));
      // No matching plain-text representation: keep the HTML's special spaces.
      for (const text of [undefined,'different text']) {
        const retained=await editor().evaluate((el,text) => Quill.find(el).clipboard.convert({html:'<b>20&nbsp;kg</b>',text}).ops.map(op=>op.insert).join(''),text);
        assert.ok(retained.includes('20\u00a0kg'));
      }
      for (const [html,text,expected] of [
        ['<p style="text-align:justify">A&nbsp;B</p>','A B','A B\n'],
        ['<p>A&nbsp;B</p>','A B\n','A B'],
        ['<p>A&nbsp;B</p><p>C&nbsp;D</p>','A B\r\nC D','A B\nC D'],
        ['<b>😀&nbsp;e\u0301</b>','😀 e\u0301','😀 e\u0301'],
        ['<b>A&nbsp;B</b>','A\tB','A\u00a0B'],
      ]) {
        const result=await editor().evaluate((el,input) => Quill.find(el).clipboard.convert(input).ops.map(op=>op.insert).join(''),{html,text});
        assert.equal(result,expected);
      }
      await page.getByRole('button',{name:'Justify',exact:true}).click();
      await close();
      const splitWords=await target().locator('.grid-content').evaluate(el => {
        const walker=document.createTreeWalker(el,NodeFilter.SHOW_TEXT), broken=[];
        for(let node;(node=walker.nextNode());) for(const match of node.data.matchAll(/[\p{L}\p{M}]+/gu)) {
          const range=document.createRange(); range.setStart(node,match.index); range.setEnd(node,match.index+match[0].length);
          if(new Set([...range.getClientRects()].filter(r=>r.width>0).map(r=>Math.round(r.top*10))).size>1) broken.push(match[0]);
        }
        return broken;
      });
      assert.deepEqual(splitWords,[],'Copied ordinary words wrap at word boundaries');
      await open();
      assert.equal(await editor().evaluate(el => Quill.find(el).getText()),copyText+'\n');
      await editor().evaluate(el => {const q=Quill.find(el); q.setContents([{insert:'\n'}]); q.setSelection(0,0,'user');});
      await page.keyboard.type('instant typing');
      assert.equal(await editor().evaluate(el => Quill.find(el).getText()), 'instant typing\n');
      const text = '  Șară  \n\ncentre\njustifié\t\nlast\n';
      await editor().evaluate((el, text) => Quill.find(el).setText(text + '\n', 'user'), text);
      await editor().evaluate(el => Quill.find(el).setSelection(2,4,'user'));
      await page.getByRole('button',{name:'Bold',exact:true}).click();
      for (const [offset, button] of [[0,'Align right'],[9,'Align center'],[10,'Align center'],[17,'Justify'],[27,'Align left']]) {
        await editor().evaluate((el, index) => Quill.find(el).setSelection(index,0,'user'), offset);
        await page.getByRole('button',{name:button,exact:true}).click();
      }
      const originalDelta = await editor().evaluate(el => Quill.find(el).getContents().ops);
      await close();
      const saved = (await payload(page)).rows[0].editors[field].html;
      assert.ok(saved.includes('font-weight: bold'), saved);
      for (const alignment of ['right','center','justify','left']) assert.ok(saved.includes('text-align: ' + alignment), saved);
      await open();
      assert.equal(await editor().evaluate(el => Quill.find(el).getText()), text + '\n');
      assert.deepEqual(semantics(await editor().evaluate(el => Quill.find(el).getContents().ops), kind === 'etymon' ? '#FF0000' : '#000000'),
        semantics(originalDelta, kind === 'etymon' ? '#FF0000' : '#000000'));
      await editor().evaluate(el => Quill.find(el).setSelection(0,Quill.find(el).getLength(),'user'));
      await page.getByRole('button',{name:'Align center',exact:true}).click();
      await close(false);
      assert.equal((await payload(page)).rows[0].editors[field].html, saved);
      await open();
      // Selecting paragraphs and resetting left removes alignment without text changes.
      await editor().evaluate(el => Quill.find(el).setSelection(0,Quill.find(el).getLength(),'user'));
      await page.getByRole('button',{name:'Align left',exact:true}).click();
      await close(); await open();
      assert.equal(await editor().evaluate(el => Quill.find(el).getText()), text + '\n');
      assert.ok((await editor().evaluate(el => Quill.find(el).getContents().ops)).every(op => !op.attributes?.align));
      await editor().evaluate(el => {const q=Quill.find(el); q.setContents([{insert:'\n'}]); q.setSelection(0,0,'user');});
      await page.locator('.ql-editor').evaluate(el => {
        const data = new DataTransfer();
        data.setData('text/html','<p style="font-family:Arial; font-size:24pt; color:#0000FF; text-align:right"><b>Șară</b><i> italic</i><u> under</u><s> strike</s><span style="background-color:#ffff00"> mark</span><sup>2</sup><sub>3</sub></p>');
        data.setData('text/plain','Șară italic under strike mark23');
        el.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}));
      });
      const pasted = await editor().evaluate(el => Quill.find(el).getContents().ops);
      const bold = pasted.find(op => op.attributes?.bold);
      assert.equal(bold.attributes.font, normalize ? 'Times New Roman' : 'Arial');
      assert.equal(bold.attributes.size, normalize ? '12pt' : '24pt');
      assert.equal(bold.attributes.color.toLowerCase(), '#0000ff');
      for (const name of ['italic','underline','strike','background','script','align']) assert.ok(pasted.some(op => op.attributes?.[name]), name);
      if (normalize) assert.ok(await page.locator('.ql-editor sup').evaluate(el => parseFloat(getComputedStyle(el).fontSize) < 16));
      await close(); await open();
      assert.deepEqual(semantics(await editor().evaluate(el => Quill.find(el).getContents().ops), '#000000'), semantics(pasted, '#000000'));
      // Plain clipboard text also respects the switch, even at a styled caret.
      await editor().evaluate(el => {
        const q=Quill.find(el); q.setContents([{insert:'\n'}]); q.setSelection(0,0,'user');
        q.format('font','Arial','user'); q.format('size','21pt','user');
      });
      await page.locator('.ql-editor').evaluate(el => {
        const data = new DataTransfer(); data.setData('text/plain','Plain Șț\t words');
        el.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}));
      });
      const plain = await editor().evaluate(el => Quill.find(el).getContents().ops);
      const run = plain.find(op => op.insert.includes('Plain'));
      assert.equal(run.attributes.font, normalize ? 'Times New Roman' : 'Arial');
      assert.equal(run.attributes.size, normalize ? '12pt' : '21pt');
      assert.equal(await editor().evaluate(el => Quill.find(el).getText()), 'Plain Șț\t words\n');
      await close(false);
      console.log(`ok - ${kind}: TNR12 defaults, four alignments/blank lines/save/reopen/Cancel, rich and plain paste (normalization ${normalize})`);
    }
    assert.deepEqual(errors, []);
  } finally {
    if (context) await context.close();
    if (server.exitCode === null) {const ended=once(server,'exit'); server.kill(); await ended;}
    rmSync(directory,{recursive:true,force:true});
  }
}
(async () => {
  const browser = await chromium.launch({headless:true});
  try {await run(browser,true); await run(browser,false);} finally {await browser.close();}
})().catch(error => {console.error(error); process.exitCode=1;});
