<script>
  // El trabajo con Claude de un video (hacerlo entero o sacarle shorts): en qué fase va, qué está haciendo Claude, Detener / Seguir con Claude y la pausa por cuota.
  import { onDestroy } from "svelte";
  import { pedir } from "../lib/api.js";
  import { enMarcha, lanzarTrabajo, vivo } from "../lib/eventos.svelte.js";
  import { fase as nombreFase, tiempo } from "../lib/formato.js";
  import { enlace } from "../lib/rutas.svelte.js";

  let { proyecto, trabajo } = $props();

  const TODAS = [
    ["tema", "Tema"], ["guion", "Guion"], ["dibujos", "Dibujos"], ["miniatura", "Miniaturas"],
    ["elegir", "Elegir"], ["voz", "Voz"], ["revisar", "Revisar"], ["montaje", "Montaje"],
  ];
  // un short solo no lleva miniatura
  const FASES = $derived(
    sacando ? TODAS.filter(([f]) => f !== "tema" && f !== "miniatura")
    : TODAS.filter(([f]) => f !== "miniatura" || proyecto.opciones?.tipo !== "short"),
  );
  const ORDEN = TODAS.map(([f]) => f);
  const ESTADO_FASE = { hecha: "hecha", "en-curso": "en curso", parada: "se quedó aquí", falta: "falta" };

  let info = $state(null); // GET /api/proyectos/{id}/claude
  let error = $state("");
  let lanzando = $state(false);
  let deteniendo = $state(false);
  let detalles = $state(false);
  let registro = $state("");
  let ahora = $state(Date.now());
  const reloj = setInterval(() => (ahora = Date.now()), 1000);
  onDestroy(() => clearInterval(reloj));

  // la pausa queda guardada en el video: si el programa se cerró durante la pausa, no hay trabajo pero sí pausa
  $effect(() => {
    const id = proyecto.id;
    trabajo?.estado;
    pedir("GET", `/api/proyectos/${encodeURIComponent(id)}/claude`).then((d) => (info = d)).catch(() => {});
  });

  const auto = $derived(["auto", "sacar_shorts"].includes(trabajo?.tipo) ? trabajo : null);
  const sacando = $derived(trabajo?.tipo === "sacar_shorts");
  // si se paró antes de escribir los shorts, el video quedó como estaba: no hay nada que seguir
  const puedeSeguir = $derived(!sacando || Boolean(info?.seguir));
  const pausaGuardada = $derived(!trabajo && info?.pausa_hasta ? info.pausa_hasta : null);
  // el programa se cerró (o se fue la luz) a mitad del video con Claude: no hay trabajo, pero falta algo
  const aMedias = $derived(!trabajo && !pausaGuardada && Boolean(info?.seguir));
  const corriendo = $derived(enMarcha(auto));
  const p = $derived(auto?.progreso ?? null);
  const actual = $derived(p?.fase ?? null);

  function estadoDe(f) {
    if (auto.estado === "hecho" || !(auto.fases ?? []).includes(f)) return "hecha";
    const i = actual ? ORDEN.indexOf(actual) : -1;
    if (ORDEN.indexOf(f) < i) return "hecha";
    if (f === actual) return corriendo ? "en-curso" : "parada";
    return "falta";
  }

  const queHace = $derived.by(() => {
    if (!corriendo) return "";
    if (!p) return auto.estado === "en_cola" ? "Esperando su turno" : "Empezando";
    if (p.total) return `${nombreFase(p.fase)}: ${p.hecho} de ${p.total}`;
    return p.texto ? `${nombreFase(p.fase)}: ${p.texto.charAt(0).toLowerCase()}${p.texto.slice(1)}` : nombreFase(p.fase);
  });

  const falta = $derived.by(() => {
    if (!corriendo || auto.restante_s == null) return null;
    const desde = (ahora - (vivo.recibido[auto.id] ?? ahora)) / 1000;
    return auto.estado === "corriendo" ? Math.max(0, auto.restante_s - desde) : auto.restante_s;
  });

  const hhmm = (s) => {
    const d = new Date(s * 1000);
    return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  };

  const titulo = $derived.by(() => {
    if (sacando) {
      if (auto.estado === "pausado") return "Los shorts nuevos están en pausa";
      if (auto.estado === "cancelado") return "Detuviste los shorts nuevos";
      if (auto.estado === "error") return "Los shorts nuevos se detuvieron";
      return "Sacando shorts del video";
    }
    if (pausaGuardada || auto?.estado === "pausado") return "El video con Claude está en pausa";
    if (aMedias) return "El video con Claude quedó a medias";
    if (auto?.estado === "cancelado") return "Detuviste el video con Claude";
    if (auto?.estado === "error") return "El video con Claude se detuvo";
    return "Haciendo el video con Claude";
  });

  async function detener() {
    deteniendo = true;
    await pedir("DELETE", `/api/trabajos/${auto.id}`).catch((e) => (error = e.message));
    deteniendo = false;
  }

  async function seguir() {
    error = "";
    lanzando = true;
    try {
      await lanzarTrabajo(proyecto.id, { tipo: "auto" });
    } catch (e) {
      error = e.message;
    } finally {
      lanzando = false;
    }
  }

  async function verRegistro() {
    detalles = !detalles;
    if (detalles) registro = await pedir("GET", `/api/trabajos/${auto.id}/registro`).catch((e) => e.message);
  }
  $effect(() => {
    auto?.progreso;
    if (detalles && auto) pedir("GET", `/api/trabajos/${auto.id}/registro`).then((t) => (registro = t)).catch(() => {});
  });
