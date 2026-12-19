<script>
  import { onMount } from "svelte";
  import { pedir } from "../../lib/api.js";
  import { enMarcha, lanzarTrabajo } from "../../lib/eventos.svelte.js";
  import { ir } from "../../lib/rutas.svelte.js";
  import Aviso from "../../componentes/Aviso.svelte";
  import LoQueHizo from "../../componentes/LoQueHizo.svelte";
  import PedirCambio from "../../componentes/PedirCambio.svelte";

  let { proyecto, trabajo, onCambio } = $props();
  const base = $derived(`/api/proyectos/${encodeURIComponent(proyecto.id)}`);

  let texto = $state("");
  let revisado = $state(null); // el texto tal como se revisó la última vez
  let analisis = $state(null);
  let anterior = $state(null); // para deshacer «usar el ejemplo»
  let estilos = $state([]);
  let editando = $state(null); // {bloque, n, texto}
  let ocupado = $state(false);
  let error = $state("");
  let archivo = $state();
  let sinParar = $state(false);

  const tituloEstilo = $derived(estilos.find((e) => e.nombre === proyecto.estilo)?.titulo ?? proyecto.estilo);
  const sucio = $derived(revisado !== null && texto !== revisado);
  const partes = $derived.by(() => {
    const m = new Map();
    for (const p of analisis?.planos ?? []) {
      if (!m.has(p.bloque)) m.set(p.bloque, []);
      m.get(p.bloque).push(p);
    }
    return [...m];
  });

  onMount(async () => {
    try {
      const [g, es] = await Promise.all([pedir("GET", `${base}/guion`), pedir("GET", "/api/estilos").catch(() => [])]);
      estilos = es;
      if (!texto) texto = g.yaml; // si ya pegó algo mientras cargaba, se queda lo suyo
      if (g.yaml) {
        revisado = g.yaml;
        analisis = g;
      }
    } catch (e) {
      error = e.message;
    }
  });

  // Claude escribe o cambia el guion mientras esta pantalla está abierta: se vuelve a traer en cada fase de su trabajo,
  // salvo que la persona haya escrito algo encima (lo suyo no se pisa)
  let ultimaFase = null;
  $effect(() => {
    const t = trabajo;
    if (!t || !["auto", "cambio", "sacar_shorts"].includes(t.tipo)) return;
    const marca = `${t.id}:${t.estado}:${t.progreso?.fase ?? ""}`;
    if (marca === ultimaFase) return;
    ultimaFase = marca;
    pedir("GET", `${base}/guion`)
      .then((g) => {
        const intacto = revisado === null ? !texto.trim() : texto === revisado;
        if (!g.yaml || !intacto || g.yaml === revisado) return;
        texto = g.yaml;
        revisado = g.yaml;
        analisis = g;
      })
      .catch(() => {});
  });

  const short = $derived(proyecto.opciones?.tipo === "short");
  const FORMA = $derived(short ? 'dibujos: …\nshorts:\n  - titulo: "…"\n    planos:\n      - {t: "…"}' : 'titulo: …\nlargo:\n  - {t: "…"}');

  function nombreParte(b) {
    return b === "largo" ? "Largo" : b.replace(/^short(\d+)$/, "Short $1");
  }

  async function revisar() {
    error = "";
    if (!texto.trim()) {
      error = "Pega o escribe el guion primero.";
      return;
    }
    ocupado = true;
    try {
      analisis = await pedir("PUT", `${base}/guion`, { yaml: texto });
      revisado = texto;
      anterior = null;
      onCambio?.();
    } catch (e) {
      error = e.message;
    } finally {
      ocupado = false;
    }
  }

  async function usarEjemplo() {
    error = "";
    try {
      const { yaml } = await pedir("GET", `/api/estilos/${encodeURIComponent(proyecto.estilo)}/ejemplo${short ? "?tipo=short" : ""}`);
      if (texto.trim() && texto !== yaml) anterior = texto;
      texto = yaml;
    } catch (e) {
      error = e.message;
    }
  }

  async function leerArchivo(ev) {
    const f = ev.currentTarget.files?.[0];
    ev.currentTarget.value = "";
    if (!f) return;
    if (texto.trim()) anterior = texto;
    texto = await f.text();
  }

  function editar(p) {
    editando = { bloque: p.bloque, n: p.n, texto: p.t };
  }

  function enfocar(n) {
    n.focus();
    n.select();
  }

  async function teclaPlano(ev) {
    if (ev.key === "Escape") {
      editando = null;
    } else if (ev.key === "Enter") {
      ev.preventDefault();
      await guardarPlano();
    }
  }

  async function guardarPlano() {
    if (!editando) return;
    error = "";
    try {
      analisis = await pedir("PATCH", `${base}/guion/plano`, editando);
      const g = await pedir("GET", `${base}/guion`);
      texto = revisado = g.yaml;
      editando = null;
      onCambio?.();
    } catch (e) {
      error = e.message;
    }
  }

  async function hacerDibujos() {
    error = "";
    try {
      await lanzarTrabajo(proyecto.id, { tipo: sinParar ? "todo" : "dibujos" });
      ir("crear", proyecto.id, sinParar ? "listo" : "dibujos");
    } catch (e) {
      error = e.message;
    }
  }
</script>

