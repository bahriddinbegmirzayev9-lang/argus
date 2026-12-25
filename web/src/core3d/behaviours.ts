import type { AssistantState } from '../state/assistant'

/**
 * How the core behaves in each state. These are targets: the engine eases every
 * number towards them, so any state can flow into any other.
 */
export interface Behaviour {
  /** Main light, and the interface accent while this state is active. */
  light: string
  /** Second light, towards the edge of the heart. */
  edge: string
  /** Heart brightness. */
  glow: number
  /** How much of the glass sphere the energy fills. */
  density: number
  /** Speed at which the energy moves. */
  flow: number
  /** How tangled the energy is. */
  turbulence: number
  /** Star contact angle in degrees. Small is open, near 90 is shut. */
  contact: number
  /** Swing around that angle, in degrees, and swings per second. */
  contactSwing: number
  contactRate: number
  /** 1 moves the star between fixed positions instead of smoothly. */
  contactSteps: number
  latticeSpin: number
  ringSpin: number
  /** 0: rings tumble freely. 1: all rings face the viewer like an aperture. */
  ringAlign: number
  /** 1 holds the rings at right angles to each other. */
  ringLock: number
  ringLight: number
  /** 1 shows the live sound spectrum on the inner ring. */
  spectrum: number
  /** 1 shows task progress on the outer ring. */
  progress: number
  /** Particle drift: negative falls inwards, positive streams outwards. */
  stream: number
  orbit: number
  /** 1 flattens particles into the plane of the rings. */
  order: number
  dust: number
  /** A bright front that spreads across the lattice, and its speed. */
  scan: number
  scanRate: number
  /** 1 leaves the lattice lit behind the front, then clears it. */
  retain: number
  /** Displaces strands out of the pattern. */
  fault: number
  pulse: number
  pulseRate: number
  /** How strongly sound moves the core. */
  hearing: number
  /** How strongly sound sends waves outwards. */
  voice: number
}

const base: Behaviour = {
  light: '#4d7dff',
  edge: '#6a4dff',
  glow: 0.62,
  density: 0.55,
  flow: 0.12,
  turbulence: 0.5,
  contact: 64,
  contactSwing: 4,
  contactRate: 0.06,
  contactSteps: 0,
  latticeSpin: 0.035,
  ringSpin: 0.06,
  ringAlign: 0,
  ringLock: 0,
  ringLight: 0.16,
  spectrum: 0,
  progress: 0,
  stream: 0.012,
  orbit: 0.03,
  order: 0,
  dust: 0.5,
  scan: 0,
  scanRate: 0.2,
  retain: 0,
  fault: 0,
  pulse: 0.1,
  pulseRate: 0.16,
  hearing: 0,
  voice: 0,
}