</script>

{#if auto?.estado === "hecho"}
  <section class="panel listo" aria-labelledby="auto-titulo">
    <h2 id="auto-titulo">{sacando ? "Listo: los shorts nuevos ya están en la Biblioteca" : "Listo: el video ya está en la Biblioteca"}</h2>
    <a class="btn" href={enlace("biblioteca", proyecto.id)}>Ver en la Biblioteca →</a>
  </section>
{:else if auto || pausaGuardada || aMedias}
  <section class="panel {pausaGuardada ? 'pausado' : aMedias ? 'cancelado' : auto.estado}" aria-labelledby="auto-titulo">
    <div class="entre">
      <h2 id="auto-titulo">{titulo}</h2>
      {#if falta != null}<span class="falta numeros" title="Tiempo que falta, más o menos">faltan {tiempo(falta)}</span>{/if}
    </div>

    {#if auto}
      <ol class="fases" style="--n:{FASES.length}">
        {#each FASES as [f, nombre] (f)}
          {@const e = estadoDe(f)}
          <li class={e}>
            <span class="punto" aria-hidden="true">{e === "hecha" ? "✓" : ""}</span>
            <span class="nombre">{nombre}</span><span class="oculto">, {ESTADO_FASE[e]}</span>
          </li>
        {/each}
      </ol>
    {/if}

    {#if corriendo}
      <p class="haciendo" aria-live="polite">{queHace}</p>
    {:else if pausaGuardada}
      <p class="aviso">
        En pausa: se acabó la cuota de Claude.
        {pausaGuardada * 1000 > ahora ? `Prueba otra vez después de las ${hhmm(pausaGuardada)}.` : "Ya puedes probar otra vez."}
      </p>
    {:else if aMedias}
      <p class="aviso">Lo que ya estaba hecho se queda. Claude sigue desde ahí cuando quieras.</p>
    {:else if auto.estado === "pausado"}
      <p class="aviso">
        {#if !puedeSeguir}
          {auto.mensaje}
        {:else if auto.reanudar_en}
          En pausa: se acabó la cuota de Claude. Sigue sola a las {hhmm(auto.reanudar_en)} si dejas el programa abierto.
        {:else}
          {auto.mensaje?.includes("No pude seguir sola") ? auto.mensaje : "En pausa: se acabó la cuota de Claude. Prueba otra vez más tarde."}
        {/if}
      </p>
    {:else if auto.estado === "cancelado"}
      <p class="aviso">{puedeSeguir ? "Lo que ya estaba hecho se queda. Claude sigue desde ahí cuando quieras." : "El video quedó como estaba."}</p>
    {:else if auto.estado === "error"}
      <p class="mal">{auto.mensaje}</p>
    {/if}
    {#if error}<p class="mal" role="alert">{error}</p>{/if}

    <div class="fila acciones">
      {#if corriendo}
        <button type="button" class="btn g" onclick={detener} disabled={deteniendo}>Detener</button>
      {:else if !puedeSeguir}
        <a class="btn g" href={enlace("biblioteca", proyecto.id)}>Volver a la Biblioteca</a>
      {:else}
        <button type="button" class="btn" onclick={seguir} disabled={lanzando}>Seguir con Claude</button>
        {#if auto?.estado === "pausado"}
          <button type="button" class="btn g" onclick={detener} disabled={deteniendo}>Detener</button>
        {/if}
        {#if pausaGuardada || auto?.estado === "pausado"}<span class="chico">Mientras tanto puedes seguir tú en cada paso.</span>{/if}
      {/if}
      {#if auto}
        <button type="button" class="enlace" onclick={verRegistro} aria-expanded={detalles}>{detalles ? "Ocultar detalles" : "Ver detalles"}</button>
      {/if}
    </div>
    {#if detalles}<pre class="registro">{registro || "…"}</pre>{/if}
  </section>
{/if}

<style>
  .panel { display: grid; gap: 12px; padding: 16px 18px; border-radius: var(--radio); background: var(--c2); border: 1px solid var(--l); border-left: 3px solid var(--o); }
  .panel.pausado { border-left-color: var(--warn); }
  .panel.error { border-left-color: var(--bad); }
  .panel.cancelado { border-left-color: var(--t3); }
  .panel.listo { border-left-color: var(--ok); display: flex; flex-wrap: wrap; gap: 12px 18px; align-items: center; justify-content: space-between; }
  .listo h2 { color: var(--ok); }
  .falta { font-size: 18px; font-weight: 700; color: var(--o); }

  /* la fila de fases: un riel con un punto por fase; la línea entre puntos se pinta hasta la fase en curso */
  .fases { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(var(--n), minmax(0, 1fr)); }
  .fases li { position: relative; display: grid; justify-items: center; gap: 6px; font-size: 12.5px; color: var(--t3); text-align: center; }
  .fases li + li::before { content: ""; position: absolute; top: 9px; right: 50%; width: 100%; height: 2px; background: var(--l); z-index: 0; }
  .fases li.hecha + li::before { background: rgba(76, 195, 138, 0.55); }
  .punto { position: relative; z-index: 1; width: 20px; height: 20px; border-radius: 50%; display: grid; place-items: center;
    font-size: 11px; font-weight: 800; background: var(--c2); border: 2px solid var(--l); }
  .hecha { color: var(--t2); }
  .hecha .punto { background: var(--ok); border-color: var(--ok); color: var(--c); }
  .en-curso { color: var(--t); font-weight: 700; }
  .en-curso .punto { background: var(--o); border-color: var(--o); box-shadow: 0 0 0 5px var(--o-fondo); animation: latido 1.8s ease-in-out infinite; }
  .parada { color: var(--t); font-weight: 700; }
  .parada .punto { border-color: var(--warn); background: var(--c2); }
  @keyframes latido { 50% { box-shadow: 0 0 0 9px transparent; } }
  .oculto { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }

  .haciendo { color: var(--t); font-variant-numeric: tabular-nums; }
  .aviso { color: var(--t); }
  .mal { color: #f0938d; }
  .acciones { gap: 14px; }
  .registro { margin: 0; max-height: 260px; overflow: auto; background: var(--c); border: 1px solid var(--l); border-radius: var(--radio-chico);
    padding: 10px 12px; font: 12px/1.45 ui-monospace, Consolas, monospace; color: var(--t2); white-space: pre-wrap; }
  @media (max-width: 720px) {
    .fases { grid-template-columns: repeat(4, minmax(0, 1fr)); row-gap: 12px; }
    .fases li:nth-child(5)::before { display: none; }
  }
</style>
