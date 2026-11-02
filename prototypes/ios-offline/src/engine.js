import { encodeRequest, decodeResponse, concatenate, f64 } from './codec.js';

export const MAX_PAGE_PIXELS = 16_000_000;
const MAX_OUTPUT_BYTES = 128 * 1024 * 1024;

export async function createEngine(moduleBytes, bindings) {
  let inputs = [], retainedInputs = [], output = [], outputLength = 0, closed = false;
  let memory;
  // The same synchronous callbacks as the upstream OPFS lane, backed by owned
  // document bytes instead of browser storage. This also works in local files.
  globalThis.host_read_at = (index, offset, count, pointer) => {
    const source = inputs[index];
    if (!source || offset > source.length) return -1;
    const bytes = source.subarray(offset, Math.min(source.length, offset + count));
    new Uint8Array(memory.buffer).set(bytes, pointer);
    return bytes.length;
  };
  globalThis.host_write_chunk = (sink, pointer, length) => {
    if (sink !== 0 || outputLength + length > MAX_OUTPUT_BYTES) return -1;
    output.push(new Uint8Array(memory.buffer, pointer, length).slice());
    outputLength += length;
    return 0;
  };
  const module = await bindings.default({ module_or_path: moduleBytes });
  memory = module.memory;
  const lane = bindings.lane_init();

  function call(op, fields = {}, sources = [], sinkCount = 0) {
    if (closed) throw Error('Engine is closed');
    inputs = sources.length ? sources : retainedInputs;
    output = []; outputLength = 0;
    const lengths = new Uint8Array(sources.length * 8);
    const view = new DataView(lengths.buffer);
    sources.forEach((source, index) => view.setFloat64(index * 8, source.length, true));
    try {
      const fieldsOut = decodeResponse(bindings.lane_execute(lane, encodeRequest(op, fields), lengths, sinkCount));
      return { fields: fieldsOut, bytes: concatenate(output) };
    } finally { inputs = retainedInputs; output = []; }
  }
  function withDocument(bytes, callback, editor = false) {
    if (!(bytes instanceof Uint8Array) || !bytes.length) throw Error('Choose a nonempty PDF');
    retainedInputs = [bytes];
    let handle;
    try {
      const info = call(editor ? 'editorOpen' : 'open', {}, [bytes]).fields;
      handle = info.handleId;
      return callback(info);
    } finally {
      if (handle != null) call(editor ? 'editorDispose' : 'docDispose', { handleId: handle });
      retainedInputs = []; inputs = [];
    }
  }
  async function withDocumentAsync(bytes, callback) {
    retainedInputs = [bytes];
    let handle;
    try {
      const info = call('open', {}, [bytes]).fields;
      handle = info.handleId;
      return await callback(info);
    } finally {
      if (handle != null) call('docDispose', { handleId: handle });
      retainedInputs = []; inputs = [];
    }
  }
  function newBuilder() { return call('builderCreate').fields.handleId; }
  function appendImage(handle, image) {
    const { width, height, bytes } = image;
    if (!(width > 0 && height > 0) || !Number.isFinite(width + height)) throw Error('Invalid image dimensions');
    const landscape = width > height;
    const pw = image.pageWidth ?? (landscape ? 841.89 : 595.28);
    const ph = image.pageHeight ?? (landscape ? 595.28 : 841.89);
    const scale = Math.min(pw / width, ph / height);
    const w = width * scale, h = height * scale;
    call('builderAddPage', { handleId: handle, width: f64(pw), height: f64(ph) });
    call('builderPageOp', { handleId: handle, pageOp: 'image', sourceLength: bytes.length,
      x: f64((pw - w) / 2), y: f64((ph - h) / 2), width: f64(w), height: f64(h), altText: 'Scanned page' }, [bytes]);
    call('builderPageDone', { handleId: handle });
  }
  function saveBuilder(handle) { return call('builderSave', { handleId: handle }, [], 1).bytes; }
  function disposeBuilder(handle) { call('builderDispose', { handleId: handle }); }
  function render(info, pageIndex, dpi) {
    const page = info.pages[pageIndex];
    if (!page) throw Error('Page does not exist');
    const rotated = Math.abs(page.rotation % 180) === 90;
    const pointWidth = rotated ? page.height : page.width;
    const pointHeight = rotated ? page.width : page.height;
    const maxWidth = Math.max(1, Math.ceil(pointWidth * dpi / 72));
    const maxHeight = Math.max(1, Math.ceil(pointHeight * dpi / 72));
    if (!Number.isFinite(maxWidth * maxHeight) || maxWidth * maxHeight > MAX_PAGE_PIXELS) {
      throw Error('This page is too large for the mobile prototype. Choose a lower resolution.');
    }
    const frame = call('render', { handleId: info.handleId, page: pageIndex, maxWidth, maxHeight }).fields;
    return { ...frame, pageWidth: pointWidth, pageHeight: pointHeight };
  }
  return {
    call, withDocument, withDocumentAsync, newBuilder, appendImage, saveBuilder, disposeBuilder, render,
    inspectPdf: bytes => withDocument(bytes, info => ({ ...info })),
    renderPdfPage: (bytes, page, dpi = 150) => withDocument(bytes, info => render(info, page, dpi)),
    imagesToPdf(images) {
      if (!images.length) throw Error('Choose at least one image');
      const builder = newBuilder();
      try { for (const image of images) appendImage(builder, image); return saveBuilder(builder); }
      finally { disposeBuilder(builder); }
    },
    mergePdfs(pdfs) {
      if (!pdfs.length) throw Error('Choose at least one PDF');
      return withDocument(pdfs[0], info => {
        for (const bytes of pdfs.slice(1)) call('editorMergeFrom', { handleId: info.handleId, otherBytes: bytes });
        return call('editorSave', { handleId: info.handleId }, [], 1).bytes;
      }, true);
    },
    close() { if (!closed) bindings.lane_destroy(lane); closed = true; retainedInputs = []; inputs = []; }
  };
}
