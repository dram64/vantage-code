/** Loads one of the C++ modules in lab/flight/engine. Works in the page, in a worker and in Node tests. */
export interface Engine {
  call: Record<string, (...args: number[]) => number>;
  /** Live view of `n` doubles at a pointer a module returned. Take a new one after each call. */
  f64: (ptr: number, n: number) => Float64Array;
  f32: (ptr: number, n: number) => Float32Array;
}

export async function instantiate(bytes: BufferSource): Promise<Engine> {
  const { instance } = await WebAssembly.instantiate(bytes, {});
  const { memory, _initialize, ...call } = instance.exports as Record<string, never> & { memory: WebAssembly.Memory; _initialize?: () => void };
  _initialize?.();
  return { call, f64: (ptr, n) => new Float64Array(memory.buffer, ptr, n), f32: (ptr, n) => new Float32Array(memory.buffer, ptr, n) };
}

export async function loadEngine(name: 'rocket' | 'jet' | 'tunnel'): Promise<Engine> {
  // Asks the server whether its copy is newer, so the page never runs on yesterday’s physics.
  const res = await fetch(`${import.meta.env.BASE_URL}lab/flight/${name}.wasm`, { cache: 'no-cache' });
  if (!res.ok) throw new Error('The physics engine did not load.');
  return instantiate(await res.arrayBuffer());
}
