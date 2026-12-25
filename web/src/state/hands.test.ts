import { isUsable, sanitizeHands } from './hands'

describe('the settings for hands', () => {
  it('keep what is right and replace what is not', () => {
    const usual = sanitizeHands(null)
    expect(sanitizeHands({ calm: 0.2, pinch: 'much', dwell: 1e9, mouse: false, deviceId: 7, actions: { palm: 'home', fist: 'delete_all' } })).toEqual({
      ...usual, calm: 0.2, mouse: false, actions: { ...usual.actions, palm: 'home' },
    })
    expect(sanitizeHands('?')).toEqual(usual)
  })

  it('do not take an area in which nobody could aim', () => {
    const area = { left: 0.3, top: 0.3, right: 0.7, bottom: 0.7 }
    expect(sanitizeHands({ area }).area).toEqual(area)
    for (const wrong of [{ ...area, right: 0.32 }, { ...area, top: 0.9 }, { ...area, left: Number.NaN }, { left: 0 }, null]) {
      expect(sanitizeHands({ area: wrong }).area).toEqual(sanitizeHands(null).area)
    }
    expect(isUsable({ left: -2, top: 0, right: 2, bottom: 1 })).toBe(false)
  })
})
