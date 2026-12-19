<script>
  import { onMount, tick, untrack } from "svelte";
  import { pedir } from "../../lib/api.js";
  import { enMarcha, lanzarTrabajo } from "../../lib/eventos.svelte.js";
  import { tiempo } from "../../lib/formato.js";
  import { ir } from "../../lib/rutas.svelte.js";
  import Aviso from "../../componentes/Aviso.svelte";
  import LoQueHizo from "../../componentes/LoQueHizo.svelte";
  import Avance from "../../componentes/Avance.svelte";

  // marcado: un dibujo que hay que mostrar (viene de «Cambiar el dibujo» en Revisar)
  let { proyecto, trabajo, marcado = null, onCambio } = $props();
  const base = $derived(`/api/proyectos/${encodeURIComponent(proyecto.id)}`);
  const SUYOS = ["dibujos", "otros", "todo"];

  let filas = $state(null);
  let claude = $state(null); // GET …/claude: qué eligió Claude y qué eligió la persona
  let estimado = $state(null);
  let error = $state("");

  const ocupado = $derived(enMarcha(trabajo));
  const verAvance = $derived(!!trabajo && SUYOS.includes(trabajo.tipo) && trabajo.estado !== "hecho");
  const conDibujos = $derived((filas ?? []).filter((f) => f.candidatos.length));
  const faltan = $derived((filas ?? []).length - conDibujos.length);
  const elegidos = $derived((filas ?? []).filter((f) => f.elegido != null).length);

  async function cargar() {
    pedir("GET", `${base}/claude`).then((d) => (claude = d)).catch(() => {});
    try {
      filas = await pedir("GET", `${base}/dibujos`);
    } catch (e) {
      error = e.message;
    }
  }

  onMount(async () => {
    await cargar();
    estimado = (await pedir("GET", `${base}/estimados`).catch(() => ({}))).dibujos ?? null;
    if (marcado) {
      await tick();
      document.getElementById(`d-${marcado}`)?.scrollIntoView({ block: "center" });
    }
  });

  // mientras dibuja, la lista se pone al día (como mucho cada 1,2 s); al terminar, en el acto
  let ultimo = 0;
  let espera = null;
  $effect(() => {
    const t = trabajo;
    if (!t || !SUYOS.includes(t.tipo)) return;
    const estado = t.estado;
    t.progreso?.hecho;
    t.progreso?.fase;
    untrack(() => {
      clearTimeout(espera);
      const falta = estado === "corriendo" ? Math.max(0, 1200 - (Date.now() - ultimo)) : 0;
      espera = setTimeout(() => {
        ultimo = Date.now();
        cargar();
      }, falta);
    });
    return () => clearTimeout(espera);
  });

  function poner(d) {
    for (const f of filas) {
      const semillas = f.candidatos.map((c) => c.semilla);
      f.elegido = semillas.includes(d[f.nombre]) ? d[f.nombre] : semillas.length === 1 ? semillas[0] : null;
    }
  }

  // los cambios de elegidos salen de uno en uno, en el orden de los clics
  let enCurso = Promise.resolve();
  const enOrden = (f) => (enCurso = enCurso.then(f, f));

  async function elegir(f, semilla) {
    const antes = f.elegido;
    f.elegido = semilla;
    error = "";
    try {
      poner(await enOrden(() => pedir("PUT", `${base}/elegidos`, { cambios: { [f.nombre]: semilla } })));
      pedir("GET", `${base}/claude`).then((d) => (claude = d)).catch(() => {});
      onCambio?.();
    } catch (e) {
      f.elegido = antes;
      error = e.message;
    }
  }

  async function alAzar() {
    error = "";
    try {
      poner(await enOrden(() => pedir("POST", `${base}/elegidos/al-azar`)));
      onCambio?.();
    } catch (e) {
      error = e.message;
    }
  }

  async function lanzar(cuerpo) {
    error = "";
    try {
      await lanzarTrabajo(proyecto.id, cuerpo);
    } catch (e) {
      error = e.message;
    }
  }

  // la marca solo mientras siga elegido el de Claude y la persona no lo haya tocado
  const deClaude = (f, c) =>
    f.elegido === c.semilla && claude?.dibujos_claude?.[f.nombre] === c.semilla && !claude?.a_mano?.dibujos?.includes(f.nombre);

  function nombre(f) {
    return f.vertical ? `${f.base} vertical` : f.base;
  }

  function dondeSale(planos) {
    return planos.map((p) => (p.bloque === "largo" ? `plano ${p.n}` : `${p.bloque.replace(/^short/, "short ")}, plano ${p.n}`)).join(" · ");
  }

  function vista(archivo) {
    return `${base}/archivo/${archivo.split("/").map(encodeURIComponent).join("/")}?ancho=480`;
  }
</script>

