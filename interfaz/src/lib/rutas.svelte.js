// Rutas por «#»: #/crear, #/crear/<id>, #/crear/<id>/<paso>, #/biblioteca, #/biblioteca/<id>, #/componentes, #/ajustes.
function leer() {
  const h = location.hash.replace(/^#\/?/, "");
  return h ? h.split("/").map(decodeURIComponent) : ["crear"];
}

export const ruta = $state({ partes: leer() });

window.addEventListener("hashchange", () => (ruta.partes = leer()));

export function enlace(...partes) {
  return "#/" + partes.filter((p) => p !== undefined && p !== null).map(encodeURIComponent).join("/");
}

export function ir(...partes) {
  location.hash = enlace(...partes);
}

// cambia la dirección sin dejar una entrada más en «Atrás»
export function reemplazar(...partes) {
  history.replaceState(history.state, "", enlace(...partes));
  ruta.partes = leer();
}
