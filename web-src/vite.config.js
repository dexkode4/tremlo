// Builds the browser view into ONE file, web/index.html, with all code, styles and fonts inlined,
// so it works offline and when opened straight from disk. The graph data stays in web/graph.js,
// which `tremlo export` rewrites without needing a rebuild.
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { viteSingleFile } from "vite-plugin-singlefile";

export default defineConfig(({ command }) => ({
  plugins: [react(), viteSingleFile()],
  // In `npm run dev`, serve ../web so graph.js is available; in a build, leave web/ alone.
  publicDir: command === "serve" ? "../web" : false,
  build: {
    outDir: "../web",
    emptyOutDir: false, // keep graph.js and graph.json
    reportCompressedSize: false,
  },
  server: { fs: { allow: [".."] } },
}));
