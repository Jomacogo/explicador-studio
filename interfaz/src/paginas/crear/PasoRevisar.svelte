<script>
  import { onMount } from "svelte";
  import { pedir } from "../../lib/api.js";
  import { enMarcha, lanzarTrabajo } from "../../lib/eventos.svelte.js";
  import { tiempo } from "../../lib/formato.js";
  import { ir } from "../../lib/rutas.svelte.js";
  import Aviso from "../../componentes/Aviso.svelte";
  import LoQueHizo from "../../componentes/LoQueHizo.svelte";
  import PedirCambio from "../../componentes/PedirCambio.svelte";
  import Avance from "../../componentes/Avance.svelte";

  let { proyecto, trabajo, onCambio } = $props();
  const base = $derived(`/api/proyectos/${encodeURIComponent(proyecto.id)}`);
  const SUYOS = ["revisar", "todo"];

  let planos = $state(null); // [{bloque, n, t, imagenes}]
  let dibujos = $state([]); // filas de GET …/dibujos, para «Cambiar el dibujo»
  let estimados = $state({});
  let abierto = $state(null); // el plano del panel
  let texto = $state("");
  let guardado = $state(false);
  let error = $state("");
  let version = $state(0);

  const ocupado = $derived(enMarcha(trabajo));
  const verAvance = $derived(!!trabajo && SUYOS.includes(trabajo.tipo) && trabajo.estado !== "hecho");
  const hayCapturas = $derived((planos ?? []).some((p) => p.imagenes.length));
  const vigentes = $derived(proyecto.estado?.revisar === "hecho");
  const partes = $derived.by(() => {
    const m = new Map();
    for (const p of planos ?? []) {
      if (!m.has(p.bloque)) m.set(p.bloque, []);
      m.get(p.bloque).push(p);
    }
    return [...m];
  });

  async function cargar() {
    try {
      [planos, dibujos] = await Promise.all([pedir("GET", `${base}/revision`), pedir("GET", `${base}/dibujos`).catch(() => [])]);
      version += 1;
    } catch (e) {
      error = e.message;
    }
  }

  onMount(async () => {
    await cargar();
    estimados = await pedir("GET", `${base}/estimados`).catch(() => ({}));
  });

  // al terminar las capturas (o el «todo»), la cuadrícula se pone al día
  $effect(() => {
    if (trabajo && SUYOS.includes(trabajo.tipo) && ["hecho", "error"].includes(trabajo.estado)) cargar();
  });

  function parte(b) {
    return b === "largo" ? "largo" : b.replace(/^short(\d+)$/, "short $1");
  }

  function titulo(b) {
    const t = parte(b);
    return t[0].toUpperCase() + t.slice(1);
  }

  function vista(rel) {
    return `${base}/archivo/${rel.split("/").map(encodeURIComponent).join("/")}?ancho=480&v=${version}`;
  }

  function abrir(p) {
    abierto = p;
    texto = p.t;
    guardado = false;
  }

  const dibujosDe = (p) => dibujos.filter((d) => d.planos.some((x) => x.bloque === p.bloque && x.n === p.n));

  async function teclaTexto(ev) {
    if (ev.key === "Escape") {
      abierto = null;
    } else if (ev.key === "Enter") {
      ev.preventDefault();
      await guardarTexto();
    }
  }

  async function guardarTexto() {
    error = "";
    if (!texto.trim() || texto.trim() === abierto.t) return;
    try {
      await pedir("PATCH", `${base}/guion/plano`, { bloque: abierto.bloque, n: abierto.n, texto: texto.trim() });
      abierto.t = texto.trim();
      guardado = true;
      onCambio?.();
    } catch (e) {
      error = e.message;
    }
  }

  async function lanzar(tipo, luego) {
    error = "";
    try {
      await lanzarTrabajo(proyecto.id, { tipo });
      if (luego) ir("crear", proyecto.id, luego);
    } catch (e) {
      error = e.message;
    }
  }
</script>

