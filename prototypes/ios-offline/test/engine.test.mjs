import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createEngine } from '../src/engine.js';
import * as bindings from '../../../build/ios-offline/vendor/pdf_oxide.js';

const wasm = await readFile(new URL('../../../build/ios-offline/vendor/pdf_oxide_bg.wasm', import.meta.url));
const png = Uint8Array.from(Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a6x8AAAAASUVORK5CYII=', 'base64'));

test('actual pinned WASM creates, merges and renders PDFs entirely through byte callbacks', async () => {
  const previousFetch = globalThis.fetch;
  globalThis.fetch = () => { throw new Error('Network must not be used'); };
  const engine = await createEngine(wasm, bindings);
  try {
    const first = engine.imagesToPdf([{ bytes: png, width: 1, height: 1 }]);
    assert.equal(engine.inspectPdf(first).pageCount, 1);
    const merged = engine.mergePdfs([first, first]);
    assert.equal(engine.inspectPdf(merged).pageCount, 2);
    const page = engine.renderPdfPage(merged, 1, 72);
    assert.ok(page.width > 100 && page.height > 100);
    assert.deepEqual([...page.data.subarray(0, 8)], [137,80,78,71,13,10,26,10]);
    assert.throws(() => engine.inspectPdf(new TextEncoder().encode('not a PDF')), /PDF|pdf|parse|header|Invalid/i);
    assert.equal(engine.inspectPdf(first).pageCount, 1, 'bad input must not poison later jobs');
  } finally { engine.close(); globalThis.fetch = previousFetch; }
});
