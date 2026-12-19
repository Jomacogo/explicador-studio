<script>
  // Una fila de Componentes: qué es, cómo está, y el avance mientras se instala.
  import { pedir } from "../lib/api.js";
  import { enMarcha, vivo } from "../lib/eventos.svelte.js";
  import Avance from "./Avance.svelte";

  let { que, titulo, descripcion, datos, carpeta = null, instalable = true, etiqueta = "Instalar", pendiente = "Falta", alCambiar = () => {}, children = null } = $props();

  let error = $state("");
  let pidiendo = $state(false);
  let conCarpeta = $state(false);
  let ruta = $state("");
  const id = $props.id();

  // la última instalación de este motor: en marcha, o la que falló
  const trabajo = $derived(Object.values(vivo.trabajos).filter((t) => t.tipo === "instalar" && t.que === que).at(-1) ?? null);
  const instalando = $derived(enMarcha(trabajo));

  async function instalar(extra = {}) {
    error = "";
    pidiendo = true;
    try {
      await pedir("POST", "/api/componentes/instalar", { que, ...extra });
      conCarpeta = false;
      alCambiar();
    } catch (e) {
      error = e.message;
    } finally {
      pidiendo = false;
    }
  }

  async function buscar() {
    error = "";
    try {
      ruta = (await pedir("POST", "/api/componentes/buscar-carpeta")).carpeta ?? ruta;
    } catch (e) {
      error = e.message;
    }
  }
</script>

<section class="motor" aria-labelledby={id}>
  <header class="cabeza">
    <div>
      <h2 {id}>{titulo}</h2>
      <p class="chico">{descripcion}</p>
    </div>
    {#if instalando}
      <span class="pildora o">Instalando</span>
    {:else if datos.estado === "listo"}
      <span class="pildora ok">Listo</span>
    {:else}
      <span class="pildora">{pendiente}</span>
    {/if}
  </header>

  {#if instalando || (trabajo?.estado === "error" && datos.estado !== "listo")}
    <Avance {trabajo} />
  {/if}

  {#if !instalando && datos.estado !== "listo" && instalable}
    <div class="fila">
      <button type="button" class="btn g" onclick={() => instalar()} disabled={pidiendo}>{etiqueta}</button>
      {#if carpeta}
        <button type="button" class="enlace" aria-expanded={conCarpeta} onclick={() => (conCarpeta = !conCarpeta)}>Ya tengo los modelos</button>
      {/if}
    </div>
    {#if conCarpeta}
      <div class="carpeta">
        <p class="chico">{carpeta.ayuda}</p>
        <div class="ruta">
          <label class="campo">
            <span>Carpeta de los modelos</span>
            <input type="text" bind:value={ruta} spellcheck="false" placeholder={carpeta.ejemplo} />
          </label>
          <button type="button" class="btn g" onclick={buscar}>Buscar…</button>
          <button type="button" class="btn g" onclick={() => instalar({ [carpeta.campo]: ruta.trim() })} disabled={pidiendo || !ruta.trim()}>Usar esta carpeta</button>
        </div>
      </div>
    {/if}
  {/if}
  {#if error}<p class="mal" role="alert">{error}</p>{/if}
  {@render children?.()}
</section>

<style>
  .motor { display: grid; gap: 12px; padding: 18px 0; border-top: 1px solid var(--l); }
  .cabeza { display: flex; gap: 12px; align-items: flex-start; justify-content: space-between; }
  .cabeza .chico { margin-top: 3px; max-width: 70ch; }
  .pildora { flex: none; }
  .carpeta { display: grid; gap: 8px; }
  .ruta { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; }
  .ruta .campo { flex: 1 1 300px; min-width: 0; }
  .mal { color: #f0938d; }
  .motor :global(.mal) { overflow-wrap: anywhere; }
</style>
