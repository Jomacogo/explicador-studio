<script>
  import { onMount } from "svelte";
  import { pedir } from "../lib/api.js";
  import { alCambiar } from "../lib/eventos.svelte.js";
  import { tardanza } from "../lib/formato.js";
  import { DIBUJOS, VOCES, peso } from "../lib/niveles.js";
  import { refrescar } from "../lib/programa.svelte.js";
  import { enlace } from "../lib/rutas.svelte.js";
  import Aviso from "../componentes/Aviso.svelte";

  let { alDesinstalar = () => {} } = $props();

  const DURACIONES = [
    ["muestra", "Muestra (1 min)"],
    ["corto", "Corto (3–4 min)"],
    ["medio", "Medio (7–8 min)"],
    ["largo", "Largo (12–15 min)"],
  ];

  let a = $state(null);
  let c = $state(null); // lo instalado, para ofrecer «Instalar» junto a lo elegido
  let d = $state(null); // qué borra desinstalar
  let error = $state("");
  let errores = $state({}); // por sección: el mensaje sale junto a lo que se quiso cambiar
  let area = $state("");
  let confirmar = $state(false);
  let borrando = $state(false);

  const puede = $derived(!!c && (c.recomendacion.puede || !c.equipo.detectado));

  async function componentes() {
    c = await pedir("GET", "/api/componentes").catch(() => c);
  }

  onMount(() => {
    pedir("GET", "/api/ajustes").then((x) => ((a = x), (area = x.area_canal))).catch((e) => (error = e.message));
    pedir("GET", "/api/desinstalar").then((x) => (d = x)).catch(() => {});
    componentes();
    return alCambiar((t, antes) => {
      if (t.tipo === "instalar" && t.estado !== antes?.estado) componentes();
    });
  });

  async function poner(seccion, cambio) {
    errores = { ...errores, [seccion]: "" };
    const antes = a;
    a = { ...a, ...cambio };
    try {
      a = await pedir("PUT", "/api/ajustes", cambio);
      if (seccion === "voz" || seccion === "dibujos") componentes();
      refrescar();
    } catch (e) {
      a = antes; // la marca vuelve a lo que de verdad está puesto
      errores = { ...errores, [seccion]: e.message };
    }
  }

  async function instalar(que) {
    errores = { ...errores, [que]: "" };
    try {
      await pedir("POST", "/api/componentes/instalar", { que });
      await componentes();
    } catch (e) {
      errores = { ...errores, [que]: e.message };
    }
  }

  const abrir = (que) => pedir("POST", "/api/abrir", { que }).catch((e) => (error = e.message));

  async function desinstalar() {
    borrando = true;
    try {
      await pedir("POST", "/api/desinstalar", { confirmar: true });
      alDesinstalar();
    } catch (e) {
      errores = { ...errores, desinstalar: e.message };
      confirmar = false;
    } finally {
      borrando = false;
    }
  }
</script>

