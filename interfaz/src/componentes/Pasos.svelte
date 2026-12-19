<script>
  import { enlace } from "../lib/rutas.svelte.js";
  import { PASOS, hecho as hechoEn, primeroSinHacer } from "../lib/pasos.js";

  // estado: {guion, dibujos, voz, revisar, listo} de GET /api/proyectos/{id}; actual: el paso a la vista
  let { id, estado, actual } = $props();

  const hecho = (p) => hechoEn(estado, p);
  // se puede ir a los pasos hechos y al primero sin hacer
  const primero = $derived(primeroSinHacer(estado));
</script>

<nav aria-label="Pasos del video">
  <ol>
    {#each PASOS as [p, titulo], i (p)}
      {@const h = hecho(p)}
      <li>
        {#if p === actual}
          <span class="paso actual" aria-current="step">{i + 1} {titulo}</span>
        {:else if p !== "tema" && (h || p === primero)}
          <a class="paso" class:hecho={h} href={enlace("crear", id, p)}>{h ? "✓" : i + 1} {titulo}</a>
        {:else}
          <span class="paso" class:hecho={h} title={p === "tema" ? "El tema queda fijo al crear el video" : undefined}>{h ? "✓" : i + 1} {titulo}</span>
        {/if}
      </li>
    {/each}
  </ol>
</nav>

<style>
  ol { list-style: none; margin: 0; padding: 0; display: flex; gap: 6px; flex-wrap: wrap; }
  .paso { display: inline-block; padding: 6px 13px; border-radius: 99px; background: var(--c2); color: var(--t2); border: 1px solid var(--l); font-size: 13px; text-decoration: none; }
  a.paso:hover { border-color: var(--t3); color: var(--t); }
  .hecho { color: var(--ok); border-color: rgba(76, 195, 138, 0.4); }
  .actual { background: var(--o); color: var(--tinta-o); font-weight: 700; border-color: var(--o); }
</style>
