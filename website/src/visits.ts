/** In-memory counterpart of acquisition.phone_summary. Scouting only. */
type Position = { latitude:number; longitude:number };
type Settings = { csv:string; reference?:Position|null; repeat?:string|null };
type Fixes = { raw:Position[]; times:bigint[]; target:string|null };
type Timing = { firstUtc:string; lastUtc:string; elapsedSeconds:number; longestGapSeconds:number };
type Offset = { east:number; north:number; distance:number };
type Sample = { count:number; elapsedSeconds:number|null; fromFirstM:number; shift:number; distance?:number };
type Session = { count:number; distinct:number; target:string|null; timing:Timing|null; radius95:number };
type Visit = Position & Session & {
  role:'scouting'; accuracy:null; warning:string; maximum:number; drift:number;
  offsets:[number,number][]; running:Sample[]; reference?:Offset;
  repeat?:Session & { reference:Offset|null; distance:number; gapSeconds:number|null };
};

// Python counts Unicode code points. Avoid materializing an array of the entire file.
function tooLong(text:string, limit:number) {
  if (text.length <= limit) return false;
  if (text.length > 2*limit) return true;
  let count = 0;
  for (const _ of text) if (++count > limit) return true;
  return false;
}

const csvError = 'Check CSV quoting and column lengths in each phone visit.';
const headerError = 'Use a CSV header with latitude and longitude in decimal degrees.';
// Match csv.reader(strict=True), including doubled quotes and newlines inside fields.
function* records(text:string): Generator<string[]> {
  let i = 0, width = 0;
  const header = new Set<string>();
  while (text[i] === '\ufeff') i++;
  while (i < text.length) {
    const row:string[] = [];
    if (text[i] !== '\n' && text[i] !== '\r') {
      for (;;) {
        let value:string;
        if (text[i] === '"') {
          const start = ++i;
          for (;;) {
            i = text.indexOf('"', i);
            if (i < 0) throw Error(csvError);
            if (text[i+1] !== '"') break;
            i += 2;
          }
          if (i-start > 2*131072) throw Error(csvError);
          value = text.slice(start,i++).replaceAll('""','"');
        } else {
          const start = i;
          while (i < text.length && text[i] !== ',' && text[i] !== '\n' && text[i] !== '\r') i++;
          value = text.slice(start,i);
        }
        if (tooLong(value,131072)) throw Error(csvError);
        // A row of millions of commas needs no array of millions of cells.
        if (!width) {
          value = strip(value).toLowerCase();
          if (header.has(value)) throw Error(headerError);
          header.add(value);
        }
        if (!width || row.length <= width) row.push(value);
        if (text[i] !== ',') break;
        i++;
      }
    }
    if (text[i] === '\r') i++;
    if (text[i] === '\n') i++;
    else if (i < text.length) throw Error(csvError);
    if (!width) {
      width = row.length;
      header.clear();
    }
    yield row;
  }
}

// String.trim() also strips an embedded byte order mark, which can change IDs.
function strip(s:string) {
  const space = /[\p{White_Space}\x1c-\x1f]/u;
  let start = 0, end = s.length;
  while (start < end && space.test(s[start])) start++;
  while (start < end && space.test(s[end-1])) end--;
  return s.slice(start,end);
}

// Python float() also accepts Unicode decimal digits. Decimal blocks are
// contiguous runs of 0 through 9, sometimes with adjacent blocks.
function asciiDigit(digit:string) {
  const code = digit.codePointAt(0)!;
  let first = code;
  while (/\p{Nd}/u.test(String.fromCodePoint(first-1))) first--;
  return String((code-first)%10);
}

function coordinate(input:unknown, label:string, limit:number): number {
  // The manual reference form supplies decimal strings. Never coerce missing values to zero.
  if (typeof input === 'string') {
    if (/[\x1c-\x1f]/.test(input)) throw Error(label+' is missing or invalid.');
    const trimmed = strip(input);
    const s = /[^\x00-\x7f]/.test(trimmed) ? trimmed.replace(/\p{Nd}/gu,asciiDigit) : trimmed;
    if (/^[+-]?(?:\d(?:_?\d)*(?:\.(?:\d(?:_?\d)*)?)?|\.\d(?:_?\d)*)(?:e[+-]?\d(?:_?\d)*)?$/i.test(s))
      input = Number(s.replaceAll('_',''));
    else if (/^[+-]?(?:nan|inf(?:inity)?)$/i.test(s)) input = NaN;
  }
  if (typeof input !== 'number' && typeof input !== 'boolean') throw Error(`${label} is missing or invalid.`);
  if (typeof input !== 'number' || !Number.isFinite(input) || Math.abs(input) > limit)
    throw Error(`${label} must be between ${-limit} and ${limit}.`);
  return input;
}

