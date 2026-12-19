// Qué cambia en cada nivel, en palabras. Lo usan Componentes y Ajustes.
export const DIBUJOS = {
  completa: ["Completa", "El modelo entero y dos opciones por dibujo para elegir."],
  media: ["Media", "El mismo modelo, comprimido para que quepa en menos memoria: puede perder algo de detalle."],
  liviana: ["Liviana", "Más comprimido, una sola opción por dibujo y hasta 15 dibujos por video; lo demás se arma con mapas y plantillas."],
};

export const VOCES = {
  grande: ["Grande", "La que mejor imita la voz de cada estilo. Pide una tarjeta de 8 GB o más."],
  pequena: ["Pequeña", "Cabe en tarjetas de 4 GB. Puede sonar algo menos natural."],
};

// 17_240_000_000 → "17 GB"; 350_000_000 → "350 MB"
export function peso(bytes) {
  if (bytes == null) return "";
  const gb = bytes / 1e9;
  if (gb < 1) return `${Math.round(bytes / 1e6)} MB`;
  return `${gb < 10 ? gb.toFixed(1).replace(".", ",").replace(",0", "") : Math.round(gb)} GB`;
}

// memoria en MiB → "8 GB", como la anuncian las tiendas
export const memoria = (mb) => `${Math.max(1, Math.round(mb / 1024))} GB`;
