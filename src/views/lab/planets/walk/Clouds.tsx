import { useEffect, useMemo } from 'react';
import { useFrame, useThree } from '@react-three/fiber';
import * as THREE from 'three';
import { theme } from '../../../../theme';
import type { GasId } from '../data';
import { GASES } from './gases';

const RADIUS: Record<GasId, number> = { jupiter: 71492, saturn: 60268, uranus: 25559, neptune: 24764 };
/** Moons you could see from the clouds: bearing and height in the sky, and width in degrees. */
const MOONS: Record<GasId, [number, number, number][]> = {
  jupiter: [[305, 31, 0.59], [338, 22, 0.27]], saturn: [], uranus: [[300, 34, 0.26]], neptune: [[318, 30, 0.47]],
};
const SPAN = 128;

const FULL = 'varying vec2 vP; void main() { vP = position.xy; gl_Position = vec4(position.xy, 1.0, 1.0); }';

/** A block of repeating noise: soft billows in red, cells of three sizes in the rest. Painted by the graphics card at the start. */
export function billows(gl: THREE.WebGLRenderer) {
  const target = new THREE.WebGL3DRenderTarget(SPAN, SPAN, SPAN, { depthBuffer: false, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter, magFilter: THREE.LinearFilter });
  const t = target.texture;
  t.wrapS = t.wrapT = t.wrapR = THREE.RepeatWrapping;
  const material = new THREE.ShaderMaterial({
    uniforms: { uZ: { value: 0 } }, vertexShader: FULL, depthTest: false,
    fragmentShader: /* glsl */ `varying vec2 vP; uniform float uZ;
      vec3 hash(vec3 p, float n) {
        uvec3 q = uvec3(ivec3(mod(p, n))) * uvec3(1597334673u, 3812015801u, 2798796415u);
        uint h = q.x ^ q.y ^ q.z;
        return vec3((uvec3(h) * uvec3(1597334673u, 3812015801u, 2798796415u)) >> 8) / 16777215.0;
      }
      float cells(vec3 p, float n) {
        p *= n;
        vec3 i = floor(p), f = p - i;
        float d = 9.0;
        for (int x = -1; x <= 1; x++) for (int y = -1; y <= 1; y++) for (int z = -1; z <= 1; z++) {
          vec3 o = vec3(x, y, z), r = o + hash(i + o, n) - f;
          d = min(d, dot(r, r));
        }
        return 1.0 - min(sqrt(d), 1.0);
      }
      float smooth_(vec3 p, float n) {
        p *= n;
        vec3 i = floor(p), f = p - i, u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
        float s = 0.0;
        for (int k = 0; k < 8; k++) {
          vec3 o = vec3(k & 1, (k >> 1) & 1, k >> 2), w = mix(1.0 - u, u, o);
          s += w.x * w.y * w.z * dot(normalize(hash(i + o, n) * 2.0 - 1.0 + 0.001), f - o);
        }
        return s;
      }
      void main() {
        vec3 p = vec3(vP * 0.5 + 0.5, uZ);
        float s = 0.0, a = 1.0;
        for (float n = 4.0; n < 40.0; n *= 2.0) { s += a * smooth_(p, n); a *= 0.55; }
        float w = cells(p, 4.0) * 0.6 + cells(p, 8.0) * 0.27 + cells(p, 16.0) * 0.13;
        float soft = clamp(s * 0.75 + 0.5, 0.0, 1.0);
        gl_FragColor = vec4(clamp((soft - (0.95 - w) * 0.62) / (1.0 - (0.95 - w) * 0.62), 0.0, 1.0), cells(p, 6.0), cells(p, 12.0), cells(p, 24.0));
      }`,
  });
  const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material), scene = new THREE.Scene().add(quad), camera = new THREE.Camera();
  quad.frustumCulled = false;
  const before = gl.getRenderTarget();
  for (let z = 0; z < SPAN; z++) {
    material.uniforms.uZ.value = (z + 0.5) / SPAN;
    gl.setRenderTarget(target, z);
    gl.render(scene, camera);
  }
  gl.setRenderTarget(before);
  quad.geometry.dispose();
  material.dispose();
  return target;
}

