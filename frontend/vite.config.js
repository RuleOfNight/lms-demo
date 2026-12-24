import { fileURLToPath } from "node:url";

const page = (name) => fileURLToPath(new URL(name, import.meta.url));

// The embedded chat is a separate build. Sharing chunks with the main app
// would change the order in which the main app's styles load.
export default ({ mode }) => ({
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
  build: {
    outDir: "../dist",
    emptyOutDir: mode !== "embed",
    rollupOptions: {
      input:
        mode === "embed"
          ? [page("embed.html"), page("demo.html"), page("nhan-xet.html")]
          : page("index.html"),
    },
  },
});
