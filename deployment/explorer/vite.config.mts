import { defineConfig } from "vite";
import { nodePolyfills } from "vite-plugin-node-polyfills";
export default defineConfig({
  root: "examples",
  plugins: [nodePolyfills()],
  build: { outDir: "../dist/site", emptyOutDir: true },
});
