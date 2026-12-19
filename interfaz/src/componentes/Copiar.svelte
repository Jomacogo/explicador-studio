<script>
  // Copia `texto` (o lo que devuelva `obtener()`) al portapapeles y lo confirma en el mismo botón.
  let { texto = "", obtener = null, etiqueta = "copiar", clase = "enlace" } = $props();
  let hecho = $state(false);
  let error = $state("");

  async function copiar() {
    error = "";
    try {
      const t = obtener ? await obtener() : texto;
      try {
        await navigator.clipboard.writeText(t);
      } catch {
        const a = Object.assign(document.createElement("textarea"), { value: t });
        document.body.append(a); a.select(); document.execCommand("copy"); a.remove();
      }
      hecho = true;
      setTimeout(() => (hecho = false), 2000);
    } catch (e) {
      error = e.message;
    }
  }
</script>

<button type="button" class={clase} onclick={copiar} title={error || undefined}>{hecho ? "Copiado ✓" : etiqueta}</button>
