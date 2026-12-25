import { output } from './common'

export const dustVertex = /* glsl */ `
attribute vec4 aSeed; // direction u, direction v, radius phase, size
uniform float uTravel, uOrbit, uOrder, uPixels, uLevel, uVoice, uWave, uRetain;
varying float vAlpha, vHeat;

void main() {
  float phase = fract(aSeed.z + uTravel * (.6 + .8 * aSeed.w));
  float r = mix(1.12, 4.2, phase * phase * .55 + phase * .45);
  float ang = aSeed.x * 6.28318 + uOrbit * (2.4 / r) * (aSeed.w > .5 ? 1. : .72);
  float y = (aSeed.y * 2. - 1.) * mix(1., .05, uOrder);
  float flat_ = sqrt(max(0., 1. - y * y));
  vec3 p = vec3(cos(ang) * flat_, y, sin(ang) * flat_) * r;
  p += .06 * sin(p.zxy * 2.3 + uOrbit * .6 + aSeed.w * 9.) * (1. - uOrder * .7);
  p *= 1. + uVoice * uLevel * .07 * sin(r * 6. - uWave * 1.6);

  vec4 mv = modelViewMatrix * vec4(p, 1.);
  gl_Position = projectionMatrix * mv;

  // Near dust is larger and fainter, as if out of focus.
  float near_ = smoothstep(10.5, 6.5, -mv.z);
  float size = mix(.010, .024, aSeed.w * aSeed.w) * (1. + near_ * 1.6);
  gl_PointSize = max(1.2, size * uPixels / -mv.z);
  float ends = smoothstep(0., .12, phase) * smoothstep(1., .55, phase);
  vAlpha = ends * mix(1., .34, near_) * (.35 + .65 * aSeed.w);
  vHeat = smoothstep(.45, .0, phase);
}
`

export const dustFragment = /* glsl */ `
uniform vec3 uLight, uEdge;
uniform float uDust, uGlow;
varying float vAlpha, vHeat;
void main() {
  float d = length(gl_PointCoord - .5) * 2.;
  float disc = smoothstep(1., .15, d);
  vec3 c = mix(mix(vec3(.55, .64, .82), uEdge, .35), uLight, vHeat);
  gl_FragColor = vec4(c * disc * vAlpha * uDust * (.5 + vHeat * uGlow), 1.);
  ${output}
}
`
