// Los seis pasos de Crear video, en orden. «tema» queda hecho al crear el proyecto.
export const PASOS = [
  ["tema", "Tema"], ["guion", "Guion"], ["dibujos", "Dibujos"], ["voz", "Voz"], ["revisar", "Revisar"], ["listo", "Listo"],
];

export const hecho = (estado, p) => p === "tema" || estado?.[p] === "hecho";

export function primeroSinHacer(estado) {
  return PASOS.find(([p]) => !hecho(estado, p))?.[0] ?? "listo";
}

export function titulo(p) {
  return PASOS.find(([n]) => n === p)?.[1] ?? p;
}
