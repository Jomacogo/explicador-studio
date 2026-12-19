// Piezas básicas del montaje: funciones puras que devuelven SVG (mismo tiempo -> mismo dibujo). Los colores y la letra los pone el tema del canal.
const K = '#17130f';
let C = {}, TEMA = {}, AN = 1920, AL = 1080, V = false, MED = {};
// ---------- tiempo
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const p01 = (t, t0, dur) => clamp((t - t0) / dur);
const io = u => u * u * (3 - 2 * u);
const sal = u => 1 - Math.pow(1 - u, 3);
const rebote = u => u <= 0 ? 0 : u >= 1 ? 1 : 1 + 2.4 * Math.pow(u - 1, 3) + 1.4 * Math.pow(u - 1, 2);
const pop = (t, t0, dur = 0.28) => rebote(p01(t, t0, dur));
const mez = (a, b, u) => a + (b - a) * u;
const azar = n => { const x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };

// ---------- básicos
const g = (dentro, tr = '', extra = '') => `<g ${tr ? `transform="${tr}"` : ''} ${extra}>${dentro}</g>`;
const en = (x, y, s, dentro, rot = 0) => s <= 0.001 ? '' : g(dentro, `translate(${x} ${y}) rotate(${rot}) scale(${s})`);
const tr = (d, fill = 'none', w = 6, stroke = K, extra = '') =>
  `<path d="${d}" fill="${fill}" stroke="${stroke}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round" ${extra}/>`;
const circ = (x, y, r, fill = C.blanco, w = 6, stroke = K) => `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" stroke="${stroke}" stroke-width="${w}"/>`;
const elip = (x, y, a, b, fill, w = 6, stroke = K) => `<ellipse cx="${x}" cy="${y}" rx="${a}" ry="${b}" fill="${fill}" stroke="${stroke}" stroke-width="${w}"/>`;
const caja = (x, y, a, b, fill, w = 6, r = 4, stroke = K) => `<rect x="${x}" y="${y}" width="${a}" height="${b}" rx="${r}" fill="${fill}" stroke="${stroke}" stroke-width="${w}"/>`;
const tubo = (d, w, fill) => tr(d, 'none', w + 11) + tr(d, 'none', w, fill);
const poli = pts => 'M' + pts.map(p => p.map(v => v.toFixed(1)).join(',')).join('L');
// línea que se va dibujando (u de 0 a 1)
const traza = (d, u, color, w, extra = '') => u <= 0 ? '' :
  `<path d="${d}" pathLength="1000" stroke-dasharray="1000" stroke-dashoffset="${1000 * (1 - u)}" fill="none" stroke="${color}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round" ${extra}/>`;

// ---------- texto
function txt(s, x, y, tam, o = {}) {
  const { fill = K, borde = null, ancla = 'middle', fuente = TEMA.fuente, peso = TEMA.peso, esp = 0 } = o;
  const b = borde ? `stroke="${borde}" stroke-width="${o.grosor || tam * 0.14}" paint-order="stroke" stroke-linejoin="round"` : '';
  return `<text x="${x}" y="${y}" font-family="${fuente}" font-weight="${peso}" font-size="${tam}" text-anchor="${ancla}" letter-spacing="${esp}" fill="${fill}" ${b}>${s}</text>`;
}
// título en líneas: [[texto, cuándo aparece], ...]; *palabra* sale en el color de acento
function titulo(lineas, t, o = {}) {
  const { x = 960, y = 120, tam = 92, fill = K, borde = null, acento = C.tacha, ancla = 'middle', salto = 1.16 } = o;
  return lineas.map(([s, t0], i) => {
    const u = pop(t, t0, 0.22);
    if (u <= 0) return '';
    const yy = y + i * tam * salto;
    const marcado = s.replace(/\*([^*]+)\*/g, `<tspan fill="${acento}">$1</tspan>`);
    return en(x, yy, mez(0.8, 1, u), txt(marcado, 0, 0, tam, { fill, borde, ancla }));
  }).join('');
}
const equis = (x, y, r, t, t0, w = 30) => traza(`M${x - r},${y - r}L${x + r},${y + r}`, sal(p01(t, t0, 0.12)), C.tacha, w) +
  traza(`M${x + r},${y - r}L${x - r},${y + r}`, sal(p01(t, t0 + 0.12, 0.12)), C.tacha, w);
const sello = (s, x, y, tam, t, t0, o = {}) => {
  const u = p01(t, t0, 0.16); if (u <= 0) return '';
  const ancho = (o.ancho || s.length * tam * 0.5 + tam * 0.9), alto = tam * 1.5;
  return g(caja(-ancho / 2, -alto / 2, ancho, alto, o.fondo || C.rojo, 7, 10) + txt(s, 0, tam * 0.36, tam, { fill: o.fill || '#fff' }),
    `translate(${x} ${y}) rotate(${o.rot ?? -3}) scale(${mez(1.9, 1, sal(u))})`, `opacity="${clamp(u * 3)}"`);
};
function flecha(d, u, color, w, punta) { // punta: [x, y, ángulo en grados]
  return traza(d, u, K, w + 12) + traza(d, u, color, w) +
    (u > 0.97 ? g(tr(`M0,0L${-w * 2.4},${-w * 1.7}L${-w * 2.4},${w * 1.7}Z`, color, 6), `translate(${punta[0]} ${punta[1]}) rotate(${punta[2]})`) : '');
}
