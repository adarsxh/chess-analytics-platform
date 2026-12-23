// Copies the in-browser Stockfish (stockfish.js, lite single-threaded build, ADR-050) from
// node_modules to public/engine/, where the game page's Web Worker loads it. Runs before
// `dev` and `build`; the copied files aren't committed (public/engine/ is ignored).
import { copyFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const from = join(root, "node_modules", "stockfish");
const to = join(root, "public", "engine");
mkdirSync(to, { recursive: true });
for (const file of ["bin/stockfish-19-lite-single.js", "bin/stockfish-19-lite-single.wasm", "Copying.txt"]) {
  copyFileSync(join(from, file), join(to, file.split("/").pop()));
}
console.log("engine copied to public/engine/");
