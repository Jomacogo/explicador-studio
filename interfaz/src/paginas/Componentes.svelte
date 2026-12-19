<script>
  import { onMount } from "svelte";
  import { pedir } from "../lib/api.js";
  import { alCambiar } from "../lib/eventos.svelte.js";
  import { tardanza } from "../lib/formato.js";
  import { DIBUJOS, VOCES, memoria, peso } from "../lib/niveles.js";
  import { enlace } from "../lib/rutas.svelte.js";
  import Aviso from "../componentes/Aviso.svelte";
  import IniciarClaude from "../componentes/IniciarClaude.svelte";
  import Motor from "../componentes/Motor.svelte";

  let c = $state(null);
  let error = $state("");
  let pidiendo = $state(false);

  async function cargar() {
    try {
      c = await pedir("GET", "/api/componentes");
    } catch (e) {
      error = e.message;
    }
  }

  onMount(() => {
    cargar();
    return alCambiar((t, antes) => {
      if (t.tipo === "instalar" && t.estado !== antes?.estado) cargar();
    });
  });

  const eq = $derived(c?.equipo);
  const r = $derived(c?.recomendacion);
  const claude = $derived(c?.motores.claude);
  // con una tarjeta que se sabe que no sirve no se ofrece bajar gigas en vano; si no se pudo detectar, sí
  const puede = $derived(!!r && (r.puede || !eq.detectado));
  const faltan = $derived(c && puede ? Object.entries(c.motores).filter(([, m]) => m.estado === "falta" || m.estado === "error").map(([k]) => k) : []);
  const bajar = $derived(
    (faltan.includes("dibujos") ? c.niveles[c.elegido.dibujos].bytes : 0) + (faltan.includes("voz") ? c.voces[c.elegido.voz].bytes : 0),
  );
  const tarjeta = $derived(eq?.tarjetas.find((t) => t.nombre === r?.tarjeta) ?? eq?.tarjetas.find((t) => !t.integrada) ?? eq?.tarjetas[0]);
  const MARCA = { sin_probar: "sin probar", puede_fallar: "puede no funcionar" };

  async function instalar(que) {
    error = "";
    pidiendo = true;
    try {
      await pedir("POST", "/api/componentes/instalar", { que });
      await cargar();
    } catch (e) {
      error = e.message;
    } finally {
      pidiendo = false;
    }
  }
</script>

<header>
  <h1>Componentes</h1>
  <p class="sub">Lo que el programa usa para dibujar, grabar la voz y montar los videos. Se instala aquí mismo.</p>
</header>

