import { canTakeScreen, takeScreen } from './screenPicture'

const stop = vi.fn()

function browser(answer: () => Promise<MediaStream>) {
  vi.stubGlobal('navigator', { ...navigator, mediaDevices: { getDisplayMedia: vi.fn(answer) } })
}

beforeEach(() => {
  stop.mockClear()
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined)
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({ drawImage: vi.fn() } as never)
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const stream = () => ({ getTracks: () => [{ stop }] }) as unknown as MediaStream

it('takes one picture and then stops looking', async () => {
  browser(async () => stream())
  vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((done) => done(new Blob(['x'], { type: 'image/png' })))
  const file = await takeScreen('Ekran')
  expect(file?.name).toBe('Ekran.png')
  expect(file?.type).toBe('image/png')
  expect(stop).toHaveBeenCalledOnce()
})

it('stops looking even if the picture fails', async () => {
  browser(async () => stream())
  vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((done) => done(null))
  await expect(takeScreen('Ekran')).rejects.toThrow()
  expect(stop).toHaveBeenCalledOnce()
})

it('takes a closed question for a no, not for a fault', async () => {
  browser(() => Promise.reject(new DOMException('', 'NotAllowedError')))
  expect(await takeScreen('Ekran')).toBeNull()
})

it('is not offered where the browser cannot do it', () => {
  vi.stubGlobal('navigator', { ...navigator, mediaDevices: {} })
  expect(canTakeScreen()).toBe(false)
  vi.stubGlobal('navigator', { ...navigator, mediaDevices: undefined })
  expect(canTakeScreen()).toBe(false)
})