export const BEHAVIOURS: Record<AssistantState, Behaviour> = {
  // Slow breathing. Present, not busy.
  idle: base,
  // The lattice opens, the rings turn to face you and show what they hear.
  listening: {
    ...base,
    light: '#38cfe6',
    edge: '#3f7bff',
    glow: 0.7,
    contact: 24,
    contactSwing: 0,
    latticeSpin: 0.02,
    ringAlign: 1,
    ringSpin: 0.02,
    ringLight: 0.22,
    spectrum: 1,
    stream: -0.09,
    pulse: 0.03,
    hearing: 1,
  },
  // Quick intake: fast flow, everything drawn towards the centre.
  processing: {
    ...base,
    light: '#5c97ff',
    glow: 0.95,
    density: 0.65,
    flow: 0.75,
    contact: 48,
    contactSwing: 5,
    contactRate: 0.7,
    latticeSpin: 0.3,
    ringSpin: 0.7,
    ringLight: 0.3,
    stream: -0.3,
    orbit: 0.22,
    pulse: 0.12,
    pulseRate: 1.1,
  },
  // Dense, deep and slow. The pattern keeps rethinking itself.
  thinking: {
    ...base,
    light: '#8a6bff',
    edge: '#3a55ff',
    glow: 0.9,
    density: 0.95,
    flow: 0.34,
    turbulence: 1.25,
    contact: 55,
    contactSwing: 20,
    contactRate: 0.13,
    latticeSpin: -0.08,
    ringSpin: 0.22,
    ringLight: 0.24,
    orbit: 0.08,
    pulse: 0.08,
    pulseRate: 0.3,
  },
  // Order: the star steps between positions while a front searches the lattice.
  planning: {
    ...base,
    light: '#6f8bff',
    edge: '#9a62ff',
    glow: 0.66,
    density: 0.45,
    flow: 0.2,
    turbulence: 0.25,
    contact: 52,
    contactSwing: 18,
    contactRate: 0.22,
    contactSteps: 1,
    latticeSpin: 0.06,
    ringLock: 0.65,
    ringSpin: 0.12,
    ringLight: 0.3,
    order: 0.55,
    orbit: 0.1,
    dust: 0.8,
    scan: 1,
    scanRate: 0.42,
    pulse: 0.02,
  },
  // Direct and steady. The outer ring fills as work completes.
  executing: {
    ...base,
    light: '#3f8dff',
    edge: '#37c6e8',
    glow: 1,
    density: 0.7,
    flow: 0.6,
    turbulence: 0.35,
    contact: 66,
    contactSwing: 0,
    latticeSpin: 0.42,
    // Fully aligned, so progress starts exactly at the top.
    ringAlign: 1,
    ringSpin: 0.05,
    ringLight: 0.14,
    progress: 1,
    orbit: 0.5,
    order: 0.9,
    dust: 1,
    scan: 0.35,
    scanRate: 0.8,
    pulse: 0.03,
    pulseRate: 0.8,
  },
  // Words leave the centre as light, as fast as the text is really being written.
  answering: {
    ...base,
    light: '#86b4ff',
    edge: '#4f74ff',
    glow: 0.8,
    density: 0.68,
    flow: 0.34,
    contact: 36,
    contactSwing: 3,
    contactRate: 0.3,
    latticeSpin: 0.1,
    ringSpin: 0.16,
    ringAlign: 0.2,
    ringLight: 0.24,
    stream: 0.26,
    orbit: 0.08,
    dust: 0.8,
    scan: 0.45,
    scanRate: 0.5,
    pulse: 0.03,
    hearing: 0.55,
    voice: 0.75,
  },
  // Sound leaves the centre as waves through glass, lattice and dust.
  speaking: {
    ...base,
    light: '#74b8ff',
    edge: '#5a6bff',
    glow: 0.8,
    density: 0.7,
    flow: 0.3,
    contact: 40,
    contactSwing: 0,
    ringAlign: 0.35,
    ringLight: 0.22,
    spectrum: 1,
    stream: 0.2,
    pulse: 0.02,
    hearing: 0.7,
    voice: 1,
  },
  // Dust falls in and the lattice lights up strand by strand, and stays lit.
  learning: {
    ...base,
    light: '#5fd0d8',
    edge: '#8a63ff',
    glow: 0.78,
    density: 0.8,
    flow: 0.22,
    turbulence: 0.7,
    contact: 60,
    contactSwing: 2,
    ringSpin: 0.12,
    stream: -0.2,
    orbit: 0.3,
    dust: 1,
    scan: 1,
    scanRate: 0.11,
    retain: 1,
    pulse: 0.05,
  },
  // Everything stops and the lattice shuts. Nothing moves until you answer.
  awaiting_permission: {
    ...base,
    light: '#ffab4a',
    edge: '#c25a1c',
    glow: 0.6,
    density: 0.4,
    flow: 0.03,
    turbulence: 0.2,
    contact: 80,
    contactSwing: 0,
    latticeSpin: 0,
    ringSpin: 0,
    ringLock: 1,
    ringLight: 0.42,
    stream: 0,
    orbit: 0,
    dust: 0.3,
    pulse: 0.42,
    pulseRate: 0.5,
  },
  // The pattern itself is broken, and the light is low.
  error: {
    ...base,
    light: '#ff5247',
    edge: '#7a1230',
    glow: 0.42,
    density: 0.35,
    flow: 0.07,
    turbulence: 1.4,
    contact: 62,
    contactSwing: 0,
    latticeSpin: 0.006,
    ringSpin: 0,
    ringLight: 0.1,
    stream: 0.004,
    orbit: 0.006,
    dust: 0.22,
    fault: 1,
    pulse: 0.2,
    pulseRate: 0.28,
  },
}

/** Speeds and swings are cut, meaning is kept: colour, shape and progress still change. */
export function calm(b: Behaviour): Behaviour {
  return {
    ...b,
    flow: b.flow * 0.15,
    contactSwing: 0,
    latticeSpin: 0,
    ringSpin: 0,
    stream: 0,
    orbit: 0,
    scan: b.retain ? b.scan : b.scan * 0.4,
    scanRate: b.scanRate * 0.3,
    pulse: 0,
    hearing: b.hearing * 0.4,
    voice: b.voice * 0.25,
  }
}
