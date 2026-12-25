/**
 * Where the core sits and how it is being touched. Written by the interface,
 * read once per frame by the renderer, so it is plain data and not React state.
 */
export const stage = {
  /** The element the core should fill. Null uses the resting place. */
  anchor: null as HTMLElement | null,
  pointer: { x: 0, y: 0 },
  /** Where the user's head is, if the camera follows it. Then it counts instead of the pointer. */
  head: null as { x: number; y: number } | null,
  drag: { dx: 0, dy: 0, held: false },
  /** Two hands in front of the camera hold it: how much larger, and turned by how much. */
  grip: { scale: 1, turn: 0 },
}

export interface Placement {
  cx: number
  cy: number
  /** Distance from the middle to the outer ring. */
  radius: number
}

/** How much of the picture the core is: the subject, a companion to a conversation, or background. */
export type View = 'home' | 'beside' | 'away'

/** In other sections the core rests in the lower right corner, mostly out of view. */
export function placement(box: DOMRect | null, width: number, height: number): Placement {
  if (box && box.width > 0 && box.height > 0) {
    return {
      cx: box.x + box.width / 2,
      cy: box.y + box.height / 2,
      radius: Math.min(box.width, box.height) / 2,
    }
  }
  const radius = Math.min(height * 0.62, width * 0.42)
  return { cx: width - radius * 0.02, cy: height - radius * 0.02, radius }
}
