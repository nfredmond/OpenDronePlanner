/** The synthetic practice yard from site_coverage.py. All distances are local meters. */
import type { Layer, Review, Spot, View } from '../../web/src/coverage_map';

type Camera = { name:string; diagonal:number; imageWidth:number; imageHeight:number; interval:number };
export const cameras: Record<string, Camera> = Object.freeze({
  mini12: Object.freeze({name:'DJI Mini 4 Pro · 12 MP', diagonal:82.1, imageWidth:4032, imageHeight:3024, interval:2}),
  mini48: Object.freeze({name:'DJI Mini 4 Pro · 48 MP', diagonal:82.1, imageWidth:8064, imageHeight:6048, interval:5}),
  m4e: Object.freeze({name:'DJI Matrice 4E · wide', diagonal:84, imageWidth:5280, imageHeight:3956, interval:.5}),
});

type Settings = {
  camera?:string; height?:number; front?:number; side?:number;
  missed?:number; crosshatch?:boolean; minimum?:number; image?:boolean;
};

const left = 16, bottom = 14, right = 136, top = 88;
const widthM = right - left, heightM = top - bottom;
const columns = 320, cellM = widthM / columns, rows = Math.ceil(heightM / cellM);
const gridTop = (bottom + top + rows * cellM) / 2;
const outside = 65535, mergeM = .01, maxSpots = 40;

function yardGrid(): Review['grid'] {
  // The lattice extends 0.125 m above and below the yard. Every cell center is inside.
  return {
    left, top:gridTop, columns, rows, cellM, samples:columns * rows, areaM2:widthM * heightM,
    outlines:[[[right,bottom], [right,top], [left,top], [left,bottom], [right,bottom]]],
  };
}

function checkRange(value:number, label:string, low:number, high:number) {
  if (typeof value !== 'number' && typeof value !== 'boolean') throw Error(`${label} is missing or invalid.`);
  if (!Number.isFinite(value) || value < low || value > high) {
    throw Error(`${label} must be between ${low} and ${high}.`);
  }
}

// Keep the widest circle first, break ties by original order, then restore the frame order.
function distinctCenters(frames:View[]): View[] {
  const buckets = new Map<number, View[]>();
  const keep = new Set<View>();
  // Yard indices in centimeters fit in 16 bits per axis.
  const key = (col:number, row:number) => col * 65536 + row;
  frame: for (const view of [...frames].sort((a,b) => b[2] - a[2])) {
    const [x,y] = view;
    const u = Math.floor(x / mergeM), v = Math.floor(y / mergeM);
    for (let col = u - 1; col <= u + 1; col++) {
      for (let row = v - 1; row <= v + 1; row++) {
        const near = buckets.get(key(col,row));
        if (near && near.some(([a,b]) => Math.hypot(x-a, y-b) <= mergeM)) continue frame;
      }
    }
    const id = key(u,v);
    const bucket = buckets.get(id) ?? [];
    bucket.push(view);
    buckets.set(id, bucket);
    keep.add(view);
  }
  return frames.filter(view => keep.has(view));
}

function countsFor(views:View[]): Uint16Array {
  // Each circle adds one inclusive interval to each intersected row. Accumulate
  // endpoints, then sweep once, even for dense perpendicular passes.
  const stride = columns + 1;
  const delta = new Int32Array(rows * stride);
  for (const [x,y,radius] of views) {
    const first = Math.max(0, Math.ceil((gridTop - y - radius) / cellM - .5));
    const last = Math.min(rows-1, Math.floor((gridTop - y + radius) / cellM - .5));
    for (let row = first; row <= last; row++) {
      const dy = gridTop - (row + .5) * cellM - y;
      const half = Math.sqrt(Math.max(0, radius ** 2 - dy ** 2));
      const start = Math.max(0, Math.ceil((x - half - left) / cellM - .5));
      const stop = Math.min(columns, Math.floor((x + half - left) / cellM - .5) + 1);
      delta[row * stride + start]++;
      delta[row * stride + stop]--;
    }
  }
  const counts = new Uint16Array(columns * rows);
  for (let row = 0; row < rows; row++) {
    const y = gridTop - (row + .5) * cellM;
    let count = 0;
    for (let col = 0; col < columns; col++) {
      count += delta[row * stride + col];
      const x = left + (col + .5) * cellM;
      counts[row * columns + col] = x > left && x < right && y > bottom && y < top ? count : outside;
    }
  }
  return counts;
}

function pack(counts:Uint16Array): string {
  const bytes = new Uint8Array(counts.length * 2);
  const data = new DataView(bytes.buffer);
  for (let i = 0; i < counts.length; i++) data.setUint16(i * 2, counts[i], true);
  let raw = '';
  // Keep the call stack bounded and pass typed slices without spreading each byte.
  for (let i = 0; i < bytes.length; i += 8192) {
    raw += Reflect.apply(String.fromCharCode, null, bytes.subarray(i, i+8192));
  }
  return btoa(raw);
}

