import assert from 'node:assert/strict';
import { readFileSync, statSync } from 'node:fs';
import test from 'node:test';
import { cellAt, columns, rows, readYard, westPile } from '../src/measure_model.ts';

const bytes = readFileSync(new URL('../public/yard-surfaces.bin',import.meta.url));
const yard = readYard(Uint8Array.from(bytes).buffer);
const nw = {x:0,y:0}, se = {x:383,y:255};

test('synthetic assets fit the budget and preserve the grid extent', () => {
  assert.ok(bytes.length + statSync(new URL('../public/synthetic-march.jpg',import.meta.url)).size < 1500000);
  assert.equal(bytes.length,4 + 384*256*4);
  assert.deepEqual(cellAt(0,0),nw);
  assert.deepEqual(cellAt(1,1),se);
  assert.deepEqual(cellAt(1/384,1/256),{x:1,y:1});
  assert.deepEqual(cellAt(.5,.5),{x:192,y:128});
  for (const x of [-.1, 1.1, NaN, Infinity]) assert.throws(()=>cellAt(x,0), RangeError);
  for (const x of [-1, .1, NaN, columns]) assert.throws(()=>yard.point({x,y:0}), RangeError);
  assert.throws(()=>yard.rectangle(nw,{x:0,y:rows}),RangeError);
});

test('YRD1 rejects truncated, extended, wrong version or invalid height data', () => {
  for (const size of [0,bytes.length-1,bytes.length+1]) {
    const data = new Uint8Array(size);
    data.set(bytes.subarray(0,size));
    assert.throws(()=>readYard(data.buffer),/Unrecognized/);
  }
  const data = Uint8Array.from(bytes);
  data[3]++;
  assert.throws(()=>readYard(data.buffer),/Unrecognized/);
  data[3]--;
  new DataView(data.buffer).setUint16(bytes.length-2,15001,true);
  assert.throws(()=>readYard(data.buffer),RangeError);
});

test('synthetic two-by-two fixture uses inclusive cells and separates gain and loss', () => {
  const data = new ArrayBuffer(bytes.length);
  const view = new DataView(data);
  view.setUint32(0,0x59524431);
  // Two dates in mm above the fictional 100 m reference. Deltas +15000, -1200, 0, +1.
  for (const [i,march,april] of [[0,0,15000],[1,1200,0],[384,15,15],[385,2,3]]) {
    view.setUint16(4+2*i,march,true);
    view.setUint16(4+2*(384*256+i),april,true);
  }
  const fixture = readYard(data);
  assert.deepEqual(fixture.point(nw),{marchM:100,aprilM:115,changeM:15});
  const end = {x:1,y:1};
  const expected = {left:0,top:0,width:2,height:2,areaM2:.64,gainM3:2.40016,lossM3:.192,netM3:2.20816};
  assert.deepEqual(fixture.rectangle(nw,end),expected);
  assert.deepEqual(fixture.rectangle(end,nw),expected);
  assert.deepEqual(fixture.rectangle({x:1,y:0},{x:0,y:1}),expected);
  assert.equal(fixture.rectangle(end,end).netM3,.00016);
  assert.equal(fixture.rectangle(end,end).areaM2,.16);
});

test('packaged synthetic March and April reproduce the west and east peaks', () => {
  assert.deepEqual(yard.point({x:128,y:107}),{marchM:108.349,aprilM:111.562,changeM:3.213});
  assert.deepEqual(yard.point({x:255,y:111}),{marchM:109.716,aprilM:107.604,changeM:-2.112});
  assert.deepEqual(yard.point(se),{marchM:101.25,aprilM:101.25,changeM:0});
});

test('west example and full synthetic yard integrate the packaged cells exactly', () => {
  assert.deepEqual(yard.rectangle(...westPile),{
    left:75,top:59,width:110,height:103,areaM2:1812.8,gainM3:1205.26832,lossM3:0,netM3:1205.26832,
  });
  assert.deepEqual(yard.rectangle(nw,se),{
    left:0,top:0,width:384,height:256,areaM2:15728.64,gainM3:1442.93376,lossM3:501.27168,netM3:941.66208,
  });
});
