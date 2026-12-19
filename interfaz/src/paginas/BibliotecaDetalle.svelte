<script>
  import { onMount } from "svelte";
  import { pedir } from "../lib/api.js";
  import { alCambiar, enMarcha } from "../lib/eventos.svelte.js";
  import { duracion } from "../lib/formato.js";
  import { enlace } from "../lib/rutas.svelte.js";
  import Aviso from "../componentes/Aviso.svelte";
  import Copiar from "../componentes/Copiar.svelte";
  import SacarShorts from "../componentes/SacarShorts.svelte";

  let { id } = $props();
  const base = $derived(`/api/proyectos/${encodeURIComponent(id)}`);

  let d = $state(null);
  let pestana = $state(null); // archivo del video a la vista, o "miniatura"
  let error = $state("");

  async function cargar() {
    try {
      d = await pedir("GET", `/api/biblioteca/${encodeURIComponent(id)}`);
      if (!pestana || (pestana !== "miniatura" && !d.videos.some((v) => v.archivo === pestana)))
        pestana = d.videos[0]?.archivo ?? (d.miniatura ? "miniatura" : null);
      error = "";
    } catch (e) {
      error = e.message;
    }
  }

  onMount(() => {
    cargar();
    return alCambiar((t, antes) => {
      if (t.proyecto === id && t.estado !== antes?.estado && !enMarcha(t)) cargar();
    });
  });

  const url = (archivo) => `${base}/archivo/${encodeURIComponent(archivo)}`;

  async function abrir(cuerpo) {
    error = "";
    try {
      await pedir("POST", "/api/abrir", { id, ...cuerpo });
    } catch (e) {
      error = e.message;
    }
  }
</script>

<aside class="detalle caja" aria-label="Video elegido">
  {#if error}<Aviso tipo="bad">{error}</Aviso>{/if}
  {#if d}
    {#if pestana}
      <div class="pantalla">
        {#if pestana === "miniatura"}
          <img src="{url('miniatura.png')}?ancho=960" alt="Miniatura de {d.titulo}" />
        {:else}
          {#key pestana}
            <!-- svelte-ignore a11y_media_has_caption -->
            <video controls preload="metadata" src={url(pestana)} poster={d.miniatura && pestana === d.videos[0]?.archivo ? `${url("miniatura.png")}?ancho=960` : undefined}></video>
          {/key}
        {/if}
      </div>
      <div class="pestanas" role="tablist" aria-label="Qué ver">
        {#each d.videos as v (v.archivo)}
          <button type="button" role="tab" aria-selected={pestana === v.archivo} onclick={() => (pestana = v.archivo)}>
            {v.nombre}{#if v.duracion}<small class="numeros">{duracion(v.duracion)}</small>{/if}
          </button>
        {/each}
        {#if d.miniatura}
          <button type="button" role="tab" aria-selected={pestana === "miniatura"} onclick={() => (pestana = "miniatura")}>Miniatura</button>
        {/if}
      </div>
    {:else}
      <div class="caja sin">
        <p>Este video todavía no está montado.</p>
        <a class="btn g" href={enlace("crear", id)}>Seguir en Crear video</a>
      </div>
    {/if}

    <h2>{d.titulo}</h2>

    <div class="fila">
      {#if pestana}
        <button type="button" class="btn g" onclick={() => abrir({ que: "archivo", archivo: pestana === "miniatura" ? "miniatura.png" : pestana })}>
          {pestana === "miniatura" ? "▶ Abrir la imagen" : "▶ Abrir el video"}
        </button>
      {/if}
      <button type="button" class="btn g" onclick={() => abrir({ que: "carpeta" })}>📁 Su carpeta</button>
    </div>

    {#key id}<SacarShorts {id} sacar={d.sacar} />{/key}

    {#if d.paquetes.length}
      <section class="subir">
        <h3>Para subirlo a YouTube</h3>
        {#each d.paquetes as pq (pq.nombre)}
          <div class="paquete">
            {#if d.paquetes.length > 1}<h4>{pq.nombre}</h4>{/if}
            <div class="dato">
              <div><span>Título</span><p class="uno">{pq.titulo}</p></div>
              <Copiar texto={pq.titulo} />
            </div>
            <div class="dato">
              <div>
                <span>Descripción</span><p class="varias">{pq.descripcion}</p>
                {#if pq.descripcion.includes("{LARGO}")}<p class="pegar">Cambia {"{LARGO}"} por el enlace de tu video largo.</p>{/if}
              </div>
              <Copiar texto={pq.descripcion} />
            </div>
            <div class="dato">
              <div><span>Etiquetas</span><p class="uno">{pq.etiquetas.join(", ")}</p></div>
              <Copiar texto={pq.etiquetas.join(", ")} />
            </div>
          </div>
        {/each}
      </section>
    {/if}
  {:else if !error}
    <p class="chico">Cargando…</p>
  {/if}
</aside>

<style>
  .detalle { display: grid; gap: 14px; position: sticky; top: 20px; max-height: calc(100vh - 40px); overflow-y: auto; }
  .pantalla { background: #000; border-radius: 8px; overflow: hidden; display: grid; place-items: center; }
  .pantalla video, .pantalla img { width: 100%; max-height: 58vh; display: block; object-fit: contain; }
  .pestanas { display: flex; gap: 6px; flex-wrap: wrap; }
  .pestanas button { display: inline-flex; gap: 6px; align-items: baseline; font-size: 12.5px; padding: 4px 12px; border-radius: 99px;
    border: 1px solid transparent; background: var(--c3); color: var(--t2); cursor: pointer; }
  .pestanas button:hover { color: var(--t); }
  .pestanas button[aria-selected="true"] { background: var(--o-fondo); color: var(--o); border-color: rgba(242, 179, 61, 0.35); }
  .pestanas small { font-size: 11px; opacity: 0.8; }
  .sin { display: grid; gap: 10px; justify-items: start; }
  h2 { font-size: 16px; line-height: 1.3; }
  .subir { display: grid; gap: 10px; padding-top: 12px; border-top: 1px solid var(--l); }
  h3 { font-size: 13.5px; font-weight: 700; color: var(--t2); }
  h4 { font-size: 13px; font-weight: 700; margin: 4px 0 2px; }
  .paquete { display: grid; gap: 6px; }
  .dato { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 10px; align-items: start; background: var(--c);
    border: 1px solid var(--l); border-radius: var(--radio-chico); padding: 8px 10px; }
  .dato span { font-size: 11.5px; font-weight: 600; color: var(--t3); }
  .dato p { margin: 1px 0 0; font-size: 13px; color: var(--t2); }
  .dato .pegar { color: var(--o); font-size: 12px; }
  .uno { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .varias { white-space: pre-line; display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
</style>
