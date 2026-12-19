// Lo que todas las pantallas saben del programa: qué falta instalar y si están encendidas las fotos de archivo.
import { pedir } from "./api.js";

export const programa = $state({ estado: null });

export async function refrescar() {
  programa.estado = await pedir("GET", "/api/estado").catch(() => programa.estado);
  return programa.estado;
}

// Lo que falta, como se dice en una frase: «el motor de dibujo y las herramientas del montaje».
export function loQueFalta() {
  const m = programa.estado?.motores;
  if (!m) return "";
  const cosas = [
    !m.imagen && "el motor de dibujo",
    !m.voz && "el motor de voz",
    (!m.ffmpeg || !m.chromium) && "las herramientas del montaje",
  ].filter(Boolean);
  return cosas.length > 1 ? `${cosas.slice(0, -1).join(", ")} y ${cosas.at(-1)}` : (cosas[0] ?? "");
}

export const conFotos = () => programa.estado?.fotos !== false;
