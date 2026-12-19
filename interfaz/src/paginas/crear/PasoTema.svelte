<script>
  import { onMount } from "svelte";
  import { pedir } from "../../lib/api.js";
  import { tardanza } from "../../lib/formato.js";
  import { conFotos } from "../../lib/programa.svelte.js";
  import { ir } from "../../lib/rutas.svelte.js";
  import IniciarClaude from "../../componentes/IniciarClaude.svelte";

  const DURACIONES = [
    ["muestra", "Muestra (1 min)"],
    ["corto", "Corto (3–4 min)"],
    ["medio", "Medio (7–8 min)"],
    ["largo", "Largo (12–15 min)"],
  ];

  let tipo = $state("largo"); // largo | short
  let tema = $state("");
  let aleatorio = $state(false);
  let area = $state("");
  let duracion = $state("medio");
  let shorts = $state(2);
  let estilos = $state([]);
  let estilo = $state("");
  let error = $state("");
  let creando = $state(false);
  let claude = $state(null); // {listo, instalado, sesion, mensaje}
  let comprobando = $state(false);
  let segundos = $state(null);

  onMount(async () => {
    comprobar();
    try {
      const [es, aj] = await Promise.all([pedir("GET", "/api/estilos"), pedir("GET", "/api/ajustes")]);
      estilos = es;
      estilo ||= es[0]?.nombre ?? "";
      area ||= aj.area_canal ?? "";
      duracion = aj.duracion ?? duracion;
      shorts = aj.shorts ?? shorts;
    } catch (e) {
      error = e.message;
    }
  });

  // se pregunta de nuevo cada vez que se abre esta pantalla: la sesión pudo cerrarse desde la última vez
  async function comprobar() {
    comprobando = true;
    try {
      claude = await pedir("GET", "/api/claude/estado?fresco=1");
    } catch (e) {
      claude = { listo: false, instalado: false, sesion: false, mensaje: e.message };
    } finally {
      comprobando = false;
    }
  }

  $effect(() => {
    const q = new URLSearchParams({ tipo, estilo, duracion, shorts: String(shorts), aleatorio: aleatorio ? "1" : "0" });
    let vigente = true;
    pedir("GET", `/api/claude/estimado?${q}`)
      .then((r) => vigente && (segundos = r.segundos))
      .catch(() => vigente && (segundos = null));
    return () => (vigente = false);
  });

  // la duración y los shorts solo se recuerdan cuando se usaron
  const formato = () => (tipo === "short" ? {} : { duracion, shorts });
  const recordar = () => pedir("PUT", "/api/ajustes", { area_canal: area.trim(), ...formato() });
  const opciones = () => ({ tipo, estilo, area: area.trim(), ...formato() });

  async function conClaude() {
    error = "";
    if (!aleatorio && !tema.trim()) {
      error = "Escribe de qué es el video, o pulsa «Aleatorio» para que Claude elija el tema.";
      return;
    }
    creando = true;
    try {
      await recordar();
      const p = await pedir("POST", "/api/proyectos", { ...opciones(), tema: aleatorio ? "" : tema.trim(), aleatorio });
      await pedir("POST", `/api/proyectos/${encodeURIComponent(p.id)}/trabajos`, { tipo: "auto" });
      ir("crear", p.id);
    } catch (e) {
      error = e.message;
    } finally {
      creando = false;
    }
  }

  async function aMano(ev) {
    ev.preventDefault();
    error = "";
    if (aleatorio) {
      error = "El tema al azar lo elige Claude. Para escribir tú el guion, escribe el tema.";
      return;
    }
    if (!tema.trim()) {
      error = "Escribe de qué es el video.";
      return;
    }
    creando = true;
    try {
      await recordar().catch(() => {});
      const p = await pedir("POST", "/api/proyectos", { ...opciones(), tema: tema.trim() });
      ir("crear", p.id, "guion");
    } catch (e) {
      error = e.message;
    } finally {
      creando = false;
    }
  }
</script>

