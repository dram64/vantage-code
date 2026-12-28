import * as THREE from 'three';
import { FullScreenQuad } from 'three/examples/jsm/postprocessing/Pass.js';
import type { GroundId } from '../data';
import { WALKS } from './worlds';

const DIR = '/lab/planets/walk/';
export const FINE = 1024;
/** Metres across the repeating tile of fine relief, and how much wider its second copy is. */
export const TILE = 64;
export const WIDER = 3.7;
const TURN = 0.62;

interface MapInfo { n: number; step: number; low: number; size: number }
interface Info { sun: [number, number]; maps: MapInfo[]; fine: { low: number; size: number } }

interface Layer extends MapInfo {
  heights: Float32Array;
  /** Slope east, slope south, share of Sun seen (bare rock on the fine tile), share of sky seen. */
  slopes: THREE.WebGLRenderTarget;
}

export interface Terrain {
  id: GroundId;
  sun: THREE.Vector3;
  uniforms: Record<string, THREE.IUniform>;
  /** Half the width in metres of the sharpest map: as far as you can walk. */
  reach: number;
  height: (x: number, z: number) => number;
  /** Share of the Sun that clears the hills at a point. */
  lit: (x: number, z: number) => number;
  /** Share of bare rock in the fine relief at a point. */
  stony: (x: number, z: number) => number;
  dispose: () => void;
}

async function heights(file: string, n: number, low: number, size: number): Promise<Float32Array> {
  const r = await fetch(DIR + file);
  if (!r.ok || !r.body) throw new Error(`${file} did not load`);
  const steps = new Uint16Array(await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());
  const out = new Float32Array(n * n);
  for (let row = 0; row < n; row++) {
    let v = 0;
    for (let i = row * n; i < (row + 1) * n; i++) {
      v = (v + steps[i]) & 0xffff;
      out[i] = v * size + low;
    }
  }
  return out;
}

async function picture(file: string): Promise<{ texture: THREE.Texture; data: Uint8ClampedArray; n: number }> {
  const image = await createImageBitmap(await (await fetch(DIR + file)).blob());
  const g = new OffscreenCanvas(image.width, image.height).getContext('2d')!;
  g.drawImage(image, 0, 0);
  const { data } = g.getImageData(0, 0, image.width, image.height);
  const texture = new THREE.DataTexture(new Uint8Array(data.buffer), image.width, image.height, THREE.RGBAFormat);
  texture.minFilter = texture.magFilter = THREE.LinearFilter;
  texture.needsUpdate = true;
  return { texture, data, n: image.width };
}

function floats(data: Float32Array, n: number, format: THREE.PixelFormat = THREE.RedFormat): THREE.DataTexture {
  const t = new THREE.DataTexture(data, n, n, format, THREE.FloatType);
  t.needsUpdate = true;
  return t;
}

/** Turns a height map into a picture of its slopes, with smaller copies for distance. */
function slopes(gl: THREE.WebGLRenderer, height: THREE.Texture, light: THREE.Texture, n: number, step: number, wrap: boolean) {
  const target = new THREE.WebGLRenderTarget(n, n, {
    type: THREE.HalfFloatType, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter,
    depthBuffer: false, anisotropy: 8, wrapS: wrap ? THREE.RepeatWrapping : THREE.ClampToEdgeWrapping, wrapT: wrap ? THREE.RepeatWrapping : THREE.ClampToEdgeWrapping,
  });
  const quad = new FullScreenQuad(new THREE.ShaderMaterial({
    uniforms: { h: { value: height }, light: { value: light }, n: { value: n }, step_: { value: step } },
    vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }',
    fragmentShader: `uniform highp sampler2D h; uniform sampler2D light; uniform int n; uniform float step_; varying vec2 vUv;
      float at(ivec2 p) { return texelFetch(h, ${wrap ? '(p + n) % n' : 'clamp(p, ivec2(0), ivec2(n - 1))'}, 0).r; }
      void main() {
        ivec2 p = ivec2(gl_FragCoord.xy);
        vec2 s = vec2(at(p + ivec2(1, 0)) - at(p - ivec2(1, 0)), at(p + ivec2(0, 1)) - at(p - ivec2(0, 1))) / (2.0 * step_);
        gl_FragColor = vec4(s, texture2D(light, vUv).rg);
      }`,
  }));
  const before = gl.getRenderTarget();
  gl.setRenderTarget(target);
  quad.render(gl);
  gl.setRenderTarget(before);
  (quad.material as THREE.Material).dispose();
  quad.dispose();
  return target;
}

