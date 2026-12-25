import { output } from './common'

export const airVertex = /* glsl */ `
varying vec2 vUv;
void main() { vUv = uv; gl_Position = vec4(position.xy, 1., 1.); }
`

/** The room: near-black air, haze lit by the core, a faint shaft from above. */
export const airFragment = /* glsl */ `
uniform vec2 uCentre; // screen position of the core, 0 to 1
uniform float uAspect, uGlow, uTime, uReach;
uniform vec3 uLight, uEdge;
varying vec2 vUv;

float n2(vec2 p) { return sin(p.x * 1.7 + sin(p.y * 1.3 + uTime * .05)) * cos(p.y * 1.9 - sin(p.x * 1.1 - uTime * .04)); }

void main() {
  vec2 p = (vUv - uCentre) * vec2(uAspect, 1.);
  float d = length(p) / uReach;
  float haze = .78 + .22 * n2(p * 2.6) * n2(p * 5.1 + 3.);
  vec3 c = mix(vec3(.0105, .0122, .0180), vec3(.0040, .0046, .0068), smoothstep(0., 1.5, d));
  c += mix(uLight, uEdge, smoothstep(.1, .9, d)) * (exp(-d * d * 5.) * .10 + exp(-d * 2.1) * .028) * uGlow * haze;
  float shaft = smoothstep(.5, 0., abs(p.x + p.y * .16) / (.32 + max(p.y, 0.) * .3)) * smoothstep(-.35, .75, p.y);
  c += vec3(.5, .62, 1.) * shaft * .011 * haze;
  // Fine noise keeps dark gradients from showing bands.
  float g = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(.06711056, .00583715))));
  c += (g - .5) * .0011;
  gl_FragColor = vec4(max(c, 0.), 1.);
  ${output}
}
`
