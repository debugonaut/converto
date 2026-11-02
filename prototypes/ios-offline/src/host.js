import { installPackage, loadInstalled } from './package.js';
import { fromBase64 } from './sha256.js';
const cancelled=error=>/cancel|dismiss|abort/i.test(String(error?.message||error));
const didExport=value=>typeof value==='string'?value.length>0:Array.isArray(value)&&value.length>0;
// Scriptable documents fileSize() in kilobytes, unlike native Dart File.stat.
function fileBytes(fm,path){const size=fm.fileSize(path);if(typeof size!=='number'||!Number.isFinite(size)||size<0)throw Error('Cannot read the local file size.');return Math.ceil(size*1024);}
export function localLauncher(env,fm){
  const path=env.module?.filename;
  return typeof path==='string'&&fm.fileExists(path)&&typeof fm.isFileStoredIniCloud==='function'&&!fm.isFileStoredIniCloud(path);
}

export function safeFilename(value,extension='pdf') {
  const clean=String(value||'Converto').replace(/[\x00-\x1f\x7f/\\]/g,'_').replace(/^\.+|[. ]+$/g,'').trim();
  let stem='',length=0;
  for(const point of clean.replace(/\.(pdf|json)$/i,'')){
    const code=point.codePointAt(0),size=code<128?1:code<2048?2:code<65536?3:4;
    if(length+size>200)break;stem+=point;length+=size;
  }
  stem=stem||'Converto';
  return `${stem}.${extension}`;
}
export function createNativeApi(env,root,installed,pin,launcherLocal) {
  const fm=env.FileManager.local(),results=fm.joinPath(root,'Results');fm.createDirectory(results,true);
  const exports=new Map(),saves=new Map();let nextId=0,engineBase64=null;
  return async function handle(action,payload={}) {
    switch(action){
      case 'status':return {version:pin.version,launcherLocal,host:'Scriptable',ios:env.Device.systemVersion(),localAssetsVerified:true,
        runUrl:env.URLScheme?.forRunningScript?.()||null,deviceValidation:'pending'};
      case 'list':return fm.listContents(results).filter(name=>/^[^.][^/\\\x00-\x1f\x7f]*\.pdf$/i.test(name)&&!fm.isDirectory(fm.joinPath(results,name)))
        .map(name=>({name,time:fm.modificationDate?.(fm.joinPath(results,name))?.getTime()||0}))
        .sort((a,b)=>b.time-a.time||a.name.localeCompare(b.name)).slice(0,20).map(({name})=>{
          const path=fm.joinPath(results,name),id=String(++nextId);exports.set(id,path);return {id,name,bytes:fileBytes(fm,path)};
        });
      case 'pick':{
        let paths;try{paths=await env.DocumentPicker.open(['public.data']);}catch(error){if(cancelled(error))return {cancelled:true,files:[]};throw error;}
        if(!paths?.length)return {cancelled:true,files:[]};
        const files=[];let total=0,actualTotal=0;
        for(const path of paths){
          if(fm.isDirectory(path))throw Error('Choose regular JPG, PNG or PDF files.');
          const name=path.split('/').pop();if(!/\.(jpe?g|png|pdf)$/i.test(name))throw Error('This prototype supports JPG, PNG and PDF files.');
          const size=fileBytes(fm,path);total+=size;
          if(total>96*1024*1024)throw Error('Choose fewer or smaller files: selected input exceeds the 96 MB limit.');
          const data=fm.read(path);if(!data)throw Error('Download this file to On My iPhone before using it offline.');
          const base64=data.toBase64String();actualTotal+=base64.length/4*3-(base64.endsWith('==')?2:base64.endsWith('=')?1:0);
          if(actualTotal>96*1024*1024)throw Error('Choose fewer or smaller files: selected input exceeds the 96 MB limit.');
          files.push({name,base64});
        }
        return {files};
      }
      case 'engine':{
        engineBase64=fm.read(fm.joinPath(installed.folder,'pdf_oxide_bg.wasm')).toBase64String();
        return {worker:fm.readString(fm.joinPath(installed.folder,'worker.js')),chunks:Math.ceil(engineBase64.length/524288),
          bytes:pin.members.find(item=>item.path==='pdf_oxide_bg.wasm').bytes};
      }
      case 'engineChunk':{
        if(!engineBase64||!Number.isInteger(payload.index)||payload.index<0||payload.index>=Math.ceil(engineBase64.length/524288))throw Error('Invalid engine chunk');
        return {base64:engineBase64.slice(payload.index*524288,(payload.index+1)*524288)};
      }
      case 'releaseEngine':engineBase64=null;return {};
      case 'beginSave':{
        if(!Number.isInteger(payload.length)||payload.length<=0||payload.length>180*1024*1024)throw Error('Invalid output length');
        const token=String(++nextId);saves.set(token,{name:payload.name,length:payload.length,parts:[],received:0});return {token};
      }
      case 'saveChunk':{
        const pending=saves.get(payload.token);
        if(!pending||payload.index!==pending.parts.length||typeof payload.base64!=='string'||payload.base64.length>524288||pending.received+payload.base64.length>pending.length)throw Error('Invalid result chunk');
        pending.parts.push(payload.base64);pending.received+=payload.base64.length;return {};
      }
      case 'abortSave':saves.delete(payload.token);return {};
      case 'commitSave':{
        const pending=saves.get(payload.token);saves.delete(payload.token);
        if(!pending||pending.received!==pending.length)throw Error('Result transfer is incomplete');
        return handle('save',{name:pending.name,base64:pending.parts.join('')});
      }
      case 'save':{
        if(typeof payload.base64!=='string'||payload.base64.length>180*1024*1024)throw Error('Output exceeds the prototype memory budget.');
        const header=fromBase64(payload.base64.slice(0,8));
        const data=env.Data.fromBase64String(payload.base64);
        if(!data||String.fromCharCode(...header.subarray(0,5))!=='%PDF-')throw Error('The engine did not produce a valid PDF header.');
        const length=payload.base64.length/4*3-(payload.base64.endsWith('==')?2:payload.base64.endsWith('=')?1:0);
        const name=safeFilename(payload.name);const stem=name.slice(0,-4);let candidate=name,index=1;
        while(fm.fileExists(fm.joinPath(results,candidate))){candidate=`${stem} (${++index}).pdf`;if(index>9999)throw Error('Choose a different result name.');}
        const path=fm.joinPath(results,candidate),staging=fm.joinPath(results,`.writing-${Date.now()}-${++nextId}`);
        try{fm.write(staging,data);fm.move(staging,path);}
        finally{if(fm.fileExists(staging))fm.remove(staging);}
        const id=String(++nextId);exports.set(id,path);return {id,name:candidate,bytes:length};
      }
      case 'export':{
        const path=exports.get(String(payload.id));if(!path||!fm.fileExists(path))throw Error('Create a result before exporting.');
        try{return {exported:didExport(await env.DocumentPicker.export(path))};}catch(error){if(cancelled(error))return {exported:false};throw error;}
      }
      case 'diagnostics':{
        const details={version:pin.version,host:'Scriptable',ios:env.Device.systemVersion(),launcherLocal,localAssetsVerified:true,
          engineReady:payload.engineReady===true,offscreenCanvas:payload.offscreenCanvas===true,webAssembly:payload.webAssembly===true,
          worker:payload.worker===true,localSelfTest:payload.localSelfTest===true,deviceValidation:'User must test airplane-mode cold launch, file import/export and reboot.'};
        try{return {exported:didExport(await env.DocumentPicker.exportString(JSON.stringify(details,null,2),'Converto-diagnostics.json'))};}
        catch(error){if(cancelled(error))return {exported:false};throw error;}
      }
      default:throw Error('Unknown local app request');
    }
  };
}