<form class="pila" onsubmit={aMano} novalidate>
  <header>
    <h1>¿De qué es el video?</h1>
    <p class="sub">Escribe el tema o deja que Claude lo elija. Claude escribe el guion, elige los dibujos y revisa el video; tú puedes cambiar lo que no te guste.</p>
  </header>

  <fieldset>
    <legend>¿Qué quieres hacer?</legend>
    <div class="tipos">
      <label><input type="radio" name="tipo" value="largo" bind:group={tipo} aria-label="Un video largo" aria-describedby="d-largo" />
        <span><b>Un video largo</b><span class="chico" id="d-largo">Horizontal, con los shorts que quieras.</span></span></label>
      <label><input type="radio" name="tipo" value="short" bind:group={tipo} aria-label="Solo un short" aria-describedby="d-short" />
        <span><b>Solo un short</b><span class="chico" id="d-short">Vertical, de 40 a 55 segundos.</span></span></label>
    </div>
  </fieldset>

  <div class="tema">
    <label class="campo">
      <span>Tema</span>
      {#if aleatorio}
        <input type="text" value="Claude elige el tema" disabled />
      {:else}
        <input type="text" bind:value={tema} placeholder="La caída de Constantinopla: los 70 barcos que cruzaron una colina" maxlength="200" />
      {/if}
    </label>
    <button type="button" class="btn g azar" aria-pressed={aleatorio} onclick={() => (aleatorio = !aleatorio)}>Aleatorio</button>
  </div>
  {#if error}<p class="mal" role="alert">{error}</p>{/if}

  <div class="campo">
    <label class="campo">
      <span>¿De qué trata tu canal?</span>
      <input type="text" bind:value={area} placeholder="Historia y mitos contados como un misterio" maxlength="200" aria-describedby="ayuda-area" />
    </label>
    <small id="ayuda-area" class="chico">Claude lo usa para elegir temas al azar y para el tono del guion.</small>
  </div>

  {#if tipo === "largo"}
  <div class="fila opciones">
    <label class="campo">
      <span>Duración</span>
      <select bind:value={duracion}>
        {#each DURACIONES as [valor, nombre] (valor)}<option value={valor}>{nombre}</option>{/each}
      </select>
    </label>
    <label class="campo">
      <span>Shorts</span>
      <select bind:value={shorts}>
        {#each [0, 1, 2, 3] as n (n)}<option value={n}>{n}</option>{/each}
      </select>
    </label>
  </div>
  {/if}

  <fieldset>
    <legend>Estilo</legend>
    <div class="estilos">
      {#each estilos as e (e.nombre)}
        <button type="button" class="estilo" aria-pressed={estilo === e.nombre} onclick={() => (estilo = e.nombre)}>
          <img src="/api/estilos/{encodeURIComponent(e.nombre)}/muestra" alt="" onerror={(ev) => ev.currentTarget.remove()} />
          <span>{e.titulo}</span>
        </button>
      {/each}
    </div>
  </fieldset>

  <section class="claude" aria-label="Hacer el video con Claude">
    <button type="button" class="btn grande" onclick={conClaude} disabled={creando || !claude?.listo}>Hacer el video con Claude</button>
    {#if claude && !claude.listo}
      <div class="sin-claude" role="status">
        <p>{claude.mensaje}</p>
        {#if claude.instalado && !claude.sesion}
          <IniciarClaude alListo={comprobar} />
        {:else}
          <div><button type="button" class="btn g" onclick={comprobar} disabled={comprobando}>Volver a comprobar</button></div>
        {/if}
      </div>
    {:else if !claude}
      <p class="chico">Comprobando Claude Code…</p>
    {/if}
    {#if segundos}
      <p class="cuanto">Tarda {tardanza(segundos)} en este equipo. Usa parte de la cuota de tu plan de Claude.</p>
    {/if}
    <p class="chico">{conFotos() ? "Usan internet Claude, con tu cuenta, y las fotos de archivo de Wikimedia Commons." : "Solo Claude usa internet, con tu cuenta."} Los dibujos, la voz y el montaje se hacen en este equipo.</p>
  </section>

  <div class="fila">
    <button type="submit" class="btn g" disabled={creando}>Seguir con el guion →</button>
    <span class="chico">Escribes o pegas el guion tú, sin Claude.</span>
  </div>
</form>

<style>
  form { max-width: 760px; }
  .mal { color: #f0938d; margin-top: -8px; }
  .tipos { display: flex; gap: 12px; flex-wrap: wrap; }
  .tipos label { flex: 1 1 240px; display: flex; gap: 10px; align-items: flex-start; padding: 12px 14px; cursor: pointer;
    background: var(--c2); border: 1px solid var(--l); border-radius: var(--radio); }
  .tipos label:hover { border-color: var(--t3); }
  .tipos label:has(input:checked) { border-color: var(--o); background: var(--o-fondo); }
  .tipos input { accent-color: var(--o); width: 17px; height: 17px; margin: 2px 0 0; }
  .tipos .chico { display: block; }
  .tema { display: flex; gap: 10px; align-items: flex-end; }
  .tema .campo { flex: 1; }
  .azar { padding-block: 9px; }
  .azar[aria-pressed="true"] { background: var(--o-fondo); border-color: var(--o); color: var(--o); }
  input:disabled { color: var(--t2); font-style: italic; cursor: not-allowed; }
  .opciones { gap: 16px; align-items: flex-start; }
  select {
    min-width: 170px; background: var(--c); border: 1px solid var(--l); border-radius: var(--radio-chico); padding: 9px 11px;
  }
  select:focus { outline: none; border-color: var(--o); box-shadow: 0 0 0 3px var(--o-fondo); }
  fieldset { border: 0; margin: 0; padding: 0; display: grid; gap: 6px; }
  legend { font-size: 12.5px; font-weight: 600; color: var(--t2); padding: 0; margin-bottom: 6px; }
  .estilos { display: flex; gap: 12px; flex-wrap: wrap; }
  .estilo { position: relative; width: 168px; aspect-ratio: 16 / 9; border-radius: 9px; overflow: hidden; padding: 0; cursor: pointer;
    background: var(--c3); border: 2px solid var(--l); display: flex; align-items: flex-end; }
  .estilo img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .estilo span { position: relative; width: 100%; padding: 18px 10px 7px; text-align: left; font-weight: 800; font-size: 13.5px; color: #fff;
    background: linear-gradient(transparent, rgba(0, 0, 0, 0.75)); text-shadow: 0 1px 3px #000; }
  .estilo:hover { border-color: var(--t3); }
  .estilo[aria-pressed="true"] { border-color: var(--o); box-shadow: 0 0 0 3px var(--o-fondo); }
  .claude { display: grid; gap: 8px; justify-items: start; padding: 16px 18px; border-radius: var(--radio);
    background: var(--c2); border: 1px solid var(--l); border-left: 3px solid var(--o); }
  .grande { font-size: 15px; padding: 11px 20px; }
  .cuanto { font-variant-numeric: tabular-nums; }
  .sin-claude { display: grid; gap: 8px; padding: 10px 12px; border-radius: var(--radio-chico); background: var(--bad-fondo); }
  .sin-claude p:first-child { color: #f0938d; font-weight: 600; }
</style>