<section class="pila">
  <header>
    <h2>El guion</h2>
    <p class="sub">
      Pídele a Claude que lo escriba con la misma forma que el guion de ejemplo, o escríbelo tú. Pégalo aquí y revísalo:
      te dice qué falta y cómo quedan los planos.
    </p>
  </header>

  <label class="campo">
    <span>Guion</span>
    <textarea class="codigo" rows="16" spellcheck="false" bind:value={texto} placeholder={FORMA}></textarea>
  </label>

  <div class="fila">
    <button type="button" class="btn" onclick={revisar} disabled={ocupado}>Revisar el guion</button>
    <button type="button" class="btn g" onclick={() => archivo.click()}>Cargar un archivo guion.yaml</button>
    <button type="button" class="btn g" onclick={usarEjemplo}>Usar el guion de ejemplo de {tituloEstilo}</button>
    <input type="file" accept=".yaml,.yml,.txt" hidden bind:this={archivo} onchange={leerArchivo} />
    {#if anterior !== null}
      <button type="button" class="enlace" onclick={() => { texto = anterior; anterior = null; }}>Volver al texto anterior</button>
    {/if}
  </div>

  <LoQueHizo id={proyecto.id} fases={["tema", "guion"]} {trabajo} />
  {#if error}<Aviso tipo="bad">{error}</Aviso>{/if}
  {#if sucio}<p class="chico">Cambiaste el guion: revísalo otra vez antes de seguir.</p>{/if}

  {#if analisis}
    {#if analisis.error}
      <Aviso tipo="bad">{analisis.error}</Aviso>
    {/if}
    {#each analisis.avisos as a (a)}
      <Aviso tipo="warn">{a}</Aviso>
    {/each}
    {#if analisis.ok}
      <div class="caja resumen">
        <ul>
          {#each analisis.resumen as linea (linea)}<li class="numeros">{linea}</li>{/each}
        </ul>
      </div>

      {#each partes as [bloque, planos] (bloque)}
        <section class="parte">
          <h3>{nombreParte(bloque)}</h3>
          <ol class="planos">
            {#each planos as p (p.n)}
              <li>
                <span class="n numeros">{p.n}</span>
                <div class="cuerpo">
                  {#if editando && editando.bloque === p.bloque && editando.n === p.n}
                    <input type="text" aria-label="Texto del plano" bind:value={editando.texto} onkeydown={teclaPlano} use:enfocar />
                    <small class="chico">Enter para guardar, Esc para cancelar</small>
                  {:else}
                    <button type="button" class="texto" onclick={() => editar(p)} title="Cambiar el texto">{p.t}</button>
                  {/if}
                  <div class="meta">
                    <span class="tipo">{p.plano}</span>
                    {#each p.dibujos as d (d)}<span class="pildora">{d}</span>{/each}
                  </div>
                </div>
              </li>
            {/each}
          </ol>
        </section>
      {/each}
    {/if}
  {/if}

  {#if revisado}<div class="caja"><PedirCambio id={proyecto.id} {trabajo} /></div>{/if}

  <div class="final pila">
    <div class="sinparar">
      <label class="interruptor"><input type="checkbox" role="switch" bind:checked={sinParar} /><span>Hacer todo sin parar</span></label>
      <small class="chico">Salta las elecciones (un solo dibujo de cada uno) y deja el video listo al final.</small>
    </div>
    <div class="fila">
    <button type="button" class="btn" onclick={hacerDibujos} disabled={!analisis?.ok || sucio || enMarcha(trabajo)}>
      {sinParar ? "Hacer todo sin parar →" : "Hacer los dibujos →"}
    </button>
    {#if !sinParar && proyecto.estado?.dibujos !== "pendiente"}
      <button type="button" class="btn g" onclick={() => ir("crear", proyecto.id, "dibujos")}>Seguir con los dibujos →</button>
    {/if}
    {#if enMarcha(trabajo)}<span class="chico">Hay un trabajo en marcha en este video.</span>{/if}
    </div>
  </div>
</section>

<style>
  textarea { min-height: 260px; }
  .resumen ul { margin: 0; padding-left: 18px; display: grid; gap: 2px; color: var(--t2); }
  .parte { display: grid; gap: 8px; }
  h3 { font-size: 14px; font-weight: 700; color: var(--t2); }
  .planos { list-style: none; margin: 0; padding: 0; border: 1px solid var(--l); border-radius: var(--radio); overflow: hidden; }
  .planos li { display: grid; grid-template-columns: 34px 1fr; gap: 10px; padding: 10px 12px; border-top: 1px solid var(--l); background: var(--c2); }
  .planos li:first-child { border-top: 0; }
  .n { color: var(--t3); font-weight: 700; text-align: right; padding-top: 2px; }
  .cuerpo { display: grid; gap: 6px; min-width: 0; }
  .texto { all: unset; cursor: text; line-height: 1.45; border-radius: 4px; padding: 1px 3px; margin: -1px -3px; }
  .texto:hover { background: rgba(255, 255, 255, 0.05); }
  .texto:focus-visible { outline: 2px solid var(--o); }
  .meta { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
  .tipo { font-size: 12px; color: var(--o); }
  .final { padding-top: 14px; border-top: 1px solid var(--l); gap: 12px; }
  .sinparar { display: grid; gap: 2px; }
  .interruptor { display: inline-flex; align-items: center; gap: 10px; cursor: pointer; font-weight: 600; width: fit-content; }
  .interruptor input { appearance: none; margin: 0; width: 36px; height: 20px; border-radius: 99px; background: var(--c3); border: 1px solid var(--l); position: relative; cursor: pointer; transition: background 0.15s; }
  .interruptor input::after { content: ""; position: absolute; top: 2px; left: 2px; width: 14px; height: 14px; border-radius: 50%; background: var(--t2); transition: transform 0.15s; }
  .interruptor input:checked { background: var(--o); border-color: var(--o); }
  .interruptor input:checked::after { transform: translateX(16px); background: var(--tinta-o); }
  .sinparar small { padding-left: 46px; }
</style>