{#snippet nivel(seccion, campo, opciones, recomendada, detalle)}
  <div class="opciones">
    {#each Object.entries(opciones) as [valor, [nombre, que]] (valor)}
      <label class="opcion" class:puesta={a[campo] === valor}>
        <input type="radio" name={campo} value={valor} aria-label={nombre} aria-describedby="{campo}-{valor}" checked={a[campo] === valor}
          onchange={() => poner(seccion, { [campo]: valor })} />
        <span id="{campo}-{valor}">
          <b>{nombre}</b>{#if recomendada === valor}<span class="chico">, recomendada para tu tarjeta</span>{/if}
          <span class="que">{que}</span>
          {#if c}<span class="chico">{detalle(valor)}</span>{/if}
        </span>
      </label>
    {/each}
  </div>
  {#if errores[seccion]}<p class="mal" role="alert">{errores[seccion]}</p>{/if}
  {#if c && c.motores[seccion].estado === "instalando"}
    <p class="chico">Se está instalando. <a href={enlace("componentes")}>Ver el avance</a></p>
  {:else if puede && c.motores[seccion].estado !== "listo"}
    <div class="fila">
      <button type="button" class="btn" onclick={() => instalar(seccion)}>Instalar</button>
      <span class="chico">Lo que elegiste todavía no está instalado.</span>
    </div>
  {/if}
{/snippet}

<header>
  <h1>Ajustes</h1>
  <p class="sub">Los cambios se guardan solos y valen para los próximos trabajos.</p>
</header>

{#if error}<Aviso tipo="bad">{error}</Aviso>{/if}

{#if a}
  <div class="secciones">
    {#each a.avisos as x (x)}<Aviso tipo="warn">{x}</Aviso>{/each}

    <fieldset>
      <legend>Voz</legend>
      {@render nivel("voz", "voz_modelo", VOCES, a.recomendado?.voz, (v) => `Pesa ${peso(c.voces[v].bytes)}.`)}
    </fieldset>

    <fieldset>
      <legend>Calidad de los dibujos</legend>
      {@render nivel("dibujos", "dibujos_calidad", DIBUJOS, a.recomendado?.dibujos,
        (n) => `Pesa ${peso(c.niveles[n].bytes)}. Un video de 7–8 min tarda ${tardanza(c.niveles[n].tarda_s)} (estimado).`)}
    </fieldset>

    <fieldset>
      <legend>Para cada video nuevo</legend>
      <label class="campo area">
        <span>¿De qué trata tu canal?</span>
        <input type="text" bind:value={area} maxlength="200" placeholder="Historia y mitos contados como un misterio" onchange={() => poner("nuevo", { area_canal: area })} />
      </label>
      <div class="fila">
        <label class="campo">
          <span>Duración</span>
          <select value={a.duracion} onchange={(ev) => poner("nuevo", { duracion: ev.currentTarget.value })}>
            {#each DURACIONES as [valor, nombre] (valor)}<option value={valor}>{nombre}</option>{/each}
          </select>
        </label>
        <label class="campo">
          <span>Shorts</span>
          <select value={String(a.shorts)} onchange={(ev) => poner("nuevo", { shorts: Number(ev.currentTarget.value) })}>
            {#each [0, 1, 2, 3] as n (n)}<option value={String(n)}>{n}</option>{/each}
          </select>
        </label>
      </div>
      {#if errores.nuevo}<p class="mal" role="alert">{errores.nuevo}</p>{/if}
    </fieldset>

    <fieldset>
      <legend>Fotos de archivo de internet</legend>
      <label class="opcion suelta">
        <input type="checkbox" checked={a.fotos_archivo} aria-label="Usar fotos de archivo" aria-describedby="d-fotos" onchange={(ev) => poner("fotos", { fotos_archivo: ev.currentTarget.checked })} />
        <span>
          <b>Usar fotos de archivo</b>
          <span class="que" id="d-fotos">Algunos planos muestran fotos y cuadros antiguos de Wikimedia Commons, con licencia libre. Si las apagas, el video se hace solo con dibujos, mapas y plantillas.</span>
        </span>
      </label>
      {#if errores.fotos}<p class="mal" role="alert">{errores.fotos}</p>{/if}
    </fieldset>

    <section>
      <h2>Carpeta de los videos</h2>
      <code>{a.carpeta_videos}</code>
      <div><button type="button" class="btn g" onclick={() => abrir("videos")}>Abrir la carpeta</button></div>
    </section>

    <section>
      <h2>Acerca de</h2>
      <p>Explicador Studio {a.version}, con licencia MIT.</p>
      <p>{a.creditos}</p>
      <div><button type="button" class="btn g" onclick={() => abrir("repositorio")}>Ver el código en GitHub</button></div>
    </section>

    {#if d}
      <section>
        <h2>Desinstalar</h2>
        <p class="sub">{d.impedimento || d.explicacion}</p>
        {#if !d.impedimento}
          <div><button type="button" class="btn g" onclick={() => (confirmar = true)}>Desinstalar…</button></div>
        {/if}
        {#if errores.desinstalar}<p class="mal" role="alert">{errores.desinstalar}</p>{/if}
      </section>
    {/if}
  </div>
{:else if !error}
  <p class="chico">Cargando…</p>
{/if}

{#if confirmar}
  <div class="velo">
    <div class="dialogo caja" role="alertdialog" aria-modal="true" aria-labelledby="t-des" aria-describedby="d-des">
      <h2 id="t-des">¿Desinstalar Explicador Studio?</h2>
      <div id="d-des" class="pila">
        <div><p><b>Se borra</b></p>{#each d.borra as x (x)}<code>{x}</code>{/each}</div>
        <div><p><b>Se queda</b></p>{#each d.deja as x (x)}<code>{x}</code>{/each}</div>
      </div>
      <div class="fila">
        <button type="button" class="btn peligro" onclick={desinstalar} disabled={borrando}>Desinstalar</button>
        <button type="button" class="btn g" onclick={() => (confirmar = false)}>Cancelar</button>
      </div>
    </div>
  </div>
{/if}

<style>
  .secciones { display: grid; gap: 30px; max-width: 760px; }
  fieldset { border: 0; margin: 0; padding: 0; display: grid; gap: 12px; min-width: 0; }
  legend { font-size: 16px; font-weight: 700; padding: 0; margin-bottom: 10px; }
  section { display: grid; gap: 10px; min-width: 0; }
  section .sub { margin: 0; }
  .opciones { border: 1px solid var(--l); border-radius: var(--radio); background: var(--c2); }
  .opcion { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 12px; padding: 12px 14px; cursor: pointer; }
  .opcion + .opcion { border-top: 1px solid var(--l); }
  .opcion.suelta { padding: 0; }
  .opcion input { accent-color: var(--o); width: 17px; height: 17px; margin: 2px 0 0; }
  .puesta b { color: var(--o); }
  .que { display: block; margin-top: 2px; max-width: 68ch; }
  .area { max-width: 520px; }
  a { color: var(--o); }
  select { min-width: 170px; background: var(--c); border: 1px solid var(--l); border-radius: var(--radio-chico); padding: 9px 11px; }
  code { font-family: ui-monospace, Consolas, monospace; font-size: 12.5px; color: var(--t2); overflow-wrap: anywhere; display: block; }
  .mal { color: #f0938d; }
  .velo { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.55); display: grid; place-items: center; padding: 20px; z-index: 10; }
  .dialogo { max-width: 520px; display: grid; gap: 16px; box-shadow: 0 20px 60px rgba(0, 0, 0, 0.5); }
</style>