<section class="pila">
  <header>
    <h2>Revisa cada plano antes de montar</h2>
    <p class="sub">Dos capturas por plano, con su número. Haz clic en un plano para cambiar su texto o su dibujo.</p>
  </header>

  {#if verAvance}{#key trabajo.id}<Avance {trabajo} />{/key}{/if}
  {#if error}<Aviso tipo="bad">{error}</Aviso>{/if}
  <LoQueHizo id={proyecto.id} fases={["revisar"]} {trabajo} />

  {#if planos === null}
    <p class="chico">Cargando…</p>
  {:else if !hayCapturas}
    {#if !ocupado}
      <div class="caja vacio">
        <p>Todavía no hay capturas de este video.</p>
        <div class="fila">
          <button type="button" class="btn" onclick={() => lanzar("revisar")}>Hacer las capturas</button>
          {#if estimados.revisar}<span class="chico numeros">Tarda {tiempo(estimados.revisar)} en tu equipo.</span>{/if}
        </div>
      </div>
    {/if}
  {:else}
    {#if !vigentes && !ocupado}
      <Aviso tipo="warn">
        Cambiaste el guion o los dibujos después de las capturas. Al volver a hacerlas también se graba de nuevo el párrafo que cambió.
        <div class="otra"><button type="button" class="btn g" onclick={() => lanzar("revisar")}>Volver a hacer las capturas</button></div>
      </Aviso>
    {/if}
    {#each partes as [bloque, lista] (bloque)}
      <section class="parte">
        <h3>{titulo(bloque)}</h3>
        <div class="cuadricula" class:vertical={bloque !== "largo"}>
          {#each lista as p (p.n)}
            <button type="button" class="plano" class:abierto={abierto?.bloque === p.bloque && abierto?.n === p.n} onclick={() => abrir(p)}>
              <span class="n numeros">{p.n}</span>
              <span class="caps">
                {#each p.imagenes as rel, k (rel)}
                  <img src={vista(rel)} alt="{parte(bloque)}, plano {p.n}, captura {k + 1}" loading="lazy" />
                {/each}
              </span>
            </button>
          {/each}
        </div>
      </section>
    {/each}
  {/if}

  {#if hayCapturas}<div class="caja"><PedirCambio id={proyecto.id} {trabajo} /></div>{/if}

  <div class="fila final">
    <button type="button" class="btn" disabled={!vigentes || ocupado} onclick={() => lanzar("listo", "listo")}>Montar el video →</button>
    {#if estimados.listo}<span class="chico numeros">Tarda {tiempo(estimados.listo)} en tu equipo.</span>{/if}
  </div>
</section>

{#if abierto}
  <aside class="panel" aria-label="Plano {abierto.n} de {titulo(abierto.bloque).toLowerCase()}">
    <div class="entre">
      <h3>{titulo(abierto.bloque)}, plano {abierto.n}</h3>
      <button type="button" class="btn x" onclick={() => (abierto = null)} aria-label="Cerrar">✕</button>
    </div>
    <div class="grandes" class:vertical={abierto.bloque !== "largo"}>
      {#each abierto.imagenes as rel (rel)}<img src={vista(rel)} alt="" />{/each}
    </div>
    <label class="campo">
      <span>Texto del plano</span>
      <textarea rows="3" bind:value={texto} onkeydown={teclaTexto}></textarea>
    </label>
    <div class="fila">
      <button type="button" class="btn g" onclick={guardarTexto} disabled={!texto.trim() || texto.trim() === abierto.t}>Guardar el texto</button>
      {#if guardado}<span class="chico" role="status">Guardado ✓</span>{/if}
    </div>
    <div class="dibujos">
      {#each dibujosDe(abierto) as d (d.nombre)}
        <button type="button" class="btn g" onclick={() => ir("crear", proyecto.id, "dibujos", d.nombre)}>
          Cambiar el dibujo «{d.base}{d.vertical ? " vertical" : ""}»
        </button>
      {:else}
        <p class="chico">Este plano no usa dibujos.</p>
      {/each}
    </div>
    {#key abierto.bloque + abierto.n}<PedirCambio id={proyecto.id} bloque={abierto.bloque} n={abierto.n} {trabajo} />{/key}
  </aside>
{/if}

<style>
  .vacio { display: grid; gap: 12px; }
  .otra { margin-top: 8px; }
  .parte { display: grid; gap: 8px; }
  h3 { font-size: 14px; font-weight: 700; color: var(--t2); }
  .cuadricula { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 10px; }
  .cuadricula.vertical { grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); }
  .plano { display: grid; grid-template-columns: 22px 1fr; gap: 6px; align-items: start; padding: 6px; border-radius: 9px; border: 2px solid transparent;
    background: var(--c2); cursor: pointer; color: var(--t); text-align: left; }
  .plano:hover { border-color: var(--l); }
  .plano.abierto { border-color: var(--o); }
  .n { font-weight: 700; color: var(--t2); font-size: 12px; padding-top: 2px; text-align: right; }
  .caps { display: grid; grid-template-columns: 1fr 1fr; gap: 4px; }
  .caps img { width: 100%; aspect-ratio: 16 / 9; object-fit: cover; border-radius: 4px; background: var(--c3); }
  .vertical .caps img { aspect-ratio: 9 / 16; }
  .final { padding-top: 14px; border-top: 1px solid var(--l); }
  .panel { position: fixed; top: 0; right: 0; bottom: 0; width: min(420px, 100vw); background: var(--c2); border-left: 1px solid #000;
    box-shadow: -18px 0 40px rgba(0, 0, 0, 0.45); padding: 18px; display: grid; gap: 14px; align-content: start; overflow-y: auto; z-index: 5; }
  .grandes { display: grid; gap: 6px; }
  .grandes.vertical { grid-template-columns: 1fr 1fr; }
  .grandes img { width: 100%; border-radius: 6px; background: var(--c3); }
  .panel textarea { resize: vertical; }
  .dibujos { display: grid; gap: 6px; justify-items: start; }
</style>
