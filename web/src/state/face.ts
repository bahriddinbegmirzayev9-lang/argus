import { create } from 'zustand'
import { api } from '../api/client'
import type { Place } from '../face/look'
import { useHands, useHandSettings } from './hands'
import { resource } from './resource'

interface Face {
  /** How many are in the picture. This and what follows change a few times a second at most. */
  faces: number
  /** Whether the nearest one looks at the screen, as far as that can be told. */
  looking: boolean
  /** Where it looks, in degrees from the camera. */
  gaze: Place | null
  /** When it was last seen looking at the screen. */
  lookedAt: number
  /** Finding faces failed. Hands are followed without it. */
  broken: boolean
}

export const useFace = create<Face>()(() => ({ faces: 0, looking: false, gaze: null, lookedAt: 0, broken: false }))

/** The file that finds faces. It is only fetched when the user asks for it. */
export const faceModel = resource(api.faceModel)

/** Somebody may look up only after the first word. (ms) */
const BEFORE = 1000

/** Whether something that was said since then was meant for somebody else. Without a camera nobody can know, so it counts. */
export function saidElsewhere(since: number): boolean {
  const { face, onlyLooking } = useHandSettings.getState()
  return face && onlyLooking && useHands.getState().phase === 'on' && useFace.getState().lookedAt < since - BEFORE
}
