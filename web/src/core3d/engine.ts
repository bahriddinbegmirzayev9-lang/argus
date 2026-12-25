import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  Color,
  CustomBlending,
  CylinderGeometry,
  DoubleSide,
  Euler,
  Group,
  InstancedBufferAttribute,
  InstancedBufferGeometry,
  Mesh,
  OneFactor,
  OneMinusSrcAlphaFactor,
  PlaneGeometry,
  Points,
  Quaternion,
  ShaderMaterial,
  SphereGeometry,
  Vector2,
  Vector3,
  type IUniform,
  type PerspectiveCamera,
} from 'three'
import { BIN_COUNT, type Levels } from '../audio/levels'
import type { AssistantState } from '../state/assistant'
import { BEHAVIOURS, calm, type Behaviour } from './behaviours'
import { buildStrands } from './girih'
import type { TierSettings } from './quality'
import { airFragment, airVertex } from './shaders/air'
import { dustFragment, dustVertex } from './shaders/dust'
import { glassFragment, heartFragment, sphereVertex } from './shaders/heart'
import { latticeFragment, latticeVertex } from './shaders/lattice'
import { ringFragment, ringVertex } from './shaders/ring'

export interface FrameInput {
  state: AssistantState
  progress: number | null
  levels: Levels
  reducedMotion: boolean
  /** True at full frame rate, where changing the sampling noise each frame hides it. */
  fast: boolean
  /** Pointer position, -1 to 1 on both axes. */
  pointer: { x: number; y: number }
  /** Distance from the middle to the outer ring on screen, in CSS pixels. */
  radius: number
}

type Numbers = { [K in keyof Behaviour as Behaviour[K] extends number ? K : never]: number }
const NUMBERS = (Object.keys(BEHAVIOURS.idle) as (keyof Behaviour)[]).filter(
  (k): k is keyof Numbers => typeof BEHAVIOURS.idle[k] === 'number',
)

/** Below the first size only the heart and the rings are drawn. Finer parts would be noise there. */
const FINE_FROM = 46
const FINE_FULL = 110

const RADIUS = { heart: 1, lattice: 1.42, rings: [1.78, 2.0, 2.2] } as const
const STRAND = { width: 0.0185, depth: 0.026 }
/** Radius that must fit on screen, rings included. */
export const CORE_EXTENT = 2.3

/** Eases a value towards a target at a rate that does not depend on frame rate. */
export const approach = (from: number, to: number, rate: number, dt: number) =>
  to + (from - to) * Math.exp(-rate * dt)

/** A ring with a rectangular section. u runs around it, v across the engraved face. */
function ringGeometry(radius: number, width: number, thickness: number, hoop: boolean) {
  const segments = 220
  const positions: number[] = []
  const normals: number[] = []
  const uvs: number[] = []
  const flats: number[] = []
  const index: number[] = []
  const radial = hoop ? thickness : width
  const axial = hoop ? width : thickness
  const [r0, r1, z0, z1] = [radius - radial / 2, radius + radial / 2, -axial / 2, axial / 2]
  // Each side: two (r, z, v) edges, a normal (r, z), and whether it carries marks.
  const sides = [
    { e: [[r0, z1, 0], [r1, z1, 1]], n: [0, 1], flat: !hoop },
    { e: [[r1, z0, 0], [r0, z0, 1]], n: [0, -1], flat: !hoop },
    { e: [[r1, z1, 1], [r1, z0, 0]], n: [1, 0], flat: hoop },
    { e: [[r0, z0, 0], [r0, z1, 1]], n: [-1, 0], flat: hoop },
  ] as const
  for (const side of sides) {
    const start = positions.length / 3
    for (let i = 0; i <= segments; i++) {
      const a = (i / segments) * Math.PI * 2
      const [c, s] = [Math.cos(a), Math.sin(a)]
      for (const [r, z, v] of side.e) {
        positions.push(c * r, s * r, z)
        normals.push(c * side.n[0], s * side.n[0], side.n[1])
        // The lower washer face is mirrored so both faces read outwards.
        uvs.push(i / segments, side.n[1] === -1 ? 1 - v : v)
        flats.push(side.flat ? 1 : 0)
      }
      if (i < segments) {
        const k = start + i * 2
        index.push(k, k + 1, k + 2, k + 1, k + 3, k + 2)
      }
    }
  }
  const g = new BufferGeometry()
  g.setAttribute('position', new BufferAttribute(new Float32Array(positions), 3))
  g.setAttribute('normal', new BufferAttribute(new Float32Array(normals), 3))
  g.setAttribute('uv', new BufferAttribute(new Float32Array(uvs), 2))
  g.setAttribute('aFlat', new BufferAttribute(new Float32Array(flats), 1))
  g.setIndex(index)
  return g
}

