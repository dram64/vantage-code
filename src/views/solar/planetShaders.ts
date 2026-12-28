// Linear-light shading. The light and polar axis stay in world space as the surface turns.
export const vertex = /* glsl */ `
varying vec2 coords;
varying vec3 world;
varying vec3 radial;
varying vec3 center;
void main() {
  coords = uv;
  center = modelMatrix[3].xyz;
  radial = mat3(modelMatrix) * position;
  world = center + radial;
  gl_Position = projectionMatrix * viewMatrix * vec4(world, 1.);
}`;

const common = /* glsl */ `
varying vec2 coords;
varying vec3 world;
varying vec3 radial;
varying vec3 center;
uniform vec3 tint, cold;
// Where the Sun is. Zero, the middle of the Solar System, unless a scene says otherwise.
uniform vec3 sunAt;
uniform float seconds;
uniform float polar;
uniform vec3 pole;
// Transform vectors to an equivalent sphere for limb and ring-shadow intersections.
vec3 unstretch(vec3 a) { return a+pole*dot(a,pole)*(1./max(.5,polar)-1.); }
float sat(float v) {return clamp(v, 0., 1.);}
float hash(vec2 p) {
  vec3 a = fract(vec3(p.xyx) * .1031);
  a += dot(a, a.yzx + 33.33);
  return fract((a.x + a.y) * a.z);
}
float noise2(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f*f*(3.-2.*f);
  return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+1.),f.x),f.y);
}
float fractal(vec2 p) {
  float n = 0.;
  float w = .53;
  for(int i=0; i<5; i++) {
    n += w * noise2(p);
    p = mat2(1.6,1.2,-1.2,1.6) * p + 16.8;
    w *= .49;
  }
  return n;
}
`;

