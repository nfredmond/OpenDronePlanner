import './measure.css';
import { cellAt, columns, rows, readYard, westPile, type Cell } from './measure_model.ts';

const template = `
  <div class="ym-title">
    <div><small>Synthetic yard · 2026</small><h2 id="ym-name">Compare stockpiles</h2></div>
    <button type="button" class="ym-close" autofocus>Close</button>
  </div>
  <p class="ym-status" role="status">Loading both dates…</p>
  <div class="ym-body" hidden>
    <div>
      <div class="ym-map">
        <button type="button" class="ym-pick" aria-describedby="ym-help ym-keys">
          <img src="/synthetic-yard.jpg" alt="" draggable="false">
          <img class="ym-march" src="/synthetic-march.jpg" alt="" draggable="false">
          <span class="ym-date ym-before">Mar 16</span>
          <span class="ym-date ym-after">Apr 18</span>
          <span class="ym-box" hidden></span>
          <span class="ym-pin" hidden></span>
          <span class="ym-cursor"></span>
        </button>
        <div class="ym-slider" role="slider" tabindex="0" aria-label="March share of the map"
          aria-valuemin="0" aria-valuemax="100" aria-valuenow="50">
          <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor"
            stroke-width="2" aria-hidden="true"><path d="m9 6-6 6 6 6m6-12 6 6-6 6"/></svg>
        </div>
      </div>
      <div class="ym-caption"><span>Drag the divider to compare dates.</span><span>20 m</span></div>
    </div>
    <div class="ym-panel">
      <div class="ym-tools" role="group" aria-label="Measurement">
        <button type="button" class="ym-height">Point height</button>
        <button type="button" class="ym-volume">Volume change</button>
      </div>
      <div role="status" aria-atomic="true">
        <p id="ym-help"></p>
        <dl class="ym-values"></dl>
      </div>
      <div class="ym-actions">
        <button type="button" class="ym-example">Measure west pile</button>
        <button type="button" class="ym-reset">Reset</button>
      </div>
      <p class="ym-note">Synthetic 0.4 m grid on a fictional benchmark. For practice only. Do not use for navigation or survey work.</p>
      <details>
        <summary>Method and keyboard controls</summary>
        <p>Each cell averages 16 modeled heights. The model includes the pad and piles only. Trucks, walls and trees are illustrations.</p>
        <p>Change is April minus March. Volume includes both corner cells and sums each height change times 0.16 m². Small changes count. Displayed values round independently.</p>
        <p id="ym-keys">Focus the map and move with the arrow keys. Hold Shift to move ten cells. Press Enter to select. On the divider, use the arrow keys or Home and End.</p>
      </details>
    </div>
  </div>`;

