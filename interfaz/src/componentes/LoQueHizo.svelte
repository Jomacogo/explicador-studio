<script>
  // «Lo que hizo Claude» en un paso: las notas de trabajo/claude/hecho.json de esas fases, las últimas primero a la vista.
  import { pedir } from "../lib/api.js";

  let { id, fases, trabajo = null } = $props();
  const VISIBLES = 4;

  let hecho = $state([]);
  let todo = $state(false);

  // se vuelve a leer cuando un trabajo del video empieza, cambia de fase o termina
  $effect(() => {
    const pid = id;
    trabajo?.id;
    trabajo?.estado;
    trabajo?.progreso?.fase;
    pedir("GET", `/api/proyectos/${encodeURIComponent(pid)}/claude`).then((d) => (hecho = d.hecho ?? [])).catch(() => {});
  });

  const suyos = $derived(hecho.filter((h) => fases.includes(h.fase)));
  const vista = $derived(todo ? suyos : suyos.slice(-VISIBLES));
</script>

{#if suyos.length}
  <section class="hizo" aria-labelledby="hizo-{fases.join('-')}">
    <h3 id="hizo-{fases.join('-')}">Lo que hizo Claude</h3>
    <ul>
      {#each vista as h, i (h.cuando + i)}<li>{h.texto}</li>{/each}
    </ul>
    {#if suyos.length > VISIBLES}
      <button type="button" class="enlace" onclick={() => (todo = !todo)} aria-expanded={todo}>
        {todo ? "Ver solo lo último" : `Ver las ${suyos.length} notas`}
      </button>
    {/if}
  </section>
{/if}

<style>
  .hizo { display: grid; gap: 6px; justify-items: start; padding: 12px 14px; border-radius: var(--radio); background: var(--c2);
    border: 1px solid var(--l); }
  h3 { font-size: 13px; font-weight: 700; color: var(--t2); }
  ul { margin: 0; padding-left: 18px; display: grid; gap: 3px; max-width: 80ch; }
  li::marker { color: var(--o); }
</style>