export const surface = common + /* glsl */ `
uniform sampler2D albedo, ringMap, cityMap, clouds;
uniform float haze, relief;
uniform vec2 ringSpan;
uniform vec3 ember;
void main() {
  vec3 n = normalize(unstretch(unstretch(radial)));
  vec3 v = normalize(cameraPosition - world);
  vec3 l = normalize(sunAt-center);
  float mu = sat(dot(n,v));
  float sun = dot(n,l);
  float edge = 1. - mu;
  vec2 p = coords;
  #ifdef GAS
    float wind = sin(p.y*85.0)*.002 + sin(p.y*34.)*.003;
    p.x += sin(seconds*.062)*wind;
  #endif
  vec3 base = texture2D(albedo,p).rgb;
  #ifdef VENUS
    float shear=sin(p.y*19.+seconds*.009)*.014;
    vec2 bank=vec2(sin(p.x*6.2831853+shear)*11.,p.y*66.);
    float curl=fractal(bank+fractal(bank*.37)*2.);
    base*=.81+.39*curl;
  #endif
  #ifdef ICE
    // Ice fields follow the rotating body instead of remaining fixed in world space.
    float lat=(p.y-.5)*3.14159265;
    vec3 iceAxis=vec3(cos(lat)*cos(p.x*6.2831853),sin(lat),cos(lat)*sin(p.x*6.2831853));
    float ice = fractal(iceAxis.xz*5. + iceAxis.y*3.);
    float soil = fractal(iceAxis.xy*18.+iceAxis.z*6.);
    base = tint * (.34 + .44*soil + .42*smoothstep(.46,.65,ice));
    base = mix(base,vec3(.8),smoothstep(.59,.82,ice+.25*abs(iceAxis.y)));
  #endif
  #ifdef GAS
    // Fine, anti-aliased zonal bands over the photographed cloud decks.
    float jet = noise2(p*vec2(23.,135.));
    float y = p.y + .002*noise2(p*vec2(45.,54.)) + .0018*jet;
    float curl = noise2(p*vec2(150.,390.) + vec2(jet*4.,y*90.));
    base *= 1. + .16*(curl-.5)*(1.-smoothstep(.001,.005,fwidth(p.y)));
    float bands = noise2(vec2(y*530.,5.)) + .5*noise2(vec2(y*1210.,8.)) - .75;
    base *= 1. + .135*bands*(1.-smoothstep(.0008,.003,fwidth(p.y)));
  #endif
  #if defined(ROCK) || defined(ICE)
    // Visual relief from albedo, not measured height. Attenuate detail at distance.
    float h = sqrt(max(.00001,dot(base, vec3(.299,.587,.114))));
    float resolved = 1.-smoothstep(.0008,.004,fwidth(p.y));
    float grit = noise2(p*vec2(2310.,1155.))-.5;
    base *= 1.+.13*resolved*grit;
    vec3 r1 = cross(dFdy(world),n), r2 = cross(n,dFdx(world));
    float det = dot(dFdx(world),r1);
    vec3 grad = (r1*dFdx(h) + r2*dFdy(h))*sign(det);
    vec3 bumped = normalize(n - relief * grad / max(abs(det), 1.e-10));
    float roughSun = dot(bumped,l);
    float lowLight = 1.-smoothstep(.0,.49,abs(sun));
    sun = mix(sun, roughSun, (.34+.29*lowLight)*smoothstep(.02,.32,mu));
    base *= 1.-.31*lowLight*max(0.,dot(n,l)-roughSun);
  #endif
  float direct = pow(sat((sun+.06)/1.06),.72);
  float wrap = smoothstep(-.19,.18,sun);
  float visibility = 1.;
  #ifdef RINGED
    // Intersect the surface-to-Sun ray with the equatorial plane.
    float d = dot(pole,l);
    float t = -dot(radial,pole)/(abs(d)<.0001 ? .0001 : d);
    float u = (length(radial + t*l)-ringSpan.x)/(ringSpan.y-ringSpan.x);
    float shadow = texture2D(ringMap,vec2(clamp(u,0.,1.),.5)).a;
    if(t > 0. && u>0. && u<1.) visibility -= shadow*.87;
  #endif
  vec3 color = base * (1.25*direct*visibility + .004 + .013*edge);
  #ifdef EARTH
    vec2 flow = vec2(seconds*.00065,0.);
    vec3 east = normalize(cross(pole,n)+vec3(.0000001));
    vec3 north = cross(n,east);
    vec2 parallax = vec2(dot(v,east),dot(v,north))*.00025/max(.16,mu);
    float cloud = texture2D(clouds,p+flow+parallax).g;
    vec3 tangent = -east;
    vec2 drift = .002*vec2(-dot(l,tangent),dot(l,cross(tangent,n)));
    float shade = texture2D(clouds,p+flow+drift).g;
    float water = smoothstep(.004,.038,base.b-base.r);
    float spec = sat(dot(reflect(-l,n),v));
    float glint = (.73*pow(spec,136.)+.29*pow(spec,29.))*(1.+1.5*pow(edge,4.));
    color = mix(color*(1.-.56*shade) + cold*water*glint*.83*direct,
                vec3(1.13)*direct+.003, sat(cloud*1.23));
    float silver = max(0.,cloud-shade);
    color += cold*silver*wrap*(.17+.43*edge);
    color += texture2D(cityMap,p).rgb * 2.25 * (1.-wrap) * (1.-.75*cloud);
    color += ember * exp(-abs(sun)*20.) * (.03 + .31*edge*edge);
  #endif
  #if defined(GAS) || defined(VENUS)
    // Mild limb darkening and a forward-scattering haze on the crescent.
    color *= .75+.25*sqrt(mu);
    color += tint*visibility*wrap*pow(edge,2.)*(.08+.24*pow(sat(-dot(v,l)),4.));
  #endif
  float rim = pow(edge,3.) * (.05+.65*wrap) + pow(edge,10.)*(.14+.63*wrap);
  color += tint * haze * (rim + .065*edge*direct) * visibility;
  color += cold * pow(edge,6.)*.019;
  gl_FragColor = vec4(color,1.);
  #include <colorspace_fragment>
}`;

