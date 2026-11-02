// Adapter for pdf_manipulator 5.0.1's documented-in-source binary lane protocol.
// See THIRD_PARTY_NOTICES.md. Numeric tags are pinned to that engine version.
const encoder = new TextEncoder();
const decoder = new TextDecoder();
export const f64 = value => ({ float64: value });

export function encodeRequest(operation, fields = {}) {
  const chunks = [];
  const raw = bytes => chunks.push(bytes);
  const scalar = (size, method, value) => {
    const bytes = new Uint8Array(size);
    new DataView(bytes.buffer)[method](0, value, true);
    raw(bytes);
  };
  const byte = value => raw(Uint8Array.of(value));
  const sized = bytes => { scalar(4, 'setUint32', bytes.length); raw(bytes); };
  const name = value => { const bytes = encoder.encode(value); if (bytes.length > 255) throw Error('Protocol name too long'); byte(bytes.length); raw(bytes); };
  name(operation);
  const entries = Object.entries(fields).filter(([, value]) => value != null);
  scalar(2, 'setUint16', entries.length);
  for (const [key, value] of entries) {
    name(key);
    if (typeof value === 'boolean') { byte(4); byte(value ? 1 : 0); }
    else if (typeof value === 'number') { byte(1); scalar(4, 'setInt32', value); }
    else if (typeof value === 'string') { byte(5); sized(encoder.encode(value)); }
    else if (value instanceof Uint8Array) { byte(6); sized(value); }
    else if (Array.isArray(value) && value.every(Number.isInteger)) {
      byte(7); scalar(4, 'setUint32', value.length);
      for (const number of value) scalar(4, 'setInt32', number);
    } else if (typeof value?.float64 === 'number' && Number.isFinite(value.float64)) {
      byte(3); scalar(8, 'setFloat64', value.float64);
    } else throw Error(`Unsupported wire field: ${key}`);
  }
  return concatenate(chunks);
}

export function concatenate(chunks) {
  const result = new Uint8Array(chunks.reduce((sum, item) => sum + item.length, 0));
  let offset = 0;
  for (const item of chunks) { result.set(item, offset); offset += item.length; }
  return result;
}

export function decodeResponse(bytes, nested = false) {
  let offset = 0;
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const take = size => {
    if (!Number.isSafeInteger(size) || size < 0 || offset + size > bytes.length) throw Error('Truncated engine response');
    const result = bytes.subarray(offset, offset + size); offset += size; return result;
  };
  const number = (size, method) => { take(size); return view[method](offset - size, true); };
  const u8 = () => number(1, 'getUint8');
  const u32 = () => number(4, 'getUint32');
  const string = () => decoder.decode(take(u32()));
  const list = read => {
    const count = u32();
    if (count > bytes.length) throw Error('Invalid engine list length');
    return Array.from({ length: count }, read);
  };
  const value = () => {
    switch (u8()) {
      case 0: return null;
      case 1: return number(4, 'getInt32');
      case 2: return Number(number(8, 'getBigInt64'));
      case 3: return number(8, 'getFloat64');
      case 4: return u8() !== 0;
      case 5: return string();
      case 6: return take(u32()).slice();
      case 7: return list(() => number(4, 'getInt32'));
      case 8: return list(() => number(8, 'getFloat64'));
      case 9: return list(string);
      case 10: return list(() => decodeResponse(take(u32()), true));
      default: throw Error('Unsupported engine response field');
    }
  };
  if (!nested) {
    const status = u8();
    if (status === 0) throw Error(string());
    if (status === 2) throw Error('Conversion cancelled');
    if (status !== 1) throw Error('Invalid engine response status');
  }
  const count = number(2, 'getUint16');
  const result = Object.create(null);
  for (let i = 0; i < count; i++) { const key = decoder.decode(take(u8())); result[key] = value(); }
  if (offset !== bytes.length) throw Error('Unexpected trailing engine response');
  return result;
}
