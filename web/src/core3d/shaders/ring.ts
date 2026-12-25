import { BIN_COUNT } from '../../audio/levels'
import { output, studio } from './common'

export const ringVertex = /* glsl */ `
attribute float aFlat; // 1 on the engraved faces
varying vec3 vP, vN;
varying vec2 vUv;
varying float vFlat;
void main() {
  vUv = uv;
  vFlat = aFlat;
  vec4 world = modelMatrix * vec4(position, 1.);
  vP = world.xyz;
  vN = normalize(mat3(modelMatrix) * normal);
  gl_Position = projectionMatrix * viewMatrix * world;
}
`

/** A graduated instrument ring. Its marks are also the meter and the progress bar. */
export const ringFragment = /* glsl */ `
uniform vec3 uLight, uOrigin;
uniform float uGlow, uRingLight, uSpectrum, uProgress, uProgressOn, uMarks;
uniform float uBins[${BIN_COUNT}];
varying vec3 vP, vN;
varying vec2 vUv;
varying float vFlat;
${studio}

float line(float x, float halfWidth) {
  float d = abs(fract(x + .5) - .5);
  float w = max(fwidth(x), 1e-5);
  return 1. - smoothstep(halfWidth, halfWidth + w * 1.2, d);
}

void main() {
  vec3 N = normalize(vN);
  vec3 V = normalize(cameraPosition - vP);
  if (dot(N, V) < 0.) N = -N;
  float ndv = clamp(dot(N, V), 0., 1.);
  vec3 toHeart = normalize(uOrigin - vP);

  // Turned metal: reflections stretch around the ring.
  vec3 R = reflect(-V, N);
  float grain = .85 + .15 * sin(vUv.y * 260.);
  vec3 c = vec3(.013, .015, .02);
  c += studio(R, uLight) * (.22 + .78 * pow(1. - ndv, 5.)) * grain * .75;
  c += uLight * uGlow * pow(max(dot(N, toHeart), 0.), 1.5) * .5;
  c += uLight * uGlow * pow(max(dot(R, toHeart), 0.), 9.) * .3;

  // Polished edges catch the light and make the ring read as machined.
  float bevel = smoothstep(.09, .0, min(vUv.y, 1. - vUv.y)) * vFlat;
  c += (vec3(.10, .12, .17) * (.5 + .5 * N.y) + uLight * uGlow * .10) * bevel;

  // Marks: every fifth is longer, every tenth longest.
  float a = vUv.x * uMarks;
  float i = floor(a + .5);
  float tall = .3 + .22 * step(abs(mod(i, 5.)), .5) + .26 * step(abs(mod(i, 10.)), .5);
  float mark = line(a, .1) * vFlat;
  float inTall = step(vUv.y, tall);

  float mirrored = 1. - abs(fract(vUv.x + .25) * 2. - 1.);
  int bin = int(clamp(mirrored * float(${BIN_COUNT}), 0., float(${BIN_COUNT - 1})));
  float heard = uBins[bin];
  float meter = step(vUv.y, heard * 1.05) * step(.02, heard) * uSpectrum;

  float done = step(vUv.x, uProgress) * step(.0001, uProgress);
  float edge = smoothstep(.012, 0., abs(vUv.x - uProgress)) * step(.0001, uProgress);

  c *= 1. - mark * inTall * .5;
  c += uLight * mark * inTall * uRingLight * 3.2;
  c += mix(uLight, vec3(1.), .2) * mark * meter * 1.7;
  c += uLight * uProgressOn * vFlat * (done * (mark * 1.5 + .16) + edge * 1.6);

  float depth = dot(vP - uOrigin, normalize(cameraPosition - uOrigin));
  c *= mix(.42, 1., smoothstep(-2.2, .8, depth));
  gl_FragColor = vec4(c, 1.);
  ${output}
}
`
