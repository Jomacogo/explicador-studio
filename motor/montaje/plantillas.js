// Plantillas de escena. Cada una recibe (p, d, W, ev) y devuelve {dib, tex}: funciones del tiempo t (0..d) que dan SVG.
//   p = plano del guion · d = duración · W(frase) = segundo en que se dice · ev(sonido, t, volumen) = apunta un efecto
// Los textos admiten «texto @frase»: aparece justo cuando el narrador dice esa frase. *palabra* = color de acento.
const T = {};
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const luz = hex => { const n = parseInt(hex.slice(1), 16); return (0.299 * (n >> 16) + 0.587 * (n >> 8 & 255) + 0.114 * (n & 255)) / 255; };
const tinta = bg => luz(bg) > 0.56 ? { fill: K, borde: bg, acento: C.tacha } : { fill: '#fff', borde: K, acento: C.oro };
const color = (c, def) => c ? (C[c] || c) : def;
const _cx = document.createElement('canvas').getContext('2d');
const medir = (s, tam, fuente = TEMA.fuente, peso = TEMA.peso) => { _cx.font = `${peso} 100px ${fuente}`; return _cx.measureText(String(s).replace(/\*/g, '')).width * tam / 100; };
const cabe = (s, tam, max) => Math.min(tam, tam * max / Math.max(medir(s, tam), 1));
let _W = null; // frase -> segundo, del plano que se está preparando
const cuando = (x, def = 0) => x === undefined || x === null || x === true ? def : typeof x === 'number' ? x : Math.max(_W(String(x).replace(/^@/, '')) - 0.08, 0);
const parte = (s, def = 0) => { const m = String(s).match(/^(.*?)\s*@([^@]+)$/); return m ? [m[1], cuando(m[2])] : [String(s), def]; };
const miles = n => Math.round(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.');

// ---------------------------------------------------------------- texto que siempre cabe
function partir(s, tam, max) { // reparte en líneas sin cortar los *acentos*
  const pal = []; let dentro = false;
  for (const w of s.split(/\s+/)) { let x = w; if (dentro && !x.startsWith('*')) x = '*' + x; const n = (w.match(/\*/g) || []).length; if (n % 2) dentro = !dentro; if (dentro && !x.endsWith('*')) x += '*'; pal.push(x); }
  const jun = []; // un *acento* de varias palabras viaja entero si cabe en una línea
  for (const g0 of s.match(/[^\s*]*\*[^*]+\*[^\s*]*|\S+/g) || []) jun.push(g0);
  const out = []; let act = '';
  for (const w of jun.every(x => medir(x, tam) <= max) ? jun : pal) { const pr = act ? act + ' ' + w : w; if (act && medir(pr, tam) > max) { out.push(act); act = w; } else act = pr; }
  if (act) out.push(act);
  return out.map(l => l.replace(/\* \*/g, ' '));
}
function rotulo(p, d, bg, o = {}) { // título del plano: calcula tamaño y líneas una sola vez
  if (!p.titulo) return Object.assign(() => '', { fin: 0 });
  const lista = (Array.isArray(p.titulo) ? p.titulo : [p.titulo]).map((s, i) => parte(s, i ? Math.min(d * 0.45, 1.6) * i : 0.08)).map(([s, t]) => [esc(s), t]);
  const max = o.max || AN - (V ? 110 : 150), tope = V ? 4 : 3;
  let tam = p.tam || o.tam || (V ? 96 : lista.length > 1 ? 98 : 116), L;
  for (; tam > 44; tam -= 4) { L = lista.flatMap(([s, t]) => partir(s, tam, max).map(x => [x, t])); if (L.length <= Math.max(tope, lista.length) && (V || L.length === lista.length || tam <= 76)) break; }
  const ti = tinta(bg), alto = (L.length - 1) * tam * 1.16;
  const y = o.y !== undefined ? o.y + tam * 0.8 : p.titulo_abajo ? AL - (V ? 470 : 52) - alto : (V ? 215 : 38) + tam;
  return Object.assign(t => titulo(L, t, { x: o.x || AN / 2, y, tam, fill: ti.fill, borde: ti.borde, acento: ti.acento }), { fin: p.titulo_abajo ? 0 : y + alto + tam * 0.2 });
}

// ---------------------------------------------------------------- dibujos
const _id = id => { const k = V && MED[id + '__v'] ? id + '__v' : id; if (!MED[k]) throw new Error('falta el dibujo «' + id + '»'); return k; };
const uso = k => `<use href="#im-${k.replace(/[^\w]/g, '_')}"/>`;
// dibujo suelto dentro de una caja: x = centro, y = suelo, hasta maxA × maxH. Respira un poco para que nada quede quieto.
function fig(id, x, y, maxA, maxH, o = {}) {
  const k = _id(id), m = MED[k], { t = 0, u = 1, dx = 0, dy = 0, rot = 0, vida = 0.008, voltear = false } = o;
  if (u <= 0.001) return '';
  const s = Math.min(maxA / m.w, maxH / m.h), yy = m.corte && y >= AL - 2 ? AL + 12 : y;
  return g(uso(k), `translate(${x + dx} ${yy + dy}) rotate(${rot}) scale(${(voltear ? -1 : 1) * s * u} ${s * u * (1 + vida * Math.sin(t * 3.1 + x))}) translate(${-m.w / 2} ${-m.h})`);
}
const tam = (id, maxA, maxH) => { const m = MED[_id(id)], s = Math.min(maxA / m.w, maxH / m.h); return [m.w * s, m.h * s]; };
// escena a todo el cuadro, apoyada abajo, con cámara lenta
function llena(id, t, d, o = {}) {
  const k = _id(id), m = MED[k], s = AN / m.W, u = t / d, mv = o.mover || 'acercar';
  const fin = o._fin || 0;
  if (m.w < m.W * 0.98) { const y = V ? 1400 : 1030; return fig(id, AN / 2, y, AN * 0.84, Math.min(y - fin - (V ? 70 : 40), V ? 960 : 860), { t }); } // es un dibujo suelto
  let z = 1.02 + 0.07 * u, dx = 0;
  if (mv === 'alejar') z = 1.1 - 0.08 * u;
  if (mv === 'izq' || mv === 'der') { z = 1.09; dx = (mv === 'izq' ? 1 : -1) * mez(AN * 0.04, -AN * 0.04, u); }
  if (mv === 'fijo') z = 1;
  const cx = (o.foco ? o.foco[0] : 0.5) * AN, cy = (o.foco ? o.foco[1] : 1) * AL, arr = AL - m.H * s + m.y * s, aire = AL - arr - m.h * s; // aire = suelo vacío bajo el dibujo
  const falta = fin ? AL - (AL - fin - 14) / 1.1 - arr : 0, baja = o.baja ?? clamp(falta, 0, Math.max(aire - 8, 0) + (m.corte ? AL * 0.15 : 0));
  return g(g(uso(k), `translate(0 ${arr + baja}) scale(${s})`), `translate(${cx + dx} ${cy}) scale(${z}) translate(${-cx} ${-cy})`);
}
const entrada = (tipo, t, t0, dur = 0.42) => { // [dx, dy, escala]
  const q = 1 - sal(p01(t, t0, dur)), v = t >= t0 ? 1 : 0;
  return { izq: [-AN * q, 0, v], der: [AN * q, 0, v], abajo: [0, AL * 0.6 * q, v], arriba: [0, -AL * 0.8 * q, v], ya: [0, 0, 1], nada: [0, 0, v] }[tipo] || [0, 0, pop(t, t0)];
};
const suena = (tipo, ev, t0) => ev(tipo === 'izq' || tipo === 'der' || tipo === 'abajo' || tipo === 'arriba' ? 'aire' : tipo === 'ya' ? null : 'pop', t0, 0.4);
const suelo = () => V ? 1400 : 985;
const linea2 = (d, w, col) => tr(d, 'none', w + 11) + tr(d, 'none', w, col);
const piso = (bg, y) => `<rect x="-20" y="${y}" width="${AN + 40}" height="${AL}" fill="#000" opacity="0.2"/>` + tr(`M-20,${y}L${AN + 20},${y}`, 'none', 7);

T.escena = (p, d, W, ev) => {
  const tb = p.temblor !== undefined ? cuando(p.temblor) : null;
  if (tb !== null) ev('golpe', tb, 0.9);
  return { dib: t => { const s = tb !== null && t > tb ? Math.exp(-(t - tb) * 4) * 18 * Math.sin(t * 46) : 0; return g(llena(p.im, t, d, p), `translate(${s} ${s / 2})`); } };
};

// A contra B: cifras y dibujos enfrentados
T.versus = (p, d, W, ev, bg) => {
  const ti = tinta(bg), a = p.izq, b = p.der, tb = cuando(b.en, d * 0.35), centro = !V && p.empieza_centrado !== false;
  const pa = a.peso || 1, pb = b.peso || 1, corte = centro || !V ? AN * pa / (pa + pb) : 0; // el lado con más «peso» ocupa más
  ev('pop', 0, 0.4); ev('aire', tb - 0.25, 0.5); ev('golpe', tb + 0.1, 0.9);
  const ca = a.cifra ? parte(a.cifra, 0)[0] : '', cb = b.cifra ? parte(b.cifra, 0)[0] : '';
  const colA = color(a.color, luz(bg) > .56 ? C.azul : '#fff'), colB = color(b.color, luz(bg) > .56 ? C.tacha : C.oro);
  const borde = luz(bg) > .56 ? null : K, y0 = p.titulo ? 150 : 0;
  if (V) {
    const ar = Math.max(p._fin || 0, 300), mi = (1425 - ar) / 2, zc = Math.min(170, mi * 0.34), al = mi - zc - 40, fila = (y, tt, cf, col) => t => en(AN / 2, y, pop(t, tt, 0.22), txt(esc(cf), 0, 0, cabe(cf, zc, 900), { fill: col, borde }));
    const fa = fila(ar + zc, 0, ca, colA), fb = fila(ar + mi + zc, tb + 0.1, cb, colB);
    return { dib: t => fig(a.im, AN / 2, ar + mi - 10, 860 * Math.min(pa / pb, 1) ** 0.4, al, { t }) + fig(b.im, AN / 2, 1425, 1000, al, { t, dx: entrada('der', t, tb)[0] }), tex: t => fa(t) + fb(t) };
  }
  const xa = corte / 2, xb = corte + (AN - corte) / 2, ta = cabe(ca, 200, corte - 60), tbz = cabe(cb, 240, AN - corte - 60);
  const k = t => centro ? io(p01(t, tb - 0.3, 0.35)) : 1;
  const [wa] = tam(a.im, corte - 50, 640 - y0);
  return {
    dib: t => fig(b.im, xb, 1000, AN - corte - 40, 660 - y0, { t, dx: entrada('der', t, tb, 0.5)[0] }) +
      fig(a.im, mez(AN / 2, xa, k(t)), 985, mez(wa * 1.5, wa, k(t)), 660 - y0, { t, dx: t > tb + 0.35 ? Math.sin(t * 34) * 2 : 0, u: mez(0.9, 1, pop(t, 0, 0.3)) }),
    tex: t => en(mez(AN / 2, xa, k(t)), 260 + y0, 1, txt(esc(ca), 0, 0, ta, { fill: colA, borde })) + en(xb, 260 + y0, pop(t, tb + 0.12), txt(esc(cb), 0, 0, tbz, { fill: colB, borde })) +
      [[a, xa, 0], [b, xb, tb + 0.4]].map(([o, x, t0]) => o.rotulo && t > t0 && k(t) > 0.9 ? txt(esc(o.rotulo), x, 1050, 40, { fill: ti.fill, borde: ti.borde }) : '').join('')
  };
};

// Una persona: nombre enorme + dato en sello
T.retrato = (p, d, W, ev, bg) => {
  const ti = tinta(bg), izq = p.lado === 'izq', x = V ? AN / 2 : AN * (izq ? 0.27 : 0.73), xt = V ? AN / 2 : AN * (izq ? 0.71 : 0.29);
  const [nom, tn] = parte(p._gancho ? '' : p.nombre || '', 0.1), tz = cabe(nom, nom.length < 6 ? (V ? 230 : 320) : V ? 170 : 200, V ? 940 : AN * 0.48);
  const [se, ts] = p.dato ? parte(p.dato, d * 0.45) : ['', 0], tsz = se ? cabe(se, V ? 92 : 112, V ? 760 : AN * 0.4) : 0;
  if (nom) ev('golpe', tn, 0.7); if (se) ev('golpe', ts, 0.7);
  const abajo = MED[_id(p.im)].corte, by = abajo ? AL : suelo(), yn = V ? Math.max(360, 215 + tz * 0.8) : 400 + tz * 0.1, ys = V ? (p._gancho ? 655 : nom ? yn + 70 + tsz * 0.75 : 330) : yn + 80 + tsz * 0.75;
  const arr = V ? (se ? ys + tsz * 0.8 + 40 : nom ? yn + 60 : p._gancho ? 590 : 300) : 60;
  return {
    dib: t => (p.detras ? llena(p.detras, t, d, { mover: 'der' }) : '') + fig(p.im, x, V && abajo ? AL : by, V ? 940 : AN * 0.42, Math.min(by - arr, V ? 1180 : 960), { t, dy: (1 - sal(p01(t, 0, 0.4))) * 260 }),
    tex: t => (nom ? en(xt, yn, pop(t, tn, 0.22), txt(esc(nom), 0, 0, tz, { fill: ti.fill, borde: ti.borde })) : '') + (se ? sello(esc(se), xt, ys, tsz, t, ts, { ancho: medir(se, tsz) + tsz * 0.9 }) : '')
  };
};

// El narrador piensa: nube con la idea
T.idea = (p, d, W, ev, bg) => {
  const q = p.pregunta !== undefined ? cuando(p.pregunta, d * 0.7) : null, cx = V ? AN / 2 : 1380, cy = V ? Math.max((p._fin || 0) + 340, 620) : 620, ks = V ? 1.02 : 1;
  ev('pop', 0.1, 0.4); ev('pop', 0.18, 0.4); ev('aire', 0.26, 0.4); if (q !== null) ev('pop', q, 0.6);
  const bolas = V ? [[640, cy + 400, 20], [600, cy + 330, 32]] : [[770, 650, 22], [850, 590, 34]];
  return { dib: t => fig(p.quien || 'narrador/piensa', V ? 360 : 390, AL, V ? 700 : 600, V ? Math.min(AL - cy - 290, 940) : 830, { t, dx: entrada('izq', t, 0, 0.3)[0] * 0.1 }) +
      bolas.map(([x, y, r], i) => en(x, y, pop(t, 0.1 + i * 0.08), circ(0, 0, r, '#fff', 7))).join('') +
      en(cx, cy, ks * pop(t, 0.24, 0.3), tr('M-430,60Q-500,-110 -340,-180Q-290,-320 -100,-280Q40,-380 190,-290Q390,-310 400,-140Q500,-20 390,90Q370,240 180,220Q20,310 -130,232Q-350,270 -430,60Z', '#fff', 9) +
        fig(p.im, q !== null ? -60 : -10, 200, q !== null ? 520 : 640, 430, { t, rot: Math.sin(t * 3) * 1.1 }) + (q !== null ? en(290, -60, pop(t, q), txt('?', 0, 60, 230, { fill: C.tacha })) : '')) };
};

// Tamaño real: línea de medida + persona (u objeto) a la misma escala
T.medida = (p, d, W, ev, bg) => {
  const m = MED[_id(p.im)], c = p.comparar, mc = c && MED[_id(c.im)], vert = p.eje === 'alto', [cf, tc] = parte(p.cifra, d * 0.4);
  const anM = vert ? p.metros * m.w / m.h : p.metros, alM = vert ? p.metros : p.metros * m.h / m.w; // metros que ocupa el objeto
  const cA = c ? c.metros * mc.w / mc.h : 0, hueco = V ? 60 : 130, maxA = (V ? 980 : 1660) - hueco, maxH = V ? 620 : vert ? 780 : 470;
  const px = Math.min(maxA / (anM + cA), maxH / Math.max(alM, c ? c.metros : 0)), y = V ? 1360 : 935, total = (anM + cA) * px + (c ? hueco : 0);
  const x = AN / 2 - total / 2 + anM * px / 2 + (vert && !V ? 260 : 0), xc = x + anM * px / 2 + hueco + cA * px / 2;
  ev('rodar', 0, 0.6); ev('golpe', tc, 0.8);
  const L = p.metros * px, ti = tinta(bg);
  return {
    dib: t => { const u = io(p01(t, tc - 0.25, 0.5)); let s = piso(bg, y - 6) + fig(p.im, x, y + 2, anM * px + 1, alM * px + 1, { t, vida: 0, dx: entrada('izq', t, 0, 0.45)[0] }) + (c ? fig(c.im, xc, y + 2, cA * px + 1, c.metros * px + 1, { t, u: pop(t, 0.3) }) : '');
      if (u > 0) { const q = vert ? `M${x - anM * px / 2 - 60},${y}L${x - anM * px / 2 - 60},${y - L * u}m-34,0l68,0M${x - anM * px / 2 - 94},${y}l68,0` : `M${x - L / 2},${y - alM * px - 45}L${x - L / 2 + L * u},${y - alM * px - 45}m0,-34l0,68M${x - L / 2},${y - alM * px - 79}l0,68`; s += linea2(q, 9, C.oro); }
      return s; },
    tex: t => en(V ? AN / 2 : vert ? 420 : x, V ? (p._gancho ? 740 : 560) : vert ? 520 : Math.min(y - alM * px - 130, 470), pop(t, tc), txt(esc(cf), 0, 0, cabe(cf, V ? 170 : 220, V ? 900 : vert ? 640 : 1100), { fill: C.oro, borde: K })) + (c && c.rotulo ? txt(esc(c.rotulo), xc, y + 72, 44, { fill: ti.fill, borde: ti.borde }) : '')
  };
};

// Número que sube o baja mientras se dice. im = escena o dibujo; repite = cuántas copias van saliendo
T.cuenta = (p, d, W, ev, bg) => {
  const de = p.de || 0, a = p.a, tf = cuando(p.en, d * 0.6) + 0.15, ti = tinta(bg), esc_ = p.im && MED[_id(p.im)].w >= MED[_id(p.im)].W * 0.98;
  const uno = Math.abs(a - de) <= 1;   // un solo paso no se cuenta: el número sale de una vez (contando se quedaba en «-0»)
  if (!uno) for (let i = 0; i < 12; i++) ev('tic', 0.1 + (tf - 0.1) * i / 12, 0.4);
  ev('golpe', tf, 0.7);
  const num = u => { const n = Math.round(uno ? a : mez(de, a, u)); return (n || p.prefijo !== '-' ? p.prefijo || '' : '') + (p.sin_puntos ? String(n) : miles(n)) + (p.sufijo || ''); }, largo = num(1).length > num(0).length ? num(1) : num(0);
  const yn = V ? (p._gancho ? 800 : 430) : 270, juntos = p.texto && !V && medir(largo + ' ' + p.texto, 150) < 1760, z = cabe(largo, V ? 260 : 270, V ? 940 : 1000), zt = p.texto ? cabe(p.texto, V ? 92 : 100, AN - 160) : 0;
  const n = p.repite || 1, col = Math.ceil(Math.sqrt(n * (V ? 1 : 2.6))), fil = Math.ceil(n / col), ca = (V ? 980 : 1720) / col, ch = (V ? 820 : 560) / fil;
  return {
    dib: t => !p.im ? '' : esc_ ? llena(p.im, t, d, p) : n === 1 ? fig(p.im, AN / 2, suelo() + (V ? 0 : 20), V ? 960 : 1500, V ? (p._gancho ? 450 : 780) : 600, { t, u: pop(t, 0) }) :
      Array.from({ length: n }, (_, i) => fig(p.im, (V ? 50 : 100) + ca * (i % col + 0.5), (V ? 640 : 440) + ch * (Math.floor(i / col) + 1), ca * 0.92, ch * 0.92, { t, u: pop(t, 0.1 + (tf - 0.25) * i / n, 0.18) })).join(''),
    tex: t => { const s = num(p01(t, 0.1, tf - 0.1)); return juntos ? titulo([[`*${s}* ${esc(p.texto)}`, 0]], t, { x: AN / 2, y: 215, tam: 150, fill: ti.fill, borde: ti.borde, acento: luz(bg) > .56 ? C.tacha : C.oro }) :
      en(AN / 2, yn, pop(t, 0), txt(esc(s), 0, 0, z, { fill: luz(bg) > .56 ? C.tacha : C.oro, borde: ti.borde })) + (p.texto ? txt(esc(p.texto), AN / 2, yn + zt * 1.2, zt, { fill: ti.fill, borde: ti.borde }) : ''); }
  };
};

// Tarjetas que se tachan (o se marcan) una a una
T.fichas = (p, d, W, ev, bg) => {
  const L = p.fichas.map((s, i) => parte(s, 0.15 + i * 0.25)), n = L.length, tt = p.tachar !== undefined ? cuando(p.tachar, d * 0.6) : null, tm = p.marcar !== undefined ? cuando(p.marcar, d * 0.6) : null;
  const paso = V ? 170 : Math.min(1700 / n, p.im ? 420 : 560), z = V ? 92 : Math.min(...L.map(([s]) => cabe(s, p.im ? 92 : 130, paso - 90))), y0 = V ? 640 : !p.im ? 620 : p.titulo ? (Array.isArray(p.titulo) && p.titulo.length > 1 ? 400 : 330) : 220;
  L.forEach(([, t0], i) => { ev('pop', t0, 0.35); if (tt !== null || tm !== null) ev(tt !== null ? 'golpe' : 'campana', (tt ?? tm) + i * 0.28, 0.6); });
  const a = V ? Math.max(...L.map(([s]) => medir(s, z))) + 90 : 0;
  return {
    dib: t => p.im ? llena(p.im, t, d, p) : '',
    tex: t => L.map(([s, t0], i) => { const x = V ? AN / 2 : AN / 2 + (i - (n - 1) / 2) * paso, y = V ? y0 + i * paso : y0, w = V ? a : medir(s, z) + 60;
      return en(x, y, pop(t, t0, 0.22), caja(-w / 2, -z * 0.68, w, z * 1.36, '#fbf7ee', 8, 12) + txt(esc(s), 0, z * 0.38, z)) + (tt !== null ? equis(x, y, z * 0.8, t, tt + i * 0.28, 26) : '') +
        (tm !== null ? traza(`M${x + w / 2 - 30},${y}l26,30l56,-74`, sal(p01(t, tm + i * 0.28, 0.2)), K, 34) + traza(`M${x + w / 2 - 30},${y}l26,30l56,-74`, sal(p01(t, tm + i * 0.28, 0.2)), '#2fa84f', 22) : ''); }).join('')
  };
};

// Mapa con costas reales
T.mapa = (p, d, W, ev) => {
  const m = p._mapa, pos = ([lo, la]) => [(lo - m.lon0) * m.kx + AN / 2, (m.lat0 - la) * m.ky + AL / 2], ha = p.hacia ? pos(p.hacia) : [AN / 2, AL / 2], z1 = p.zoom || 1.1;
  const zonas = (p.zonas || []).map((z, i) => ({ ...z, d: m.zonas[i], t0: cuando(z.en, 0), t1: z.hasta !== undefined ? cuando(z.hasta) : 1e9, col: color(z.color, C.tacha) }));
  const puntos = (p.puntos || []).map(q => { const [s, t0] = parte(q.nombre || '', 0.3); return { ...q, s, t0, xy: pos(q.en) }; });
  const fl = (p.flechas || []).map(f => { const A = pos(f.de), B = pos(f.a), c = f.curva ?? 0.22, mx = (A[0] + B[0]) / 2 + (B[1] - A[1]) * c, my = (A[1] + B[1]) / 2 - (B[0] - A[0]) * c;
    const pts = f.via ? [A, ...f.via.map(pos), B] : null, ult = pts ? pts[pts.length - 2] : [mx, my], an = Math.atan2(B[1] - ult[1], B[0] - ult[0]) * 57.3;
    const q = pts ? 'M' + pts.map(x => x.join(',')).join('L') : `M${A}Q${mx},${my} ${B}`; return { q, t0: cuando(f.en, 0.3), dur: f.dura || 0.9, B, an, col: color(f.color, C.tacha), w: f.grosor || 16 }; });
  zonas.forEach(z => z.t0 > 0 && ev('golpe', z.t0, 0.5)); puntos.forEach(q => ev('pop', q.t0, 0.45)); fl.forEach(f => ev('aire', f.t0, 0.5)); ev('aire', 0, 0.35);
  const olas = Array.from({ length: 16 }, (_, i) => [azar(i + 3) * AN * 1.4 - AN * 0.2, azar(i + 40) * AL * 1.4 - AL * 0.2]);
  const cam = t => { const u = io(t / d), z = mez(p.zoom0 || 1, z1, u); return { z, x: mez(AN / 2, ha[0], u), y: mez(AL / 2, ha[1], u) }; };
  const tf = t => { const c = cam(t); return `translate(${AN / 2} ${AL / 2}) scale(${c.z}) translate(${-c.x} ${-c.y})`; };
  const pant = (xy, t) => { const c = cam(t); return [AN / 2 + (xy[0] - c.x) * c.z, AL / 2 + (xy[1] - c.y) * c.z]; };
  return {
    dib: t => `<rect x="-50" y="-50" width="${AN + 100}" height="${AL + 100}" fill="${C.mar}"/>` + g(
      olas.map(([x, y]) => tr(`M${x - 36 + Math.sin(t * 1.8 + x) * 7},${y}q12,-12 24,0t24,0t24,0`, 'none', 5, '#ffffff', 'opacity="0.45"')).join('') + tr(m.tierra, C.tierra, 7) +
      zonas.map(z => { const o = p01(t, z.t0, 0.35) * (1 - p01(t, z.t1, 0.35)); return o > 0 ? `<path d="${z.d}" fill="${z.col}" opacity="${0.85 * o}"/><path d="${z.d}" fill="none" stroke="${K}" stroke-width="5" opacity="${o}" stroke-linejoin="round"/>` : ''; }).join('') +
      (m.fronteras ? `<path d="${m.fronteras}" fill="none" stroke="${K}" stroke-width="2.5" opacity="0.5"/>` : '') + (m.rios ? `<path d="${m.rios}" fill="none" stroke="${C.mar}" stroke-width="6" stroke-linecap="round"/>` : '') + (m.lagos ? tr(m.lagos, C.mar, 5) : '') +
      fl.map(f => flecha(f.q, io(p01(t, f.t0, f.dur)), f.col, f.w, [...f.B, f.an])).join(''), tf(t)),
    tex: t => puntos.map(q => { const [x, y] = pant(q.xy, t), u = pop(t, q.t0), r = q.grande ? 24 : 17; const zq = q.grande ? 74 : 52, w = medir(q.s, zq), sale = q.izq ? x - r - 16 - w < 20 : x + r + 16 + w > AN - 20, lx = clamp(x, w / 2 + 24, AN - w / 2 - 24); return u <= 0 ? '' : (q.grande ? `<circle cx="${x}" cy="${y}" r="${58 * u * (1 + 0.2 * Math.sin(t * 6))}" fill="${C.oro}" opacity="0.45"/>` : '') + circ(x, y, r * u, color(q.color, C.tacha), 6) +
        (!q.s ? '' : sale ? en(lx, y + r + zq + 6, u, txt(esc(q.s), 0, 0, zq, { fill: '#fff', borde: K })) : en(x + (q.izq ? -r - 16 : r + 16), y + 18, u, txt(esc(q.s), 0, 0, zq, { fill: '#fff', borde: K, ancla: q.izq ? 'end' : 'start' }))); }).join('') +
      zonas.map(z => { if (!z.rotulo || t < z.t0) return ''; const [x, y] = pant(pos(z.rotulo_en), t); return en(x, y, pop(t, z.t0) * (1 - p01(t, z.t1, 0.3)), txt(esc(z.rotulo), 0, 0, 60, { fill: '#fff', borde: K })); }).join('')
  };
};

// Línea de tiempo
T.linea = (p, d, W, ev, bg) => {
  const q = p.quien, x0 = V ? 130 : q ? 780 : 190, x1 = V ? 950 : 1740, y = V ? 980 : p.titulo ? 720 : 640, ti = tinta(bg), X = v => x0 + (x1 - x0) * (v - p.desde) / (p.hasta - p.desde);
  const E = p.eventos.map((e, i) => { const [s, t0] = parte(e.texto, 0.2 + i * 0.3); return { ...e, s, t0 }; }), tr_ = p.tramo && { ...p.tramo, t0: cuando(p.tramo.en, d * 0.4) };
  const zl = V ? 58 : 64, izq = q && !V ? 700 : 20, finF = []; E.forEach((e, i) => { const w = medir(e.s, zl); e.x = clamp(X(e.v), izq + w / 2, AN - 20 - w / 2); e.f = p.alterna ? i % 2 : 0; while (e.x - w / 2 < (finF[e.f] ?? -1e9) + 26) e.f++; finF[e.f] = e.x + w / 2; });
  E.forEach(e => ev('pop', e.t0, 0.4)); if (tr_) { ev('aire', tr_.t0, 0.6); ev('golpe', tr_.t0 + 0.7, 0.6); }
  return {
    dib: t => { let s = linea2(`M${x0},${y}L${x0 + (x1 - x0) * sal(p01(t, 0, 0.4))},${y}`, 8, '#fff');
      if (tr_) { const u = io(p01(t, tr_.t0, 0.8)); if (u > 0) s += `<rect x="${X(tr_.de)}" y="${y - 22}" width="${(X(tr_.a) - X(tr_.de)) * u}" height="44" rx="6" fill="${color(tr_.color, C.tacha)}" stroke="${K}" stroke-width="6"/>`; }
      s += E.map(e => { const u = pop(t, e.t0); return (e.f && u > 0.5 ? tr(`M${X(e.v)},${y}L${X(e.v)},${y + 34 + e.f * 80}`, 'none', 5) : '') + circ(X(e.v), y, 17 * u, C.oro, 6) + (e.im ? fig(e.im, X(e.v), y - 34, V ? 300 : 330, V ? 300 : 290, { t, u }) : ''); }).join('');
      return s + (q ? fig(q === true ? 'narrador/senala' : q, V ? 300 : 350, AL, V ? 480 : 620, V ? 470 : 800, { t }) : ''); },
    tex: t => E.map(e => en(e.x, y + 96 + e.f * 80, pop(t, e.t0), txt(esc(e.s), 0, 0, zl, { fill: e.fin ? C.tacha : ti.fill, borde: ti.borde }))).join('') +
      (tr_ && tr_.texto && t > tr_.t0 ? en((X(tr_.de) + X(tr_.a)) / 2, y - (E.some(e => e.im) ? 340 : 80), pop(t, tr_.t0 + 0.5), txt(esc(tr_.texto), 0, 0, 110, { fill: luz(bg) > .56 ? C.tacha : C.oro, borde: ti.borde })) : '')
  };
};

// Balanza: qué pesa más
T.balanza = (p, d, W, ev, bg) => {
  const q = p.quien, X = V ? AN / 2 : q ? 1270 : AN / 2, Y = V ? 720 : 430, L = V ? 300 : 420, a = p.izq, b = p.der, ta = cuando(a.en, 0.2), tb = cuando(b.en, d * 0.5), gana = { izq: -11, der: 11, igual: 0 }[p.gana || 'der'], ti = tinta(bg);
  ev('pop', ta, 0.5); ev('golpe', tb, 0.8); ev('hierro', tb, 0.4);
  return { dib: t => { const inc = pop(t, ta, 0.5) * -8 * (1 - p01(t, tb, 0.2)) + gana * pop(t, tb + 0.05, 0.5), rad = (inc + Math.sin(t * 3) * 1.1) / 57.3;
      const plato = (sx, o, t0) => { const x = X + sx * L * Math.cos(rad), y = Y + sx * L * Math.sin(rad), al = V ? 250 : 290; return tr(`M${x},${y}L${x - 150},${y + al}M${x},${y}L${x + 150},${y + al}`, 'none', 7) + (o.im ? fig(o.im, x, y + al + 4, 270, al - 60, { u: pop(t, t0), vida: 0 }) : '') +
        tr(`M${x - 180},${y + al}Q${x},${y + al + 86} ${x + 180},${y + al}Z`, C.oro, 8) + (o.rotulo ? en(x, y + al + 138, pop(t, t0), partir(esc(o.rotulo), 60, V || q ? 430 : 620).map((l, i) => txt(l, 0, i * 64, cabe(l, 60, V || q ? 430 : 620), { fill: ti.fill, borde: ti.borde })).join('')) : ''); };
      const pie = V ? 1360 : 1000, palo = `M${X},${Y}L${X},${pie}M${X - 150},${pie + 10}L${X + 150},${pie + 10}`, br = `M${X - L * Math.cos(rad)},${Y - L * Math.sin(rad)}L${X + L * Math.cos(rad)},${Y + L * Math.sin(rad)}`;
      return tr(palo, 'none', 34) + tr(palo, 'none', 20, C.bronce) + plato(-1, a, ta) + plato(1, b, tb) + tr(br, 'none', 34) + tr(br, 'none', 20, C.bronce) + circ(X, Y, 30, C.oro, 8) + (q ? fig(q === true ? 'narrador/duda' : q, V ? 250 : 330, AL, V ? 400 : 640, V ? 420 : 830, { t }) : ''); } };
};

// Imagen real (pintura, mapa antiguo, documento) como cuadro enmarcado con su nombre
T.archivo = (p, d, W, ev, bg) => {
  const m = MED[p._foto], conT = !!p.titulo && !p.titulo_abajo, maxA = V ? 960 : 1560, maxH = V ? 860 : conT ? 700 : 860, s = Math.min(maxA / m.w, maxH / m.h), a = m.w * s, h = m.h * s, cx = AN / 2, cy = V ? 960 : conT ? 610 : 500;
  const [pie, tp] = p.pie ? parte(p.pie, 0.35) : ['', 0], zp = pie ? cabe(pie, V ? 50 : 52, V ? 900 : 1500) : 0, k = p._foto.replace(/[^\w]/g, '_');
  ev('aire', 0, 0.45); if (pie) ev('pop', tp, 0.35);
  return { dib: t => { const u = t / d, z = p.mover === 'alejar' ? 1.12 - 0.1 * u : 1.02 + 0.1 * u, rot = mez(-2.4, -1.1, sal(p01(t, 0, 0.5)));
      return g(`<rect x="${-a / 2 - 24}" y="${-h / 2 - 24}" width="${a + 48}" height="${h + 48}" rx="6" fill="#fbf7ee" stroke="${K}" stroke-width="10"/><svg x="${-a / 2}" y="${-h / 2}" width="${a}" height="${h}" viewBox="${-a / 2} ${-h / 2} ${a} ${h}">${g(`<use href="#im-${k}"/>`, `scale(${s * z}) translate(${-m.w / 2} ${-m.h / 2})`)}</svg><rect x="${-a / 2}" y="${-h / 2}" width="${a}" height="${h}" fill="none" stroke="${K}" stroke-width="5"/>`, `translate(${cx} ${cy + (1 - sal(p01(t, 0, 0.35))) * 120}) rotate(${rot})`); },
    tex: t => pie ? sello(esc(pie), cx, cy + h / 2 + (V ? 80 : 62), zp, t, tp, { rot: 0, fondo: C.sello || C.rojo, ancho: medir(pie, zp) + zp }) : '' };
};

// Frase textual con su autor
T.cita = (p, d, W, ev, bg) => {
  const ti = tinta(bg), izq = p.im && !V, x = izq ? AN * 0.63 : AN / 2, max = izq ? AN * 0.66 : AN - 200;
  let z = V ? 92 : 104, L; for (; z > 46; z -= 4) { L = partir(esc(parte(p.cita)[0]), z, max); if (L.length * z * 1.2 < (V ? 620 : 560)) break; }
  const t0 = parte(p.cita, 0.1)[1], fin = Math.max(d * 0.72 - t0, 0.3), y = (V ? 620 : 520) - (L.length - 1) * z * 0.6, [au, ta] = p.autor ? parte(p.autor, Math.min(t0 + fin, d * 0.8)) : ['', 0];
  ev('aire', t0, 0.4); if (au) ev('pop', ta, 0.4);
  return { dib: t => p.im ? fig(p.im, V ? AN / 2 : AN * 0.15, AL, V ? 620 : AN * 0.3, V ? 720 : 900, { t }) : '',
    tex: t => txt('“', V ? 120 : x - max / 2 - (izq ? 10 : 30), y - z * 0.2, 240, { fill: C.oro, borde: ti.borde, ancla: 'start' }) + titulo(L.map((s, i) => [s, t0 + fin * i / L.length]), t, { x, y: y + z * 0.3, tam: z, fill: ti.fill, borde: ti.borde, acento: ti.acento, salto: 1.2 }) +
      (au && t > ta ? txt('— ' + esc(au), x, y + L.length * z * 1.2 + 60, 54, { fill: luz(bg) > .56 ? C.tacha : C.oro, borde: ti.borde }) : '') };
};

// Ecuación visual: [pieza, "+", pieza, "=", pieza]
T.suma = (p, d, W, ev, bg) => {
  const ti = tinta(bg), P = p.piezas, nP = P.filter(x => typeof x !== 'string').length; let k = 0;
  const N = P.map((x, i) => typeof x === 'string' ? { op: x } : { ...x, t0: cuando(x.en, 0.15 + (d * 0.65) * k++ / nP) });
  N.forEach((x, i) => { if (x.op) x.t0 = N[i + 1].t0 - 0.12; else ev(i === N.length - 1 ? 'golpe' : 'pop', x.t0, i === N.length - 1 ? 0.8 : 0.5); });
  const y0v = Math.max((p._fin || 0) + 40, 400), opA = V ? 90 : 120, res = P.includes('=') ? 1.55 : 1, pes = nP - 1 + res, cA = (V ? 900 : 1780 - opA * (N.length - nP)) / (V ? 1 : pes), y0 = p.titulo ? p._fin + 40 : 110, cH = V ? (1400 - y0v - opA * (N.length - nP)) / nP : 0; let c = V ? y0v : AN / 2 - (cA * pes + opA * (N.length - nP)) / 2;
  N.forEach((x, i) => { const l = x.op ? opA : V ? cH : cA * (i === N.length - 1 ? res : 1); x.a = l; x.c = c + l / 2; c += l; });
  const hay = N.some(x => x.rotulo) ? 90 : 0, cif = N.some(x => x.cifra) ? 170 : 0, altos = N.filter(x => x.im).map(x => tam(x.im, x.a * 0.88, 960 - y0 - hay - cif)[1]), base = V ? 0 : cif || !altos.length ? 900 : Math.min((y0 + 1040) / 2 + (Math.max(...altos) + hay) / 2, 980);
  const pieza = (x, t) => { const u = pop(t, x.t0), alto = V ? cH - 20 : 900 - y0, r = x.rotulo ? parte(x.rotulo)[0] : '', zr = r ? cabe(r, 62, (V ? 440 : x.a - 30)) : 0;
    if (u <= 0) return ''; const X = V ? AN / 2 : x.c, Y = V ? x.c + cH / 2 - 10 : base;
    const col = color(x.color, luz(bg) > .56 ? C.tacha : C.oro);
    if (V) return (x.im ? fig(x.im, r || x.cifra ? 300 : X, Y, 440, alto, { t, u }) : '') + (x.cifra ? en(x.im ? 760 : X, Y - alto / 2 + 30, u, txt(esc(x.cifra), 0, 0, cabe(x.cifra, 150, x.im ? 480 : 900), { fill: col, borde: ti.borde })) : '') + (r ? en(x.im ? 760 : X, Y - alto / 2 + (x.cifra ? 110 : 20), u, txt(esc(r), 0, 0, zr, { fill: ti.fill, borde: ti.borde })) : '');
    return (x.im ? fig(x.im, X, Y - hay * 0.9, x.a * 0.88, (cif ? alto : 960 - y0) - hay - cif, { t, u }) : '') + (x.cifra ? en(X, x.im ? y0 + 90 : 620, u, txt(esc(x.cifra), 0, 0, cabe(x.cifra, x.im ? 140 : 210, x.a - 20), { fill: col, borde: ti.borde })) : '') + (r ? en(X, Y + 10, u, txt(esc(r), 0, 0, zr, { fill: ti.fill, borde: ti.borde })) : ''); };
  return { dib: () => '', tex: t => N.map(x => x.op ? en(V ? AN / 2 : x.c, V ? x.c + 40 : altos.length && !cif ? base - hay - Math.min(...altos) / 2 + 60 : 660, pop(t, x.t0), txt(esc(x.op), 0, 0, V ? 130 : 190, { fill: ti.fill, borde: ti.borde })) : pieza(x, t)).join('') };
};

// Barras con los valores del guion
T.barras = (p, d, W, ev, bg) => {
  const ti = tinta(bg), B = p.barras.map((b, i) => ({ ...b, t0: cuando(b.en, 0.2 + i * 0.35) })), mx = Math.max(...B.map(b => b.valor)), x0 = V ? 90 : 220, x1 = V ? 990 : 1700, y0 = V ? 1360 : 930, H = V ? 620 : p.titulo ? 500 : 640, cA = (x1 - x0) / B.length;
  B.forEach(b => { ev('aire', b.t0, 0.4); ev('golpe', b.t0 + 0.4, 0.4); });
  return { dib: t => B.map((b, i) => { const h = Math.max(H * b.valor / mx * sal(p01(t, b.t0, 0.55)), 0); return h < 1 ? '' : caja(x0 + cA * (i + 0.16), y0 - h, cA * 0.68, h, color(b.color, i === B.length - 1 ? C.tacha : C.azul), 8, 6); }).join('') + linea2(`M${x0 - 30},${y0}L${x1 + 30},${y0}`, 6, '#fff'),
    tex: t => B.map((b, i) => { const h = H * b.valor / mx * sal(p01(t, b.t0, 0.55)), x = x0 + cA * (i + 0.5), s = b.texto || miles(b.valor); return t < b.t0 ? '' : txt(esc(s), x, y0 - h - 28, cabe(s, 92, cA * 0.95), { fill: ti.fill, borde: ti.borde }) + txt(esc(b.rotulo), x, y0 + 72, cabe(b.rotulo, 52, cA * 0.95), { fill: ti.fill, borde: ti.borde }); }).join('') };
};

// Lista numerada (reglas, causas, lecciones)
T.lista = (p, d, W, ev, bg) => {
  const ti = tinta(bg), q = p.quien && !V, L = p.puntos.map((s, i) => parte(s, 0.2 + i * d * 0.8 / p.puntos.length)), n = L.length, y0 = V ? 640 : p.titulo ? 330 : 200, paso = Math.min((V ? 760 : 960 - y0) / n, V ? 190 : 190), x = V ? 90 : q ? 760 : 260, max = AN - x - 190;
  const z = Math.min(...L.map(([s]) => cabe(s, V ? 92 : 96, max))); L.forEach(([, t0]) => ev('pop', t0, 0.5));
  return { dib: t => (q ? fig(p.quien === true ? 'narrador/senala' : p.quien, 350, AL, 620, 800, { t }) : '') + L.map(([, t0], i) => en(x + 50, y0 + paso * (i + 0.5), pop(t, t0), circ(0, 0, 50, C.oro, 8) + txt(String((p.desde || 1) + i), 0, 25, 70))).join(''),
    tex: t => L.map(([s, t0], i) => { const u = sal(p01(t, t0, 0.25)); return u <= 0 ? '' : g(titulo([[esc(s), -1]], t, { x: 0, y: 0, tam: z, fill: ti.fill, borde: ti.borde, acento: ti.acento, ancla: 'start' }), `translate(${x + 130 + (1 - u) * 60} ${y0 + paso * (i + 0.5) + z * 0.35})`, `opacity="${u}"`); }).join('') };
};

T.libre = () => ({ dib: () => '' }); // solo título y «capas»

// ---------------------------------------------------------------- adornos que admite cualquier plantilla (posiciones de 0 a 1)
function adornos(p, d, ev, bg) {
  const D = [], X = [];
  for (const c of p.capas || []) { const t0 = cuando(c.en, 0), ent = c.entra || 'pop', mv = c.mueve || [0, 0]; suena(ent, ev, t0);
    D.push(t => { const [dx, dy, u] = entrada(ent, t, t0), v = Math.max(t - t0, 0) / d, trote = c.trote ? Math.abs(Math.sin(t * 9 + c.x * 9)) * -8 : 0; return fig(c.im, c.x * AN, c.y * AL, (c.ancho || 1) * AN, (c.alto || 1) * AL, { t, u, dx: dx + mv[0] * AN * v, dy: dy + mv[1] * AL * v + trote, rot: c.rot || 0, voltear: c.voltear }); }); }
  if (p.sello) { const o = typeof p.sello === 'string' ? { texto: p.sello } : p.sello, [s, t0] = parte(o.texto, d * 0.5), x = (o.x ?? (V ? 0.5 : 0.24)) * AN, y = (o.y ?? (V ? 0.32 : 0.42)) * AL, z = cabe(s, o.tam || (V ? 84 : 92), V ? 820 : 900); ev('golpe', t0, 0.7);
    X.push(t => sello(esc(s), x, y, z, t, t0, { ancho: medir(s, z) + z * 0.9, fondo: color(o.color, C.rojo) })); }
  for (const q of p.tachar && !p.fichas ? [].concat(p.tachar) : []) { const o = typeof q === 'object' ? q : { en: q }, t0 = cuando(o.en, d * 0.6); ev('golpe', t0, 0.8); X.push(t => equis((o.x ?? 0.5) * AN, (o.y ?? (V ? 0.58 : 0.64)) * AL, o.r || 160, t, t0, 46)); }
  for (const o of p.circulo ? [].concat(p.circulo) : []) { const t0 = cuando(o.en, d * 0.4), r = o.r || 130; ev('aire', t0, 0.4); const q = `M${o.x * AN + r},${o.y * AL}a${r},${r * 0.9} 0 1 1 -12,-${r * 0.35}`; X.push(t => traza(q, io(p01(t, t0, 0.4)), K, 26) + traza(q, io(p01(t, t0, 0.4)), C.tacha, 15)); }
  for (const o of p.flecha ? [].concat(p.flecha) : []) { const t0 = cuando(o.en, d * 0.4), [a, b] = [o.de, o.a].map(([x, y]) => [x * AN, y * AL]), mx = (a[0] + b[0]) / 2 + (b[1] - a[1]) * 0.2, my = (a[1] + b[1]) / 2 - (b[0] - a[0]) * 0.2; ev('aire', t0, 0.5); X.push(t => flecha(`M${a}Q${mx},${my} ${b}`, io(p01(t, t0, 0.5)), color(o.color, C.tacha), 18, [...b, Math.atan2(b[1] - my, b[0] - mx) * 57.3])); }
  for (const o of p.dice ? [].concat(p.dice) : []) { const [s, t0] = parte(o.texto, d * 0.35), z = cabe(s, o.tam || 64, 620), w = medir(s, z) + 70, x = o.x * AN, y = o.y * AL, lado = o.cola === 'izq' ? -1 : 1; ev('pop', t0, 0.5);
    X.push(t => en(x, y, pop(t, t0, 0.22), tr(`M${lado * w * 0.18},${z * 0.6}L${lado * w * 0.42},${z * 1.5}L${lado * w * 0.36},${z * 0.5}Z`, '#fff', 7) + caja(-w / 2, -z * 0.8, w, z * 1.5, '#fff', 7, z * 0.5) + `<rect x="${lado * w * 0.27 - w * 0.085}" y="${z * 0.5}" width="${w * 0.17}" height="${z * 0.16}" fill="#fff"/>` + txt(esc(s), 0, z * 0.32, z))); }
  if (p.nota) { const z = 34, s = esc(p.nota), ti = tinta(bg); X.push(() => txt(s, AN / 2, AL - (V ? 330 : 24), Math.min(z, cabe(p.nota, z, AN - 120)), { fill: ti.fill, borde: ti.borde, peso: 500 })); }
  return [D, X];
}

// ---------------------------------------------------------------- subtítulos, gancho y capítulos
function subtitulos(palabras) { // shorts: grupos cortos, la palabra actual en color
  const G = []; let a = [];
  const lleno = () => { if (a.length) { G.push(a); a = []; } };
  for (const p of palabras) { const l = a.reduce((n, x) => n + x.w.length + 1, 0); if (a.length >= 4 || l + p.w.length > 20 || (a.length && p.s - a[a.length - 1].e > 0.45)) lleno(); a.push(p); if (/[.?!…:]$/.test(p.w)) lleno(); }
  lleno();
  G.forEach((gr, i) => { gr.s = gr[0].s; gr.e = i + 1 < G.length ? Math.min(G[i + 1][0].s, gr[gr.length - 1].e + 0.5) : gr[gr.length - 1].e + 0.4; const s = gr.map(p => p.w).join(' ').toUpperCase(); gr.z = Math.min(86, 86 * 960 / medir(s, 86)); });
  return t => { const gr = G.find(x => t >= x.s - 0.05 && t < x.e); if (!gr) return ''; let k = gr.findIndex(p => t < p.e); if (k < 0) k = gr.length - 1;
    const s = gr.map((p, i) => `<tspan fill="${i === k ? C.oro : '#fff'}">${esc(p.w.toUpperCase())}</tspan>`).join(' '); return txt(s, AN / 2, 1500, gr.z, { fill: '#fff', borde: K, grosor: gr.z * 0.17 }); };
}
function banda(s, dur) { // gancho de los shorts: franja de color desde el primer fotograma
  let z = 112, L; for (; z > 60; z -= 4) { L = partir(esc(s), z, 900); if (L.length <= 2) break; }
  return t => t > dur ? '' : en(AN / 2, 250, mez(1.12, 1, sal(p01(t, 0, 0.3))), L.map((l, i) => { const w = medir(l, z) + 60; return `<rect x="${-w / 2}" y="${i * z * 1.32}" width="${w}" height="${z * 1.34}" fill="${C.sello || C.rojo}"/>`; }).join('') + L.map((l, i) => txt(l, 0, i * z * 1.32 + z * 1.03, z, { fill: '#fff' })).join(''));
}
const capitulo = (s, dur = 2.8) => { const z = cabe(s, 50, 1100), w = medir(s, z) + 70; return t => { if (t > dur) return ''; const u = sal(p01(t, 0.1, 0.35)) * (1 - io(p01(t, dur - 0.3, 0.3))); return g(`<rect x="0" y="${AL - 118}" width="${w}" height="78" fill="${C.sello || C.rojo}" stroke="${K}" stroke-width="6"/>` + txt(esc(s), 32, AL - 61, z, { fill: '#fff', ancla: 'start' }), `translate(${-(w + 20) * (1 - u) - 6} 0)`); }; };
