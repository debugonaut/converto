import { fromBase64 } from './sha256.js';
const $=id=>document.getElementById(id);
const pendingHost=new Map(),hostQueue=[];let hostCounter=0,nativeTake;
window.convertoBridgeNext=callback=>{if(hostQueue.length)callback(hostQueue.shift());else nativeTake=callback;};
window.convertoBridgeResolve=message=>{const pending=pendingHost.get(message.id);if(!pending)return;pendingHost.delete(message.id);message.error?pending.reject(Error(message.error)):pending.resolve(message.result);};
function host(action,payload={}) {
  if(window.__convertoTestHost)return window.__convertoTestHost(action,payload);
  return new Promise((resolve,reject)=>{
    const request={id:++hostCounter,action,payload};pendingHost.set(request.id,{resolve,reject});
    if(nativeTake){const callback=nativeTake;nativeTake=null;callback(request);}else hostQueue.push(request);
  });
}
function encoded(bytes){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(Error('Could not prepare the local result.'));reader.readAsDataURL(new Blob([bytes]));});}
const tools={images:{title:'Images to PDF',description:'Combine JPG and PNG images into one PDF, in the order below.',action:'Create PDF',name:'Converto-images.pdf'},
  merge:{title:'Merge PDFs',description:'Combine every page of your selected PDFs, in the order below.',action:'Merge PDFs',name:'Converto-merged.pdf'},
  scan:{title:'Create scanned PDF',description:'Adjust the appearance of images or every page of a PDF. Originals stay unchanged.',action:'Create scanned PDF',name:'Converto-scanned.pdf'}};
let tool='images',files=[],busy=false,picking=false,committing=false,engineReady=false,result,worker,workerUrl,previewUrl,jobCounter=0,generation=0,previewTimer;
const jobs=new Map();const diagnostics={engineReady:false,worker:typeof Worker==='function',webAssembly:typeof WebAssembly==='object',offscreenCanvas:typeof OffscreenCanvas==='function',localSelfTest:false};
const formatBytes=bytes=>bytes<1024?`${bytes} B`:bytes<1024*1024?`${Math.round(bytes/1024)} KB`:`${(bytes/1024/1024).toFixed(1)} MB`;
function error(message){$('error').textContent=message;$('error').hidden=!message;}
function settings(){return {contrast:Number($('contrast').value)/100,brightness:Number($('brightness').value)/100,
  threshold:Number($('threshold').value)/100,mode:$('mode').value,dpi:Number($('dpi').value),original:$('original').checked};}
function compatible(){return files.length>0&&(tool==='images'?files.every(f=>/\.(jpe?g|png)$/i.test(f.name)):tool==='merge'?files.every(f=>/\.pdf$/i.test(f.name)):true);}
function controls(){
  $('run').disabled=busy||!engineReady||!compatible();$('add').disabled=busy||picking;$('cancel').hidden=!busy;$('cancel').disabled=committing;
  document.querySelectorAll('nav button,fieldset input,fieldset select,.output-settings input,.output-settings select,.file-actions button,.saved-file,#clear,#original').forEach(el=>el.disabled=busy);
  $('export').disabled=busy||!result;
}
function icon(path,label,click,disabled=false){const button=document.createElement('button');button.className='icon';button.title=label;button.setAttribute('aria-label',label);button.disabled=disabled||busy;
  button.innerHTML=`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`;button.onclick=click;return button;}
function renderFiles(){
  $('files').replaceChildren();$('empty').hidden=files.length>0;$('clear').hidden=!files.length;$('file-count').textContent=String(files.length);
  $('total-size').textContent=files.length?`${files.length} ${files.length===1?'file':'files'} · ${formatBytes(files.reduce((s,f)=>s+f.bytes.length,0))}`:tool==='images'?'JPG · PNG':tool==='merge'?'PDF':'JPG · PNG · PDF';
  files.forEach((file,index)=>{
    const row=document.createElement('li');row.className='file';const number=document.createElement('span');number.className='file-index';number.textContent=String(index+1);
    const name=document.createElement('span');name.className='file-name';name.textContent=file.name;
    const actions=document.createElement('div');actions.className='file-actions';
    const move=delta=>{[files[index],files[index+delta]]=[files[index+delta],files[index]];renderFiles();schedulePreview();};
    actions.append(icon('m6 14 6-6 6 6',`Move ${file.name} up`,()=>move(-1),index===0),icon('m6 10 6 6 6-6',`Move ${file.name} down`,()=>move(1),index===files.length-1),
      icon('m7 7 10 10M17 7 7 17',`Remove ${file.name}`,()=>{files.splice(index,1);renderFiles();schedulePreview();}));
    row.append(number,name,actions);$('files').append(row);
  });controls();
}
function rpc(operation,payload={},transfer=[]) {
  if(!worker)return Promise.reject(Error('Local engine is not ready.'));
  const id=++jobCounter;return new Promise((resolve,reject)=>{jobs.set(id,{resolve,reject,generation});worker.postMessage({id,operation,...payload},transfer);});
}
function stopWorker(){generation++;if(worker)worker.terminate();worker=null;if(workerUrl)URL.revokeObjectURL(workerUrl);workerUrl=null;engineReady=false;document.body.classList.remove('ready');diagnostics.engineReady=false;diagnostics.localSelfTest=false;
  for(const job of jobs.values())job.reject(Error('Conversion cancelled'));jobs.clear();}
