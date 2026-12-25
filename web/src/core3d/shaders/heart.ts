import { output, studio } from './common'

export const sphereVertex = /* glsl */ `
varying vec3 vP, vN, vL;
void main() {
  vL = position;
  vec4 world = modelMatrix * vec4(position, 1.);
  vP = world.xyz;
  vN = normalize(mat3(modelMatrix) * normal);
  gl_Position = projectionMatrix * viewMatrix * world;
}
`

/** Light held in smoke: thin folded sheets, sampled along the view ray. */
export const heartFragment = /* glsl */ `
uniform vec3 uLight, uEdge, uCamera;
uniform float uGrain, uGlow, uDensity, uTurbulence, uFlow, uLevel, uVoice, uWave;
varying vec3 vL;

mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }
float sheet(vec3 p) { return dot(sin(p), cos(p.yzx)); }

float energy(vec3 p, float r) {
  vec3 q = p * 3.1;
  q.xz *= rot(uFlow * .35 + r * 1.4);
  q.yz *= rot(uFlow * .21);
  q += uTurbulence * .9 * sin(q.zxy * 1.25 + uFlow);
  float f = sheet(q) + .5 * uTurbulence * sheet(q * 2.07 - uFlow * 1.3);
  float thin = .085 / (abs(f) + .085);
  thin *= thin;
  float ripple = 1. + uVoice * uLevel * 1.6 * sin(r * 17. - uWave * 2.);
  float fill = mix(.6, 1.02, clamp(uDensity + uLevel * .3, 0., 1.));
  float body = smoothstep(fill + .02, fill * .25, r);
  float seed = exp(-r * r * mix(34., 21., uLevel));
  return thin * body * ripple * 3.6 + seed * (2.4 + uLevel * .9);
}

void main() {
  vec3 ro = uCamera;
  vec3 rd = normalize(vL - uCamera);
  float b = dot(ro, rd);
  float h = b * b - dot(ro, ro) + .94;
  if (h < 0.) discard;
  h = sqrt(h);
  float dt = 2. * h / float(STEPS);
  // Interleaved gradient noise hides the sampling steps.
  float jitter = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(.06711056, .00583715))) + uGrain);
  float t = -b - h + dt * jitter;

  vec3 light = vec3(0.);
  float clear = 1.;
  for (int i = 0; i < STEPS; i++) {
    vec3 p = ro + rd * t;
    float r = length(p);
    float e = energy(p, r);
    vec3 tint = mix(uEdge, uLight, smoothstep(.95, .3, r));
    tint = mix(tint, vec3(1.), smoothstep(.24, .0, r) * .7);
    float a = 1. - exp(-e * dt * 1.5);
    light += clear * a * tint * (1.3 + uGlow * 2.4);
    clear *= 1. - a * .55;
    t += dt;
  }
  gl_FragColor = vec4(light * uGlow, 1. - clear);
  ${output}
}
`

/** The glass around the heart: rim, room reflections, slight colour split. */
export const glassFragment = /* glsl */ `
uniform vec3 uLight, uEdge;
uniform float uGlow, uLevel, uFlow;
varying vec3 vP, vN, vL;
${studio}
void main() {
  vec3 V = normalize(cameraPosition - vP);
  vec3 q = vL * 5. + uFlow;
  vec3 N = normalize(vN + (sin(q.yzx * 1.3) * cos(q.zxy)) * (.012 + uLevel * .05));
  float ndv = clamp(dot(N, V), 0., 1.);
  vec3 rim = pow(vec3(1. - ndv), vec3(3.2, 3.7, 4.3));
  float F = .04 + .96 * pow(1. - ndv, 5.);
  vec3 c = studio(reflect(-V, N), uLight) * F * .5;
  c += rim * mix(uEdge, uLight, .55) * (.24 + uGlow * .42);
  // The room's main lamp: a crescent near the rim and a small sharp glint.
  float lamp = max(dot(N, normalize(vec3(-.5, .78, .38))), 0.);
  c += vec3(.78, .86, 1.) * (pow(1. - ndv, 4.) * pow(lamp, 5.) * .55 + pow(lamp, 1400.) * 1.3);
  gl_FragColor = vec4(c, F * .25);
  ${output}
}
`