function latticeGeometry() {
  const strands = buildStrands()
  // A rod: x runs 0 to 1 along the strand; y is height and z is width, both -0.5 to 0.5.
  const bar = new CylinderGeometry(0.5, 0.5, 1, 8, 5, true)
  bar.rotateZ(-Math.PI / 2).translate(0.5, 0, 0)
  const g = new InstancedBufferGeometry()
  g.setIndex(bar.getIndex())
  g.setAttribute('position', bar.getAttribute('position'))
  g.setAttribute('normal', bar.getAttribute('normal'))
  g.setAttribute('aCenter', new InstancedBufferAttribute(strands.center, 3))
  g.setAttribute('aMid', new InstancedBufferAttribute(strands.toMid, 3))
  g.setAttribute('aCorner', new InstancedBufferAttribute(strands.toCorner, 3))
  g.setAttribute('aInfo', new InstancedBufferAttribute(strands.info, 4))
  g.setAttribute('aSeed', new InstancedBufferAttribute(strands.seed, 1))
  g.instanceCount = strands.count
  return g
}

function dustGeometry(count: number) {
  const seeds = new Float32Array(count * 4)
  // Repeatable pseudo-random values, so the core looks the same on every load.
  let x = 0x2f6e2b1
  for (let i = 0; i < seeds.length; i++) {
    x ^= x << 13
    x ^= x >>> 17
    x ^= x << 5
    seeds[i] = (x >>> 0) / 0xffffffff
  }
  const g = new BufferGeometry()
  g.setAttribute('position', new BufferAttribute(new Float32Array(count * 3), 3))
  g.setAttribute('aSeed', new BufferAttribute(seeds, 4))
  return g
}

/**
 * The 3D core. Plain three.js with no knowledge of React or of the application:
 * it is given a state and live sound once per frame, and draws them.
 */
export class CoreEngine {
  readonly group = new Group()
  readonly background: Mesh
  /** Rotation added by the user dragging the core. */
  readonly turn = { x: 0, y: 0, vx: 0, vy: 0, roll: 0 }

  private readonly now: Numbers
  private readonly light = new Color(BEHAVIOURS.idle.light)
  private readonly edge = new Color(BEHAVIOURS.idle.edge)
  private readonly target = new Color()
  private readonly shared: Record<string, IUniform>
  private readonly dust: Points<BufferGeometry, ShaderMaterial>
  private readonly heart: Mesh<SphereGeometry, ShaderMaterial>
  private readonly lattice: Mesh<InstancedBufferGeometry, ShaderMaterial>
  private readonly rings: { mesh: Mesh<BufferGeometry, ShaderMaterial>; spin: number }[]
  private readonly parallax = new Vector2()

  private time = 0
  private frame = 0
  private contactPhase = 0
  private pulsePhase = 0
  private precession = 0
  private scanAt = 0
  private lastState: AssistantState = 'idle'