async function startWorker(){
  $('status').textContent='Loading local PDF engine…';const myGeneration=generation;
  const assets=await host('engine');if(myGeneration!==generation)return;
  workerUrl=URL.createObjectURL(new Blob([assets.worker],{type:'text/javascript'}));worker=new Worker(workerUrl);
  worker.onmessage=event=>{
    const message=event.data;
    if(message.type==='decodeImage'){
      const target=worker,epoch=generation;
      createImageBitmap(new Blob([message.bytes],{type:message.bytes[0]===137?'image/png':'image/jpeg'})).then(bitmap=>{
        if(target!==worker||epoch!==generation){bitmap.close();return;}
        target.postMessage({type:'decodedImage',decodeId:message.decodeId,bitmap},[bitmap]);
      }).catch(e=>{if(target===worker&&epoch===generation)target.postMessage({type:'decodedImage',decodeId:message.decodeId,error:e.message});});return;
    }
    const job=jobs.get(message.id);if(!job||job.generation!==generation)return;
    if(message.type==='progress'){if(busy){$('progress').value=message.done/message.total;$('progress-text').textContent=`${message.done} of ${message.total} pages`;}return;}
    jobs.delete(message.id);message.type==='error'?job.reject(Error(message.error)):job.resolve(message.result);
  };
  worker.onerror=event=>{const message=event.message||'The host could not start the local PDF worker.';stopWorker();busy=false;committing=false;$('progress').hidden=true;error(message);$('status').textContent='Engine unavailable in this host';controls();};
  const bytes=new Uint8Array(assets.bytes);let offset=0;
  try {
    for(let index=0;index<assets.chunks;index++){
      if(myGeneration!==generation)return;
      const chunk=fromBase64((await host('engineChunk',{index})).base64);bytes.set(chunk,offset);offset+=chunk.length;
      $('status').textContent=`Loading local engine · ${Math.round((index+1)/assets.chunks*100)}%`;
    }
  } finally {await host('releaseEngine');}
  if(myGeneration!==generation)return;
  if(offset!==bytes.length)throw Error('The local engine transfer is incomplete.');
  const capabilities=await rpc('init',{bytes},[bytes.buffer]);
  if(myGeneration!==generation)return;engineReady=true;diagnostics.engineReady=true;diagnostics.localSelfTest=true;
  diagnostics.localSelfTest=capabilities.selfTest===true;diagnostics.offscreenCanvas=capabilities.offscreenCanvas;
  document.body.classList.add('ready');$('status').textContent='Local PDF engine ready';controls();
}
function schedulePreview(){clearTimeout(previewTimer);previewTimer=setTimeout(()=>preview(),350);}
async function preview(){
  if(busy||!engineReady)return;
  if(!files.length||tool==='merge'){$('preview').hidden=true;$('preview-empty').hidden=false;$('preview-empty').textContent=tool==='merge'?'Your PDFs will be merged without changing their pages.':'Add a file to preview its first page.';return;}
  const first=files[0],key=JSON.stringify([tool,first.name,first.bytes.length,settings()]),myGeneration=generation;
  $('preview-caption').textContent='Rendering first-page preview…';
  try {
    const image=await rpc('preview',{files:[first],settings:tool==='scan'?settings():{original:true}});
    if(myGeneration!==generation||first!==files[0]||key!==JSON.stringify([tool,files[0]?.name,files[0]?.bytes.length,settings()]))return;
    if(previewUrl)URL.revokeObjectURL(previewUrl);previewUrl=URL.createObjectURL(new Blob([image.bytes],{type:'image/png'}));
    $('preview').src=previewUrl;$('preview').hidden=false;$('preview-empty').hidden=true;
    $('preview-caption').textContent='First-page preview. Every page is processed when you create the PDF.';
  }catch(e){if(myGeneration===generation)$('preview-caption').textContent=`Preview unavailable: ${e.message}`;}
}
document.querySelectorAll('[data-tool]').forEach(button=>button.onclick=()=>{
  tool=button.dataset.tool;document.querySelectorAll('[data-tool]').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));
  const info=tools[tool];$('title').textContent=info.title;$('description').textContent=info.description;$('run').textContent=info.action;$('filename').value=info.name;
  $('scan-settings').hidden=tool!=='scan';$('original-label').hidden=tool!=='scan';$('resolution-label').hidden=tool==='merge';
  $('empty').innerHTML=tool==='images'?'Choose files stored on your iPhone.<br>Each image becomes one A4 page.':tool==='merge'?'Choose two or more PDFs stored on your iPhone.':'Choose JPG, PNG or PDF files stored on your iPhone.';
  error('');renderFiles();schedulePreview();
});
$('add').onclick=async()=>{
  if(picking||busy)return;picking=true;controls();error('');try{
    const picked=await host('pick');if(picked.cancelled)return;
    const added=picked.files.map(file=>({name:file.name,bytes:fromBase64(file.base64)}));
    if(files.concat(added).reduce((sum,file)=>sum+file.bytes.length,0)>96*1024*1024)throw Error('Choose fewer or smaller files: selected input exceeds the 96 MB limit.');
    files.push(...added);renderFiles();schedulePreview();
  }catch(e){error(e.message);}finally{picking=false;controls();}
};
$('clear').onclick=()=>{files=[];renderFiles();schedulePreview();};
for(const id of ['contrast','brightness','threshold','mode','dpi','original'])$(id).oninput=()=>{
  for(const name of ['contrast','brightness','threshold'])$(name+'-value').textContent=$ (name).value+'%';
  $('threshold-label').hidden=$('mode').value!=='bw';schedulePreview();
};
$('run').onclick=async()=>{
  if(busy||!compatible()||!engineReady)return;error('');clearTimeout(previewTimer);busy=true;controls();$('progress').hidden=false;$('progress').value=0;$('progress-text').textContent='Processing locally…';
  const myGeneration=generation;
  try {
    const output=await rpc(tool,{files,settings:settings()});if(myGeneration!==generation)return;
    const base64=await encoded(output.bytes);const {token}=await host('beginSave',{name:$('filename').value,length:base64.length});let saved;
    try {
      for(let index=0,offset=0;offset<base64.length;index++,offset+=524288){
        if(myGeneration!==generation)return;
        await host('saveChunk',{token,index,base64:base64.slice(offset,offset+524288)});
      }
      if(myGeneration!==generation)return;committing=true;controls();$('progress-text').textContent='Finishing local save…';saved=await host('commitSave',{token});
    } finally {await host('abortSave',{token});}
    if(myGeneration!==generation)return;
    showResult(saved,output.pageCount);await refreshSaved();$('progress-text').textContent='Saved on this device.';
  }catch(e){if(myGeneration===generation)error(e.message);}
  finally{if(myGeneration===generation){busy=false;committing=false;$('progress').hidden=true;controls();schedulePreview();}}
};
$('cancel').onclick=async()=>{if(committing)return;stopWorker();busy=false;$('progress').hidden=true;$('progress-text').textContent='Cancelled. Previous results are kept.';controls();try{await startWorker();}catch(e){error(e.message);}};
$('export').onclick=async()=>{if(!result)return;try{const outcome=await host('export',{id:result.id});$('export-status').textContent=outcome.exported?'Exported to your selected location.':'Export cancelled. The local PDF is kept.';}catch(e){error(e.message);}};
$('diagnostics').onclick=async()=>{try{await host('diagnostics',diagnostics);}catch(e){error(e.message);}};
window.__convertoState=()=>({tool,busy,engineReady,fileCount:files.length,result:result?{name:result.name,bytes:result.bytes}:null,diagnostics:{...diagnostics}});
function showResult(saved,pages){result=saved;$('result-section').hidden=false;$('result-name').textContent=saved.name;$('result-info').textContent=`${pages?`${pages} ${pages===1?'page':'pages'} · `:''}${formatBytes(saved.bytes)}`;$('export-status').textContent='';controls();}
async function refreshSaved(){
  const saved=await host('list');$('saved').replaceChildren();$('saved-section').hidden=!saved.length;
  for(const file of saved){const item=document.createElement('li'),button=document.createElement('button');button.className='saved-file';button.textContent=file.name;button.onclick=()=>showResult(file);item.append(button);$('saved').append(item);}
  controls();
}
async function main(){
  const status=await host('status');$('launcher-warning').hidden=status.launcherLocal!==false;
  if(status.runUrl){$('shortcut').hidden=false;$('run-url').value=status.runUrl;$('run-url').onclick=()=>$('run-url').select();}
  await refreshSaved();
  await startWorker();if(!diagnostics.offscreenCanvas)throw Error('This host lacks the canvas support required by the prototype.');
  renderFiles();
}
main().catch(e=>{error(e.message);$('status').textContent='Local setup needs attention';controls();});