{#if error}<Aviso tipo="bad">{error}</Aviso>{/if}

{#if c}
  <section class="equipo caja" aria-label="Tu equipo">
    <dl>
      <div class="ancho"><dt>Tarjeta de video</dt><dd>{tarjeta ? `${tarjeta.nombre}, ${memoria(tarjeta.vram_mb)}` : "No se pudo detectar"}</dd></div>
      <div><dt>Memoria del equipo</dt><dd>{eq.ram_mb ? memoria(eq.ram_mb) : "No se pudo leer"}</dd></div>
      <div><dt>Disco libre</dt><dd>{Math.floor(eq.disco_libre_mb / 1024)} GB</dd></div>
      <div><dt>Sistema</dt><dd>{eq.sistema}</dd></div>
      {#if tarjeta?.controlador}<div><dt>Controlador</dt><dd>{tarjeta.controlador}</dd></div>{/if}
    </dl>
    {#if r.puede}
      <div class="nivel">
        <p class="titulo">
          <span class="chico">Calidad recomendada para tu tarjeta</span>
          <b>{DIBUJOS[r.dibujos][0]}</b>
          {#if MARCA[r.estado]}<span class="pildora o">{MARCA[r.estado]}</span>{/if}
        </p>
        <p>{DIBUJOS[r.dibujos][1]}{r.voz === "pequena" ? ` Con la voz pequeña. ${VOCES.pequena[1]}` : ""}</p>
        <p class="chico">
          Son {peso(c.niveles[r.dibujos].bytes + c.voces[r.voz].bytes)} de modelos. Un video de 7–8 min tarda {tardanza(c.niveles[r.dibujos].tarda_s)} (estimado).
        </p>
        {#if c.elegido.dibujos !== r.dibujos || c.elegido.voz !== r.voz}
          <p class="chico">
            Tienes puesto: calidad {DIBUJOS[c.elegido.dibujos][0].toLowerCase()} y voz {VOCES[c.elegido.voz][0].toLowerCase()}. <a href={enlace("ajustes")}>Cambiarlo en Ajustes</a>
          </p>
        {/if}
      </div>
    {:else}
      <p class="nivel">{r.motivo}</p>
    {/if}
  </section>
  {#each r.avisos as a (a)}<Aviso tipo="warn">{a}</Aviso>{/each}

  {#if faltan.length}
    <div class="todo">
      <button type="button" class="btn grande" onclick={() => instalar("todo")} disabled={pidiendo}>Instalar lo que falta</button>
      <p class="chico">
        {bajar ? `Se bajan unos ${peso(bajar)} de modelos, además de los programas que los usan. ` : ""}Puedes cerrar esta ventana mientras tanto. Si se corta la conexión, sigue donde quedó.
      </p>
    </div>
  {/if}

  <div class="motores">
    <Motor que="dibujos" titulo="Dibujos" descripcion="Hace las ilustraciones del video (FLUX.2 klein en ComfyUI)." datos={c.motores.dibujos} instalable={puede} alCambiar={cargar}
      carpeta={{ campo: "modelos", ayuda: "Si ya usas ComfyUI, se aprovechan sus modelos sin copiarlos ni cambiarlos.", ejemplo: "C:\\ComfyUI\\models" }} />
    <Motor que="voz" titulo="Voz" descripcion="Lee el guion con la voz de cada estilo (Qwen3-TTS) y revisa que se entienda (Whisper)." datos={c.motores.voz} instalable={puede} alCambiar={cargar}
      carpeta={{ campo: "hf", ayuda: "La carpeta de Hugging Face donde ya bajaste Qwen3-TTS y faster-whisper.", ejemplo: "C:\\Users\\tu-usuario\\.cache\\huggingface" }} />
    <Motor que="montaje" titulo="Herramientas del montaje" descripcion="Arman el video final (ffmpeg y Chromium)." datos={c.motores.montaje} alCambiar={cargar} />
    <Motor que="claude" titulo="Claude" descripcion="Escribe el guion, elige los dibujos y revisa el video. Es lo único que no corre en tu equipo: usa tu cuenta de Claude."
      datos={claude.listo || claude.estado !== "listo" ? claude : { ...claude, estado: "falta" }} instalable={!claude.instalado} etiqueta="Instalar Claude Code"
      pendiente={!claude.instalado ? "Falta" : claude.viejo ? "Falta actualizarlo" : "Falta iniciar sesión"} alCambiar={cargar}>
      {#if !claude.instalado}
        <p class="chico">Hace falta un plan de Claude que incluya Claude Code. Sin Claude puedes escribir o pegar tú el guion.</p>
      {:else if claude.listo}
        <p class="chico">Sesión iniciada. Versión {claude.version}.</p>
      {:else if claude.estado !== "instalando"}
        <p>{claude.aviso}</p>
        {#if claude.viejo}
          <div><button type="button" class="btn" onclick={() => instalar("claude")} disabled={pidiendo}>Actualizar Claude Code</button></div>
        {:else}
          <IniciarClaude alListo={cargar} />
        {/if}
      {/if}
    </Motor>
  </div>
{:else if !error}
  <p class="chico">Revisando tu equipo…</p>
{/if}

<style>
  .equipo { display: grid; gap: 16px; max-width: 860px; }
  dl { margin: 0; display: flex; flex-wrap: wrap; gap: 12px 32px; }
  dl div { display: grid; gap: 2px; min-width: 0; }
  dt { font-size: 12.5px; color: var(--t2); }
  dd { margin: 0; font-weight: 600; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
  .ancho { flex: 1 1 280px; }
  .nivel { display: grid; gap: 4px; padding-top: 14px; border-top: 1px solid var(--l); }
  .nivel p { max-width: 74ch; }
  .titulo { display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; }
  .titulo b { font-size: 16px; color: var(--o); }
  .nivel a { color: var(--o); }
  .todo { display: flex; gap: 10px 16px; align-items: center; flex-wrap: wrap; max-width: 860px; }
  .todo p { flex: 1 1 280px; }
  .grande { font-size: 15px; padding: 11px 20px; }
  .motores { max-width: 860px; }
</style>
