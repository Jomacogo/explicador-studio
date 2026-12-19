<script>
  import { onMount } from "svelte";
  import { pedir } from "./lib/api.js";
  import { alCambiar, conectar } from "./lib/eventos.svelte.js";
  import { conFotos, loQueFalta, refrescar } from "./lib/programa.svelte.js";
  import { enlace, reemplazar, ruta } from "./lib/rutas.svelte.js";
  import Aviso from "./componentes/Aviso.svelte";
  import Ajustes from "./paginas/Ajustes.svelte";
  import Biblioteca from "./paginas/Biblioteca.svelte";
  import Componentes from "./paginas/Componentes.svelte";
  import Crear from "./paginas/Crear.svelte";

  const SECCIONES = [
    ["crear", "Crear video"],
    ["biblioteca", "Biblioteca"],
    ["componentes", "Componentes"],
    ["ajustes", "Ajustes"],
  ];

  let salida = $state("abierto"); // abierto | confirmar | cerrado | desinstalado
  let mensajeSalir = $state("");
  let errorSalir = $state("");

  const seccion = $derived(SECCIONES.some(([s]) => s === ruta.partes[0]) ? ruta.partes[0] : "crear");
  const falta = $derived(loQueFalta());

  onMount(() => {
    conectar();
    refrescar().then(() => {
      if (!location.hash && loQueFalta()) reemplazar("componentes"); // recién abierto: lo primero es instalar
    });
    return alCambiar((t, antes) => {
      if (t.tipo === "instalar" && t.estado !== antes?.estado) refrescar();
    });
  });

  async function salir(forzar = false) {
    errorSalir = "";
    try {
      await pedir("POST", "/api/salir", { forzar });
      salida = "cerrado";
      setTimeout(() => window.close(), 400);
    } catch (e) {
      if (e.estado === 409) {
        mensajeSalir = e.message;
        salida = "confirmar";
      } else {
        errorSalir = e.message;
      }
    }
  }
</script>

{#if salida === "desinstalado"}
  <main class="cerrado">
    <h1>Explicador Studio</h1>
    <p class="sub">Se está desinstalando. Cierra esta ventana para que termine.</p>
  </main>
{:else if salida === "cerrado"}
  <main class="cerrado">
    <h1>Explicador Studio se cerró</h1>
    <p class="sub">Ya puedes cerrar esta ventana.</p>
  </main>
{:else}
  <div class="marco">
    <nav class="lado" aria-label="Menú">
      <a class="logo" href={enlace("crear")}>Explicador <span>Studio</span></a>
      <ul>
        {#each SECCIONES as [s, nombre] (s)}
          <li><a href={enlace(s)} aria-current={seccion === s ? "page" : undefined}>{nombre}</a></li>
        {/each}
      </ul>
      <div class="pie">
        {#if conFotos()}
          <p>Todo corre en tu PC. Solo usan internet Claude, con tu cuenta, y las fotos de archivo de Wikimedia Commons.</p>
        {:else}
          <p>Todo corre en tu PC. Solo usa internet Claude, con tu cuenta.</p>
        {/if}
        <button type="button" class="btn x salir" onclick={() => salir(false)}>Salir</button>
        {#if errorSalir}<p class="mal">{errorSalir}</p>{/if}
      </div>
    </nav>

    <main class="principal">
      {#if falta && seccion === "crear"}
        <Aviso tipo="warn">Falta instalar {falta}. <a href={enlace("componentes")}>Ve a Componentes</a></Aviso>
      {/if}
      {#if seccion === "componentes"}
        <Componentes />
      {:else if seccion === "ajustes"}
        <Ajustes alDesinstalar={() => (salida = "desinstalado")} />
      {:else if seccion === "biblioteca"}
        <Biblioteca id={ruta.partes[1]} />
      {:else}
        <Crear id={ruta.partes[1]} paso={ruta.partes[2]} marcado={ruta.partes[3]} />
      {/if}
    </main>
  </div>

  {#if salida === "confirmar"}
    <div class="velo">
      <div class="dialogo caja" role="alertdialog" aria-modal="true" aria-labelledby="t-salir" aria-describedby="d-salir">
        <h2 id="t-salir">¿Salir ahora?</h2>
        <p id="d-salir" class="sub">{mensajeSalir}</p>
        <div class="fila">
          <button type="button" class="btn peligro" onclick={() => salir(true)}>Salir y detenerlo</button>
          <button type="button" class="btn g" onclick={() => (salida = "abierto")}>Seguir trabajando</button>
        </div>
      </div>
    </div>
  {/if}
{/if}

<style>
  .marco { display: grid; grid-template-columns: 176px minmax(0, 1fr); min-height: 100vh; }
  .lado { background: var(--lado); border-right: 1px solid #000; padding: 18px 10px 14px; display: flex; flex-direction: column; position: sticky; top: 0; height: 100vh; }
  .logo { font-weight: 800; font-size: 15.5px; padding: 0 8px 18px; text-decoration: none; letter-spacing: 0.01em; }
  .logo span { color: var(--o); }
  ul { list-style: none; margin: 0; padding: 0; display: grid; gap: 2px; }
  ul a { display: block; padding: 8px 10px; border-radius: var(--radio-chico); color: var(--t2); text-decoration: none; }
  ul a:hover { color: var(--t); background: rgba(255, 255, 255, 0.03); }
  ul a[aria-current="page"] { background: var(--c3); color: var(--t); font-weight: 600; }
  .pie { margin-top: auto; padding: 0 8px; display: grid; gap: 12px; }
  .pie p { font-size: 11.5px; color: var(--t3); line-height: 1.4; }
  .salir { justify-content: center; }
  .mal { color: #f0938d; }
  .principal { padding: 26px 32px 48px; max-width: 1180px; width: 100%; display: grid; gap: 20px; align-content: start; }
  .velo { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.55); display: grid; place-items: center; padding: 20px; }
  .dialogo { max-width: 440px; display: grid; gap: 14px; box-shadow: 0 20px 60px rgba(0, 0, 0, 0.5); }
  .cerrado { min-height: 100vh; display: grid; place-content: center; text-align: center; gap: 6px; }
  @media (max-width: 720px) {
    .marco { grid-template-columns: 1fr; }
    .lado { position: static; height: auto; flex-direction: row; flex-wrap: wrap; align-items: center; gap: 10px; }
    .logo { padding-bottom: 0; }
    ul { display: flex; flex-wrap: wrap; }
    .pie { display: contents; }
    .salir { margin-left: auto; }
    .pie p { order: 10; flex-basis: 100%; padding: 0 8px; }
    .principal { padding: 18px; }
  }
</style>
