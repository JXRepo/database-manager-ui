const {test} = require('node:test');
const assert = require('node:assert/strict');
const {crc32} = require('node:zlib');
const files = require('../../static/assets/js/figure-files.js');

const image = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64');

test('Print dimensions use the actual raster and do not resample or duplicate density chunks', () => {
  assert.equal(files.pixels(85), 2008);
  assert.equal(files.pixels(180), 4252);
  const once = files.withDensity(image, 600 / .0254);
  const png = Buffer.from(files.withDensity(once, 2304 / .085));
  assert.equal(png.length, image.length + 21);
  assert.equal(png.subarray(37, 41).toString(), 'pHYs');
  assert.equal(png.readUInt32BE(41), 27106);
  assert.equal(png.readUInt32BE(45), 27106);
  assert.equal(png[49], 1);
  assert.equal(png.readUInt32BE(50), crc32(png.subarray(37, 50)));
  assert.deepEqual(Buffer.concat([png.subarray(0, 33), png.subarray(54)]), image);
  assert.throws(() => files.withDensity(image, NaN));
  assert.throws(() => files.withDensity(image.subarray(0, 46), 200));
});

test('Figure tables quote text, handle formulas safely and preserve numeric precision', () => {
  const csv = files.csv([['A "name", B', '  =SUM(2)', '@link', '\t+12', '-4*5'], ['β\nδ', '-1.00000000000000003', '1e-150', 0, '']]);
  assert.equal(csv, '"A ""name"", B","\'  =SUM(2)","\'@link","\'\t+12","\'-4*5"\r\n"β\nδ","-1.00000000000000003","1e-150","0",""\r\n');
});