const MARCH = /* glsl */ `
varying vec2 vP;
uniform highp sampler3D uNoise; uniform sampler2D uRing; uniform sampler2D uPast;
uniform mat4 uUnview, uPastView; uniform vec3 uEye, uMoved, uSun; uniform vec2 uLens, uSize;
uniform vec3 uTop, uLow, uSunColor, uDecks[3], uBand, uDeep; uniform vec4 uDeck[3]; uniform vec3 uMoons[2];
uniform float uScale, uDrawn, uHaze, uRadius, uTime, uFrame, uDisc, uKeep, uFlash, uRings; uniform vec3 uFlashAt;

float hash12(vec2 p) { vec3 q = fract(vec3(p.xyx) * 0.1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
float grain() { return fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))) + 0.61803399 * mod(uFrame, 64.0)); }

/** Clouds at a point: how thick, and which layer. The coarser the step, the blurrier the noise that is read. */
float cloud(vec3 p, float coarse, bool fine, out float layer, out float up) {
  layer = 0.0; up = 0.0;
  for (int i = 0; i < 3; i++) {
    vec4 d = uDeck[i];
    if (p.y < d.x || p.y > d.y) continue;
    layer = float(i);
    up = (p.y - d.x) / (d.y - d.x);
    vec3 q = vec3(p.x / uDrawn + uTime * (0.03 - 0.011 * layer), p.y * 1.25, p.z) / uScale + layer * vec3(0.37, 0.13, 0.71);
    float lod = log2(max(coarse / uScale * ${SPAN}.0 * 0.6, 1.0));
    vec4 wide = textureLod(uNoise, q * 0.17 + vec3(0.0, layer * 0.3 - q.y * 0.17, 0.0), max(lod - 2.0, 0.0));
    float cover = d.z + 0.34 * (wide.g - 0.52) + 0.18 * (wide.r - 0.35);
    // flat below, heaped above; tall towers only where there is plenty of cloud
    float tall = clamp(0.35 + 1.5 * (cover - 0.35), 0.25, 1.0);
    float shape = smoothstep(0.0, 0.12, up) * smoothstep(tall, tall * 0.35, up);
    // a second, smaller size of billow breaks up the round lumps
    float base = textureLod(uNoise, q, max(lod - 1.0, 0.0)).r * 0.8 + textureLod(uNoise, q * 2.7 + 0.4, lod).r * 0.24;
    float v = base * 1.35 * shape - (1.0 - cover) * 0.62;
    if (v <= 0.0) return 0.0;
    if (fine) {
      vec4 n = textureLod(uNoise, q * 4.3 + vec3(0.0, uTime * 0.02, 0.0), lod);
      float bits = n.g * 0.6 + n.b * 0.28 + n.a * 0.12;
      if (coarse < 2.0) { vec4 m = textureLod(uNoise, q * 17.0, lod); bits = mix(bits, m.g * 0.6 + m.b * 0.4, 0.42 * (1.0 - coarse * 0.5)); }
      v -= mix(1.0 - bits, bits, smoothstep(0.05, 0.4, up)) * 0.85 * (1.0 - smoothstep(0.1, 0.95, v));
    }
    return clamp(v * 4.5, 0.0, 1.0) * d.w * mix(0.55, 1.0, up);
  }
  return 0.0;
}

float phase(float c, float g) { float k = 1.0 + g * g - 2.0 * g * c; return (1.0 - g * g) / (4.0 * k * sqrt(k)); }

vec3 stripes(vec3 p, float layer) {
  float z = p.z + 34.0 * (textureLod(uNoise, vec3(p.x / 1900.0, 0.2, p.z / 900.0), 0.0).g - 0.5) * 6.0;
  float s = 0.5 + 0.34 * sin(z / 71.0) + 0.24 * sin(z / 29.0 + 1.3);
  vec3 c = layer < 0.5 ? uDecks[0] : layer < 1.5 ? uDecks[1] : uDecks[2];
  return mix(c, uBand, smoothstep(0.35, 0.9, s) * (layer < 0.5 ? 0.62 : 0.8));
}

vec3 skyAt(vec3 d) {
  float near = max(dot(d, uSun), 0.0);
  vec3 c = mix(uLow, uTop, pow(clamp(d.y, 0.0, 1.0), 0.42));
  return c * 0.72 + uSunColor * uLow * (0.42 * pow(near, 7.0) + 0.9 * pow(near, 90.0));
}

vec3 heavens(vec3 d) {
  vec3 c = skyAt(d);
  c += uSunColor * 900.0 * smoothstep(uDisc - 0.0000006, uDisc + 0.0000006, dot(d, uSun)) * step(0.0, d.y);
  c += uSunColor * 5.0 * pow(max(dot(d, uSun), 0.0), 6000.0);
  if (uRings > 0.0 && d.y > 0.0) { // Saturn's rings lie over the equator, to the south of us
    vec3 axis = vec3(0.0, 0.53, -0.848), o = vec3(0.0, uRadius, 0.0);
    float t = -dot(o, axis) / dot(d, axis), r = length(o + d * t);
    if (t > 0.0) {
      vec4 ring = texture2D(uRing, vec2((r - 74500.0) / (140220.0 - 74500.0), 0.5));
      float in_ = step(74500.0, r) * step(r, 140220.0);
      c = mix(c, uSunColor * ring.rgb * 1.25, ring.a * in_ * 0.72 * smoothstep(0.0, 0.16, d.y));
    }
  }
  // thin ice cloud high above, combed out by the wind
  if (d.y > 0.01) {
    vec2 p = d.xz * 30.0 / (d.y + 0.05) / uScale + uTime * vec2(0.006, 0.0);
    float comb = textureLod(uNoise, vec3(p.x * 0.05, 0.1, p.y * 0.22), 0.0).r + 0.5 * textureLod(uNoise, vec3(p.x * 0.17 + p.y * 0.08, 0.6, p.y * 0.9), 0.0).r, patch_ = textureLod(uNoise, vec3(p * 0.03, 0.4), 0.0).g;
    c = mix(c, uSunColor * uDecks[0] * (0.55 + 1.6 * pow(max(dot(d, uSun), 0.0), 6.0)), 0.55 * smoothstep(0.35, 0.95, comb) * smoothstep(0.3, 0.75, patch_) * smoothstep(0.01, 0.12, d.y));
  }
  for (int i = 0; i < 2; i++) if (uMoons[i].y > 0.0) {
    vec3 m = uMoons[i]; float up = radians(m.y), b = radians(m.x), size = radians(m.z) * 1.0;
    vec3 to = vec3(sin(b) * cos(up), sin(up), -cos(b) * cos(up)), off = d - to * dot(d, to);
    float e = length(off) / (size * 0.5);
    if (e < 1.0 && dot(d, to) > 0.0) c = mix(c, uSunColor * (0.55 + 0.2 * textureLod(uNoise, off * 60.0, 0.0).g) * max(dot(normalize(off / (size * 0.5) - to * sqrt(1.0 - e * e)), uSun), 0.0) * 1.6 + c * 0.5, smoothstep(1.0, 0.9, e));
  }
  return c;
}

void main() {
  vec3 d = normalize(mat3(uUnview) * vec3(vP * uLens, -1.0));
  float mu = dot(d, uSun), blend = mix(phase(mu, 0.72), phase(mu, -0.18), 0.42);
  float roof = uDeck[0].y, floor_ = uDeck[2].x - 40.0;
  float t = 0.0, seen = 1.0, depth = 0.0, weight = 0.0, k = float(STEPS);
  // above the clouds, skip straight to them
  if (uEye.y > roof) {
    float b = d.y + 0.0, c = (uEye.y - roof);
    float disc = b * b * uRadius * uRadius - 2.0 * uRadius * c;
    t = (b < 0.0 && disc > 0.0) ? max(-b * uRadius - sqrt(disc), 0.0) : 1e9;
  }
  vec3 light = vec3(0.0);
  float first = t, j = grain(), sure = 0.0;
  float grow = pow(2600.0 / 0.35, 1.0 / k) - 1.0;
  if (t < 1e8) for (int i = 0; i < STEPS; i++) {
    float gone = t - first, step_ = max((0.35 + gone) * grow * 0.9, 0.06);
    float s = t + step_ * j;
    vec3 p = uEye + d * s;
    p.y += s * s * (1.0 - d.y * d.y) / (2.0 * uRadius);
    if (p.y > roof + 0.5 && d.y > -0.001 && s > 2.0) break;
    if (p.y < floor_) break;
    float layer, up, v = cloud(p, step_, true, layer, up);
    if (v > 0.002) {
      float shade = 0.0, l = uScale * 0.012, a, b;
      for (int n = 0; n < SUNS; n++) {
        vec3 q = p + uSun * l * (0.6 + 0.8 * fract(j + float(n) * 0.37));
        if (q.y > roof) break;
        shade += cloud(q, max(step_, l), n < 2, a, b) * l;
        l *= 2.4;
      }
      vec3 color = stripes(p, layer);
      // light that has bounced around inside spreads further than light that comes straight
      float thick = shade * 1.15, straight = exp(-thick) * blend * 2.1 + exp(-thick * 0.3) * 0.34 + exp(-thick * 0.07) * 0.1;
      float dark = exp(-0.012 * max(roof - p.y, 0.0));
      vec3 glow = uSunColor * straight * 5.2 * mix(0.45, 1.0, dark) * mix(vec3(1.0), color, 0.35);
      glow += mix(uLow * color, uTop, 0.3) * (0.1 + 0.34 * up) * (0.25 + 0.75 * dark);
      vec3 f = p - uFlashAt;
      glow += vec3(0.75, 0.85, 1.0) * uFlash * 260.0 / (18.0 + dot(f, f));
      float through = exp(-v * step_ * 1.5);
      vec3 here = glow * color;
      float air_ = exp(-s * uHaze);
      here = mix(skyAt(normalize(vec3(d.x, max(d.y, 0.0), d.z))), here, air_);
      light += seen * (1.0 - through) * here;
      depth += seen * (1.0 - through) * s;
      weight += seen * (1.0 - through);
      seen *= through;
      if (seen < 0.012) { seen = 0.0; break; }
    }
    t += step_;
  }
  float far = weight > 0.02 ? depth / weight : 900.0;
  float drop = clamp((roof - uEye.y) / (roof - uDeck[2].x), 0.0, 1.0);
  vec3 back = heavens(d);
  // no floor: the air itself closes in, warmer and darker with depth
  vec3 pit = mix(uDeep, uLow * 0.5, 0.35 * (1.0 - drop)) * (0.5 + 0.9 * exp(-2.4 * drop));
  float horizon = -sqrt(max(2.0 * (uEye.y - roof), 0.0) / uRadius);
  back = mix(back, mix(skyAt(vec3(d.x, 0.0, d.z)), pit, smoothstep(0.0, 0.3, horizon - d.y)), smoothstep(horizon + 0.012, horizon - 0.012, d.y));
  back = mix(back, pit, drop * (0.35 + 0.65 * smoothstep(0.5, -0.2, d.y)));
  light += seen * back;
  light *= mix(vec3(1.0), mix(vec3(1.0), uDecks[1], 0.6) * 0.62, drop);

  // mix with the last picture, moved to where it would be seen from here
  vec3 p = d * far;
  vec4 was = uPastView * vec4(p + uMoved, 1.0);
  vec2 uv = was.xy / was.w * 0.5 + 0.5;
  float keep = uKeep * step(0.0, was.w) * step(0.0, min(uv.x, uv.y)) * step(max(uv.x, uv.y), 1.0);
  vec3 past = texture2D(uPast, uv).rgb;
  if (any(isnan(light))) light = vec3(0.0);
  float jump = length(past - light) / (0.35 + length(light) + length(past));
  gl_FragColor = vec4(mix(min(light, vec3(60.0)), past, keep * (1.0 - 0.75 * smoothstep(0.35, 0.8, jump))), far);
}`;

