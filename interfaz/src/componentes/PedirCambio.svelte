<script>
  // «Pedirle un cambio a Claude»: de todo el video o de un plano (bloque y n). Claude cambia el guion y lo cambiado
  // queda por rehacer: «Rehacer lo que cambió» lanza el trabajo con Claude, que solo rehace eso.
  import { onMount } from "svelte";
  import { pedir } from "../lib/api.js";
  import { enMarcha, lanzarTrabajo } from "../lib/eventos.svelte.js";
  import Avance from "./Avance.svelte";

  let { id, bloque = null, n = null, trabajo = null } = $props();

  let pedido = $state("");
  let claude = $state(null);
  let mio = $state(null); // el trabajo «cambio» pedido desde esta caja
  let resumen = $state(null);
  let error = $state("");
  let enviando = $state(false);

  onMount(async () => {
    claude = await pedir("GET", "/api/claude/estado").catch((e) => ({ listo: false, mensaje: e.message }));
  });

  const suyo = $derived(trabajo && trabajo.id === mio ? trabajo : null);
  const corriendo = $derived(enMarcha(suyo));
  const ocupado = $derived(enMarcha(trabajo));
  const apagada = $derived(!claude?.listo);

  $effect(() => {
    if (suyo?.estado !== "hecho") return;
    pedir("GET", `/api/proyectos/${encodeURIComponent(id)}/claude`)
      .then((d) => (resumen = d.ultimo_cambio?.resumen || "hizo lo que pediste."))
      .catch(() => (resumen = "hizo lo que pediste."));
  });

  async function enviar(ev) {
    ev.preventDefault();
    error = "";
    if (!pedido.trim()) {
      error = "Escribe qué quieres cambiar.";
      return;
    }
    enviando = true;
    try {
      const t = await pedir("POST", `/api/proyectos/${encodeURIComponent(id)}/claude/cambio`, { pedido: pedido.trim(), bloque, n });
      mio = t.id;
      resumen = null;
      pedido = "";
    } catch (e) {
      error = e.message;
    } finally {
      enviando = false;
    }
  }

  async function rehacer() {
    error = "";
    try {
      await lanzarTrabajo(id, { tipo: "auto" });
      mio = null;
      resumen = null;
    } catch (e) {
      error = e.message;
    }
  }
</script>

<form class="pedir" onsubmit={enviar} novalidate>
  <label class="campo">
    <span>Pedirle un cambio a Claude</span>
    <textarea rows="2" bind:value={pedido} maxlength="2000" disabled={apagada || corriendo}
      placeholder={bloque ? "Por ejemplo: que diga que la casa era roja" : "Por ejemplo: que el gancho del primer short sea más misterioso"}></textarea>
  </label>
  {#if claude && !claude.listo}<p class="mal">{claude.mensaje}</p>{/if}
  <div class="fila">
    <button type="submit" class="btn g" disabled={apagada || ocupado || enviando}>Pedirle a Claude</button>
    <span class="chico">Claude cambia el guion; después rehaces solo lo que cambió.</span>
  </div>
  {#if corriendo}{#key suyo.id}<Avance trabajo={suyo} />{/key}{/if}
  {#if suyo && ["error", "pausado"].includes(suyo.estado)}<p class="mal">{suyo.mensaje}</p>{/if}
  {#if resumen}
    <div class="listo" role="status">
      <p>Claude cambió: {resumen}</p>
      <button type="button" class="btn" onclick={rehacer} disabled={ocupado}>Rehacer lo que cambió</button>
    </div>
  {/if}
  {#if error}<p class="mal" role="alert">{error}</p>{/if}
</form>

<style>
  .pedir { display: grid; gap: 8px; }
  textarea { resize: vertical; }
  textarea:disabled { opacity: 0.55; cursor: not-allowed; }
  .mal { color: #f0938d; }
  .listo { display: flex; flex-wrap: wrap; gap: 10px 14px; align-items: center; padding: 10px 12px; border-radius: var(--radio-chico);
    background: var(--ok-fondo); }
  .listo p { color: var(--t); }
</style>