  constructor(tier: TierSettings) {
    this.now = Object.fromEntries(NUMBERS.map((k) => [k, BEHAVIOURS.idle[k]])) as Numbers
    const u = <T,>(value: T): IUniform<T> => ({ value })
    this.shared = {
      uLight: u(this.light),
      uEdge: u(this.edge),
      uOrigin: u(new Vector3()),
      uGlow: u(0),
      uGrain: u(0),
      uLevel: u(0),
      uVoice: u(0),
      uWave: u(0),
      uFlow: u(0),
      uDensity: u(0.5),
      uTurbulence: u(0.5),
      uContact: u(1),
      uFault: u(0),
      uScan: u(0),
      uScanAt: u(0),
      uRetain: u(0),
      uRingLight: u(0),
      uSpectrum: u(0),
      uProgress: u(0),
      uProgressOn: u(0),
      uBins: u(new Float32Array(BIN_COUNT)),
      uTravel: u(0),
      uOrbit: u(0),
      uOrder: u(0),
      uDust: u(0.5),
      uPixels: u(1000),
      uCamera: u(new Vector3()),
      uTime: u(0),
      uCentre: u(new Vector2(0.5, 0.5)),
      uAspect: u(1),
      uReach: u(1),
      uRadius: u(RADIUS.lattice),
      uWidth: u(STRAND.width),
      uDepth: u(STRAND.depth),
    }

    this.background = new Mesh(
      new PlaneGeometry(2, 2),
      this.material(airVertex, airFragment, { depthTest: false, depthWrite: false }),
    )
    this.background.frustumCulled = false
    this.background.renderOrder = -10

    this.lattice = new Mesh(latticeGeometry(), this.material(latticeVertex, latticeFragment))
    this.lattice.frustumCulled = false

    this.rings = RADIUS.rings.map((radius, i) => {
      const material = this.material(ringVertex, ringFragment, { side: DoubleSide })
      // Only the inner ring shows sound and only the outer one shows progress.
      material.uniforms = {
        ...material.uniforms,
        uMarks: u([120, 180, 240][i]),
        ...(i === 0 ? {} : { uSpectrum: u(0) }),
        ...(i === 2 ? {} : { uProgressOn: u(0) }),
      }
      const geometry = ringGeometry(radius, [0.13, 0.075, 0.09][i]!, 0.018, i === 1)
      return { mesh: new Mesh(geometry, material), spin: i * 1.3 }
    })

    this.heart = new Mesh(
      new SphereGeometry(RADIUS.heart, 64, 40),
      this.material(sphereVertex, heartFragment, {
        defines: { STEPS: tier.heartSteps },
        transparent: true,
        depthWrite: false,
        blending: CustomBlending,
        blendSrc: OneFactor,
        blendDst: OneMinusSrcAlphaFactor,
      }),
    )
    this.heart.renderOrder = 1

    const glass = new Mesh(
      new SphereGeometry(RADIUS.heart * 1.015, 96, 64),
      this.material(sphereVertex, glassFragment, {
        transparent: true,
        depthWrite: false,
        blending: CustomBlending,
        blendSrc: OneFactor,
        blendDst: OneMinusSrcAlphaFactor,
      }),
    )
    glass.renderOrder = 2

    this.dust = new Points(
      dustGeometry(tier.particles),
      this.material(dustVertex, dustFragment, {
        transparent: true,
        depthWrite: false,
        blending: AdditiveBlending,
      }),
    )
    this.dust.frustumCulled = false
    this.dust.renderOrder = 3

    this.group.add(this.lattice, ...this.rings.map((r) => r.mesh), this.heart, glass, this.dust)
  }

  private material(
    vertexShader: string,
    fragmentShader: string,
    options: ConstructorParameters<typeof ShaderMaterial>[0] = {},
  ) {
    // Uniform objects are shared, so each value is written once per frame.
    return new ShaderMaterial({ ...options, vertexShader, fragmentShader, uniforms: this.shared })
  }

