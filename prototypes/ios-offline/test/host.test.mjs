import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { installPackage, loadInstalled } from '../src/package.js';
import { sha256, utf8, fromBase64 } from '../src/sha256.js';
import { safeFilename,localLauncher } from '../src/host.js';
import { mockNativeHost } from './support.mjs';
import { readFile } from 'node:fs/promises';

const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const Data = { fromBase64String: text => ({ toBase64String: () => text }) };
function filesystem() {
  const files = new Map(), dirs = new Set();
  return { files, dirs, failPromote:false,
    joinPath:(a,b)=>`${a}/${b}`, fileExists:p=>files.has(p)||dirs.has(p), isDirectory:p=>dirs.has(p),
    listContents:p=>[...new Set([...files.keys(),...dirs].filter(k=>k.startsWith(p+'/')).map(k=>k.slice(p.length+1).split('/')[0]))],
    createDirectory:p=>dirs.add(p), writeString:(p,s)=>files.set(p,s), readString:p=>files.get(p),
    write:(p,d)=>files.set(p,Buffer.from(d.toBase64String(),'base64')),
    read:p=>({toBase64String:()=>Buffer.from(files.get(p)).toString('base64')}),
    remove(p) { files.delete(p); dirs.delete(p); for(const k of [...files.keys()]) if(k.startsWith(p+'/')) files.delete(k); },
    move(a,b) {
      if(this.failPromote && a.includes('next-')) {this.failPromote=false;throw Error('Injected disk failure');}
      if(dirs.has(a)){dirs.delete(a);dirs.add(b);for(const [k,v]of [...files])if(k.startsWith(a+'/')){files.delete(k);files.set(b+k.slice(a.length),v);}}
      else {if(!files.has(a))throw Error('Missing file');files.set(b,files.get(a));files.delete(a);}
    }
  };
}
function fixture(text='local app') {
  const bytes=Buffer.from(text);const members=[{path:'index.html',bytes:bytes.length,sha256:digest(bytes)}];
  const raw=JSON.stringify({schema:1,version:'prototype',files:[{...members[0],base64:bytes.toString('base64')}]});
  return {raw,pin:{packageHash:digest(raw),members,version:'prototype'}};
}
test('portable SHA-256 matches standard vectors and Unicode; base64 decoding is strict',()=>{
  for(const value of ['', 'abc', 'Converto — فارسی', 'x'.repeat(1_000_003)]) assert.equal(sha256(utf8(value)),digest(value));
  assert.deepEqual([...fromBase64('AAECA/8=')],[0,1,2,3,255]);
  assert.throws(()=>fromBase64('../bad'),/base64/i);
  const large=Buffer.alloc(2*1024*1024,171);
  assert.equal(sha256(fromBase64(large.toString('base64'))),digest(large),'engine-sized payloads must not overflow the validation stack');
});
test('local install rejects tampering, traversal and missing members, then verifies installed bytes',()=>{
  const fm=filesystem();const f=fixture();
  assert.throws(()=>installPackage(fm,Data,'/local',f.raw+' ',f.pin),/integrity/i);
  const bad=JSON.parse(f.raw);bad.files[0].path='../escape';const raw=JSON.stringify(bad);
  assert.throws(()=>installPackage(fm,Data,'/local',raw,{...f.pin,packageHash:digest(raw)}),/path|member/i);
  const installed=installPackage(fm,Data,'/local',f.raw,f.pin);
  assert.equal(loadInstalled(fm,'/local',f.pin).folder,installed.folder);
  fm.files.set(`${installed.folder}/index.html`,Buffer.from('changed'));
  assert.throws(()=>loadInstalled(fm,'/local',f.pin),/integrity/i);
  assert.ok(![...fm.files.keys()].some(p=>p.includes('../')));
});
test('interrupted promotion preserves the earlier installation and results',()=>{
  const fm=filesystem(),old=fixture('old app'),next=fixture('new app');
  const installed=installPackage(fm,Data,'/local',old.raw,old.pin);
  fm.files.set('/local/Results/keep.pdf',Buffer.from('original result'));
  fm.failPromote=true;
  assert.throws(()=>installPackage(fm,Data,'/local',next.raw,next.pin),/disk failure/);
  assert.equal(loadInstalled(fm,'/local',old.pin).folder,installed.folder);
  assert.equal(fm.files.get('/local/Results/keep.pdf').toString(),'original result');
});
test('a fresh launch recovers verified metadata after process death between pointer moves',()=>{
  const fm=filesystem(),old=fixture('old app'),next=fixture('new app');
  const earlier=installPackage(fm,Data,'/local',old.raw,old.pin);
  const previous=fm.readString('/local/current.json');
  const installed=installPackage(fm,Data,'/local',next.raw,next.pin);
  // Reconstruct the on-disk state after current -> backup, before next -> current.
  // No installer catch/finally runs when the host process is killed.
  fm.move('/local/current.json','/local/next-20.json');
  fm.writeString('/local/old-10.json',previous);
  fm.writeString('/local/next-99.json',JSON.stringify({packageHash:next.pin.packageHash,directory:'../../escape'}));
  fm.files.set('/local/Results/keep.pdf',Buffer.from('original result'));
  assert.equal(loadInstalled(fm,'/local',next.pin).folder,installed.folder);
  assert.equal(JSON.parse(fm.readString('/local/current.json')).directory,installed.directory);
  assert.equal(fm.files.get('/local/Results/keep.pdf').toString(),'original result');
  // A prior pinned launcher may also recover its intact backup, never a new version.
  fm.remove('/local/current.json');
  assert.equal(loadInstalled(fm,'/local',old.pin).folder,earlier.folder);
  fm.remove('/local/current.json');
  fm.files.set(`${installed.folder}/index.html`,Buffer.from('changed'));
  assert.throws(()=>loadInstalled(fm,'/local',next.pin),/install|integrity/i);
});
test('native chunks, collision names, cancellation and saved-file recovery preserve local results',async()=>{
  const native=await mockNativeHost(),bytes=Buffer.from('%PDF-1.7\nfixture');
  const data=bytes.toString('base64');
  const save=async()=>{const {token}=await native.api('beginSave',{name:'فرم.pdf',length:data.length});
    await assert.rejects(()=>native.api('saveChunk',{token,index:1,base64:data}),/Invalid result chunk/);
    await native.api('saveChunk',{token,index:0,base64:data});return native.api('commitSave',{token});};
  const first=await save(),second=await save();assert.equal(first.name,'فرم.pdf');assert.equal(second.name,'فرم (2).pdf');assert.equal(second.bytes,bytes.length);
  native.cancelExport();assert.equal((await native.api('export',{id:first.id})).exported,false);
  native.cancelResolvedExport();assert.equal((await native.api('export',{id:first.id})).exported,false);
  await native.api('export',{id:first.id});assert.deepEqual(native.exports[0].bytes,bytes);
  await assert.rejects(()=>native.api('export',{id:'../../input.pdf'}),/Create a result/);
  native.restart();const recovered=await native.api('list');assert.equal(recovered.length,2);assert.equal(recovered[0].bytes,bytes.length);
  await native.api('export',{id:recovered[0].id});assert.deepEqual(native.exports[1].bytes,bytes);
  assert.ok(Buffer.byteLength(safeFilename('文'.repeat(120)))<255);
});
test('launcher location comes from the running module, not a same-named local copy',()=>{
  const fm={fileExists:()=>true,isFileStoredIniCloud:path=>path.startsWith('/cloud/')};
  assert.equal(localLauncher({module:{filename:'/cloud/Converto.js'}},fm),false);
  assert.equal(localLauncher({module:{filename:'/group/Converto.js'}},fm),true);
  assert.equal(localLauncher({},fm),false);
});
test('the actual 24 MB package installs and every written asset matches its pinned digest',async()=>{
  const root=new URL('../../../build/ios-offline/',import.meta.url);
  const pin=JSON.parse(await readFile(new URL('package-manifest.json',root),'utf8'));
  const raw=await readFile(new URL('Converto-offline.converto',root),'utf8');
  const fm=filesystem();installPackage(fm,Data,'/local',raw,pin);
  const installed=loadInstalled(fm,'/local',pin);
  for(const member of pin.members)assert.equal(digest(fm.files.get(`${installed.folder}/${member.path}`)),member.sha256);
});
