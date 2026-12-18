/* Local figure downloads. Keep labels and data in the current browser. */
(function (root) {
  'use strict';

  const dpi = 600;
  const pixels = (mm, density = dpi) => Math.round(mm * density / 25.4);

  function densityChunk(resolution) {
    const bytes = new Uint8Array(21);
    const view = new DataView(bytes.buffer);
    view.setUint32(0, 9);
    bytes.set([112, 72, 89, 115], 4); // pHYs
    view.setUint32(8, resolution);
    view.setUint32(12, resolution);
    bytes[16] = 1; // pixels per metre
    let crc = 0xffffffff;
    for (const byte of bytes.subarray(4, 17)) {
      crc ^= byte;
      for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0);
    }
    view.setUint32(17, ~crc);
    return bytes;
  }

  // Canvas encoders may set screen density or omit it. Only replace pHYs, never the pixels.
  function withDensity(bytes, perMetre) {
    const resolution = Math.round(perMetre);
    const source = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
    if (!Number.isFinite(resolution) || resolution < 1 || resolution > 0xffffffff
        || bytes.length < 45 || source.getUint32(0) !== 0x89504e47
        || source.getUint32(8) !== 13 || source.getUint32(12) !== 0x49484452) {
      throw new Error('Invalid PNG dimensions.');
    }
    const result = new Uint8Array(bytes.length + 21);
    result.set(bytes.subarray(0, 33));
    result.set(densityChunk(resolution), 33);
    let offset = 54;
    for (let pos = 33; pos + 12 <= bytes.length;) {
      const end = pos + source.getUint32(pos) + 12;
      if (end > bytes.length) break;
      const type = source.getUint32(pos + 4);
      if (type !== 0x70485973) {
        result.set(bytes.subarray(pos, end), offset);
        offset += end - pos;
      }
      if (type === 0x49454e44) return result.subarray(0, offset);
      pos = end;
    }
    throw new Error('Incomplete PNG.');
  }

  function curvePng(canvas, width) {
    // Keep this small, fixed size export inside the download button's activation.
    const url = canvas.toDataURL('image/png');
    const bytes = Uint8Array.from(atob(url.slice(url.indexOf(',') + 1)), char => char.charCodeAt(0));
    return new Blob([withDensity(bytes, canvas.width * 1000 / width)], {type: 'image/png'});
  }

  async function png(canvas, perMetre = dpi / .0254) {
    const image = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
    if (!image) throw new Error('The browser could not encode the image.');
    const bytes = new Uint8Array(await image.arrayBuffer());
    return new Blob([withDensity(bytes, perMetre)], {type: 'image/png'});
  }

  function download(blob, filename) {
    const link = document.createElement('a');
    const url = URL.createObjectURL(blob);
    link.href = url;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }

  function csv(rows) {
    function cell(value) {
      let text = String(value ?? '');
      if (/^[\s\u0000-\u001f]*[=+@\-＝＋＠－]|^[\t\r\n]/u.test(text)
          && !/^-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(text)) text = "'" + text;
      return '"' + text.replaceAll('"', '""') + '"';
    }
    return rows.map(row => row.map(cell).join(',') + '\r\n').join('');
  }

  const api = {dpi, pixels, withDensity, png, curvePng, download, csv};
  if (typeof module !== 'undefined') module.exports = api;
  else root.FigureFiles = api;
})(globalThis);
