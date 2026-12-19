const MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

// 492 → "8:12"; 3725 → "1:02:05"
export function duracion(s) {
  if (s == null || !isFinite(s)) return "";
  s = Math.round(s);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), seg = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${seg}` : `${m}:${seg}`;
}

// 1500 → "≈ 25 min"; 3900 → "≈ 1 h 5 min"
export function tiempo(s) {
  if (s == null || !isFinite(s)) return "";
  const min = Math.max(1, Math.round(s / 60));
  if (min < 60) return `≈ ${min} min`;
  const h = Math.floor(min / 60), m = min % 60;
  return m ? `≈ ${h} h ${m} min` : `≈ ${h} h`;
}

// Para «Tarda …»: 2400 → "unos 40 min"; 5100 → "unas 1 h 25 min"; 7200 → "unas 2 h"
export function tardanza(s) {
  if (s == null || !isFinite(s)) return "";
  const min = Math.max(1, Math.round(s / 60));
  if (min < 60) return `unos ${min} min`;
  const h = Math.floor(min / 60), m = min % 60;
  return m ? `unas ${h} h ${m} min` : `unas ${h} h`;
}

// "2026-12-16" → "16-dic"
export function fecha(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || "");
  return m ? `${Number(m[3])}-${MESES[Number(m[2]) - 1]}` : "";
}

const FASES = {
  tema: "Claude elige el tema",
  guion: "Claude escribe el guion",
  elegir: "Claude elige dibujos y miniatura",
  revisar: "Revisando el video",
  cambio: "Claude hace tu cambio",
  dibujos: "Dibujando",
  miniatura: "Haciendo las miniaturas",
  voz: "Grabando la voz",
  montaje: "Montando el video",
  descarga: "Bajando",
};

export function fase(f) {
  return FASES[f] ?? "Trabajando";
}

const TIPOS = {
  dibujos: "Haciendo los dibujos",
  otros: "Pidiendo otros dibujos",
  voz: "Grabando la voz",
  revisar: "Haciendo las capturas",
  listo: "Montando el video",
  todo: "Haciendo todo el video",
  auto: "Haciendo el video con Claude",
  cambio: "Claude hace tu cambio",
  sacar_shorts: "Sacando shorts del video",
  instalar: "Instalando",
};

export function tipo(t) {
  return TIPOS[t] ?? "Trabajando";
}

// Para el aviso al terminar: «los dibujos», «la voz»…
const QUE = {
  dibujos: "los dibujos",
  otros: "los dibujos nuevos",
  voz: "la voz",
  revisar: "las capturas",
  listo: "el video",
  todo: "el video completo",
  auto: "el video con Claude",
  cambio: "el cambio que pediste",
  sacar_shorts: "los shorts nuevos",
  instalar: "la instalación",
};

export function que(t) {
  return QUE[t] ?? "el trabajo";
}