export const limb = common + /* glsl */ `
uniform float shell, haze;
void main() {
  vec3 eye = normalize(unstretch(cameraPosition-world));
  float grazing = abs(dot(normalize(unstretch(radial)),eye));
  float altitude = (sqrt(max(0.,1.-grazing*grazing))*shell - 1.)/(shell-1.);
  float scatter = exp(-5.8*sat(altitude))*(1.-smoothstep(.75,1.,altitude));
  float light = smoothstep(-.31,.7,dot(normalize(radial),normalize(sunAt-center)));
  gl_FragColor = vec4(tint, haze*scatter*(.09+.84*light));
  #include <colorspace_fragment>
}`;

export const rings = common + /* glsl */ `
uniform sampler2D ringMap;
uniform float radius;
void main() {
  vec3 l = normalize(sunAt-world);
  vec3 v = normalize(cameraPosition-world);
  float u = coords.x;
  vec4 texel = texture2D(ringMap,vec2(u,.5));
  float fine = noise2(vec2(1731.*u,3.))-.5;
  float dust = 1. + .42*fine*(1.-smoothstep(.0005,.002,fwidth(u)));
  vec3 ray=normalize(unstretch(l));
  vec3 point=unstretch(radial);
  float proj = dot(point,ray);
  float penumbra = length(point-ray*proj)/radius;
  float lit = proj<0. ? smoothstep(.96,1.045,penumbra) : 1.;
  float phase = .7 + .45*sat(dot(v,l));
  vec3 ice = mix(texel.rgb, tint*dot(texel.rgb,vec3(.38)),.56);
  vec3 color = ice * dust * phase * mix(.065,2.28,lit);
  float grain = (1.-smoothstep(.00035,.002,fwidth(u))) * (.5+.5*cos(u*4250.+sin(u*750.)*4.));
  gl_FragColor = vec4(color*(1.+.16*grain), pow(texel.a,.75)*(1.-.15*grain));
  #include <colorspace_fragment>
}`;

export const photosphere = common + /* glsl */ `
uniform sampler2D albedo;
uniform vec3 ember;
void main(){
  vec3 n = normalize(radial);
  float mu = sat(dot(n,normalize(cameraPosition-world)));
  // Two projections keep the convection cells round near the poles.
  vec2 drift = vec2(.04,-.018)*seconds;
  float polar = smoothstep(.48,.89,abs(n.y));
  vec2 xy = n.xy*8. + drift;
  vec2 xz = n.xz*8. + drift;
  float flow = mix(fractal(xy),fractal(xz),polar);
  float cells = mix(fractal(xy*12.+flow*3.),fractal(xz*12.+flow*3.),polar);
  vec2 uv = coords + vec2(seconds*.001,0.) + (flow-.5)*.012;
  vec3 raw = texture2D(albedo,uv).rgb;
  float scaleFade=1.-smoothstep(.001,.004,fwidth(coords.y));
  float pores=noise2(xy*49.+2.*cells);
  cells+=scaleFade*.28*(pores-.5);
  float heat = sat(.21*raw.r + .51*raw.g + .18*raw.b + (flow-.42)*.42 + (cells-.48)*.51);
  vec3 color = mix(ember*.62,tint*1.48,smoothstep(.09,.66,heat));
  color *= .74 + mu*.26;
  color += vec3(.62)*smoothstep(.55,.98,heat) + tint*1.46*pow(1.-mu,5.);
  gl_FragColor = vec4(color,1.);
  #include <colorspace_fragment>
}`;

// Camera-facing corona, behind the photosphere. The radial coordinate is in apparent Sun radii.
export const corona = common + /* glsl */ `
void main(){
  vec2 q = (coords-.5)*8.;
  float r = max(.01,length(q));
  vec2 ray = q/r;
  float f = fractal(ray*12.+r*2.7-seconds*.14);
  float jet = fractal(ray*55.+f*3.-seconds*.2);
  float h = max(0.,r-1.);
  float threads = fractal(ray*83.+r*29.+f*6.-seconds*.28);
  float plasma = exp(-h*13.)*(.06+jet*jet*threads*4.);
  float veil = exp(-h*3.)*(.09+.63*f*f+.11*jet);
  float alpha = (plasma+veil+.085*exp(-h))*(1.-smoothstep(2.,4.,r));
  gl_FragColor = vec4(tint,sat(alpha));
  #include <colorspace_fragment>
}`;