/** The view of the flyer, in km, and what else the clouds need to know each frame. */
export interface Flight { at: THREE.Vector3; /** How thick the cloud around the drone is. */ mist: number; clock: number; flash: number; flashAt: THREE.Vector3 }

export default function Clouds({ id, flight, small, sun }: { id: GasId; flight: Flight; small: boolean; sun: THREE.Vector3 }) {
  const { gl, scene } = useThree();
  const kit = useMemo(() => {
    const g = GASES[id], c = theme.color.fly[id], color = (s: string) => new THREE.Color(s);
    const ring = new THREE.TextureLoader().load('/solar/textures/saturn_ring.png');
    ring.colorSpace = THREE.SRGBColorSpace;
    const make = () => new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, depthBuffer: false });
    const moons = MOONS[id].map((m) => new THREE.Vector3(...m));
    while (moons.length < 2) moons.push(new THREE.Vector3());
    const material = new THREE.ShaderMaterial({
      depthTest: false, depthWrite: false, vertexShader: FULL, fragmentShader: MARCH, defines: { STEPS: small ? 56 : 104, SUNS: small ? 4 : 5 },
      uniforms: {
        uNoise: { value: null }, uRing: { value: ring }, uPast: { value: null }, uUnview: { value: new THREE.Matrix4() }, uPastView: { value: new THREE.Matrix4() },
        uEye: { value: new THREE.Vector3() }, uMoved: { value: new THREE.Vector3() }, uSun: { value: sun }, uLens: { value: new THREE.Vector2() }, uSize: { value: new THREE.Vector2() },
        uTop: { value: color(c.top) }, uLow: { value: color(c.low) }, uSunColor: { value: color(c.sun) }, uDecks: { value: c.decks.map(color) }, uBand: { value: color(c.band) }, uDeep: { value: color(c.deep) },
        uDeck: { value: g.decks.map((d) => new THREE.Vector4(d.base, d.top, d.cover, d.thick)) }, uMoons: { value: moons },
        uScale: { value: g.scale }, uDrawn: { value: g.drawn }, uHaze: { value: g.haze }, uRadius: { value: RADIUS[id] }, uTime: { value: 0 }, uFrame: { value: 0 },
        uDisc: { value: Math.cos(THREE.MathUtils.degToRad(g.sun.size / 2)) }, uKeep: { value: 0 }, uFlash: { value: 0 }, uFlashAt: { value: flight.flashAt }, uRings: { value: g.rings ? 1 : 0 },
      },
    });
    const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material);
    quad.frustumCulled = false;
    const show = new THREE.ShaderMaterial({
      depthTest: false, depthWrite: false, vertexShader: FULL, uniforms: { uMap: { value: null } },
      fragmentShader: 'varying vec2 vP; uniform sampler2D uMap; void main() { gl_FragColor = vec4(texture2D(uMap, vP * 0.5 + 0.5).rgb, 1.0); }',
    });
    return { noise: null as THREE.WebGL3DRenderTarget | null, ring, targets: [make(), make()], material, quad, scene: new THREE.Scene().add(quad), show, eye: new THREE.Camera(), past: new THREE.Matrix4(), was: new THREE.Vector3(1e9, 0, 0), share: small ? 0.42 : 0.6, slow: 0, frame: 0 };
  }, [id, small, sun, flight]);
  useEffect(() => () => {
    kit.noise?.dispose();
    kit.noise = null;
    kit.ring.dispose();
    kit.targets.forEach((t) => t.dispose());
    kit.material.dispose();
    kit.quad.geometry.dispose();
    kit.show.dispose();
  }, [kit]);

  // light on the drone from the sky above and the clouds below
  useEffect(() => {
    const c = theme.color.fly[id], world = new THREE.Scene();
    const ball = new THREE.Mesh(new THREE.SphereGeometry(10, 32, 16), new THREE.ShaderMaterial({
      side: THREE.BackSide, uniforms: { a: { value: new THREE.Color(c.top) }, b: { value: new THREE.Color(c.low) }, f: { value: new THREE.Color(c.decks[1]) } },
      vertexShader: 'varying vec3 vN; void main() { vN = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: 'varying vec3 vN; uniform vec3 a, b, f; void main() { gl_FragColor = vec4(vN.y > 0.0 ? mix(b, a, pow(vN.y, 0.5)) : mix(b, f, min(-vN.y * 3.0, 1.0)), 1.0); }',
    }));
    const maker = new THREE.PMREMGenerator(gl), target = maker.fromScene(world.add(ball));
    scene.environment = target.texture;
    maker.dispose();
    ball.geometry.dispose();
    ball.material.dispose();
    return () => { scene.environment = null; target.dispose(); };
  }, [gl, scene, id]);

  useFrame(({ camera, size }, dt) => {
    const lens = camera as THREE.PerspectiveCamera, { uniforms: u } = kit.material;
    u.uNoise.value = (kit.noise ??= billows(gl)).texture;
    // draw fewer pixels on slower machines
    kit.slow += (Math.min(dt, 0.1) - kit.slow) * 0.04;
    if (kit.frame++ % 45 === 44) {
      if (kit.slow > 0.021) kit.share = Math.max(kit.share * 0.85, 0.22);
      else if (kit.slow < 0.0125) kit.share = Math.min(kit.share * 1.08, small ? 0.5 : 0.75);
    }
    const w = Math.max(Math.round(Math.min(size.width * kit.share, 1300)), 16), h = Math.max(Math.round((w * size.height) / size.width), 16);
    const [now, before] = kit.frame % 2 ? kit.targets : [kit.targets[1], kit.targets[0]];
    if (Math.abs(now.width - w) > 1) now.setSize(w, h);
    const eye = u.uEye.value as THREE.Vector3;
    eye.copy(camera.position).multiplyScalar(0.001).add(flight.at);
    (u.uMoved.value as THREE.Vector3).copy(eye).sub(kit.was);
    u.uKeep.value = (u.uMoved.value as THREE.Vector3).length() < 5 && kit.frame > 2 ? 0.92 : 0;
    kit.was.copy(eye);
    (u.uUnview.value as THREE.Matrix4).copy(camera.matrixWorld);
    (u.uPastView.value as THREE.Matrix4).copy(kit.past);
    const turn = new THREE.Matrix4().extractRotation(camera.matrixWorld).invert();
    kit.past.multiplyMatrices(lens.projectionMatrix, turn);
    const tan = Math.tan(THREE.MathUtils.degToRad(lens.fov / 2));
    (u.uLens.value as THREE.Vector2).set(tan * lens.aspect, tan);
    u.uTime.value = flight.clock * 0.05;
    u.uFrame.value = kit.frame;
    u.uFlash.value = flight.flash;
    u.uPast.value = before.texture;
    const old = gl.getRenderTarget();
    gl.setRenderTarget(now);
    gl.render(kit.scene, kit.eye);
    gl.setRenderTarget(old);
    kit.show.uniforms.uMap.value = now.texture;
  }, -1);

  return <mesh material={kit.show} frustumCulled={false} renderOrder={-10}><planeGeometry args={[2, 2]} /></mesh>;
}
