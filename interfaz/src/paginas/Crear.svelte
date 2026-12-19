<script>
  import { untrack } from "svelte";
  import { pedir } from "../lib/api.js";
  import { alCambiar, enMarcha, recordarTema, trabajoDe } from "../lib/eventos.svelte.js";
  import { fecha, tipo as tipoTrabajo } from "../lib/formato.js";
  import { PASOS, primeroSinHacer, titulo } from "../lib/pasos.js";
  import { enlace, reemplazar } from "../lib/rutas.svelte.js";
  import Automatico from "../componentes/Automatico.svelte";
  import Aviso from "../componentes/Aviso.svelte";
  import Pasos from "../componentes/Pasos.svelte";
  import PasoTema from "./crear/PasoTema.svelte";
  import PasoGuion from "./crear/PasoGuion.svelte";
  import PasoDibujos from "./crear/PasoDibujos.svelte";
  import PasoVoz from "./crear/PasoVoz.svelte";
  import PasoRevisar from "./crear/PasoRevisar.svelte";
  import PasoListo from "./crear/PasoListo.svelte";

  let { id = null, paso = null, marcado = null } = $props();

  let proyecto = $state(null);
  let pendientes = $state([]);
  let estilos = $state([]);
  let error = $state("");

  async function cargar(pid) {
    try {
      const p = await pedir("GET", `/api/proyectos/${encodeURIComponent(pid)}`);
      recordarTema(p.id, p.tema);
      if (pid === id) {
        proyecto = p;
        error = "";
      }
    } catch (e) {
      if (pid === id) error = e.message;
    }
  }

  async function cargarPendientes() {
    [pendientes, estilos] = await Promise.all([
      pedir("GET", "/api/proyectos").catch(() => []),
      pedir("GET", "/api/estilos").catch(() => []),
    ]);
  }

  // solo depende de `id`: leer `proyecto` aquí haría que cada carga pidiera otra, sin parar
  $effect(() => {
    if (id) {
      if (untrack(() => proyecto?.id) !== id) proyecto = null;
      cargar(id);
    } else {
      cargarPendientes();
    }
  });

  // cuando un trabajo de este video empieza, cambia de fase o termina, el estado de los pasos cambia
  // (con Claude, el guion queda hecho mientras el trabajo sigue con los dibujos)
  $effect(() => {
    const pid = id;
    return alCambiar((t, antes) => {
      if (pid && t.proyecto === pid && (t.estado !== antes?.estado || t.progreso?.fase !== antes?.progreso?.fase)) cargar(pid);
    });
  });

  // «Seguir con…» lleva a #/crear/<id> sin paso: se fija el primero sin hacer, para que el paso no cambie
  // solo bajo la persona cuando termina un trabajo o revisa el guion
  $effect(() => {
    if (id && !paso && proyecto?.id === id) reemplazar("crear", id, primeroSinHacer(proyecto.estado));
  });

  const trabajo = $derived(id ? (trabajoDe(id) ?? proyecto?.trabajo ?? null) : null);
  const actual = $derived(paso && paso !== "tema" && PASOS.some(([p]) => p === paso) ? paso : primeroSinHacer(proyecto?.estado));
  const tituloEstilo = (n) => estilos.find((e) => e.nombre === n)?.titulo ?? n ?? "";
</script>

{#if !id}
  <PasoTema />
  {#if pendientes.length}
    <section class="seguir">
      <h2>Seguir con…</h2>
      <ul>
        {#each pendientes as p (p.id)}
          {@const t = trabajoDe(p.id) ?? p.trabajo}
          <li>
            <a href={enlace("crear", p.id)}>
              <b>{p.tema || "Tema al azar (lo elige Claude)"}</b>
              <span class="chico">
                {tituloEstilo(p.estilo)}{p.creado ? `, ${fecha(p.creado)}` : ""} ·
                {#if enMarcha(t)}<span class="vivo">{tipoTrabajo(t.tipo)}</span>{:else}falta {titulo(primeroSinHacer(p.estado)).toLowerCase()}{/if}
              </span>
            </a>
          </li>
        {/each}
      </ul>
    </section>
  {/if}
{:else if error}
  <Aviso tipo="bad">{error}</Aviso>
  <div><a class="btn g" href={enlace("crear")}>Crear otro video</a></div>
{:else if proyecto}
  <header class="entre">
    <h1>{proyecto.tema || "Tema al azar (lo elige Claude)"}</h1>
    <a class="btn g" href={enlace("crear")}>Nuevo video</a>
  </header>
  <Automatico {proyecto} {trabajo} />
  <Pasos id={proyecto.id} estado={proyecto.estado} {actual} />
  {#key proyecto.id + actual}
    {#if actual === "guion"}
      <PasoGuion {proyecto} {trabajo} onCambio={() => cargar(proyecto.id)} />
    {:else if actual === "dibujos"}
      <PasoDibujos {proyecto} {trabajo} {marcado} onCambio={() => cargar(proyecto.id)} />
    {:else if actual === "voz"}
      <PasoVoz {proyecto} {trabajo} />
    {:else if actual === "revisar"}
      <PasoRevisar {proyecto} {trabajo} onCambio={() => cargar(proyecto.id)} />
    {:else}
      <PasoListo {proyecto} {trabajo} />
    {/if}
  {/key}
{:else}
  <p class="chico">Cargando…</p>
{/if}

<style>
  .seguir { display: grid; gap: 10px; margin-top: 18px; padding-top: 22px; border-top: 1px solid var(--l); }
  .seguir ul { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; max-width: 720px; }
  .seguir a { display: grid; gap: 2px; padding: 10px 14px; border: 1px solid var(--l); border-radius: var(--radio); background: var(--c2); text-decoration: none; }
  .seguir a:hover { border-color: var(--t3); }
  .vivo { color: var(--warn); }
</style>