function layer(frames:View[], minimum:number) {
  const views = distinctCenters(frames);
  const counts = countsFor(views);
  let peak = 0, below = 0, empty = 0;
  // A one-cell border prevents a component from wrapping to the next row.
  const stride = columns + 2;
  const pending = new Uint8Array(stride * (rows + 2));
  for (let i = 0; i < counts.length; i++) {
    const n = counts[i];
    if (n === outside) continue;
    peak = Math.max(peak, n);
    if (n === 0) empty++;
    if (n < minimum) {
      below++;
      pending[(Math.floor(i / columns) + 1) * stride + i % columns + 1] = 1;
    }
  }

  const spots:Spot[] = [];
  const queue = new Int32Array(below);
  // Match Grid.spots traversal for ties in both size and distance to centroid.
  const offsets = [-1, 1, -stride, stride];
  for (let start = 0; start < pending.length; start++) {
    if (!pending[start]) continue;
    pending[start] = 0;
    queue[0] = start;
    let samples = 1, zeros = 0, fewest = minimum, sumRow = 0, sumCol = 0;
    for (let i = 0; i < samples; i++) {
      const p = queue[i];
      const row = Math.floor(p / stride) - 1, col = p % stride - 1;
      sumRow += row;
      sumCol += col;
      const n = counts[row * columns + col];
      if (n === 0) zeros++;
      fewest = Math.min(fewest, n);
      for (const offset of offsets) {
        const next = p + offset;
        if (!pending[next]) continue;
        pending[next] = 0;
        queue[samples++] = next;
      }
    }
    const meanRow = sumRow / samples, meanCol = sumCol / samples;
    let best = Infinity, row = 0, column = 0;
    for (let i = 0; i < samples; i++) {
      const r = Math.floor(queue[i] / stride) - 1, c = queue[i] % stride - 1;
      if (counts[r * columns + c] !== fewest) continue;
      const distance = (r - meanRow) ** 2 + (c - meanCol) ** 2;
      if (distance < best) {
        best = distance;
        row = r;
        column = c;
      }
    }
    spots.push({row, column, views:fewest, samples, empty:zeros});
  }
  spots.sort((a,b) => b.samples - a.samples);
  const result:Layer = {
    views, repeated:frames.length - views.length, empty, below, peak, counts:pack(counts),
    regions:spots.length, spots:spots.slice(0, maxSpots),
  };
  return {result, counts};
}

export function rehearse(settings:Settings, imageBase64:string): Review {
  if (!settings || typeof settings !== 'object' || Array.isArray(settings)) {
    throw Error('Provide the review settings as an object.');
  }
  const {camera='mini12', height=32, front=78, side=68, missed=2, crosshatch=false, minimum=3} = settings;
  if (!Number.isInteger(minimum) || minimum < 1 || minimum > 20) {
    throw Error('Choose a whole number from 1 to 20 for the minimum views.');
  }
  if (typeof camera !== 'string' || !Object.hasOwn(cameras, camera)) throw Error('Choose a practice camera.');
  checkRange(height, 'Practice height', 15, 100);
  checkRange(front, 'Front overlap', 50, 90);
  checkRange(side, 'Side overlap', 45, 90);
  if (!Number.isInteger(missed) || missed < 0 || missed > 2 || typeof crosshatch !== 'boolean') {
    throw Error('Select zero, one or two missed passes and a valid grid pattern.');
  }

  const {diagonal, imageWidth, imageHeight, interval} = cameras[camera];
  const pixels = Math.sqrt(imageWidth ** 2 + imageHeight ** 2);
  // acquisition.optical_model uses a 12-unit sensor diagonal. Preserve its
  // focal lengths (6 / tan(half-angle)) at grid rounding boundaries.
  const focal = diagonal === 82.1 ? 6.890057621368651 : 6.6636750889751575;
  const width = height * (12 * imageWidth / pixels) / focal;
  const depth = height * (12 * imageHeight / pixels) / focal;
  const radius = Math.min(width, depth) / 2;
  const spacing = width * (1 - side / 100), photoSpacing = depth * (1 - front / 100);
  const all:View[] = [], retained:View[] = [];
  const passes:NonNullable<Review['practice']>['passes'] = [];
  let skipped = 0, shortestStepM = Infinity;
  for (const vertical of crosshatch ? [false,true] : [false]) {
    const span = vertical ? heightM : widthM, across = vertical ? widthM : heightM;
    const lines = Math.ceil(across / spacing), steps = Math.ceil(span / photoSpacing);
    shortestStepM = Math.min(shortestStepM, span / steps);
    const skip = vertical ? 0 : Math.min(missed, lines);
    const firstMissing = Math.floor((lines - skip) / 2);
    skipped += skip;
    for (let row = 0; row < lines; row++) {
      const missing = row >= firstMissing && row < firstMissing + skip;
      const offset = (row + .5) * across / lines;
      const start = all.length;
      for (let i = 0; i <= steps; i++) {
        const along = span * (row % 2 ? steps - i : i) / steps;
        const x = left + (vertical ? offset : along), y = bottom + (vertical ? along : offset);
        const view:View = [x, y, radius, all.length + 1];
        all.push(view);
        if (!missing) retained.push(view);
      }
      const a = all[start], b = all[all.length-1];
      passes.push({start:[a[0],a[1]], end:[b[0],b[1]], missing});
    }
  }

  const before = layer(all, minimum);
  const after = skipped ? layer(retained, minimum) : before;
  let lost = 0, gained = 0;
  for (let i = 0; i < before.counts.length; i++) {
    if (before.counts[i] >= minimum && after.counts[i] < minimum) lost++;
    if (before.counts[i] < minimum && after.counts[i] >= minimum) gained++;
  }
  return {
    model:'practice', minimum, grid:yardGrid(), mergeM, baseline:before.result, current:after.result, lost, gained,
    practice:{
      extent:[0, 0, 1536 * .1, 1024 * .1], passes, skipped, gsd:width / imageWidth * 100,
      interval, shortestStepM, speedLimit:shortestStepM / interval, width, depth,
      ...(settings.image === true ? {image:imageBase64} : {}),
    },
  };
}
