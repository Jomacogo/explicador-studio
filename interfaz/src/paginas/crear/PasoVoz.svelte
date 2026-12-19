<script>
  import { onMount } from "svelte";
  import { pedir } from "../../lib/api.js";
  import { enMarcha, lanzarTrabajo } from "../../lib/eventos.svelte.js";
  import { tiempo } from "../../lib/formato.js";
  import { ir } from "../../lib/rutas.svelte.js";
  import Aviso from "../../componentes/Aviso.svelte";
  import Avance from "../../componentes/Avance.svelte";

  let { proyecto, trabajo } = $props();
  const SUYOS = ["voz", "todo"];

  let estimado = $state(null);
  let error = $state("");

  const ocupado = $derived(enMarcha(trabajo));
  const verAvance = $derived(!!trabajo && SUYOS.includes(trabajo.tipo) && trabajo.estado !== "hecho");
  const hecha = $derived(proyecto.estado?.voz === "hecho");

  onMount(async () => {
    estimado = (await pedir("GET", `/api/proyectos/${encodeURIComponent(proyecto.id)}/estimados`).catch(() => ({}))).voz ?? null;
  });

  async function grabar() {
    error = "";
    try {
      await lanzarTrabajo(proyecto.id, { tipo: "voz" });
    } catch (e) {
      error = e.message;
    }
  }
</script>

<section class="pila">
  <header>
    <h2>La voz</h2>
    <p class="sub">Se graba párrafo por párrafo con la voz del estilo. Si después cambias un texto, solo se vuelve a grabar ese párrafo.</p>
  </header>

  {#if verAvance}{#key trabajo.id}<Avance {trabajo} />{/key}{/if}
  {#if error}<Aviso tipo="bad">{error}</Aviso>{/if}

  {#if hecha}
    <Aviso tipo="ok">La voz está grabada.</Aviso>
  {:else if !ocupado}
    <div class="fila">
      <button type="button" class="btn" onclick={grabar}>Grabar la voz</button>
      {#if estimado}<span class="chico numeros">Tarda {tiempo(estimado)} en tu equipo.</span>{/if}
    </div>
  {/if}

  <div class="fila final">
    <button type="button" class="btn" class:g={!hecha} disabled={!hecha} onclick={() => ir("crear", proyecto.id, "revisar")}>Seguir con la revisión →</button>
  </div>
</section>

<style>
  .final { padding-top: 14px; border-top: 1px solid var(--l); }
</style>
