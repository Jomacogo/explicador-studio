<script>
  // tipo: "bad" | "warn" | "ok"
  let { tipo = "warn", children } = $props();
</script>

<div class="aviso {tipo}" role={tipo === "bad" ? "alert" : "status"}>
  {@render children()}
</div>

<style>
  .aviso { border-radius: var(--radio); padding: 10px 14px; border: 1px solid; font-size: 13.5px; }
  .warn { background: rgba(232, 163, 58, 0.1); border-color: rgba(232, 163, 58, 0.45); color: #f3c47a; }
  .bad { background: var(--bad-fondo); border-color: rgba(229, 83, 75, 0.5); color: #f0938d; }
  .ok { background: var(--ok-fondo); border-color: rgba(76, 195, 138, 0.45); color: var(--ok); }
  .aviso :global(code) { font-family: ui-monospace, Consolas, monospace; background: rgba(0, 0, 0, 0.3); padding: 1px 6px; border-radius: 4px; color: var(--t); }
</style>
