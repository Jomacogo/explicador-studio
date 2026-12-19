// Trabajos en vivo: un EventSource a /api/eventos que se reconecta solo, y el aviso del sistema al terminar.
import { pedir } from "./api.js";
import { que } from "./formato.js";

export const vivo = $state({ trabajos: {}, recibido: {}, conectado: false });
const oyentes = new Set();
let fuente = null;

function poner(t) {
  const antes = vivo.trabajos[t.id];
  vivo.trabajos[t.id] = t;
  vivo.recibido[t.id] = Date.now();
  for (const f of oyentes) f(t, antes);
}

export function conectar() {
  if (fuente) return;
  oyentes.add(avisar);
  fuente = new EventSource("/api/eventos");
  fuente.onopen = () => (vivo.conectado = true);
  fuente.onerror = () => (vivo.conectado = false);
  fuente.onmessage = (e) => {
    const d = JSON.parse(e.data);
    if (d.tipo === "lista") {
      for (const t of d.trabajos) poner(t);
    } else if (d.tipo === "trabajo") {
      poner(d.trabajo);
    }
  };
}

const VIVOS = ["en_cola", "corriendo"];

// El trabajo que importa de un video: el que está en marcha o, si no, el último.
export function trabajoDe(proyecto) {
  const suyos = Object.values(vivo.trabajos).filter((t) => t.proyecto === proyecto);
  return suyos.find((t) => VIVOS.includes(t.estado)) ?? suyos.at(-1) ?? null;
}

export function enMarcha(t) {
  return !!t && VIVOS.includes(t.estado);
}

// f(trabajo, antes) en cada cambio; devuelve la función para dejar de escuchar.
export function alCambiar(f) {
  oyentes.add(f);
  return () => oyentes.delete(f);
}

// --- aviso al terminar ----------------------------------------------------------------------

const temas = {};

export function recordarTema(proyecto, tema) {
  if (proyecto && tema) temas[proyecto] = tema;
}

function avisar(t, antes) {
  if (!antes || antes.estado === t.estado || !["hecho", "error", "pausado"].includes(t.estado)) return;
  if (document.visibilityState === "visible") return;
  if (!("Notification" in window) || Notification.permission !== "granted") return;
  const tema = temas[t.proyecto] ?? t.proyecto;
  const de = tema ? ` de «${tema}»` : ""; // instalar no es de ningún video
  const body =
    t.estado === "hecho" ? `Terminó: ${que(t.tipo)}${de}`
    : t.estado === "pausado" ? `En pausa: se acabó la cuota de Claude («${tema}»)`
    : `No se pudo terminar: ${que(t.tipo)}${de}`;
  try {
    new Notification("Explicador Studio", { body });
  } catch {
    // sin avisos del sistema: la pantalla ya lo muestra
  }
}

// El permiso de avisos se pide la primera vez que se lanza un trabajo (tiene que ser durante el clic).
function pedirPermisoAvisos() {
  try {
    if ("Notification" in window && Notification.permission === "default") Notification.requestPermission();
  } catch {
    // navegador sin avisos
  }
}

export function lanzarTrabajo(proyecto, cuerpo) {
  pedirPermisoAvisos();
  return pedir("POST", `/api/proyectos/${encodeURIComponent(proyecto)}/trabajos`, cuerpo);
}
