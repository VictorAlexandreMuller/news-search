import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // bandeiras (SVG) viram arquivos separados, carregados só quando exibidos
  build: { assetsInlineLimit: (file) => (file.endsWith(".svg") ? false : undefined) },
  server: {
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
