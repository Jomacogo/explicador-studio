<script>
  import { onDestroy } from "svelte";
  import { pedir } from "../lib/api.js";
  import { vivo } from "../lib/eventos.svelte.js";
  import { fase, tiempo, tipo } from "../lib/formato.js";
  import Copiar from "./Copiar.svelte";

  let { trabajo } = $props();
  let ahora = $state(Date.now());
  const reloj = setInterval(() => (ahora = Date.now()), 1000);
  onDestroy(() => clearInterval(reloj));

  let detalles = $state(false);
  let registro = $state("");
  let cancelando = $state(false);

  const p = $derived(trabajo.progreso);
  const porcentaje = $derived(p && p.total ? Math.min(100, Math.round((100 * p.hecho) / p.total)) : null);
  // las descargas van en MB: «Bajando 1,2 de 4,1 GB»
  const gb = (mb) => (mb / 1000).toFixed(1).replace(".", ",");
  const bajado = (p) => (p.total >= 1000 ? `${gb(p.hecho)} de ${gb(p.total)} GB` : `${p.hecho} de ${p.total} MB`);
  const queHace = $derived(
    !p ? tipo(trabajo.tipo) : p.fase === "descarga" ? `${fase(p.fase)} ${bajado(p)}` : p.total ? `${fase(p.fase)} ${p.hecho} de ${p.total}` : p.texto ? `${fase(p.fase)}: ${p.texto}` : fase(p.fase),
  );
  // lo que falta, descontando los segundos desde el último aviso del servidor
  const falta = $derived.by(() => {
    if (trabajo.restante_s == null) return null;
    const desde = (ahora - (vivo.recibido[trabajo.id] ?? ahora)) / 1000;
    return trabajo.estado === "corriendo" ? Math.max(0, trabajo.restante_s - desde) : trabajo.restante_s;
  });

  async function verRegistro() {
    detalles = !detalles;
    if (detalles) registro = await pedir("GET", `/api/trabajos/${trabajo.id}/registro`).catch((e) => e.message);
  }
  $effect(() => {
    // con los detalles abiertos, el registro se pone al día con cada avance
    trabajo.progreso;
    if (detalles) pedir("GET", `/api/trabajos/${trabajo.id}/registro`).then((t) => (registro = t)).catch(() => {});
  });

  // el informe se trae en cuanto hay error: así «Copiar informe» copia en el mismo clic
  let informe = $state("");
  $effect(() => {
    if (trabajo.estado === "error" && !informe)
      pedir("GET", `/api/trabajos/${trabajo.id}/informe`).then((t) => (informe = t)).catch(() => {});
  });

  async function cancelar() {
    cancelando = true;
    await pedir("DELETE", `/api/trabajos/${trabajo.id}`).catch(() => {});
    cancelando = false;
  }
</script>

<section class="avance {trabajo.estado}" aria-label="Avance del trabajo">
  {#if trabajo.estado === "en_cola"}
    <div class="entre">
      <div><b>{tipo(trabajo.tipo)}</b> <span class="chico">· En cola (puesto {trabajo.posicion ?? 1})</span></div>
      <span class="falta numeros">{trabajo.estimado_s ? tiempo(trabajo.estimado_s) : ""}</span>
    </div>
    <div class="barra"><i style="width:0%"></i></div>
  {:else if trabajo.estado === "corriendo"}
    <div class="entre">
      <b class="numeros">{queHace}</b>
      <span class="falta numeros" title="Tiempo que falta, más o menos">{falta == null ? "" : `faltan ${tiempo(falta)}`}</span>
    </div>
    <div class="barra viva" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow={porcentaje ?? undefined}>
      <i style="width:{porcentaje ?? 4}%"></i>
    </div>
  {:else if trabajo.estado === "error"}
    <p class="mal"><b>No se pudo terminar.</b> {trabajo.mensaje}</p>
  {:else if trabajo.estado === "pausado"}
    <p class="chico">{trabajo.mensaje}</p>
  {:else if trabajo.estado === "cancelado"}
    <p class="chico">Se canceló. Puedes volver a empezarlo cuando quieras.</p>
  {/if}

  <div class="fila acciones">
    {#if trabajo.estado === "en_cola" || trabajo.estado === "corriendo"}
      <button type="button" class="btn g" onclick={cancelar} disabled={cancelando}>Cancelar</button>
    {/if}
    {#if trabajo.estado === "error"}
      <Copiar etiqueta="Copiar informe" clase="btn g" texto={informe}
        obtener={informe ? null : () => pedir("GET", `/api/trabajos/${trabajo.id}/informe`)} />
    {/if}
    <button type="button" class="enlace" onclick={verRegistro} aria-expanded={detalles}>{detalles ? "Ocultar detalles" : "Ver detalles"}</button>
  </div>
  {#if detalles}
    <pre class="registro">{registro || "…"}</pre>
  {/if}
</section>

<style>
  .avance { background: var(--c2); border: 1px solid var(--l); border-radius: var(--radio); padding: 16px 18px; display: grid; gap: 10px; }
  .avance.corriendo { border-color: rgba(242, 179, 61, 0.45); }
  .avance.error { border-color: rgba(229, 83, 75, 0.55); }
  .falta { font-size: 18px; font-weight: 700; color: var(--o); }
  .barra { height: 10px; background: var(--c3); border-radius: 99px; overflow: hidden; }
  .barra i { display: block; height: 100%; background: var(--o); border-radius: 99px; transition: width 0.6s ease; }
  /* un brillo que recorre la barra: el trabajo sigue vivo aunque el número no cambie */
  .barra.viva i { background: linear-gradient(90deg, var(--o) 0%, #ffd27a 50%, var(--o) 100%) 0 0 / 200% 100%; animation: brillo 2.4s linear infinite; }
  @keyframes brillo { to { background-position: -200% 0; } }
  .mal { color: #f0938d; }
  .acciones { gap: 14px; }
  .registro { margin: 0; max-height: 260px; overflow: auto; background: var(--c); border: 1px solid var(--l); border-radius: var(--radio-chico); padding: 10px 12px; font: 12px/1.45 ui-monospace, Consolas, monospace; color: var(--t2); white-space: pre-wrap; }
</style>
