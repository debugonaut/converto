import * as bindings from '../../../build/ios-offline/vendor/pdf_oxide.js';
import { createEngine, MAX_PAGE_PIXELS } from './engine.js';
import { scanPixels } from './scan.js';
import { encodePng } from './png.js';

let engine;
let decodeCounter=0;const decoders=new Map();
function decodeImage(bytes){return new Promise((resolve,reject)=>{const decodeId=++decodeCounter;decoders.set(decodeId,{resolve,reject});self.postMessage({type:'decodeImage',decodeId,bytes});});}
const isPdf = file => /\.pdf$/i.test(file.name);
function dimensions(bytes) {
  const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
  if(bytes[0]===137&&bytes[1]===80&&bytes.length>=24)return [view.getUint32(16),view.getUint32(20)];
  if(bytes[0]===255&&bytes[1]===216){
    let i=2;
    while(i+8<bytes.length){
      if(bytes[i++]!==255)continue;let marker=bytes[i++];while(marker===255)marker=bytes[i++];
      if(marker===217||marker===218)break;if(marker===0||marker===216||(marker>=208&&marker<=215))continue;
      const size=view.getUint16(i);if(size<2)break;
      if([192,193,194,195,197,198,199,201,202,203,205,206,207].includes(marker))return [view.getUint16(i+5),view.getUint16(i+3)];
      i+=size;
    }
  }
  throw Error('This prototype accepts JPG, PNG and PDF files.');
}
async function canvasImage(bytes, maxEdge, options) {
  const [w,h]=dimensions(bytes);
  if(!(w>0&&h>0)||w*h>64_000_000)throw Error('This image is too large for the mobile prototype. Resize it first.');
  // WebKit can decode local-file blobs on the page but not inside a blob
  // worker with an opaque origin. Transfer the decoded bitmap into the worker.
  const bitmap=await decodeImage(bytes);
  try {
    const scale=Math.min(1,maxEdge/Math.max(bitmap.width,bitmap.height));
    const width=Math.max(1,Math.round(bitmap.width*scale)),height=Math.max(1,Math.round(bitmap.height*scale));
    if(width*height>MAX_PAGE_PIXELS)throw Error('Choose a lower resolution for this image.');
    const canvas=new OffscreenCanvas(width,height),context=canvas.getContext('2d',{willReadFrequently:true});
    if(!context)throw Error('Canvas rendering is unavailable in this host.');
    context.fillStyle='white';context.fillRect(0,0,width,height);context.drawImage(bitmap,0,0,width,height);
    const pixels=context.getImageData(0,0,width,height);
    if(options)scanPixels(pixels.data,options);
    return {bytes:await encodePng(width,height,pixels.data),width,height};
  } finally {bitmap.close();}
}
async function renderScanPage(info,index,settings) {
  const rendered=engine.render(info,index,settings.dpi);
  const image=await canvasImage(rendered.data,Math.max(rendered.width,rendered.height),settings);
  return {...image,pageWidth:rendered.pageWidth,pageHeight:rendered.pageHeight};
}
async function run(message) {
  const {id,operation,files=[],settings={}}=message;
  if(!engine)throw Error('The local PDF engine is not ready.');
  if(!files.length)throw Error('Choose files first.');
  if(files.reduce((sum,file)=>sum+file.bytes.length,0)>96*1024*1024)throw Error('The mobile prototype can hold 96 MB of input at a time. Choose fewer or smaller files.');
  const progress=(done,total)=>self.postMessage({id,type:'progress',done,total});
  if(operation==='preview') {
    const file=files[0];
    if(isPdf(file))return engine.withDocumentAsync(file.bytes,async info=>{
      const page=engine.render(info,0,48);return canvasImage(page.data,720,settings.original?null:settings);
    });
    return canvasImage(file.bytes,720,settings.original?null:settings);
  }
  if(operation==='merge') {
    if(files.some(file=>!isPdf(file)))throw Error('PDF merge needs PDF files only.');
    progress(0,files.length);const bytes=engine.mergePdfs(files.map(file=>file.bytes));progress(files.length,files.length);
    return {bytes,pageCount:engine.inspectPdf(bytes).pageCount};
  }
  if(!['images','scan'].includes(operation))throw Error('Unknown tool');
  if(operation==='images'&&files.some(isPdf))throw Error('Images to PDF needs JPG or PNG files only.');
  const dpi=settings.dpi??200;if(![150,200,300].includes(dpi))throw Error('Choose 150, 200 or 300 DPI.');
  const total=files.reduce((sum,file)=>sum+(isPdf(file)?engine.inspectPdf(file.bytes).pageCount:1),0);
  const builder=engine.newBuilder();let done=0;
  try {
    for(const file of files){
      if(isPdf(file)){
        await engine.withDocumentAsync(file.bytes,async info=>{
          for(let i=0;i<info.pageCount;i++){
            engine.appendImage(builder,await renderScanPage(info,i,{...settings,dpi}));progress(++done,total);
          }
        });
      } else {
        engine.appendImage(builder,await canvasImage(file.bytes,Math.ceil(841.89*dpi/72),operation==='scan'?settings:null));
        progress(++done,total);
      }
    }
    const bytes=engine.saveBuilder(builder);return {bytes,pageCount:done};
  } finally {engine.disposeBuilder(builder);}
}
let queue=Promise.resolve();
self.onmessage=event=>{
  const message=event.data;
  if(message.type==='decodedImage'){
    const pending=decoders.get(message.decodeId);if(!pending){message.bitmap?.close();return;}
    decoders.delete(message.decodeId);message.error?pending.reject(Error(message.error)):pending.resolve(message.bitmap);return;
  }
  queue=queue.then(async()=>{
    try {
      if(message.operation==='init'){
        engine=await createEngine(new Uint8Array(message.bytes),bindings);
        if(typeof OffscreenCanvas!=='function'||typeof createImageBitmap!=='function')throw Error('This host does not provide the image APIs needed by Converto.');
        const tiny=Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a6x8AAAAASUVORK5CYII='),char=>char.charCodeAt(0));
        const check=engine.imagesToPdf([{bytes:tiny,width:1,height:1}]);
        if(engine.inspectPdf(check).pageCount!==1)throw Error('Local PDF self-test failed.');
        await canvasImage(engine.renderPdfPage(check,0,24).data,300);
        self.postMessage({id:message.id,type:'result',result:{engine:'pdf_manipulator 5.0.1 / PDF Oxide',storage:'memory callbacks',offscreenCanvas:true,selfTest:true}});
        return;
      }
      const result=await run(message);
      const buffers=result.bytes?[result.bytes.buffer]:[];
      self.postMessage({id:message.id,type:'result',result},buffers);
    } catch(error){self.postMessage({id:message.id,type:'error',error:String(error?.message||error)});}
  });
};