export async function run(env,pin) {
  try {
    if(env.config?.runsInApp===false)throw Error('Open Converto in the Scriptable app. Use a shortcut that opens its run URL, rather than running it inside a widget or extension.');
    const fm=env.FileManager.local(),root=fm.joinPath(fm.libraryDirectory(),'ConvertoOffline');
    fm.createDirectory(root,true);let installed;
    try{installed=loadInstalled(fm,root,pin);}catch{
      const alert=new env.Alert();alert.title='Install offline Converto';
      alert.message='Select the matching .converto package in Files. All app files will be kept locally in Scriptable. No conversion uses the internet.';
      alert.addAction('Choose local package');alert.addCancelAction('Cancel');
      if(await alert.presentAlert()<0)return;
      let selected;try{selected=await env.DocumentPicker.openFile();}catch{return;}
      const path=Array.isArray(selected)?selected[0]:selected;if(!path)return;
      if(fileBytes(fm,path)>40*1024*1024)throw Error('This is not the expected Converto package.');
      installed=installPackage(fm,env.Data,root,fm.readString(path),pin);
    }
    const launcherIsLocal=localLauncher(env,fm);
    const handle=createNativeApi(env,root,installed,pin,launcherIsLocal);
    const view=new env.WebView();
    view.shouldAllowRequest=request=>/^(file:|blob:|data:|about:)/i.test(request.url||'');
    await view.loadHTML(fm.readString(fm.joinPath(installed.folder,'index.html')),`file://${installed.folder}/`);
    let closed=false;const presentation=view.present(true).then(()=>{closed=true;return null;});
    while(!closed){
      const request=await Promise.race([view.evaluateJavaScript('window.convertoBridgeNext(completion)',true).catch(()=>null),presentation]);
      if(!request||closed)break;let response;
      try{response={id:request.id,result:await handle(request.action,request.payload)};}
      catch(error){response={id:request.id,error:String(error?.message||error)};}
      if(!closed)await view.evaluateJavaScript(`window.convertoBridgeResolve(${JSON.stringify(response)})`);
    }
    await presentation;
  } catch(error){
    const alert=new env.Alert();alert.title='Converto needs attention';alert.message=String(error?.message||error);alert.addAction('OK');await alert.presentAlert();
  } finally {env.Script.complete();}
}
