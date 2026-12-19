<script>
  // Entrar con la cuenta de Claude sin salir del programa: Claude abre el navegador y aquí quedan el enlace
  // (por si no se abrió) y la caja para pegar el código. El programa no ve la contraseña.
  import { onDestroy, onMount } from "svelte";
  import { pedir } from "../lib/api.js";
  import Copiar from "./Copiar.svelte";

  let { alListo = () => {} } = $props();

  let sesion = $state({ estado: "nada", url: null, pide_codigo: false, mensaje: null });
  let codigo = $state("");
  let error = $state("");
  let enviando = $state(false);
  let reloj = null;

  const URL = "/api/claude/iniciar-sesion";

  function poner(e) {
    const antes = sesion.estado;
    sesion = e;
    clearTimeout(reloj);
    if (e.estado === "esperando") reloj = setTimeout(mirar, 1000);
    else if (e.estado === "listo" && antes === "esperando") alListo();
  }

  async function mirar() {
    try {
      poner(await pedir("GET", URL));
    } catch {
      reloj = setTimeout(mirar, 3000); // el programa no contestó: se vuelve a preguntar
    }
  }

  async function hacer(metodo, ruta, cuerpo) {
    error = "";
    enviando = true;
    try {
      poner(await pedir(metodo, ruta, cuerpo));
      codigo = "";
    } catch (e) {
      error = e.message;
    } finally {
      enviando = false;
    }
  }

  function enviarCodigo() {
    if (codigo.trim()) hacer("POST", "/api/claude/codigo", { codigo });
  }

  onMount(mirar); // pudo quedar uno a medias en otra pantalla
  onDestroy(() => clearTimeout(reloj));
</script>

<div class="entrar">
  {#if sesion.estado === "esperando"}
    <p><b>Se abrió tu navegador para entrar con tu cuenta de Claude.</b></p>
    <p class="chico">Entra ahí y vuelve aquí. Tu contraseña solo la ve la página de Claude.</p>
    {#if sesion.url}
      <p class="chico">¿No se abrió? <a href={sesion.url} target="_blank" rel="noopener noreferrer">Abrir la página de Claude</a> o <Copiar texto={sesion.url} etiqueta="copiar el enlace" />.</p>
    {/if}
    {#if sesion.pide_codigo}
      <!-- sin <form>: este componente también va dentro del formulario de Crear -->
      <div class="codigo">
        <label class="campo">
          <span>Pega aquí el código</span>
          <input type="text" bind:value={codigo} autocomplete="off" spellcheck="false"
            onkeydown={(ev) => { if (ev.key === "Enter") { ev.preventDefault(); enviarCodigo(); } }} />
        </label>
        <button type="button" class="btn" onclick={enviarCodigo} disabled={enviando || !codigo.trim()}>Enviar código</button>
      </div>
      <p class="chico">Solo hace falta si la página de Claude te muestra un código.</p>
    {/if}
    <div><button type="button" class="enlace" onclick={() => hacer("POST", "/api/claude/cancelar-sesion")}>Cancelar</button></div>
  {:else}
    {#if sesion.estado === "error"}<p class="mal" role="alert">{sesion.mensaje}</p>{/if}
    <div><button type="button" class="btn" onclick={() => hacer("POST", URL)} disabled={enviando}>Iniciar sesión en Claude</button></div>
  {/if}
  {#if error}<p class="mal" role="alert">{error}</p>{/if}
</div>

<style>
  .entrar { display: grid; gap: 8px; justify-items: start; }
  .codigo { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; width: 100%; }
  .codigo .campo { flex: 1 1 260px; max-width: 420px; }
  .mal { color: #f0938d; }
  a { color: var(--o); }
</style>
