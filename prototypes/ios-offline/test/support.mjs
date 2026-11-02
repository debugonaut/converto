import { readFile } from 'node:fs/promises';
import { deflateSync, crc32 } from 'node:zlib';
import { createNativeApi } from '../src/host.js';
export const output=new URL('../../../build/ios-offline/',import.meta.url);
export function png(r,g,b,width=32,height=24){
  const chunk=(name,data)=>{const type=Buffer.from(name),length=Buffer.alloc(4),crc=Buffer.alloc(4);length.writeUInt32BE(data.length);crc.writeUInt32BE(crc32(Buffer.concat([type,data])));return Buffer.concat([length,type,data,crc]);};
  const header=Buffer.alloc(13);header.writeUInt32BE(width);header.writeUInt32BE(height,4);header[8]=8;header[9]=2;
  const pixels=Buffer.alloc((width*3+1)*height);for(let y=0;y<height;y++)for(let x=0;x<width;x++){const i=y*(width*3+1)+1+x*3;pixels[i]=r;pixels[i+1]=g;pixels[i+2]=b;}
  return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',header),chunk('IDAT',deflateSync(pixels)),chunk('IEND',Buffer.alloc(0))]);
}
export async function mockNativeHost(){
  const files=new Map(),dirs=new Set(),exports=[];let picks=[],cancelExport=false,cancelResolved=false;
  const Data={fromBase64String:text=>({toBase64String:()=>text})};
  const fm={joinPath:(a,b)=>`${a}/${b}`,fileExists:p=>files.has(p)||dirs.has(p),isDirectory:p=>dirs.has(p),
    createDirectory:p=>dirs.add(p),fileSize:p=>Buffer.byteLength(files.get(p))/1024,
    read:p=>({toBase64String:()=>Buffer.from(files.get(p)).toString('base64')}),readString:p=>files.get(p)?.toString(),
    write:(p,data)=>files.set(p,Buffer.from(data.toBase64String(),'base64')),writeString:(p,text)=>files.set(p,Buffer.from(text)),
    remove:p=>files.delete(p),move:(a,b)=>{if(!files.has(a)||files.has(b))throw Error('Invalid move');files.set(b,files.get(a));files.delete(a);},
    listContents:p=>[...files.keys()].filter(path=>path.startsWith(p+'/')).map(path=>path.slice(p.length+1)).filter(path=>!path.includes('/'))};
  const pin=JSON.parse(await readFile(new URL('package-manifest.json',output),'utf8'));
  for(const member of pin.members)files.set(`/bundle/${member.path}`,await readFile(new URL('preview/'+member.path,output)));
  const env={FileManager:{local:()=>fm},Data,Device:{systemVersion:()=> '27.0-test'},DocumentPicker:{
    open:async()=>picks,export:async path=>{if(cancelExport){cancelExport=false;throw Error('cancelled');}if(cancelResolved){cancelResolved=false;return [];}
      exports.push({path,bytes:files.get(path)});return ['/export/'+path.split('/').pop()];},
    exportString:async(text,name)=>{exports.push({name,text});return ['/export/'+name];}}};
  let handler=createNativeApi(env,'/local/Converto',{folder:'/bundle'},pin,true);
  return {api:(...args)=>handler(...args),files,exports,restart(){handler=createNativeApi(env,'/local/Converto',{folder:'/bundle'},pin,true);},
    pick(entries){picks=entries.map(([name,bytes])=>{const path='/inputs/'+name;files.set(path,Buffer.from(bytes));return path;});},
    cancelExport(){cancelExport=true;},cancelResolvedExport(){cancelResolved=true;}};
}
export async function attachNativeBridge(page,api){
  await page.exposeFunction('__nativeBridge',api);
  await page.addInitScript(()=>{window.fetch=()=>Promise.reject(Error('Network forbidden in offline test'));});
}
export async function pumpNativeBridge(page){
  await page.evaluate(()=>{
    function pump(){window.convertoBridgeNext(async request=>{let response;
      try{response={id:request.id,result:await window.__nativeBridge(request.action,request.payload)};}
      catch(error){response={id:request.id,error:error.message};}
      window.convertoBridgeResolve(response);pump();
    });}pump();
  });
}
