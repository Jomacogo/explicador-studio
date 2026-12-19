<script>
  // En la Biblioteca: Claude saca shorts nuevos de un largo terminado. `sacar` viene en el detalle del video.
  import { pedir } from "../lib/api.js";
  import { enMarcha, trabajoDe } from "../lib/eventos.svelte.js";
  import { tardanza } from "../lib/formato.js";
  import { enlace } from "../lib/rutas.svelte.js";
  import Avance from "./Avance.svelte";

  let { id, sacar } = $props();

  let cuantos = $state(1);
  let mio = $state(null); // el trabajo pedido desde aquí (para decir cuántos salieron)
  let error = $state("");
  let enviando = $state(false);

  const trabajo = $derived(trabajoDe(id));
  const suyo = $derived(trabajo?.tipo === "sacar_shorts" ? trabajo : null);
  const ocupado = $derived(enMarcha(trabajo));
  const opciones = $derived(Array.from({ length: sacar.hasta }, (_, k) => k + 1));
  const elegidos = $derived(Math.min(cuantos, sacar.hasta || 1));
  const listo = $derived(suyo?.estado === "hecho" && suyo.id === mio?.id);

  async function pedirlos() {
    error = "";
    enviando = true;
    try {
      const n = elegidos;
      const t = await pedir("POST", `/api/proyectos/${encodeURIComponent(id)}/claude/sacar-shorts`, { cuantos: n });
      mio = { id: t.id, n };
    } catch (e) {
      error = e.message;
    } finally {
      enviando = false;
    }
  }
</script>

{#if sacar.puede || sacar.a_medias || sacar.aviso || suyo}
  <section class="sacar" aria-labelledby="sacar-titulo">
    <h3 id="sacar-titulo">Sacar shorts</h3>
    {#if listo}
      <p class="bien" role="status">Listo: {mio.n === 1 ? "1 short nuevo" : `${mio.n} shorts nuevos`} en este video.</p>
    {/if}
    {#if suyo && suyo.estado !== "hecho" && !(suyo.estado === "cancelado" && sacar.puede)}{#key suyo.id}<Avance trabajo={suyo} />{/key}{/if}
    {#if sacar.a_medias && !ocupado}
      <p class="chico">Hay shorts nuevos a medias. El video largo no cambió.</p>
      <div><a class="btn g" href={enlace("crear", id)}>Terminarlos en Crear video</a></div>
    {:else if sacar.puede && !enMarcha(suyo)}
      <p class="chico">Claude escoge los mejores momentos de este video y escribe shorts nuevos. El largo y los shorts que ya tienes no cambian.</p>
      <div class="fila">
        <label class="cuantos"><span>Cuántos</span>
          <select bind:value={cuantos}>{#each opciones as n (n)}<option value={n}>{n}</option>{/each}</select>
        </label>
        <button type="button" class="btn" onclick={pedirlos} disabled={ocupado || enviando}>Sacar shorts</button>
      </div>
      <p class="chico numeros">Tarda {tardanza(sacar.segundos[elegidos - 1])} en este equipo. Usa parte de la cuota de tu plan de Claude.</p>
    {/if}
    {#if sacar.aviso && !ocupado}<p class="chico">{sacar.aviso}</p>{/if}
    {#if error}<p class="mal" role="alert">{error}</p>{/if}
  </section>
{/if}

<style>
  .sacar { display: grid; gap: 10px; padding-top: 12px; border-top: 1px solid var(--l); }
  h3 { font-size: 13.5px; font-weight: 700; color: var(--t2); }
  .cuantos { display: inline-flex; align-items: center; gap: 8px; font-size: 12.5px; font-weight: 600; color: var(--t2); }
  select { background: var(--c); border: 1px solid var(--l); border-radius: var(--radio-chico); padding: 7px 10px; }
  select:focus { outline: none; border-color: var(--o); box-shadow: 0 0 0 3px var(--o-fondo); }
  .bien { color: var(--ok); font-weight: 600; }
  .mal { color: #f0938d; }
</style>
