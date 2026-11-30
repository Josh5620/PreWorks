  // labels
  let vcol = null, vbest = 0; for (let x = X0; x <= X1; x++) { if (Math.abs(x - bar[0]) < 3) continue; let c = 0; for (let y = Y0; y <= Y1; y++) if (road0(x, y) && road0(x, y - 1) && road0(x, y + 1)) c++; if (c > vbest) { vbest = c; vcol = x; } }
  const worst = (() => { let w = null, bd = 1e9; for (let y = Y0; y <= Y1; y++) for (let x = X0; x <= X1; x++) { const t = key(x, y); if (upsetOf(t) === 4) { const d = Math.abs(x - bar[0]) + Math.abs(y - bar[1]); if (d < bd) { bd = d; w = [x, y]; } } } return w; })();
  const hx = road0(bar[0] + 4, bar[1]) ? bar[0] + 4 : bar[0] - 4;
  const V = (x, y, z) => () => new THREE.Vector3(x, y, z);
  const items = [
    { text: 'High Street', cls: 'street', at: V(px(hx), 0.05, pz(bar[1])), street: 'h' },
    ...(vcol !== null ? [{ text: 'Station Road', cls: 'street', at: V(px(vcol), 0.05, pz(bar[1] - 3)), street: 'v' }] : []),
    { text: 'Roadblock', sub: 'High Street, all day', cls: 'sign', at: V(px(bar[0]), 0.3, pz(bar[1])) },
    ...(worst ? [{ text: 'Most upset home', sub: 'Step 4 of 4', cls: 'worst', at: () => { const g = groups.get(key(...worst)); return new THREE.Vector3(px(worst[0]), g.position.y + (g.userData.top ?? 0.6), pz(worst[1])); } }] : []),
    { text: 'Aisyah', sub: 'Detouring to work', cls: 'who', at: () => pick.mesh.position.clone().setY(0.3) },
  ];
  const mk = (cls, html) => { const e = document.createElement('div'); e.className = cls; e.innerHTML = html; host.append(e); return e; };
  const proj = (v, w, h) => { v.project(cam); return [(v.x + 1) / 2 * w, (1 - v.y) / 2 * h]; };
  let hoverRoad = null, drawLabels = () => {};
  if (o.labels === 'float') {
    for (const it of items) it.el = mk('tag ' + (it.cls === 'street' ? '' : it.cls), it.text);
    drawLabels = (w, h) => {
      const placed = items.map(it => { const [x, y] = proj(it.at(), w, h); return { it, x, y: it.cls === 'street' ? y : y - 26, bw: it.el.offsetWidth, bh: it.el.offsetHeight }; }).sort((a, b) => a.y - b.y);
      const done = [];
      for (const r of placed) { // anti-overlap: push each label down past any it collides with
        for (let moved = true; moved;) { moved = false; for (const q of done) if (Math.abs(r.x - q.x) < (r.bw + q.bw) / 2 + 4 && Math.abs(r.y - q.y) < (r.bh + q.bh) / 2 + 3) { r.y = q.y + (r.bh + q.bh) / 2 + 3; moved = true; } }
        done.push(r); r.it.el.style.left = r.x + 'px'; r.it.el.style.top = r.y + 'px';
      }
    };
  } else if (o.labels === 'leader') {
    const NS = 'http://www.w3.org/2000/svg', svg = document.createElementNS(NS, 'svg'); svg.classList.add('lead'); host.append(svg); cam.zoom = 0.72; cam.updateProjectionMatrix();
    for (const it of items) {
      it.el = mk('ctag ' + it.cls, it.text + (it.sub ? '<small>' + it.sub + '</small>' : ''));
      const col = it.cls === 'sign' ? '#d3202f' : it.cls === 'worst' ? '#a6261c' : '#1e2b24';
      it.line = document.createElementNS(NS, 'polyline'); it.line.setAttribute('fill', 'none'); it.line.setAttribute('stroke-width', '1.2'); it.line.setAttribute('stroke', col);
      it.dot = document.createElementNS(NS, 'circle'); it.dot.setAttribute('r', '3.5'); it.dot.setAttribute('fill', col); svg.append(it.line, it.dot);
    }
    drawLabels = (w, h) => {
      svg.setAttribute('viewBox', `0 0 ${w} ${h}`); svg.setAttribute('width', w); svg.setAttribute('height', h);
      const pts = items.map(it => { const [x, y] = proj(it.at(), w, h); return { it, x, y, right: x > w / 2 }; });
      for (const right of [false, true]) {
        const side = pts.filter(q => q.right === right).sort((a, b) => a.y - b.y); let prev = -1e9;
        side.forEach(q => { q.ly = Math.max(q.y, prev + 46, 30); prev = q.ly; });
        for (let i = side.length - 1, next = h - 22; i >= 0; i--) { side[i].ly = Math.min(side[i].ly, next); next = side[i].ly - 46; }
        for (const q of side) {
          const e = q.it.el, bw = e.offsetWidth, lx = right ? w - 16 - bw : 16, ex = right ? lx : lx + bw, kx = right ? ex - 18 : ex + 18;
          e.style.left = lx + 'px'; e.style.top = q.ly + 'px'; e.style.textAlign = right ? 'right' : 'left';
          const by = q.ly + e.offsetHeight / 2 - 1, sx = right ? lx + bw : lx;
          q.it.line.setAttribute('points', `${sx},${by} ${ex},${by} ${kx},${by} ${q.x},${q.y}`); q.it.dot.setAttribute('cx', q.x); q.it.dot.setAttribute('cy', q.y);
        }
      }
    };
  } else if (o.labels === 'flag') {
    cam.zoom = 1.5; cam.updateProjectionMatrix();
    const sprite = (text, fg, bg, s) => {
      const c = document.createElement('canvas'), g = c.getContext('2d'); g.font = '600 40px Segoe UI'; const tw = Math.ceil(g.measureText(text).width) + 44; c.width = tw; c.height = 64;
      g.fillStyle = bg; g.beginPath(); g.roundRect(0, 0, tw, 64, 8); g.fill(); g.fillStyle = fg; g.font = '600 40px Segoe UI'; g.textBaseline = 'middle'; g.fillText(text, 22, 34);
      const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
      const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, depthTest: false })); sp.center.set(0, 0); sp.scale.set(s * tw / 64, s, 1); sp.renderOrder = 10; return sp;
    };
    const post = (x, z, hgt, text, bg) => { const g = new THREE.Group(); g.position.set(x, 0, z); box(g, mat(0x56635b), 0.03, hgt, 0.03, 0, hgt / 2, 0); const sp = sprite(text, '#ffffff', bg, 0.62); sp.position.y = hgt; g.add(sp); scene.add(g); };
    let built = false; const build = () => {
    post(px(hx) + 0.3, pz(bar[1]) + 0.55, 0.8, 'High Street', '#2e6b4f');
    if (vcol !== null) post(px(vcol) + 0.55, pz(bar[1] - 3) + 0.3, 0.8, 'Station Road', '#2e6b4f');
    post(px(bar[0]) - 0.2, pz(bar[1]) + 0.45, 0.7, 'Roadblock', '#d3202f');
    if (worst) { const g = groups.get(key(...worst)); post(px(worst[0]) + 0.25, pz(worst[1]) + 0.25, (g.userData.top ?? 0.6) + 0.9, 'Most upset home', '#a6261c'); }
    }; const who = sprite('Aisyah', '#ffffff', '#1e2b24', 0.5); scene.add(who);
    drawLabels = () => { if (!built) { built = true; build(); } who.position.copy(pick.mesh.position).setY(0.45); };
  } else if (o.labels === 'quiet') {
    let i = 0; const legend = mk('key', '');
    for (const it of items) {
      if (it.cls === 'street') { it.el = mk('stname', it.text); continue; }
      it.n = ++i; it.el = mk('dot ' + it.cls, it.n); legend.innerHTML += `<div><b class="${it.cls}">${it.n}</b>${it.text}${it.sub ? ' · ' + it.sub : ''}</div>`;
    }
    drawLabels = (w, h) => {
      const hs = hoverRoad === null || tiles[hoverRoad] !== 1 ? null : Math.floor(hoverRoad / W) === bar[1] ? 'h' : hoverRoad % W === vcol ? 'v' : null;
      for (const it of items) {
        const [x, y] = proj(it.at(), w, h); it.el.style.left = x + 'px'; it.el.style.top = (it.cls === 'street' ? y : y - 14) + 'px';
        if (it.cls === 'street') it.el.style.opacity = cam.zoom > 1.7 || hs === it.street ? 1 : 0;
      }
    };
  }
