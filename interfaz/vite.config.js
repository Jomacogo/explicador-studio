import { defineConfig } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";

// Todo sale a dist/ como archivos propios (nada en línea ni de Internet): el servidor solo entrega / y /assets.
export default defineConfig({
  plugins: [svelte()],
  base: "/",
  build: { outDir: "dist", emptyOutDir: true, assetsInlineLimit: 0 },
});
