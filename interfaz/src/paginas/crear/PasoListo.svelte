<script>
  import { onMount } from "svelte";
  import { pedir } from "../../lib/api.js";
  import { enMarcha, lanzarTrabajo } from "../../lib/eventos.svelte.js";
  import { tiempo } from "../../lib/formato.js";
  import { enlace } from "../../lib/rutas.svelte.js";
  import Aviso from "../../componentes/Aviso.svelte";
  import LoQueHizo from "../../componentes/LoQueHizo.svelte";
  import PedirCambio from "../../componentes/PedirCambio.svelte";
  import Avance from "../../componentes/Avance.svelte";

  let { proyecto, trabajo } = $props();
  const base = $derived(`/api/proyectos/${encodeURIComponent(proyecto.id)}`);
  const SUYOS = ["listo", "todo"];

  let miniaturas = $state([]);
  let estimado = $state(null);
  let version = $state(0);
  let error = $state("");

  const ocupado = $derived(enMarcha(trabajo));
  const verAvance = $derived(!!trabajo && SUYOS.includes(trabajo.tipo) && trabajo.estado !== "hecho");
  const listo = $derived(proyecto.estado?.listo === "hecho");

  async function cargar() {
    try {
      miniaturas = await pedir("GET", `${base}/miniaturas`);
      version += 1;
    } catch (e) {
      error = e.message;
    }
  }

  onMount(async () => {
    await cargar();
    estimado = (await pedir("GET", `${base}/estimados`).catch(() => ({}))).listo ?? null;
  });

  $effect(() => {
    if (trabajo && ["hecho", "error"].includes(trabajo.estado)) cargar();
  });

  async function montar() {
    error = "";
    try {
      await lanzarTrabajo(proyecto.id, { tipo: "listo" });
    } catch (e) {
      error = e.message;
    }
  }

  let eligiendo = false;
  async function elegir(evento, archivo) {
    // el segundo clic de un doble clic (detail 2) la volvería a cambiar por la de antes
    if (eligiendo || evento.detail > 1) return;
    eligiendo = true;
    error = "";
    try {
      miniaturas = await pedir("PUT", `${base}/miniatura`, { archivo });
      version += 1;
    } catch (e) {
      error = e.message;
    } finally {
      eligiendo = false;
    }
  }

  function vista(archivo) {
    return `${base}/archivo/${encodeURIComponent(archivo)}?ancho=480&v=${version}`;
  }
</script>

<section class="pila">
  <header>
    <h2>Montar el video</h2>
    <p class="sub">
      {proyecto.opciones?.tipo === "short" ? "Se monta el short, y quedan listos el título, la descripción y las etiquetas para subirlo." : "Se montan el largo y los shorts, y quedan listos el título, la descripción y las etiquetas para subirlos."}
    </p>
  </header>

  {#if verAvance}{#key trabajo.id}<Avance {trabajo} />{/key}{/if}
  {#if error}<Aviso tipo="bad">{error}</Aviso>{/if}
  <LoQueHizo id={proyecto.id} fases={["miniatura", "cambio"]} {trabajo} />

  {#if listo}
    <div class="hecho">
      <Aviso tipo="ok">El video está listo.</Aviso>
      <a class="btn" href={enlace("biblioteca", proyecto.id)}>Ver en la Biblioteca →</a>
    </div>
  {:else if !ocupado}
    <div class="fila">
      <button type="button" class="btn" onclick={montar}>Montar el video</button>
      {#if estimado}<span class="chico numeros">Tarda {tiempo(estimado)} en tu equipo.</span>{/if}
    </div>
  {/if}

  <div class="caja"><PedirCambio id={proyecto.id} {trabajo} /></div>

  {#if miniaturas.length}
    <section class="pila minis">
      <header>
        <h3>Miniatura</h3>
        <p class="sub">La del borde amarillo es la que se usa. Haz clic en otra para cambiarla.</p>
      </header>
      <div class="opciones">
        {#each miniaturas as m, i (m.archivo)}
          <button type="button" class="mini" aria-pressed={i === 0} onclick={(e) => i > 0 && elegir(e, m.archivo)}>
            <img src={vista(m.archivo)} alt="miniatura {i + 1}" />
          </button>
        {/each}
      </div>
    </section>
  {/if}
</section>

<style>
  .hecho { display: grid; gap: 12px; justify-items: start; }
  h3 { font-size: 15px; font-weight: 700; }
  .opciones { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 14px; max-width: 1000px; }
  .mini { position: relative; padding: 0; border: 3px solid transparent; border-radius: 10px; overflow: hidden; cursor: pointer; background: var(--c3); aspect-ratio: 16 / 9; }
  .mini img { width: 100%; height: 100%; object-fit: cover; }
  .mini:hover { border-color: var(--t3); }
  .mini[aria-pressed="true"] { border-color: var(--o); box-shadow: 0 0 0 3px var(--o-fondo); cursor: default; }
  .mini[aria-pressed="true"]::after { content: "✓"; position: absolute; top: 8px; right: 8px; width: 26px; height: 26px; border-radius: 50%;
    background: var(--o); color: var(--tinta-o); font-weight: 900; display: grid; place-items: center; }
</style>