export function openMeasurement():void {
  if (document.querySelector('dialog.yard-measure[open]')) return;
  const dialog = document.createElement('dialog');
  dialog.className = 'yard-measure';
  dialog.setAttribute('aria-labelledby', 'ym-name');
  dialog.innerHTML = template;
  const get = (selector:string) => dialog.querySelector<HTMLElement>(selector)!;
  const controller = new AbortController();
  dialog.addEventListener('close', () => {
    controller.abort();
    dialog.remove();
  }, {once:true});
  get('.ym-close').onclick = () => dialog.close();
  document.body.append(dialog);
  dialog.showModal();

  async function load() {
    const response = await fetch('/yard-surfaces.bin', {signal:controller.signal, mode:'same-origin'});
    if (!response.ok) throw Error('Missing yard data.');
    return readYard(await response.arrayBuffer());
  }
  Promise.all([load(), ...Array.from(dialog.querySelectorAll('img'), img => img.decode())])
    .then(([yard]) => {
      if (!dialog.open) return;
      setup(yard);
      get('.ym-status').hidden = true;
      get('.ym-body').hidden = false;
    })
    .catch(() => {
      if (dialog.open) get('.ym-status').textContent = 'Could not load the synthetic yard. Close and reopen to try again.';
    });

  function setup(yard:ReturnType<typeof readYard>) {
    const map = get('.ym-map'), slider = get('.ym-slider'), pick = get('.ym-pick');
    const pin = get('.ym-pin'), box = get('.ym-box'), cursor = get('.ym-cursor');
    const height = get('.ym-height'), volume = get('.ym-volume');
    const center = {x:128, y:107}; // A cell near the west peak.
    let focus = center, first:Cell | undefined = center, last:Cell | undefined;
    let area = false, split = 50;

    function divide(percent:number) {
      split = Math.max(0, Math.min(100, Math.round(percent)));
      map.style.setProperty('--ym-split', split+'%');
      slider.setAttribute('aria-valuenow', String(split));
      slider.setAttribute('aria-valuetext', `March ${split}%, April ${100-split}%`);
      get('.ym-before').hidden = split < 27;
      get('.ym-after').hidden = split > 73;
    }
    function place(marker:HTMLElement, cell:Cell) {
      marker.style.left = (cell.x+.5)/columns*100+'%';
      marker.style.top = (cell.y+.5)/rows*100+'%';
    }
    function move(cell:Cell) {
      focus = cell;
      place(cursor, cell);
      pick.setAttribute('aria-label', `Select ${area?'corner':'point'} on yard, column ${cell.x+1}, row ${cell.y+1}`);
    }
    function render() {
      height.setAttribute('aria-pressed', String(!area));
      volume.setAttribute('aria-pressed', String(area));
      move(focus);
      pin.hidden = !first || !!last;
      box.hidden = !last;
      if (first) place(pin, first);
      const values = get('.ym-values');
      values.replaceChildren();
      function metric(label:string, value:number, unit:string, signed=false) {
        const term = document.createElement('dt'), result = document.createElement('dd');
        term.textContent = label;
        const small = value !== 0 && Math.abs(value) < .005;
        const direction = signed ? (value > 0 ? 'Gain ' : 'Loss ') : '';
        const number = small ? direction+'<0.01' : value.toLocaleString('en-US', {
          minimumFractionDigits:2, maximumFractionDigits:2, signDisplay:signed?'exceptZero':'auto',
        });
        result.textContent = number+' '+unit;
        values.append(term, result);
      }
      let help = 'Select a point to compare heights.';
      if (area) help = first ? 'Select the opposite corner.' : 'Select the first corner of a rectangle.';
      if (first && last) {
        const r = yard.rectangle(first, last);
        box.style.left = r.left/columns*100+'%';
        box.style.top = r.top/rows*100+'%';
        box.style.width = r.width/columns*100+'%';
        box.style.height = r.height/rows*100+'%';
        metric('Area', r.areaM2, 'm²');
        metric('Gain', r.gainM3, 'm³');
        metric('Loss', r.lossM3, 'm³');
        metric('Net change', r.netM3, 'm³', true);
        help = 'Select two corners to measure another area.';
      } else if (first) {
        const p = yard.point(first);
        metric('March 16', p.marchM, 'm');
        metric('April 18', p.aprilM, 'm');
        metric('Height change', p.changeM, 'm', true);
      }
      get('#ym-help').textContent = help;
    }
    function select(cell:Cell) {
      focus = cell;
      if (area && first && !last) last = cell;
      else { first = cell; last = undefined; }
      render();
    }

    height.onclick = () => { area = false; select(focus); };
    volume.onclick = () => { area = true; first = last = undefined; render(); };
    get('.ym-example').onclick = () => {
      area = true;
      [first, last] = westPile;
      focus = center;
      divide(50);
      render();
    };
    get('.ym-reset').onclick = () => {
      area = false;
      focus = center;
      first = last = undefined;
      divide(50);
      render();
    };

    const arrows:Record<string, [number, number]> = {
      ArrowLeft:[-1,0], ArrowRight:[1,0], ArrowUp:[0,-1], ArrowDown:[0,1],
    };
    pick.onkeydown = event => {
      if (!Object.hasOwn(arrows,event.key)) return;
      event.preventDefault();
      const [dx,dy] = arrows[event.key], step = event.shiftKey?10:1;
      move({x:Math.max(0,Math.min(columns-1,focus.x+dx*step)),
            y:Math.max(0,Math.min(rows-1,focus.y+dy*step))});
    };
    // Native button activation covers Enter, Space and assistive technology.
    pick.onclick = event => { if (event.detail === 0) select(focus); };
    slider.onkeydown = event => {
      if (event.key === 'Home') divide(0);
      else if (event.key === 'End') divide(100);
      else if (Object.hasOwn(arrows,event.key)) {
        const [dx,dy] = arrows[event.key];
        divide(split + (dx-dy)*(event.shiftKey?10:1));
      } else return;
      event.preventDefault();
    };

    // A tap measures. Dragging the handle or swiping horizontally moves the split.
    let drag:{id:number; x:number; y:number; sliding:boolean} | undefined;
    map.onpointerdown = event => {
      if (!event.isPrimary || event.button !== 0 || drag) return;
      drag = {id:event.pointerId, x:event.clientX, y:event.clientY, sliding:slider.contains(event.target as Node)};
      map.setPointerCapture(event.pointerId);
    };
    const clamp = (n:number) => Math.min(1,Math.max(0,n));
    map.onpointermove = event => {
      if (drag?.id !== event.pointerId) return;
      if (Math.abs(event.clientX-drag.x) > 6) drag.sliding = true;
      if (drag.sliding) {
        const rect = map.getBoundingClientRect();
        divide(100*(event.clientX-rect.left)/rect.width);
      }
    };
    map.onpointerup = event => {
      if (drag?.id !== event.pointerId) return;
      if (!drag.sliding && Math.hypot(event.clientX-drag.x, event.clientY-drag.y) <= 6) {
        const rect = map.getBoundingClientRect();
        select(cellAt(clamp((event.clientX-rect.left)/rect.width), clamp((event.clientY-rect.top)/rect.height)));
      }
      drag = undefined;
    };
    map.onpointercancel = map.onlostpointercapture = event => {
      if (drag?.id === event.pointerId) drag = undefined;
    };
    divide(50);
    render();
  }
}
