<script>
  import { onMount } from "svelte";
  import { pedir } from "../lib/api.js";
  import { alCambiar, enMarcha, trabajoDe } from "../lib/eventos.svelte.js";
  import { duracion, fase, fecha } from "../lib/formato.js";
  import { enlace } from "../lib/rutas.svelte.js";
  import Aviso from "../componentes/Aviso.svelte";
  import BibliotecaDetalle from "./BibliotecaDetalle.svelte";

  let { id = null } = $props();

  let lista = $state(null);
  let estilos = $state([]);
  let filtro = $state("todos"); // todos | largos | shorts | estilo:<nombre>
  let error = $state("");
  let errorAbrir = $state("");

  async function cargar() {
    try {
      lista = await pedir("GET", "/api/biblioteca");
      error = "";
    } catch (e) {
      error = e.message;
    }
  }

  onMount(() => {
    cargar();
    pedir("GET", "/api/estilos").then((e) => (estilos = e)).catch(() => {});
    // al volver a la ventana (por ejemplo, después de mover archivos) la lista se pide de nuevo
    const alVolver = () => document.visibilityState === "visible" && cargar();
    window.addEventListener("focus", cargar);
    document.addEventListener("visibilitychange", alVolver);
    const dejar = alCambiar((t, antes) => {
      if (t.estado !== antes?.estado && !enMarcha(t)) cargar();
    });
    return () => {
      window.removeEventListener("focus", cargar);
      document.removeEventListener("visibilitychange", alVolver);
      dejar();
    };
  });

  const presentes = $derived([...new Set((lista ?? []).map((v) => v.estilo).filter(Boolean))]);
  const tituloEstilo = (n) => estilos.find((e) => e.nombre === n)?.titulo ?? n;
  const visibles = $derived(
    (lista ?? []).filter((v) =>
      filtro === "todos" ? true
      : filtro === "largos" ? v.tipo === "largo"
      : filtro === "shorts" ? v.tipo === "short"
      : v.estilo === filtro.slice(7),
    ),
  );

  // lo que se está haciendo: en vivo si el trabajo está en marcha
  function haciendose(v) {
    const t = trabajoDe(v.id);
    if (enMarcha(t)) {
      const p = t.progreso;
      return { porcentaje: p && p.total ? Math.round((100 * p.hecho) / p.total) : 0, fase: p?.fase ?? t.tipo };
    }
    return v.haciendose;
  }

  function meta(v) {
    const partes = [];
    if (v.tipo === "largo") partes.push("Largo");
    else if (v.tipo === "short") partes.push(v.shorts > 1 ? `${v.shorts} shorts` : "Short");
    if (v.duracion) partes.push(duracion(v.duracion));
    if (v.fecha) partes.push(fecha(v.fecha));
    if (v.tipo === "largo" && v.shorts) partes.push(`+ ${v.shorts} ${v.shorts === 1 ? "short" : "shorts"}`);
    return partes.join(" · ");
  }

  async function abrirVideos() {
    errorAbrir = "";
    try {
      await pedir("POST", "/api/abrir", { que: "videos" });
    } catch (e) {
      errorAbrir = e.message;
    }
  }

  const FILTROS = [["todos", "Todos"], ["largos", "Largos"], ["shorts", "Shorts"]];
</script>

<div class="biblioteca" class:con-detalle={!!id}>
  <section class="lista">
    <header class="entre">
      <h1>Mis videos</h1>
      <button type="button" class="btn g" onclick={abrirVideos}>📁 Abrir la carpeta de videos</button>
    </header>
    {#if errorAbrir}<Aviso tipo="bad">{errorAbrir}</Aviso>{/if}
    {#if error}<Aviso tipo="bad">{error}</Aviso>{/if}

    {#if lista && lista.length}
      <div class="filtros" role="group" aria-label="Filtrar">
        {#each FILTROS as [f, t] (f)}
          <button type="button" class="pildora" aria-pressed={filtro === f} onclick={() => (filtro = f)}>{t}</button>
        {/each}
        {#each presentes as e (e)}
          <button type="button" class="pildora" aria-pressed={filtro === `estilo:${e}`} onclick={() => (filtro = `estilo:${e}`)}>{tituloEstilo(e)}</button>
        {/each}
      </div>

      <ul class="tarjetas">
        {#each visibles as v (v.id)}
          {@const h = haciendose(v)}
          <li>
            <a class="tarjeta" class:elegida={v.id === id} href={enlace("biblioteca", v.id)} aria-current={v.id === id ? "true" : undefined}>
              <span class="mini">
                {#if v.miniatura}
                  <img src="/api/proyectos/{encodeURIComponent(v.id)}/archivo/miniatura.png?ancho=480" alt="" loading="lazy" />
                {/if}
                {#if h}<span class="haciendo numeros">⏳ {h.porcentaje} %</span>{/if}
              </span>
              <span class="titulo">{v.titulo}</span>
              {#if h}
                <small class="vivo">Haciéndose: {fase(h.fase).toLowerCase()}</small>
              {:else if v.tipo}
                <small class="chico numeros">{meta(v)}</small>
              {:else}
                <small class="chico">Sin montar todavía</small>
              {/if}
            </a>
          </li>
        {:else}
          <li class="chico">No hay videos con este filtro.</li>
        {/each}
      </ul>
    {:else if lista}
      <div class="caja vacio">
        <p>Todavía no hay videos. Crea el primero en Crear video.</p>
        <div><a class="btn" href={enlace("crear")}>Crear video</a></div>
      </div>
    {:else}
      <p class="chico">Cargando…</p>
    {/if}
  </section>

  {#if id}
    {#key id}<BibliotecaDetalle {id} />{/key}
  {/if}
</div>

<style>
  .biblioteca { display: grid; gap: 24px; align-items: start; }
  .biblioteca.con-detalle { grid-template-columns: minmax(0, 1.25fr) minmax(320px, 1fr); }
  .lista { display: grid; gap: 14px; align-content: start; }
  .filtros { display: flex; gap: 6px; flex-wrap: wrap; }
  .filtros .pildora { cursor: pointer; border: 1px solid transparent; font-size: 12.5px; padding: 4px 12px; }
  .filtros .pildora:hover { color: var(--t); }
  .filtros .pildora[aria-pressed="true"] { background: var(--o-fondo); color: var(--o); border-color: rgba(242, 179, 61, 0.35); }
  .tarjetas { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 16px; }
  .tarjeta { display: grid; gap: 5px; text-decoration: none; border-radius: 10px; padding: 6px; margin: -6px; }
  .tarjeta:hover .mini { border-color: var(--t3); }
  .mini { position: relative; display: grid; place-items: center; aspect-ratio: 16 / 9; border-radius: 8px; overflow: hidden;
    background: linear-gradient(135deg, var(--c3), #22262e); border: 2px solid transparent; }
  .elegida .mini { border-color: var(--o); box-shadow: 0 0 0 3px var(--o-fondo); }
  .mini img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .haciendo { position: relative; font-weight: 800; font-size: 18px; color: #fff; text-shadow: 0 1px 4px #000;
    background: rgba(0, 0, 0, 0.45); padding: 4px 10px; border-radius: 6px; }
  .titulo { font-weight: 650; line-height: 1.3; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .vivo { color: var(--warn); font-size: 12.5px; }
  .vacio { display: grid; gap: 12px; max-width: 560px; }
  @media (max-width: 1000px) {
    .biblioteca.con-detalle { grid-template-columns: 1fr; }
    .biblioteca.con-detalle :global(.detalle) { order: -1; }
  }
</style>
