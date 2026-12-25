/** Lighting shared by every solid part: a dark studio with softboxes, plus the heart. */
export const studio = /* glsl */ `
vec3 studio(vec3 r, vec3 tint) {
  float overhead = smoothstep(.45, .98, r.y) * smoothstep(1., .1, abs(r.x));
  float left = smoothstep(.16, .0, abs(r.x + .8)) * smoothstep(.8, .1, abs(r.y));
  float right = smoothstep(.24, .0, abs(r.x - .72)) * smoothstep(.65, .0, abs(r.y - .1));
  float ambient = .035 * (1. - .7 * abs(r.y));
  return vec3(.80, .88, 1.) * overhead * 1.1
       + vec3(.56, .68, 1.) * left * .9
       + mix(vec3(.62, .60, 1.), tint, .45) * right * .5
       + vec3(.5, .6, .85) * ambient;
}
`

export const hash = /* glsl */ `
float hash11(float n) { return fract(sin(n * 127.1) * 43758.5453); }
`

/**
 * Ends every shader. Bloom blurs the whole picture, so a single invalid pixel
 * would turn all of it black. The comparison is false for NaN, which removes it.
 */
export const output = /* glsl */ `
  gl_FragColor.rgb = mix(vec3(0.), min(gl_FragColor.rgb, 24.), vec3(greaterThanEqual(gl_FragColor.rgb, vec3(0.))));
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
`
