import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import { build } from 'esbuild';

const base=new URL('../',import.meta.url),root=new URL('../../',base),output=new URL('build/ios-offline/',root);
const digest=bytes=>createHash('sha256').update(bytes).digest('hex');
const vendor=new URL('vendor/',output);
const assets={
  'pdf_oxide.js':['wasm-pdf_oxide.js','b946623411083796f9b75d1c7b42322cc30b884658e774e6a40482aa0c52afbc'],
  'pdf_oxide_bg.wasm':['wasm-pdf_oxide_bg.wasm','5bbdf9ea1258e2ea8b8b44559d6712be89cdf900e9b2413c85b6a04c86a011eb']
};
await mkdir(vendor,{recursive:true});
for(const [name,[releaseName,expected]]of Object.entries(assets)){
  let bytes;
  try{bytes=await readFile(new URL(name,vendor));}catch(error){
    if(error.code!=='ENOENT')throw error;
    const response=await fetch(`https://github.com/whuppi/pdf_manipulator/releases/download/v5.0.1/${releaseName}`);
    if(!response.ok)throw Error(`Engine download failed: ${response.status}`);bytes=Buffer.from(await response.arrayBuffer());
    if(digest(bytes)!==expected)throw Error(`Untrusted engine asset: ${name}`);
    await writeFile(new URL(name,vendor),bytes);
  }
  if(digest(bytes)!==expected)throw Error(`Engine integrity failed: ${name}`);
}
await writeFile(new URL('package.json',vendor),'{"type":"module"}\n');
const bundle=async(file,globalName)=>{
  const result=await build({entryPoints:[fileURLToPath(new URL(`src/${file}`,base))],bundle:true,write:false,
    format:'iife',globalName,target:'es2020',charset:'ascii',minify:false,legalComments:'inline',
    define:{'import.meta.url':'"file:///Converto/pdf_oxide.js"'}});
  return result.outputFiles[0].text;
};
const app=await bundle('app.js');
const html=(await readFile(new URL('src/index.html',base),'utf8')).replace('/* STYLES */',await readFile(new URL('src/styles.css',base),'utf8'))
  .replace('/* APPLICATION */',app.replaceAll('</script','<\\/script'));
const worker=await bundle('worker.js');
const notices=Buffer.concat([
  await readFile(new URL('THIRD_PARTY_NOTICES.md',base)),Buffer.from('\n\n'),
  await readFile(new URL('LICENSE',root)),Buffer.from('\n\n'),
  await readFile(new URL('licenses/pdf_manipulator-MIT.txt',base)),Buffer.from('\n\n'),
  await readFile(new URL('licenses/pdf_oxide-MIT.txt',base))
]);
const contents={'index.html':Buffer.from(html),'worker.js':Buffer.from(worker),'pdf_oxide_bg.wasm':await readFile(new URL('pdf_oxide_bg.wasm',vendor)),'LICENSES.txt':notices};
const version='1.1.0-offline-prototype.1';
const files=Object.entries(contents).map(([path,bytes])=>({path,bytes:bytes.length,sha256:digest(bytes),base64:bytes.toString('base64')}));
const raw=JSON.stringify({schema:1,version,files});
const pin={version,packageHash:digest(raw),members:files.map(({base64,...metadata})=>metadata)};
const host=await bundle('host.js','ConvertoHost');
const launcher=`// Variables used by Scriptable.\n// icon-color: yellow; icon-glyph: file-pdf;\n${host}\nawait ConvertoHost.run({FileManager,Data,DocumentPicker,Device,WebView,Alert,Script,config,URLScheme,module:typeof module==='object'?module:null},${JSON.stringify(pin)});\n`;
await mkdir(new URL('preview/',output),{recursive:true});
for(const [name,bytes]of Object.entries(contents))await writeFile(new URL(name,new URL('preview/',output)),bytes);
await writeFile(new URL('Converto.js',output),launcher);
await writeFile(new URL('Converto-offline.converto',output),raw);
await writeFile(new URL('package-manifest.json',output),JSON.stringify({...pin,packageBytes:Buffer.byteLength(raw),launcherSha256:digest(launcher),engineVersion:'pdf_manipulator 5.0.1',deviceValidation:'Pending actual Scriptable / iOS 27 testing'},null,2)+'\n');
console.log(`Built ${version}: ${(Buffer.byteLength(raw)/1024/1024).toFixed(2)} MiB package, ${files.length} verified local assets`);
console.log(fileURLToPath(output));