  private set(name: string, value: number) {
    this.shared[name]!.value = value
  }

  /** Advances the core by dt seconds towards the given state. */
  update(dt: number, input: FrameInput, camera: PerspectiveCamera, bufferHeight: number) {
    const target = input.reducedMotion ? calm(BEHAVIOURS[input.state]) : BEHAVIOURS[input.state]
    const n = this.now
    // Trouble shows quickly; everything else takes about half a second.
    const rate = input.state === 'error' || input.state === 'awaiting_permission' ? 6 : 3.4
    for (const key of NUMBERS) n[key] = approach(n[key], target[key], rate, dt)
    const blend = 1 - Math.exp(-rate * dt)
    this.light.lerp(this.target.set(target.light), blend)
    this.edge.lerp(this.target.set(target.edge), blend)

    if (input.state !== this.lastState) {
      this.lastState = input.state
      this.scanAt = 0
    }

    // Phases accumulate, so a change of speed never makes anything jump.
    this.time += dt
    this.contactPhase += dt * n.contactRate
    this.pulsePhase += dt * n.pulseRate
    this.precession += dt * n.ringSpin
    this.scanAt += dt * n.scanRate
    if (this.scanAt > (n.retain > 0.5 ? 1.75 : 1.25)) this.scanAt = 0
    this.add('uFlow', dt * n.flow)
    this.add('uTravel', dt * n.stream)
    this.add('uOrbit', dt * n.orbit)
    this.add('uWave', dt * 7)

    const heard = Math.max(n.hearing, n.voice) * input.levels.level
    const level = this.shared.uLevel!
    // Rise fast and fall slowly, as a needle would.
    level.value = approach(level.value as number, heard, heard > level.value ? 26 : 9, dt)

    const pulse = Math.sin(this.pulsePhase * Math.PI * 2) * n.pulse
    this.set('uGlow', n.glow * (1 + pulse) + (level.value as number) * 0.28)
    this.frame = input.fast ? (this.frame + 1) % 64 : 0
    this.set('uGrain', (this.frame * 0.618034) % 1)
    this.set('uDensity', n.density)
    this.set('uTurbulence', n.turbulence)
    this.set('uFault', n.fault)
    this.set('uScan', n.scan)
    this.set('uScanAt', this.scanAt)
    this.set('uRetain', n.retain)
    this.set('uRingLight', n.ringLight * (1 + pulse))
    this.set('uVoice', n.voice)
    this.set('uOrder', n.order)
    const fine = Math.min(1, Math.max(0, (input.radius - FINE_FROM) / (FINE_FULL - FINE_FROM)))
    this.lattice.visible = this.dust.visible = fine > 0
    this.set('uDust', n.dust * fine)
    this.set('uWidth', STRAND.width * fine)
    this.set('uDepth', STRAND.depth * fine)
    this.set('uTime', this.time)
    this.set('uPixels', bufferHeight / (2 * Math.tan((camera.fov * Math.PI) / 360)))

    let swing = Math.sin(this.contactPhase * Math.PI * 2)
    // Planning moves in clear steps: hold, then turn.
    const stepped = Math.sin((Math.PI / 2) * Math.round(swing * 1.5) / 1.5)
    swing += (stepped - swing) * n.contactSteps
    const contact = ((n.contact + swing * n.contactSwing) * Math.PI) / 180
    const currentContact = this.shared.uContact!
    currentContact.value = approach(currentContact.value as number, contact, 7, dt)

    ;(this.shared.uBins!.value as Float32Array).set(input.levels.bins)
    this.set('uSpectrum', n.spectrum)
    this.set('uProgressOn', n.progress)
    const progress = this.shared.uProgress!
    progress.value = approach(progress.value as number, input.progress ?? 0, 5, dt)

    this.pose(dt, input, camera)
  }

  private add(name: string, amount: number) {
    const uniform = this.shared[name]!
    uniform.value = (uniform.value as number) + amount
  }

