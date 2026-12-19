// Hablar con el servidor local. Toda respuesta que no sea 2xx se vuelve un Error con el mensaje del servidor.
export async function pedir(metodo, ruta, cuerpo) {
  let r;
  try {
    r = await fetch(ruta, {
      method: metodo,
      credentials: "same-origin",
      headers: cuerpo === undefined ? {} : { "Content-Type": "application/json" },
      body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo),
    });
  } catch {
    throw new Error("No se pudo hablar con el programa. ¿Sigue abierto?");
  }
  const tipo = r.headers.get("content-type") || "";
  const datos = tipo.includes("json") ? await r.json() : await r.text();
  if (!r.ok) {
    const mensaje =
      (datos && typeof datos === "object" && datos.mensaje) ||
      (datos && typeof datos === "object" && datos.detail && "Faltan datos o no son válidos.") ||
      "No se pudo hablar con el programa";
    const e = new Error(mensaje);
    e.estado = r.status;
    throw e;
  }
  return datos;
}
