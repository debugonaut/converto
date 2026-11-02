import { concatenate } from './codec.js';
const crcTable=Uint32Array.from({length:256},(_,index)=>{let value=index;for(let i=0;i<8;i++)value=value&1?0xedb88320^(value>>>1):value>>>1;return value>>>0;});
function chunk(type,data){
  const bytes=new Uint8Array(data.length+12),view=new DataView(bytes.buffer);view.setUint32(0,data.length);
  for(let i=0;i<4;i++)bytes[4+i]=type.charCodeAt(i);bytes.set(data,8);
  let crc=0xffffffff;for(let i=4;i<bytes.length-4;i++)crc=crcTable[(crc^bytes[i])&255]^(crc>>>8);
  view.setUint32(bytes.length-4,(crc^0xffffffff)>>>0);return bytes;
}
// Avoid Blob.arrayBuffer() in opaque-origin WebKit workers. No URL, fetch or
// browser storage is needed: compress the RGBA scanlines as an in-memory stream.
export async function encodePng(width,height,rgba){
  if(!Number.isInteger(width)||!Number.isInteger(height)||width<=0||height<=0||rgba.length!==width*height*4)throw Error('Invalid PNG dimensions');
  const rows=new Uint8Array(height*(width*4+1));
  for(let y=0;y<height;y++)rows.set(rgba.subarray(y*width*4,(y+1)*width*4),y*(width*4+1)+1);
  const stream=new CompressionStream('deflate'),reader=stream.readable.getReader(),writer=stream.writable.getWriter(),parts=[];
  const reading=(async()=>{while(true){const {done,value}=await reader.read();if(done)break;parts.push(value);}})();
  await writer.write(rows);await writer.close();await reading;
  const header=new Uint8Array(13),view=new DataView(header.buffer);view.setUint32(0,width);view.setUint32(4,height);header[8]=8;header[9]=6;
  return concatenate([Uint8Array.of(137,80,78,71,13,10,26,10),chunk('IHDR',header),chunk('IDAT',concatenate(parts)),chunk('IEND',new Uint8Array())]);
}
