import path from "node:path"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// Registry, build çıktısını /ui altında sunar. `npm run dev` ise API'yi registry'ye proxy'ler.
export default defineConfig({
  base: "/ui/",
  plugins: [react()],
  resolve: { alias: { "@": path.resolve(__dirname, "./src") } },
  server: { proxy: { "/v1": "http://127.0.0.1:8002" } },
})
