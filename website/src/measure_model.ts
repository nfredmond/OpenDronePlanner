/** Synthetic yard only. YRD1 encoding and quantization bounds are in tools/yard.py. */
export const columns = 384, rows = 256;
const count = columns * rows;
export type Cell = { x:number; y:number };
export const westPile = [{x:75, y:59}, {x:184, y:161}] as const;

// The right and bottom image edges belong to the final cells.
export function cellAt(u:number, v:number):Cell {
  if (!(u >= 0 && u <= 1 && v >= 0 && v <= 1)) throw RangeError('Outside yard.');
  return {x:Math.min(columns-1, Math.floor(u*columns)), y:Math.min(rows-1, Math.floor(v*rows))};
}

function index({x, y}:Cell) {
  if (!Number.isInteger(x) || !Number.isInteger(y) || x < 0 || x >= columns || y < 0 || y >= rows) {
    throw RangeError('Invalid yard cell.');
  }
  return y*columns + x;
}

export function readYard(data:ArrayBuffer) {
  const view = new DataView(data);
  if (view.byteLength !== 4 + count*4 || view.getUint32(0) !== 0x59524431) {
    throw Error('Unrecognized synthetic yard data.');
  }
  const heights = new Uint16Array(count*2);
  for (let i=0; i<heights.length; i++) {
    const mm = view.getUint16(4 + 2*i, true);
    if (mm > 15000) throw RangeError('Invalid yard height.');
    heights[i] = mm;
  }

  function point(cell:Cell) {
    const i = index(cell);
    const march = heights[i], april = heights[i+count];
    return {marchM:(100000+march)/1000, aprilM:(100000+april)/1000, changeM:(april-march)/1000};
  }

  // Include both corner cells. Sum integer mm before converting to cubic meters.
  // One 0.4 m square times one mm is exactly 1/6250 m³.
  function rectangle(a:Cell, b:Cell) {
    index(a);
    index(b);
    const left = Math.min(a.x,b.x), top = Math.min(a.y,b.y);
    const width = Math.abs(a.x-b.x)+1, height = Math.abs(a.y-b.y)+1;
    let gain = 0, loss = 0;
    for (let y=top; y<top+height; y++) {
      for (let x=left; x<left+width; x++) {
        const i = y*columns+x;
        const delta = heights[i+count]-heights[i];
        if (delta > 0) gain += delta;
        else loss -= delta;
      }
    }
    return {
      left, top, width, height, areaM2:width*height*4/25,
      gainM3:gain/6250, lossM3:loss/6250, netM3:(gain-loss)/6250,
    };
  }
  return {point, rectangle};
}
