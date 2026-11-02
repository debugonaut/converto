import { sha256, utf8, fromBase64 } from './sha256.js';

function memberName(name) {
  if(typeof name!=='string'||!/^[a-zA-Z0-9][a-zA-Z0-9._-]*$/.test(name)||name.includes('..'))throw Error('Unsafe package member path');
  return name;
}
export function loadInstalled(fm, root, pin) {
  const current=JSON.parse(fm.readString(fm.joinPath(root,'current.json'))||'null');
  if(!current||current.packageHash!==pin.packageHash||!new RegExp(`^v-${pin.packageHash}-[0-9]+$`).test(current.directory))throw Error('Install this Converto package first');
  const folder=fm.joinPath(root,current.directory);
  for(const expected of pin.members){
    const file=fm.joinPath(folder,memberName(expected.path));
    if(!fm.fileExists(file)||fm.isDirectory(file))throw Error('Local package is incomplete. Reinstall the package.');
    const bytes=fromBase64(fm.read(file).toBase64String());
    if(bytes.length!==expected.bytes||sha256(bytes)!==expected.sha256)throw Error('Local package integrity check failed. Reinstall the package.');
  }
  return { ...current,folder };
}
export function installPackage(fm, Data, root, raw, pin) {
  if(typeof raw!=='string'||raw.length>40*1024*1024||sha256(utf8(raw))!==pin.packageHash)throw Error('Package integrity check failed. Choose the matching Converto package.');
  const pack=JSON.parse(raw);
  if(pack.schema!==1||pack.version!==pin.version||!Array.isArray(pack.files)||pack.files.length!==pin.members.length)throw Error('Invalid package members');
  const seen=new Set();
  for(const file of pack.files){
    memberName(file.path);
    const expected=pin.members.find(item=>item.path===file.path);
    if(!expected||seen.has(file.path))throw Error('Unexpected or duplicate package member');
    seen.add(file.path);
    const bytes=fromBase64(file.base64);
    if(bytes.length!==expected.bytes||sha256(bytes)!==expected.sha256)throw Error('Package member integrity check failed');
  }
  fm.createDirectory(root,true);
  const stamp=String(Date.now());const stage=fm.joinPath(root,`stage-${stamp}`);
  const directory=`v-${pin.packageHash}-${stamp}`;const folder=fm.joinPath(root,directory);
  const current=fm.joinPath(root,'current.json'),next=fm.joinPath(root,`next-${stamp}.json`),backup=fm.joinPath(root,`old-${stamp}.json`);
  let promoted=false;
  try {
    fm.createDirectory(stage,true);
    for(const file of pack.files)fm.write(fm.joinPath(stage,file.path),Data.fromBase64String(file.base64));
    for(const expected of pin.members){
      const bytes=fromBase64(fm.read(fm.joinPath(stage,expected.path)).toBase64String());
      if(bytes.length!==expected.bytes||sha256(bytes)!==expected.sha256)throw Error('Written package failed its integrity check');
    }
    fm.move(stage,folder);
    const metadata={schema:1,version:pin.version,packageHash:pin.packageHash,directory};
    fm.writeString(next,JSON.stringify(metadata));
    if(fm.fileExists(current))fm.move(current,backup);
    try {fm.move(next,current);promoted=true;}
    catch(error){if(fm.fileExists(backup))fm.move(backup,current);throw error;}
    if(fm.fileExists(backup))fm.remove(backup);
    return {...metadata,folder};
  } finally {
    if(fm.fileExists(stage))fm.remove(stage);
    if(fm.fileExists(next))fm.remove(next);
    if(!promoted&&fm.fileExists(folder))fm.remove(folder);
  }
}
