// Bundles src/ into dist/. FastAPI serves dist/ at http://localhost:8000
import * as esbuild from "esbuild";
import { cpSync, mkdirSync } from "node:fs";

mkdirSync("dist", { recursive: true });
cpSync("public", "dist", { recursive: true });
const opts = {
  entryPoints: ["src/main.jsx"], bundle: true, outfile: "dist/app.js", jsx: "automatic",
  minify: true, sourcemap: false, target: ["es2020"], loader: { ".jsx": "jsx" },
  define: { "process.env.NODE_ENV": '"production"' },
};
if (process.argv.includes("--watch")) {
  const ctx = await esbuild.context(opts);
  await ctx.watch();
  console.log("watching src/ ...");
} else {
  await esbuild.build(opts);
  console.log("built dist/");
}
