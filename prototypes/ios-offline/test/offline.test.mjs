import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile,mkdir } from 'node:fs/promises';
import { webkit } from 'playwright';
import { createEngine } from '../src/engine.js';
import * as bindings from '../../../build/ios-offline/vendor/pdf_oxide.js';
import { mockNativeHost,png,output,attachNativeBridge,pumpNativeBridge } from './support.mjs';

test('local-file UI boots and processes PDFs in isolated WebKit with all network disabled', {timeout:120000},async()=>{
  const browser=await webkit.launch({headless:true});
  const context=await browser.newContext({viewport:{width:402,height:874},offline:true});
  const page=await context.newPage(),native=await mockNativeHost(),requests=[],errors=[];
  context.on('request',request=>{if(/^https?:/.test(request.url()))requests.push(request.url());});
  page.on('pageerror',error=>errors.push(error.message));
  await context.route(/^https?:\/\//,route=>route.abort());
  await attachNativeBridge(page,native.api);
  const engine=await createEngine(await readFile(new URL('vendor/pdf_oxide_bg.wasm',output)),bindings);
  try{
    await page.goto(new URL('preview/index.html',output).href);
    await pumpNativeBridge(page);
    try{await page.waitForFunction(()=>window.__convertoState?.().engineReady||!document.querySelector('#error').hidden,null,{timeout:45000});
      assert.equal((await page.evaluate(()=>window.__convertoState())).engineReady,true,await page.locator('#error').textContent());}
    catch(error){throw Error(`${error.message}\nUI: ${await page.locator('#error').textContent()}\n${errors.join('\n')}`);}
    assert.equal((await page.evaluate(()=>window.__convertoState())).diagnostics.localSelfTest,true);
    await mkdir(new URL('audit/',output),{recursive:true});
    await page.screenshot({path:new URL('audit/phone-empty.png',output).pathname,fullPage:true});
    const red=await readFile(new URL('fixtures/red.jpg',import.meta.url));
    native.pick([['first.jpg',red],['second.png',png(20,60,190,32,64)]]);
    await page.click('#add');await page.waitForFunction(()=>window.__convertoState().fileCount===2);
    await page.getByRole('button',{name:'Move second.png up',exact:true}).click();
    await page.click('#run');await page.waitForFunction(()=>window.__convertoState().result);
    await page.click('#export');await page.waitForFunction(()=>document.querySelector('#export-status').textContent.includes('Exported'));assert.equal(native.exports.length,1);
    const pdf=native.exports[0].bytes;assert.equal(engine.inspectPdf(pdf).pageCount,2);
    const sample=async bytes=>page.evaluate(async text=>{
      const data=Uint8Array.from(atob(text),c=>c.charCodeAt(0));const bitmap=await createImageBitmap(new Blob([data],{type:'image/png'}));
      const canvas=new OffscreenCanvas(bitmap.width,bitmap.height),context=canvas.getContext('2d');context.drawImage(bitmap,0,0);bitmap.close();
      return [...context.getImageData(Math.floor(canvas.width/2),Math.floor(canvas.height/2),1,1).data];
    },Buffer.from(bytes).toString('base64'));
    const firstColor=await sample(engine.renderPdfPage(pdf,0,36).data),secondColor=await sample(engine.renderPdfPage(pdf,1,36).data);
    assert.ok(firstColor[2]>firstColor[0]*2,'reordering must put the blue image first');
    assert.ok(secondColor[0]>secondColor[2]*2,'the real JPG must remain red on the second page');
    assert.equal(await page.locator('#error').isVisible(),false);
    await page.screenshot({path:new URL('audit/phone-images.png',output).pathname,fullPage:true});
    const gray=engine.imagesToPdf([{bytes:png(100,100,100),width:32,height:24,pageWidth:320,pageHeight:240},
      {bytes:png(220,220,220),width:32,height:24,pageWidth:240,pageHeight:320}]);
    const rotated=engine.withDocument(gray,info=>{
      engine.call('editorMutate',{handleId:info.handleId,editOp:'setPageRotation',page:0,degrees:90});
      return engine.call('editorSave',{handleId:info.handleId},[],1).bytes;
    },true);
    await page.click('[data-tool=merge]');assert.equal(await page.locator('#run').isDisabled(),true);
    await page.click('#clear');native.pick([['gray.pdf',rotated],['images.pdf',pdf]]);await page.click('#add');
    await page.click('#run');await page.waitForFunction(()=>window.__convertoState().result?.name==='Converto-merged.pdf');
    await page.click('#export');await page.waitForFunction(()=>document.querySelector('#export-status').textContent.includes('Exported'));
    assert.equal(engine.inspectPdf(native.exports[1].bytes).pageCount,4);
    await page.click('[data-tool=scan]');await page.selectOption('#mode','bw');await page.selectOption('#dpi','150');
    await page.locator('#contrast').evaluate(el=>{el.value='180';el.dispatchEvent(new Event('input'));});
    await page.click('#run');await page.waitForFunction(()=>window.__convertoState().result?.name==='Converto-scanned.pdf');
    native.cancelExport();await page.click('#export');await page.waitForFunction(()=>document.querySelector('#export-status').textContent.includes('cancelled'));
    await page.click('#export');await page.waitForFunction(()=>document.querySelector('#export-status').textContent.includes('Exported'));assert.equal(native.exports.length,3);
    const scanned=native.exports[2].bytes,info=engine.inspectPdf(scanned);assert.equal(info.pageCount,4);
    assert.ok(Math.abs(info.pages[0].width-240)<1&&Math.abs(info.pages[0].height-320)<1,'scanning must bake the rotated page into the correct orientation');
    assert.ok((await sample(engine.renderPdfPage(scanned,0,36).data))[0]<5,'first gray page becomes black');
    assert.ok((await sample(engine.renderPdfPage(scanned,1,36).data))[0]>250,'second gray page is processed too');
    assert.deepEqual(native.files.get('/inputs/gray.pdf'),Buffer.from(rotated),'the source PDF must remain unchanged');
    await page.waitForSelector('#preview:not([hidden])');
    await page.screenshot({path:new URL('audit/phone-scan.png',output).pathname,fullPage:true});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
    await page.setViewportSize({width:1024,height:900});
    await page.screenshot({path:new URL('audit/wide-scan.png',output).pathname,fullPage:true});
    const previous=(await page.evaluate(()=>window.__convertoState())).result;
    const before=[...native.files.keys()].filter(path=>path.startsWith('/local/Converto/Results/'));
    await page.click('#clear');native.pick([['many-pages.pdf',engine.mergePdfs(Array(24).fill(rotated))]]);await page.click('#add');await page.selectOption('#dpi','300');
    await page.click('#run');await page.click('#cancel');await page.waitForFunction(()=>window.__convertoState().engineReady);
    assert.deepEqual((await page.evaluate(()=>window.__convertoState())).result,previous);
    assert.deepEqual([...native.files.keys()].filter(path=>path.startsWith('/local/Converto/Results/')),before,'cancelled work must not leave a partial result');
    await page.click('#clear');native.pick([['broken.pdf',Buffer.from('not a PDF')]]);await page.click('#add');await page.click('#run');
    await page.waitForSelector('#error:not([hidden])');await page.waitForFunction(()=>!window.__convertoState().busy);
    assert.deepEqual((await page.evaluate(()=>window.__convertoState())).result,previous);
    native.restart();await page.reload();await pumpNativeBridge(page);await page.waitForFunction(()=>window.__convertoState().engineReady);
    await page.getByRole('button',{name:'Converto-scanned.pdf',exact:true}).click();await page.click('#export');
    await page.waitForFunction(()=>document.querySelector('#export-status').textContent.includes('Exported'));
    assert.deepEqual(native.exports.at(-1).bytes,scanned,'saved files must survive a completely new app state');
    assert.deepEqual(requests,[]);assert.deepEqual(errors,[]);
  }finally{engine.close();await browser.close();}
});