  private readonly q = new Quaternion()
  private readonly q2 = new Quaternion()
  private readonly euler = new Euler()
  private readonly axis = new Vector3()

  private pose(dt: number, input: FrameInput, camera: PerspectiveCamera) {
    const n = this.now
    const turn = this.turn
    turn.x += turn.vx * dt
    turn.y += turn.vy * dt
    const friction = Math.exp(-2.4 * dt)
    turn.vx *= friction
    turn.vy *= friction
    turn.x = Math.max(-1.2, Math.min(1.2, turn.x))

    const reach = input.reducedMotion ? 0 : 0.09
    this.parallax.x = approach(this.parallax.x, input.pointer.x * reach, 3, dt)
    this.parallax.y = approach(this.parallax.y, -input.pointer.y * reach, 3, dt)
    this.group.rotation.set(turn.x + this.parallax.y, turn.y + this.parallax.x, turn.roll)

    this.lattice.rotation.y += dt * n.latticeSpin
    this.lattice.rotation.x = 0.32

    // Direction to the viewer, in the group's own space.
    this.axis.copy(camera.position)
    this.group.updateMatrixWorld()
    this.group.worldToLocal(this.axis)
    const facing = this.axis.normalize()

    this.rings.forEach((ring, i) => {
      const p = this.precession * (i === 1 ? -0.8 : 1 - i * 0.2) + i * 2.1
      this.q.setFromEuler(
        this.euler.set(1.18 + 0.34 * Math.sin(p), 0.5 * i + 0.42 * Math.cos(p * 0.8), 0),
      )
      if (n.ringLock > 0.001) {
        this.q2.setFromEuler(
          this.euler.set(i === 0 ? Math.PI / 2 : i === 1 ? 0.12 : 0, i === 2 ? Math.PI / 2.6 : 0, 0),
        )
        this.q.slerp(this.q2, n.ringLock)
      }
      if (n.ringAlign > 0.001) {
        this.q2.setFromUnitVectors(FORWARD, facing)
        this.q.slerp(this.q2, n.ringAlign)
      }
      ring.spin += dt * n.ringSpin * (i % 2 ? -0.5 : 0.5) * (1 - n.ringAlign * 0.8)
      ring.mesh.quaternion.copy(this.q)
      // While a ring is a meter it must start at the top, like a clock.
      const upright = Math.max(n.spectrum, n.progress) * n.ringAlign
      ring.mesh.rotateZ(ring.spin * (1 - upright) + (Math.PI / 2) * upright)
      // Progress runs clockwise.
      ring.mesh.scale.y = i === 2 && n.progress > 0.5 ? -1 : 1
    })

    this.group.updateMatrixWorld()
    const origin = this.shared.uOrigin!.value as Vector3
    origin.setFromMatrixPosition(this.group.matrixWorld)
    const local = this.shared.uCamera!.value as Vector3
    this.heart.worldToLocal(local.copy(camera.position))

    // Tell the room where on screen its light source is.
    const centre = this.shared.uCentre!.value as Vector2
    this.axis.copy(origin).project(camera)
    centre.set(this.axis.x * 0.5 + 0.5, this.axis.y * 0.5 + 0.5)
    this.set('uAspect', camera.aspect)
    const distance = camera.position.distanceTo(origin)
    this.set(
      'uReach',
      (this.group.scale.x * CORE_EXTENT * 1.5) /
        (2 * distance * Math.tan((camera.fov * Math.PI) / 360)),
    )
  }

  dispose() {
    this.group.traverse((o) => {
      if (o instanceof Mesh || o instanceof Points) {
        ;(o.geometry as BufferGeometry).dispose()
        ;(o.material as ShaderMaterial).dispose()
      }
    })
    this.background.geometry.dispose()
    ;(this.background.material as ShaderMaterial).dispose()
  }
}

const FORWARD = new Vector3(0, 0, 1)
