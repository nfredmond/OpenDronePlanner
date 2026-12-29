/* Offline, read-only client map. No application session or network access. */
(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const model = JSON.parse(byId('record').textContent);
  const canvas = document.querySelector('canvas');
  const ctx = canvas.getContext('2d');
  const map = byId('map'), image = byId('current'), earlier = byId('earlier'), swipe = byId('swipe');
  const status = document.querySelector('.status');
  const buttons = new Map(Array.from(document.querySelectorAll('[data-feature]'), node => [node.dataset.feature, node]));
  const clamp = (v,lo,hi) => Math.max(lo,Math.min(hi,v));
  const touches = new Map();
  let width, height, ratio, zoom, center, home, ceiling, hover, selected, ready = false;
  let shapes = true, frame = 0, moving = false, pins = [], down;
  const screen = ([x,y]) => [width/2+(x-center[0])*zoom,height/2+(y-center[1])*zoom];
  const world = ([x,y]) => [center[0]+(x-width/2)/zoom,center[1]+(y-height/2)/zoom];
  function position(e) {
    const r = canvas.getBoundingClientRect();
    return [e.clientX-r.left,e.clientY-r.top];
  }
  function refresh() {
    if (!ready) return;
    center[0] = clamp(center[0],0,model.w);
    center[1] = clamp(center[1],0,model.h);
    if (!frame) frame = requestAnimationFrame(draw);
  }
  function resize() {
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    if (!width || !height) return;
    ratio = Math.min(2,window.devicePixelRatio || 1);
    canvas.width = Math.round(width*ratio);
    canvas.height = Math.round(height*ratio);
    const fit = !zoom || Math.abs(zoom-home) < 1e-9;
    home = Math.min(width/model.w,height/model.h)*.975;
    ceiling = Math.max(home*4,16*image.naturalWidth/model.w);
    if (fit) reset();
    else {
      zoom = clamp(zoom,home,ceiling);
      refresh();
    }
  }
  function reset() {
    center = [model.w/2,model.h/2];
    zoom = home;
    refresh();
  }
  function zoomAt(factor,anchor=[width/2,height/2],origin=anchor) {
    if (!ready) return;
    const [x,y] = world(origin);
    zoom = clamp(zoom*factor,home,ceiling);
    center = [x-(anchor[0]-width/2)/zoom,y-(anchor[1]-height/2)/zoom];
    refresh();
  }
  function toggle(value) {
    shapes = value;
    byId('shapes').setAttribute('aria-pressed',String(value));
    refresh();
  }
  function select(key, focusMap) {
    if (!ready) return;
    if (selected) {
      buttons.get(selected).setAttribute('aria-expanded','false');
      byId('detail-'+selected).hidden = true;
    }
    selected = key === selected ? undefined : key;
    if (selected) {
      const feature = model.features.find(f => f.key === selected);
      const node = buttons.get(selected);
      node.setAttribute('aria-expanded','true');
      byId('detail-'+selected).hidden = false;
      let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
      for (const [x,y] of feature.points) {
        left = Math.min(x,left); right = Math.max(x,right);
        top = Math.min(y,top); bottom = Math.max(y,bottom);
      }
      center = [(left+right)/2,(top+bottom)/2];
      zoom = clamp(Math.min(width/(right-left),height/(bottom-top))*.64,home,
                   feature.points.length === 1 ? Math.min(ceiling,home*6) : ceiling);
      const pane = node.closest('aside');
      pane.scrollTop += node.getBoundingClientRect().top-pane.getBoundingClientRect().top-14;
      toggle(true);
    }
    if (focusMap) canvas.focus({preventScroll:true});
    refresh();
  }
  function outline(item,active) {
    if (item.points.length < 2) return;
    ctx.beginPath();
    item.points.forEach((point,i) => {
      const [x,y] = screen(point);
      if (!i) ctx.moveTo(x,y); else ctx.lineTo(x,y);
    });
    if (item.kind !== 'line') {
      ctx.closePath();
      ctx.fillStyle = active ? '#ffbc372b' : '#0ad3b320';
      ctx.fill();
    }
    ctx.strokeStyle = '#102d3edb';
    ctx.lineWidth = active ? 6 : 4;
    ctx.stroke();
    ctx.strokeStyle = active ? '#ffd064' : '#6bffda';
    ctx.lineWidth = active ? 3 : 2;
    ctx.stroke();
  }
  function pin(item,active) {
    const [x,y] = screen(item.points[0]);
    if (x < -20 || y < -20 || x > width+20 || y > height+20) return;
    const radius = active ? 17 : 14;
    // Keep nearby numbers individually selectable without changing the measured shape.
    const offset = [0,36,-36,72,-72].find(d => x+d>=radius && x+d<=width-radius &&
      !pins.some(p => Math.hypot(p.x-x-d,p.y-y)<35)) || 0;
    pins.push({x:x+offset,y,key:item.key});
    ctx.save();
    if (offset) {
      ctx.strokeStyle='#102e3f';ctx.lineWidth=2;
      ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x+offset,y);ctx.stroke();
      ctx.translate(offset,0);
    }
    ctx.beginPath();
    ctx.arc(x,y,radius,0,Math.PI*2);
    ctx.fillStyle = active ? '#ffc353' : item.kind === 'check' ? '#1954a3' : '#005848';
    ctx.fill();
    ctx.strokeStyle = 'white';ctx.lineWidth=2;ctx.stroke();
    ctx.textAlign = 'center';ctx.textBaseline = 'middle';
    ctx.fillStyle = active ? '#102e3f' : 'white';
    ctx.font = 'bold '+(item.key.length>3 ? 9 : 12)+'px system-ui';
    ctx.fillText(item.key,x,y,2*radius-3);
    ctx.restore();
  }
  function draw() {
    frame = 0;
    ctx.setTransform(ratio,0,0,ratio,0,0);
    ctx.clearRect(0,0,width,height);
    ctx.lineJoin = 'round';ctx.lineCap = 'round';
    const [x,y] = screen([0,0]);
    ctx.imageSmoothingEnabled = zoom*model.w/image.naturalWidth < 3;
    ctx.drawImage(image,x,y,model.w*zoom,model.h*zoom);
    if (earlier) {
      const split = width*Number(swipe.value)/100;
      const [l,t] = screen(model.comparison[0]), [r,b] = screen(model.comparison[1]);
      ctx.save();ctx.beginPath();ctx.rect(0,0,split,height);ctx.clip();
      ctx.clearRect(0,0,width,height);
      ctx.drawImage(earlier,l,t,r-l,b-t);
      ctx.restore();
      if (split > 0 && split < width) {
        ctx.fillStyle='#102d3e80';ctx.fillRect(split-2,0,4,height);
        ctx.fillStyle='white';ctx.fillRect(split-1,0,2,height);
      }
    }
    pins = [];
    if (shapes) {
      const active = model.features.find(f => f.key === selected);
      for (const item of model.features) if (item !== active) outline(item,false);
      if (active) outline(active,true);
      for (const item of model.features) if (item !== active) pin(item,false);
      if (active) pin(active,true);
    }
    const length = Math.min(140,width*.26)*model.resolution/zoom;
    const unit = Math.pow(10, Math.floor(Math.log10(length)));
    const step = [5,2,1].find(n => n*unit <= length)*unit;
    const bar = byId('scale');
    bar.style.width = (step*zoom/model.resolution)+'px';
    bar.textContent = Number((step>=1000?step/1000:step).toPrecision(5))+(step>=1000?' km':' m');
    byId('plus').disabled = zoom >= ceiling;
    byId('minus').disabled = zoom <= home;
  }
  function hit([x,y]) {
    for (let i=pins.length-1;i>=0;i--) {
      if (Math.hypot(x-pins[i].x,y-pins[i].y) <= 18) return pins[i].key;
    }
  }
  function gesture() {
    const [a,b] = touches.values();
    return b ? [[(a[0]+b[0])/2,(a[1]+b[1])/2],Math.max(1,Math.hypot(a[0]-b[0],a[1]-b[1]))] : [a,1];
  }
  canvas.onpointerdown = e => {
    if (e.button !== 0 || !ready) return;
    canvas.setPointerCapture(e.pointerId);
    canvas.focus({preventScroll:true});
    down = position(e);
    touches.set(e.pointerId,down);
    moving = touches.size>1;
  };
  canvas.onpointermove = e => {
    const point = position(e);
    if (!touches.has(e.pointerId)) {
      hover = hit(point);
      canvas.style.cursor = hover ? 'pointer' : 'grab';
      return;
    }
    const [previous,d1] = gesture();
    touches.set(e.pointerId,point);
    const [next,d2] = gesture();
    if (!moving && Math.hypot(point[0]-down[0],point[1]-down[1])>3) moving=true;
    if (moving) {
      canvas.style.cursor = 'grabbing';
      zoomAt(d2/d1,next,previous);
    }
  };
  canvas.onpointerup = e => {
    if (!touches.delete(e.pointerId)) return;
    const key = hit(position(e));
    if (!moving && key) select(key,true);
    canvas.style.cursor='grab';
  };
  canvas.onlostpointercapture = canvas.onpointercancel = e => touches.delete(e.pointerId);
  canvas.addEventListener('wheel', e => {
    e.preventDefault();
    zoomAt(Math.exp(-.23*Math.sign(e.deltaY)),position(e));
  },{passive:false});
  canvas.onkeydown = e => {
    if (!ready) return;
    const arrows = {ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
    if (e.key==='+' || e.key==='=') zoomAt(1.5);
    else if (e.key==='-') zoomAt(1/1.5);
    else if (e.key==='Home') reset();
    else if (e.key==='Escape') select();
    else if (Object.hasOwn(arrows,e.key)) {
      center = center.map((v,i)=>v+arrows[e.key][i]*50/zoom);
      refresh();
    } else return;
    e.preventDefault();
  };
  for (const [key,node] of buttons) node.onclick = () => select(key,false);
  byId('shapes').onclick = () => toggle(!shapes);
  byId('fit').onclick = () => { if (ready) { select();reset(); } };
  byId('plus').onclick = () => zoomAt(1.5);
  byId('minus').onclick = () => zoomAt(1/1.5);
  if (swipe) swipe.oninput = refresh;
  Promise.all([image,earlier].filter(Boolean).map(img => img.decode())).then(() => {
    ready=true;
    status.hidden=true;
    resize();
    new ResizeObserver(resize).observe(map);
  }).catch(() => {status.textContent='Map preview unavailable. Open report.html and check the archive.';});
})();
