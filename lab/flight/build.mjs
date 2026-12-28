// Compiles the C++ in engine/ to WebAssembly: node lab/flight/build.mjs [rocket|jet|tunnel ...]
// Needs Zig, used here only as a C++ compiler: put zig on PATH or set ZIG to its path.
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const zig = process.env.ZIG ?? 'zig';
const cache = process.env.ZIG_GLOBAL_CACHE_DIR;
const names = process.argv.length > 2 ? process.argv.slice(2) : ['rocket', 'jet', 'tunnel'];

for (const name of names) {
  execFileSync(zig, [
    'c++', '-target', 'wasm32-wasi', '-mexec-model=reactor', '-O3', '-ffast-math', '-msimd128', '-std=c++20', '-Wall', '-Wextra',
    '-fno-exceptions', '-fno-rtti', '-s', '-o', here(`../../public/lab/flight/${name}.wasm`), here(`engine/${name}.cpp`),
  ], { stdio: 'inherit', env: { ...process.env, ...(cache && { ZIG_LOCAL_CACHE_DIR: cache }) } });
}
