import { hash, output, studio } from './common'

export const latticeVertex = /* glsl */ `
attribute vec3 aCenter;
attribute vec3 aMid;
attribute vec3 aCorner;
attribute vec4 aInfo; // tan(pi/n), sin(pi/n), inradius, order
attribute float aSeed;

uniform float uContact, uRadius, uWidth, uDepth, uFault, uLevel, uVoice, uWave;

varying vec3 vN, vP;
varying float vOrder, vAlong, vSeed;
${hash}
void main() {
  // Same formula as starRadius() in star.ts.
  float t = aInfo.z * aInfo.x / (cos(uContact) + sin(uContact) * aInfo.x);
  float d = t * cos(uContact) / aInfo.y;
  vec3 a = normalize(aCenter + aMid * aInfo.z);
  vec3 b = normalize(aCenter + aCorner * d);

  vec3 along = normalize(b - a);
  vec3 up = normalize(mix(a, b, position.x));
  vec3 side = normalize(cross(up, along));
  vec3 fwd = cross(side, up);

  // Strands leave the pattern together with their neighbours in an error.
  float slip = (hash11(floor(aSeed * 90.)) - .5) * uFault;
  float wave = sin(acos(clamp(up.y, -1., 1.)) * 7. - uWave) * uVoice * uLevel;
  float radius = uRadius * (1. + slip * .34 + wave * .07);

  float cap = (step(.999, position.x) - step(position.x, .001)) * uWidth * .5;
  vec3 p = up * (radius + position.y * uDepth) + side * position.z * uWidth + fwd * cap;
  p += side * slip * .12;

  vec3 n = normalize(up * normal.y + side * normal.z);
  vec4 world = modelMatrix * vec4(p, 1.);
  vN = normalize(mat3(modelMatrix) * n);
  vP = world.xyz;
  vOrder = aInfo.w;
  vAlong = position.x;
  vSeed = aSeed;
  gl_Position = projectionMatrix * viewMatrix * world;
}
`

export const latticeFragment = /* glsl */ `
uniform vec3 uLight, uEdge, uOrigin;
uniform float uGlow, uScan, uScanAt, uRetain;
varying vec3 vN, vP;
varying float vOrder, vAlong, vSeed;
${studio}
void main() {
  vec3 N = normalize(vN);
  vec3 V = normalize(cameraPosition - vP);
  vec3 out_ = normalize(vP - uOrigin);
  float ndv = clamp(dot(N, V), 0., 1.);
  float fresnel = .32 + .68 * pow(1. - ndv, 5.);

  // Dark satin metal, lit by the room from outside and by the heart from inside.
  float sky = .5 + .5 * N.y;
  vec3 c = vec3(.030, .036, .052) * (.35 + sky * sky * 1.5);
  c += studio(reflect(-V, N), uLight) * fresnel * .22;
  float inner = max(dot(N, -out_), 0.);
  float grazing = pow(max(1. - abs(dot(N, out_)), 0.), 2.);
  c += uLight * uGlow * (inner * 1.2 + grazing * .2);

  // The travelling front, and what it leaves behind.
  float gap = uScanAt - vOrder - vSeed * .05;
  float front = exp(-gap * gap * 260.);
  float kept = uRetain * smoothstep(0., .05, gap) * smoothstep(1.62, 1.3, uScanAt);
  c += mix(uLight, vec3(1.), .25) * uScan * (front * 1.9 + kept * .55);

  // Air between the near and far side.
  float depth = dot(vP - uOrigin, normalize(cameraPosition - uOrigin));
  c *= mix(.10, 1., smoothstep(-.9, .85, depth));

  gl_FragColor = vec4(c, 1.);
  ${output}
}
`