// Date alone rounds away sub-millisecond differences. Keep UTC microseconds for ordering.
function timestamp(value:string, row:number): bigint {
  const invalid = () => Error(`Check time_utc at row ${row}. Include the date, seconds and Z or a UTC offset.`);
  const match = /^(\d{4}-\d\d-\d\d)[T ]([01]\d|2[0-3]):([0-5]\d):([0-5]\d)(?:\.(\d{1,6}))?(Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/.exec(value);
  if (!match) throw invalid();
  const [,date,h,m,s,fraction='',zone] = match;
  const midnight = Date.parse(date+'T00:00:00Z');
  if (!Number.isFinite(midnight) || date.startsWith('0000') || new Date(midnight).toISOString().slice(0,10) !== date)
    throw invalid();
  const offset = zone === 'Z' ? 0 : (zone[0] === '-' ? -1 : 1)*(Number(zone.slice(1,3))*60 + Number(zone.slice(4)));
  const utc = midnight + ((Number(h)*60 + Number(m) - offset)*60 + Number(s))*1000;
  if (utc < -62135596800000 || utc >= 253402300800000) throw invalid(); // Years 1 through 9999.
  return BigInt(utc)*1000n + BigInt(fraction.padEnd(6,'0'));
}

function iso(stamp:bigint) {
  const fraction = (stamp % 1000000n + 1000000n) % 1000000n;
  const date = new Date(Number((stamp-fraction)/1000n)).toISOString().slice(0,19);
  return date + (fraction ? '.'+String(fraction).padStart(6,'0') : '') + '+00:00';
}
const seconds = (delta:bigint) => Number(delta)/1e6;

function readVisit(text:string): Fixes {
  if (typeof text !== 'string' || tooLong(text,4000000))
    throw Error('Use a CSV of up to 4 million characters for one stationary visit.');
  const rows = records(text);
  const columns:string[] = rows.next().value ?? [];
  const lat = columns.indexOf('latitude'), lon = columns.indexOf('longitude');
  const id = columns.indexOf('target'), time = columns.indexOf('time_utc');
  if (lat < 0 || lon < 0) throw Error(headerError);
  const raw:Position[] = [], times:bigint[] = [];
  let target:string|null = null, n = 1;
  for (const row of rows) {
    n++;
    if (!row.length) continue;
    if (row.length !== columns.length || raw.length >= 50000)
      throw Error(`Check row ${n}. Use up to 50,000 fixes with consistent columns.`);
    if (id >= 0) {
      const name = strip(row[id]);
      if (name.includes('\ufffd')) throw Error(`Unreadable target ID at row ${n}. Export the original file as UTF-8 CSV.`);
      if (!name || tooLong(name,80) || /[^\p{L}\p{M}\p{N}\p{P}\p{S} ]/u.test(name))
        throw Error(`Check the target ID at row ${n}. Use 1 to 80 visible characters.`);
      if (target !== null && name !== target) throw Error(`The target changes at row ${n}. Use one target per visit.`);
      target = name;
    }
    if (time >= 0) {
      const stamp = timestamp(strip(row[time]), n);
      if (times.length && stamp <= times[times.length-1])
        throw Error(`Check time_utc at row ${n}. Each fix must be later than the previous fix.`);
      times.push(stamp);
    }
    raw.push({longitude:coordinate(row[lon],`Row ${n} longitude`,180), latitude:coordinate(row[lat],`Row ${n} latitude`,90)});
  }
  if (raw.length < 2) throw Error('Include at least two fixes in time order from one stationary visit.');
  return { raw, times, target };
}

// Vincenty's inverse and direct solutions on WGS 84. Only local geodesics are
// needed here. Reject distant pairs before iterating and bound both solves.
const radians = Math.PI/180, a = 6378137, f = 1/298.257223563, b = a*(1-f);
const wrap = (degrees:number) => degrees > 180 ? degrees-360 : degrees < -180 ? degrees+360 : degrees;
function reduced(latitude:number) {
  if (Math.abs(latitude) === 90) return { sin:Math.sign(latitude), cos:0 };
  const u = Math.atan((1-f)*Math.tan(latitude*radians));
  return { sin:Math.sin(u), cos:Math.cos(u) };
}

function coefficients(cosSqAlpha:number) {
  const u = cosSqAlpha*(a*a-b*b)/(b*b);
  const A = 1 + u/16384*(4096 + u*(-768 + u*(320-175*u)));
  const B = u/1024*(256 + u*(-128 + u*(74-47*u)));
  return { A, B };
}
function deltaSigma(B:number, sin:number, cos:number, mid:number) {
  return B*sin*(mid + B/4*(cos*(2*mid*mid-1) - B/6*mid*(4*sin*sin-3)*(4*mid*mid-3)));
}
function correction(alphaSin:number, alphaCosSq:number, sigma:number, sin:number, cos:number, mid:number) {
  const C = f/16*alphaCosSq*(4 + f*(4-3*alphaCosSq));
  return (1-C)*f*alphaSin*(sigma + C*sin*(mid + C*cos*(2*mid*mid-1)));
}
const localError = 'Could not calculate a local WGS 84 distance. Check the coordinates.';

export function inverse(origin:Position, point:Position, rangeError?:string): Offset {
  const L = wrap(point.longitude-origin.longitude)*radians;
  if (origin.latitude === point.latitude && (!L || Math.abs(origin.latitude) === 90))
    return { east:0, north:0, distance:0 };
  const u = reduced(origin.latitude), v = reduced(point.latitude);
  let lambda = L;
  for (let i = 0; i < 12; i++) {
    const east = v.cos*Math.sin(lambda);
    const north = u.cos*v.sin - u.sin*v.cos*Math.cos(lambda);
    const sin = Math.hypot(east,north), cos = u.sin*v.sin + u.cos*v.cos*Math.cos(lambda);
    const sigma = Math.atan2(sin,cos);
    // Allow a running mean to its reference, and sites up to 5 km across.
    if (sigma > .001) throw Error(rangeError ?? localError);
    if (!sin) return { east:0, north:0, distance:0 };
    const alphaSin = u.cos*east/sin, alphaCosSq = Math.max(0,1-alphaSin*alphaSin);
    const mid = alphaCosSq ? cos - 2*u.sin*v.sin/alphaCosSq : 0;
    const next = L + correction(alphaSin,alphaCosSq,sigma,sin,cos,mid);
    if (Math.abs(next-lambda) <= 1e-15) {
      const { A,B } = coefficients(alphaCosSq);
      const distance = b*A*(sigma-deltaSigma(B,sin,cos,mid));
      if (rangeError && distance > 1000) throw Error(rangeError);
      return { east:distance*east/sin, north:distance*north/sin, distance };
    }
    lambda = next;
  }
  throw Error(localError);
}

export function direct(origin:Position, east:number, north:number): Position {
  const distance = Math.hypot(east,north);
  if (!distance) return origin;
  const u = reduced(origin.latitude), sinAz = east/distance, cosAz = north/distance;
  const sigma1 = Math.atan2(u.sin,u.cos*cosAz);
  const alphaSin = u.cos*sinAz, alphaCosSq = 1-alphaSin*alphaSin;
  const { A,B } = coefficients(alphaCosSq);
  const approximate = distance/(b*A);
  let sigma = approximate;
  for (let i = 0; i < 12; i++) {
    const sin = Math.sin(sigma), cos = Math.cos(sigma), mid = Math.cos(2*sigma1 + sigma);
    const next = approximate + deltaSigma(B,sin,cos,mid);
    if (Math.abs(next-sigma) <= 1e-15) {
      const t = u.sin*sin - u.cos*cos*cosAz;
      const lat = Math.atan2(u.sin*cos + u.cos*sin*cosAz,(1-f)*Math.hypot(alphaSin,t));
      const lambda = Math.atan2(sin*sinAz,u.cos*cos - u.sin*sin*cosAz);
      const L = lambda - correction(alphaSin,alphaCosSq,sigma,sin,cos,mid);
      return { latitude:lat/radians, longitude:wrap(origin.longitude + L/radians) };
    }
    sigma = next;
  }
  throw Error(localError);
}

function timing(times:bigint[]): Timing|null {
  if (!times.length) return null;
  const last = times[times.length-1];
  let longest = 0n;
  for (let i = 1; i < times.length; i++) {
    const gap = times[i]-times[i-1];
    if (gap > longest) longest = gap;
  }
  return { firstUtc:iso(times[0]), lastUtc:iso(last), elapsedSeconds:seconds(last-times[0]), longestGapSeconds:seconds(longest) };
}

function mean(xy:Offset[], start:number, end:number) {
  let x = 0, y = 0;
  for (let i = start; i < end; i++) {
    x += xy[i].east;
    y += xy[i].north;
  }
  return { x:x/(end-start), y:y/(end-start) };
}

function summarize({raw,times,target}:Fixes, reference:Settings['reference']): Visit {
  const origin = raw[0], count = raw.length, half = Math.floor(count/2);
  const xy = raw.map(p => inverse(origin,p,'Fixes are over 1 km apart. Check coordinate order or split the visits.'));
  const { x,y } = mean(xy,0,count), center = direct(origin,x,y);
  const first = mean(xy,0,half), last = mean(xy,count-half,count);
  const radii = xy.map(p => Math.hypot(p.east-x,p.north-y)).sort((a,b) => a-b);
  const result:Visit = {
    ...center, count, target, timing:timing(times), role:'scouting', accuracy:null,
    distinct:new Set(raw.map(p => p.latitude+','+p.longitude)).size,
    radius95:radii[Math.ceil(.95*count)-1], maximum:radii[count-1],
    drift:Math.hypot(last.x-first.x,last.y-first.y), offsets:[], running:[],
    warning:'The radius describes scatter around this visit’s mean. Repeated fixes can share the same bias. No absolute accuracy or height is established.',
  };
  let known:Position|undefined;
  if (reference != null) {
    if (typeof reference !== 'object' || Array.isArray(reference))
      throw Error('Enter the independently known WGS 84 position of the same target.');
    known = {
      longitude:coordinate(reference.longitude,'Reference longitude',180),
      latitude:coordinate(reference.latitude,'Reference latitude',90),
    };
    result.reference = inverse(known,center,'Reference is over 1 km from the visit. Check the point, datum and coordinate order.');
  }
  // Include early doublings and the final fix. Each fix contributes once, even
  // when the device repeats coordinates or reports widely spaced timestamps.
  const plotStep = Math.ceil(count/600), sampleStep = Math.ceil(count/60);
  let sx = 0, sy = 0;
  for (let i = 0; i < count; i++) {
    const n = i+1, { east,north } = xy[i];
    if (i % plotStep === 0) result.offsets.push([east-x,north-y]);
    sx += east;
    sy += north;
    if (n !== count && i % sampleStep !== 0 && (n & (n-1)) !== 0) continue;
    const mx = sx/n, my = sy/n;
    const item:Sample = {
      count:n, shift:Math.hypot(mx-x,my-y), fromFirstM:Math.hypot(mx,my),
      elapsedSeconds:times.length ? seconds(times[i]-times[0]) : null,
    };
    if (known) item.distance = inverse(known,direct(origin,mx,my)).distance;
    result.running.push(item);
  }
  return result;
}

export function phoneVisit(settings:Settings): Visit {
  const first = readVisit(settings?.csv);
  const result = summarize(first,settings.reference);
  if (settings.repeat == null) return result;
  const second = readVisit(settings.repeat);
  if (first.target !== null && second.target !== null && first.target !== second.target)
    throw Error('Target IDs differ. Choose a return visit to the same target.');
  let gapSeconds:number|null = null;
  if (first.times.length && second.times.length) {
    const gap = second.times[0] - first.times[first.times.length-1];
    if (gap <= 0n) throw Error('The return visit must start after the first visit ends. Check for a repeated file or reversed visits.');
    gapSeconds = seconds(gap);
  } else if (first.raw.length === second.raw.length && first.raw.every((p,i) =>
    p.latitude === second.raw[i].latitude && p.longitude === second.raw[i].longitude)) {
    throw Error('The fixes are identical. Use two separate visits with time_utc to confirm their order.');
  }
  const other = summarize(second,settings.reference);
  const { distance } = inverse(result,other,'The two visits are over 1 km apart. Choose the same target.');
  result.repeat = {
    distance, gapSeconds, radius95:other.radius95, count:other.count, distinct:other.distinct,
    target:other.target, timing:other.timing, reference:other.reference ?? null,
  };
  return result;
}