export async function loadTerrain(id: GroundId, gl: THREE.WebGLRenderer): Promise<Terrain> {
  const walk = WALKS[id];
  const info = (await (await fetch(`${DIR}ground.json`)).json() as Record<GroundId, Info>)[id];
  const names = ['near', 'mid', 'far'];
  const [maps, lights, fine, cover, textures] = await Promise.all([
    Promise.all(info.maps.map((m, i) => heights(`${id}-${names[i]}.bin`, m.n, m.low, m.size))),
    Promise.all(names.map((k) => picture(`${id}-${k}.webp`))),
    heights(`${id}-fine.bin`, FINE, info.fine.low, info.fine.size),
    picture(`${id}-fine.webp`),
    Promise.all(walk.textures.flatMap((t) => [`${t}.jpg`, `${t}-n.jpg`]).map((f) => new THREE.TextureLoader().loadAsync(DIR + f))),
  ]);
  textures.forEach((t, i) => {
    t.wrapS = t.wrapT = THREE.RepeatWrapping;
    t.anisotropy = 8;
    if (i % 2 === 0) t.colorSpace = THREE.SRGBColorSpace;
  });
  const layers: Layer[] = info.maps.map((m, i) => {
    const texture = floats(maps[i], m.n), slope = slopes(gl, texture, lights[i].texture, m.n, m.step, false);
    texture.dispose();
    return { ...m, heights: maps[i], slopes: slope };
  });
  // the two wide maps and the fine relief, all of one size, share a texture: graphics cards may allow only 16 at once
  const [, mid, far] = maps, shared = new Float32Array(FINE * FINE * 4);
  for (let i = 0; i < mid.length; i++) { shared[i * 4] = mid[i]; shared[i * 4 + 1] = far[i]; shared[i * 4 + 2] = fine[i]; }
  const heightTextures = [floats(maps[0], info.maps[0].n), floats(shared, FINE, THREE.RGBAFormat)];
  const fineTexture = floats(fine, FINE);
  const fineSlopes = slopes(gl, fineTexture, cover.texture, FINE, TILE / FINE, true);
  [...lights, cover].forEach((l) => l.texture.dispose());
  fineTexture.dispose();

  const [bearing, up] = info.sun.map(THREE.MathUtils.degToRad);
  const sun = new THREE.Vector3(Math.sin(bearing) * Math.cos(up), Math.sin(up), -Math.cos(bearing) * Math.cos(up));

  // The same smooth curve through nine neighbours as in the shader, so feet meet the ground that is drawn.
  const smooth = (a: Float32Array, n: number, px: number, pz: number, wrap: boolean) => {
    const cx = Math.floor(px + 0.5), cz = Math.floor(pz + 0.5), fx = px - cx, fz = pz - cz;
    const wx = [0.5 * (0.5 - fx) ** 2, 0.75 - fx * fx, 0.5 * (0.5 + fx) ** 2];
    const wz = [0.5 * (0.5 - fz) ** 2, 0.75 - fz * fz, 0.5 * (0.5 + fz) ** 2];
    let sum = 0;
    for (let j = 0; j < 3; j++) {
      for (let i = 0; i < 3; i++) {
        let x = cx + i - 1, z = cz + j - 1;
        if (wrap) { x = ((x % n) + n) % n; z = ((z % n) + n) % n; }
        else { x = Math.min(Math.max(x, 0), n - 1); z = Math.min(Math.max(z, 0), n - 1); }
        sum += a[z * n + x] * wx[i] * wz[j];
      }
    }
    return sum;
  };
  const cell = TILE / FINE, c = Math.cos(TURN) / WIDER, s = Math.sin(TURN) / WIDER;
  const height = (x: number, z: number) => {
    let h = 0;
    for (let i = layers.length - 1; i >= 0; i--) {
      const { n, step, heights: a } = layers[i];
      const px = x / step + n / 2, pz = z / step + n / 2;
      const inside = i === 2 ? 1 : Math.min(Math.max((n / 2 - 2 - Math.max(Math.abs(px - n / 2), Math.abs(pz - n / 2))) / 40, 0), 1);
      if (inside > 0) h += (smooth(a, n, px, pz, false) - h) * inside;
    }
    h += walk.fine[0] * smooth(fine, FINE, x / cell, z / cell, true);
    if (walk.fine[1]) h += walk.fine[1] * WIDER * smooth(fine, FINE, (x * c - z * s) / cell, (x * s + z * c) / cell, true);
    return h;
  };
  const half = (layers[0].n * layers[0].step) / 2;

  return {
    id, sun, height, reach: walk.reach ?? half - 60,
    lit: (x, z) => {
      const { data, n } = lights[0];
      const at = (v: number) => Math.min(Math.max(Math.round((v / half / 2 + 0.5) * n), 0), n - 1);
      return data[(at(z) * n + at(x)) * 4] / 255;
    },
    stony: (x, z) => {
      const at = (v: number) => ((Math.floor(v / cell) % FINE) + FINE) % FINE;
      return cover.data[(at(z) * FINE + at(x)) * 4] / 255;
    },
    uniforms: {
      uEye: { value: new THREE.Vector2() },
      uHeights: { value: heightTextures },
      uSlopes: { value: layers.map((l) => l.slopes.texture) },
      uGrid: { value: layers.map((l) => new THREE.Vector2(l.n, l.step)) },
      uFineSlopes: { value: fineSlopes.texture },
      uFine: { value: new THREE.Vector2(...walk.fine) },
      uTurn: { value: new THREE.Vector2(c, s) },
      uColors: { value: [textures[0], textures[2], textures[4]] },
      uDetails: { value: [textures[1], textures[3], textures[5]] },
      uRadius: { value: walk.radius },
      uBare: { value: walk.bare },
      uSlabs: { value: walk.slabs },
      uOpposition: { value: walk.opposition },
    },
    dispose: () => {
      layers.forEach((l) => l.slopes.dispose());
      heightTextures.forEach((t) => t.dispose());
      fineSlopes.dispose();
      textures.forEach((t) => t.dispose());
    },
  };
}