<section class="pila">
  <header>
    <h2>Elige un dibujo de cada par</h2>
    <p class="sub">Haz clic en el que más te guste. Si ninguno sirve, pide otros dos.</p>
  </header>

  {#if verAvance}{#key trabajo.id}<Avance {trabajo} />{/key}{/if}
  {#if error}<Aviso tipo="bad">{error}</Aviso>{/if}
  <LoQueHizo id={proyecto.id} fases={["elegir"]} {trabajo} />

  {#if filas === null}
    <p class="chico">Cargando…</p>
  {:else if !conDibujos.length && !ocupado}
    <div class="caja vacio">
      <p>Todavía no hay dibujos para este video.</p>
      <div class="fila">
        <button type="button" class="btn" onclick={() => lanzar({ tipo: "dibujos" })}>Hacer los dibujos</button>
        {#if estimado}<span class="chico numeros">Tarda {tiempo(estimado)} en tu equipo.</span>{/if}
      </div>
    </div>
  {:else}
    {#if faltan && !ocupado}
      <Aviso tipo="warn">
        {faltan === 1 ? "Falta 1 dibujo" : `Faltan ${faltan} dibujos`} (el guion cambió).
        <button type="button" class="enlace" onclick={() => lanzar({ tipo: "dibujos" })}>Hacer los que faltan</button>
      </Aviso>
    {/if}
    <div class="tabla">
      {#each filas as f (f.nombre)}
        <div class="nombre" class:marcado={f.nombre === marcado} id="d-{f.nombre}">
          <b>{f.base}</b>{#if f.vertical}<span class="pildora">vertical</span>{/if}
          <small class="chico">{dondeSale(f.planos)}</small>
        </div>
        <div class="cands" class:marcado={f.nombre === marcado}>
          {#each f.candidatos as c (c.semilla)}
            <button type="button" class="cand" class:vertical={f.vertical} aria-pressed={f.elegido === c.semilla} onclick={() => elegir(f, c.semilla)}>
              <img src={vista(c.archivo)} alt="{nombre(f)}, semilla {c.semilla}" loading="lazy" />
              {#if deClaude(f, c)}<span class="de-claude" role="img" aria-label="Elegido por Claude">Claude</span>{/if}
            </button>
          {:else}
            <span class="chico">Sin dibujos todavía</span>
          {/each}
          <button type="button" class="btn x" onclick={() => lanzar({ tipo: "otros", nombres: [f.nombre] })} disabled={ocupado}>↻ otros</button>
        </div>
      {/each}
    </div>

    <div class="entre pie">
      <span class="chico">
        <span class="numeros">{elegidos} de {filas.length} elegidos</span>
        {#if elegidos < filas.length}· <button type="button" class="enlace" onclick={alAzar}>elegir el resto al azar</button>{/if}
      </span>
      <button type="button" class="btn" disabled={elegidos < filas.length} onclick={() => ir("crear", proyecto.id, "voz")}>Seguir con la voz →</button>
    </div>
  {/if}
</section>

<style>
  .vacio { display: grid; gap: 12px; }
  .tabla { display: grid; grid-template-columns: minmax(130px, 200px) 1fr; border: 1px solid var(--l); border-radius: var(--radio); overflow: hidden; }
  .tabla > div { padding: 12px 14px; border-top: 1px solid var(--l); background: var(--c2); }
  .tabla > div:nth-child(-n + 2) { border-top: 0; }
  .nombre { display: flex; flex-direction: column; gap: 3px; align-items: flex-start; word-break: break-word; }
  .nombre .pildora { font-size: 11px; padding: 1px 8px; }
  .cands { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
  .marcado { background: rgba(242, 179, 61, 0.07) !important; }
  .cand { position: relative; padding: 0; border: 2px solid transparent; border-radius: 8px; background: var(--c3); cursor: pointer; overflow: hidden; width: 192px; aspect-ratio: 16 / 9; }
  .cand.vertical { width: 76px; aspect-ratio: 9 / 16; }
  .cand img { width: 100%; height: 100%; object-fit: cover; }
  .de-claude { position: absolute; left: 6px; bottom: 6px; padding: 2px 8px; border-radius: 99px; font-size: 11.5px; font-weight: 700;
    background: rgba(17, 19, 23, 0.82); color: var(--o); border: 1px solid rgba(242, 179, 61, 0.5); }
  .cand:hover { border-color: var(--t3); }
  .cand[aria-pressed="true"] { border-color: var(--o); box-shadow: 0 0 0 3px var(--o-fondo); }
  .cand[aria-pressed="true"]::after { content: "✓"; position: absolute; top: 4px; right: 6px; width: 22px; height: 22px; border-radius: 50%;
    background: var(--o); color: var(--tinta-o); font-weight: 900; font-size: 13px; display: grid; place-items: center; }
  .pie { position: sticky; bottom: 0; background: var(--c); padding: 12px 0 4px; border-top: 1px solid var(--l); }
</style>
