import { isSoftware } from './gpu'

export const TIERS = ['low', 'medium', 'high'] as const
export type Tier = (typeof TIERS)[number]

export interface TierSettings {
  /** Upper limit on device pixel ratio. */
  dpr: number
  /** Samples taken through the volumetric heart per pixel. */
  heartSteps: number
  particles: number
  bloom: boolean
  /** Multisampling for the post-processing buffer. */
  samples: number
}

export const TIER_SETTINGS: Record<Tier, TierSettings> = {
  low: { dpr: 1, heartSteps: 8, particles: 500, bloom: false, samples: 0 },
  medium: { dpr: 1, heartSteps: 16, particles: 2200, bloom: true, samples: 4 },
  high: { dpr: 1.75, heartSteps: 30, particles: 6000, bloom: true, samples: 4 },
}

/** Picks a starting tier from the graphics card's name. Measurement corrects it. */
export function initialTier(gpu: string | null): Tier {
  if (!gpu) return 'medium'
  if (isSoftware(gpu)) return 'low'
  if (/nvidia|geforce|rtx|gtx|radeon rx|radeon pro|arc a\d|apple m\d/i.test(gpu)) return 'high'
  return 'medium'
}

/** Slower than this, for most of the window, and the tier drops. */
const SLOW_FRAME_MS = 24
export const WINDOW = 90

/**
 * Returns the next lower tier when frames are consistently slow, else the same one.
 * It never steps back up, because switching back and forth is worse than either tier.
 */
export function adaptTier(tier: Tier, frameTimes: readonly number[]): Tier {
  if (tier === 'low' || frameTimes.length < WINDOW) return tier
  const sorted = [...frameTimes].sort((a, b) => a - b)
  const median = sorted[Math.floor(sorted.length / 2)]!
  return median > SLOW_FRAME_MS ? TIERS[TIERS.indexOf(tier) - 1]! : tier
}
