import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import type { Body, Layout, LayoutText } from '../../api/client'
import { stage } from '../../core3d/stage'
import { startHands, stopHands } from '../../hands/tracker'
import en from '../../i18n/en'
import { bodies, layouts, useSpace, type SpaceItem } from '../../state/space'
import { answer, conversation, json, message, passage, RunStream, sourceOf } from '../../testing/fakeServer'
import { handAt } from '../../testing/hand'
import { inventCamera } from '../../testing/handCamera'
import { forgetEverything, openApp } from '../../testing/openApp'

const AREA = { w: 1200, h: 700 }
const t = en.space
const CORE: SpaceItem = { kind: 'core', id: 'core', x: 400, y: 150, w: 400, h: 400 }
const NOTE: SpaceItem = { kind: 'note', id: 'note', x: 20, y: 40, w: 300, h: 240, text: 'Buy milk\nand bread' }
const CUBE: SpaceItem = { kind: 'body', id: 'cube', x: 860, y: 40, w: 320, h: 320, shape: 'cube', body_id: null, yaw: 0, pitch: 0, roll: 0, zoom: 1 }

beforeEach(() => {
  forgetEverything()
  // jsdom has no layout. The room has this size, and everything else too.
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(AREA.w)
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(AREA.h)
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>('button', { name })
const windowOf = (name: string) => screen.getByRole('region', { name })
const handleOf = (name: string) => within(windowOf(name)).getByRole('button', { name })
const items = () => useSpace.getState().items
const item = (id: string) => items().find((one) => one.id === id)!

/** The workspace with these things in it, and a server that keeps layouts and objects. */
async function openSpace(things: SpaceItem[] | null, handlers: Parameters<typeof openApp>[1] = {}, kept: Layout[] = []) {
  if (things) useSpace.setState({ area: AREA, items: things, layoutId: kept[0]?.id ?? null })
  let all = kept
  const app = openApp('/spatial', {
    'GET layouts': () => json(all),
    'POST layouts': ({ body }) => {
      const made = { ...(body as LayoutText), id: `made${all.length}`, created_at: 1, updated_at: 1 }
      all = [...all, made]
      return json(made, 201)
    },
    'PUT layouts/': ({ path, body }) => {
      all = all.map((one) => (path.endsWith(one.id) ? { ...one, ...(body as LayoutText) } : one))
      return json(all.find((one) => path.endsWith(one.id)))
    },
    'DELETE layouts/': ({ path }) => {
      all = all.filter((one) => !path.endsWith(one.id))
      return new Response(null, { status: 204 })
    },
    ...handlers,
  })
  await screen.findByRole('heading', { level: 1, name: en.nav.spatial })
  await waitFor(() => expect(useSpace.getState().area).not.toBeNull())
  if (kept.length > 0) await waitFor(() => expect(layouts.use.getState().value).not.toBeNull())
  return { ...app, sent: () => app.server.calls.filter((call) => call.method !== 'GET').map(({ method, path, body }) => ({ method, path, body })) }
}
const layoutOf = (name: string, things: SpaceItem[], id = name): Layout =>
  ({ id, name, width: AREA.w, height: AREA.h, items: things, created_at: 1, updated_at: 1 })

const drag = (element: Element, by: { x: number; y: number }, end: 'pointerUp' | 'pointerCancel' = 'pointerUp') => {
  fireEvent.pointerDown(element, { pointerId: 1, button: 0, clientX: 500, clientY: 300 })
  fireEvent.pointerMove(window, { pointerId: 1, clientX: 500 + by.x / 2, clientY: 300 + by.y / 2 })
  fireEvent.pointerMove(window, { pointerId: 1, clientX: 500 + by.x, clientY: 300 + by.y })
  fireEvent[end](window, { pointerId: 1, clientX: 500 + by.x, clientY: 300 + by.y })
}

describe('the first visit', () => {
  it('begins with the core, a conversation and what goes on, and keeps nothing on the server', async () => {
    const { sent } = await openSpace(null)
    expect(await screen.findByRole('region', { name: 'Argus' })).toBeInTheDocument()
    expect(windowOf(t.kinds.talk)).toBeInTheDocument()
    expect(windowOf(t.kinds.now)).toHaveTextContent(en.center.answersNone)
    expect(sent()).toEqual([])
    expect(within(windowOf('Argus')).queryByRole('button', { name: /Close/ })).not.toBeInTheDocument()
  })
})

describe('panels', () => {
  it('are moved by their title, and are still there after the page was loaded again', async () => {
    await openSpace([CORE, NOTE])
    drag(handleOf('Buy milk'), { x: 90, y: 60 })
    expect(item('note')).toMatchObject({ x: 110, y: 100, w: 300, h: 240 })
    fireEvent(window, new Event('pagehide'))
    expect(JSON.parse(localStorage.getItem('zehn.space')!)).toMatchObject({ area: AREA, items: [{ id: 'core' }, { id: 'note', x: 110, y: 100 }] })
  })

  it('go back when the hand that held them is gone', async () => {
    await openSpace([CORE, NOTE])
    drag(handleOf('Buy milk'), { x: 90, y: 60 }, 'pointerCancel')
    expect(item('note')).toMatchObject({ x: 20, y: 40 })
  })

  it('are resized at their edges', async () => {
    await openSpace([CORE, NOTE])
    drag(windowOf('Buy milk').querySelector('[data-edge="se"]')!, { x: 50, y: -40 })
    expect(item('note')).toMatchObject({ x: 20, y: 40, w: 350, h: 200 })
    drag(windowOf('Buy milk').querySelector('[data-edge="w"]')!, { x: 900, y: 0 })
    expect(item('note')).toMatchObject({ x: 150, w: 220 })
  })

  it('can be moved, resized and closed with the keyboard, and brought back with what was in them', async () => {
    const { user } = await openSpace([CORE, NOTE])
    act(() => handleOf('Buy milk').focus())
    await user.keyboard('{ArrowRight}{ArrowRight}{Alt>}{ArrowDown}{/Alt}{Shift>}{ArrowRight}{/Shift}')
    expect(item('note')).toMatchObject({ x: 52, y: 41, w: 316, h: 240 })
    expect(handleOf('Buy milk')).toHaveAccessibleDescription(t.handle)
    await user.keyboard('{Delete}')
    expect(items().map((one) => one.id)).toEqual(['core'])
    expect(await screen.findByText(t.closed('Note'))).toBeInTheDocument()
    await user.click(button(t.back))
    expect(item('note')).toMatchObject({ x: 52, y: 41, w: 316, text: 'Buy milk\nand bread' })
  })

  it('lie in front when they are used, without being torn out of the page', async () => {
    await openSpace([CORE, NOTE, CUBE])
    const [note, cube] = [windowOf('Buy milk'), windowOf('Cube')]
    expect(Number(cube.style.zIndex)).toBeGreaterThan(Number(note.style.zIndex))
    fireEvent.pointerDown(note)
    expect(windowOf('Buy milk')).toBe(note)
    expect(Number(note.style.zIndex)).toBeGreaterThan(Number(cube.style.zIndex))
    expect(note).toHaveAttribute('data-active')
    // The core is drawn behind everything, so its frame has to stay there too.
    fireEvent.pointerDown(windowOf('Argus'))
    expect(windowOf('Argus').style.zIndex).toBe('0')
  })

  it('are added from a menu, which offers no second core and no second conversation', async () => {
    const { user } = await openSpace([CORE])
    await user.click(button(t.add))
    expect(button(/^The core/)).toBeDisabled()
    await user.click(button(/^Conversation/))
    expect(items().map((one) => one.kind)).toEqual(['core', 'talk'])
    await user.click(button(t.add))
    expect(button(/^Conversation.*Write/)).toBeDisabled()
    await user.click(button(/^Note/))
    await user.type(screen.getByRole('textbox', { name: t.kinds.note }), 'Call Sardor')
    expect(windowOf('Call Sardor')).toBeInTheDocument()
    expect(items().at(-1)).toMatchObject({ kind: 'note', text: 'Call Sardor' })
  })

  it('are put in order around the core or side by side', async () => {
    const { user } = await openSpace([CORE, NOTE, CUBE])
    for (const name of [t.arranges.around, t.arranges.side]) {
      await user.click(button(t.arrange))
      await user.click(button(name))
      const all = items()
      for (const a of all) for (const b of all) {
        if (a !== b) expect(a.x + a.w <= b.x || b.x + b.w <= a.x || a.y + a.h <= b.y || b.y + b.h <= a.y).toBe(true)
      }
      expect(item('note').x).toBeLessThan(item('cube').x)
    }
  })
})

describe('layouts', () => {
  it('are saved under a name, exactly as they are', async () => {
    const { user, sent } = await openSpace([CORE, NOTE, CUBE])
    await user.click(button(`${t.layouts}: ${t.unnamed}`))
    await user.type(screen.getByRole('textbox', { name: t.nameNew }), 'Homework{Enter}')
    expect(await screen.findByRole('button', { name: `${t.layouts}: Homework` })).toBeInTheDocument()
    expect(sent()).toEqual([{ method: 'POST', path: 'layouts', body: { name: 'Homework', width: 1200, height: 700, items: [CORE, NOTE, CUBE] } }])
  })

  it('say when something has changed, and can be saved again or go back', async () => {
    const { user, sent } = await openSpace([CORE, NOTE], {}, [layoutOf('Work', [CORE, NOTE])])
    expect(await screen.findByRole('button', { name: `${t.layouts}: Work` })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: t.keep })).not.toBeInTheDocument()
    drag(handleOf('Buy milk'), { x: 90, y: 60 })
    expect(button(`${t.layouts}: Work, ${t.changed}`)).toBeInTheDocument()
    await user.click(button(t.goBack('Work')))
    expect(items()).toEqual([CORE, NOTE])
    drag(handleOf('Buy milk'), { x: 90, y: 60 })
    await user.click(button(t.keep))
    await waitFor(() => expect(button(`${t.layouts}: Work`)).toBeInTheDocument())
    expect(sent()).toEqual([
      { method: 'PUT', path: 'layouts/Work', body: { name: 'Work', width: 1200, height: 700, items: [CORE, { ...NOTE, x: 110, y: 100 }] } },
    ])
  })

  it('are switched without losing what was not saved', async () => {
    const loose = { ...NOTE, text: 'Not saved yet' }
    const { user } = await openSpace([CORE, loose], {}, [layoutOf('Work', [CORE, NOTE]), layoutOf('School', [CORE, CUBE])])
    await user.click(await screen.findByRole('button', { name: new RegExp(`^${t.layouts}: Work`) }))
    await user.click(button('School'))
    expect(items()).toEqual([CORE, CUBE])
    expect(button(`${t.layouts}: School`)).toBeInTheDocument()
    await user.click(button(t.back))
    expect(items()).toEqual([CORE, loose])
    expect(useSpace.getState().layoutId).toBe('Work')
  })

  it('fit into another window, and are the same again in the first one', async () => {
    const layout = layoutOf('Large', [{ ...CORE, x: 800, w: 600, h: 600 }, { ...NOTE, x: 1900, y: 900 }])
    Object.assign(layout, { width: 2400, height: 1400 })
    const { user } = await openSpace([CORE], {}, [layoutOf('Work', [CORE]), layout])
    await user.click(await screen.findByRole('button', { name: `${t.layouts}: Work` }))
    await user.click(button('Large'))
    const { left, top } = { left: windowOf('Buy milk').style.translate.split(' ')[0]!, top: windowOf('Buy milk').style.translate.split(' ')[1]! }
    expect(parseInt(left)).toBeLessThanOrEqual(1200 - 220)
    expect(parseInt(top)).toBeLessThanOrEqual(700 - 150)
    // Looking at it changes nothing.
    expect(items()).toEqual(layout.items)
    expect(button(`${t.layouts}: Large`)).toBeInTheDocument()
  })

  it('are renamed, and deleted only after a question', async () => {
    const { user, sent } = await openSpace([CORE, NOTE], {}, [layoutOf('Work', [CORE, NOTE])])
    await user.click(await screen.findByRole('button', { name: `${t.layouts}: Work` }))
    await user.click(button(t.rename('Work')))
    const name = screen.getByRole('textbox', { name: t.rename('Work') })
    await user.clear(name)
    await user.type(name, 'Job{Enter}')
    await user.click(await screen.findByRole('button', { name: `${t.layouts}: Job` }))
    await user.click(button(t.remove('Job')))
    expect(sent().map((one) => one.method)).toEqual(['PUT'])
    const question = await screen.findByRole('dialog', { name: t.removeTitle })
    await user.click(within(question).getByRole('button', { name: t.removeAction }))
    expect(await screen.findByRole('button', { name: `${t.layouts}: ${t.unnamed}` })).toBeInTheDocument()
    expect(sent().at(-1)).toMatchObject({ method: 'DELETE', path: 'layouts/Work' })
    expect(items()).toEqual([CORE, NOTE])
  })
})

describe('what is in the panels', () => {
  it('goes on with a conversation in its place', async () => {
    const question = message({ content: 'Salom' })
    const reply = answer({ parent_id: question.id, status: 'running', finish: null, finished_at: null })
    const run = new RunStream()
    run.first = { type: 'snapshot', message: reply, phase: 'writing', since: Date.now() }
    const talk = conversation([question, reply])
    const { user, path } = await openSpace([CORE, { kind: 'talk', id: 'talk', conversation_id: null, x: 0, y: 0, w: 380, h: 600 }], {
      'POST messages': () => json(talk, 201),
      [`GET conversations/${talk.id}`]: () => json(talk),
      [`GET runs/${reply.id}/events`]: () => run.connect(),
    })
    await user.type(screen.getByRole('textbox', { name: en.chat.input }), 'Salom{Enter}')
    await waitFor(() => expect(item('talk')).toMatchObject({ conversation_id: talk.id }))
    expect(path()).toBe('/spatial')
    await waitFor(() => expect(run.open).toBe(1))
    act(() => run.send({ type: 'text', text: 'Va alaykum' }))
    await waitFor(() => expect(windowOf(talk.title)).toHaveTextContent('Va alaykum'))
  })

  it('reads something from the library', async () => {
    const book = sourceOf('Fizika.pdf', { id: 'book' })
    const { user } = await openSpace([CORE, { kind: 'source', id: 'read', source_id: null, x: 0, y: 0, w: 380, h: 600 }], {
      'GET sources': () => json([book, sourceOf('Unread.pdf', { id: 'other', read_at: null })]),
      'GET sources/book': () => json({ source: book, passages: [passage(1, 'Suv 100 gradusda qaynaydi.')], pictures: [] }),
    })
    await user.click(await screen.findByRole('button', { name: 'Fizika.pdf' }))
    expect(screen.queryByText('Unread.pdf')).not.toBeInTheDocument()
    expect(await within(windowOf('Fizika.pdf')).findByText('Suv 100 gradusda qaynaydi.')).toBeInTheDocument()
    await user.click(button(t.sourceOther))
    expect(await screen.findByRole('button', { name: 'Fizika.pdf' })).toBeInTheDocument()
  })

  it('says so when what was read is gone', async () => {
    await openSpace([CORE, { kind: 'source', id: 'read', source_id: 'gone', x: 0, y: 0, w: 380, h: 600 }])
    expect(await screen.findByText(t.sourceGone)).toBeInTheDocument()
    expect(screen.getByText(t.sourceEmpty)).toBeInTheDocument()
  })
})

describe('a 3D object', () => {
  it('is turned, enlarged and brought back with the keyboard and the pointer', async () => {
    const { user } = await openSpace([CORE, CUBE])
    const view = screen.getByRole('application', { name: 'Cube' })
    expect(view).toHaveAccessibleDescription(t.bodyHint)
    // Without WebGL it is drawn with lines.
    await waitFor(() => expect(view.querySelector('svg path')).toHaveAttribute('d', expect.stringMatching(/^M/)))
    act(() => view.focus())
    await user.keyboard('{ArrowRight}{ArrowRight}{ArrowDown}+')
    expect(item('cube')).toMatchObject({ yaw: expect.closeTo(Math.PI / 12, 3), pitch: expect.closeTo(Math.PI / 24, 3), zoom: 1.15 })
    drag(view, { x: 100, y: 1_000 })
    // It is never turned upside down.
    expect(item('cube')).toMatchObject({ yaw: expect.closeTo(Math.PI / 12 + 0.9, 3), pitch: expect.closeTo(Math.PI / 2, 3) })
    fireEvent.wheel(view, { deltaY: 100_000 })
    expect(item('cube')).toMatchObject({ zoom: 0.35 })
    fireEvent.doubleClick(view)
    expect(item('cube')).toMatchObject({ yaw: 0.6, pitch: 0.42, roll: 0, zoom: 1 })
  })

  it('can be another solid, or a file of the user, which is deleted only after a question', async () => {
    let own: Body[] = []
    const { user, sent } = await openSpace([CORE, CUBE], {
      'GET bodies': () => json(own),
      'POST bodies': () => {
        own = [{ id: 'gear', name: 'gear.stl', kind: 'stl', size: 2_048, created_at: 1 }]
        return json(own[0], 201)
      },
      'DELETE bodies/gear': () => {
        own = []
        return new Response(null, { status: 204 })
      },
    })
    await user.click(button(t.bodyChoose))
    await user.click(button('Sphere'))
    expect(windowOf('Sphere')).toHaveTextContent('V = 4⁄3 πr³')
    await user.upload(screen.getByLabelText(t.bodyAdd, { selector: 'input' }), new File(['solid'], 'gear.stl'))
    await waitFor(() => expect(item('cube')).toMatchObject({ body_id: 'gear' }))
    expect(within(windowOf('gear.stl')).getByRole('alert')).toHaveTextContent(t.needsWebgl)
    await user.click(button(t.bodyChoose))
    await user.click(button(t.bodyRemove('gear.stl')))
    expect(sent().map((one) => one.method)).toEqual(['POST'])
    await user.click(within(await screen.findByRole('dialog', { name: t.bodyRemoveTitle })).getByRole('button', { name: t.bodyRemoveAction }))
    expect(await screen.findByText(t.bodyGone)).toBeInTheDocument()
    expect(bodies.use.getState().value).toEqual([])
  })
})

describe('two hands', () => {
  const READY = {
    'GET hands/model/file': () => new Response('a model'),
    'GET hands/model': () => json({ name: 'hand_landmarker.task', source: 'storage.googleapis.com', size: 7_819_105, installed: true }),
  }
  const both = (left: number, right: number, tilt = 0) => [
    handAt({ at: { x: left, y: 0.5 - tilt }, gap: 0.05 }),
    handAt({ at: { x: right, y: 0.5 + tilt }, gap: 0.05 }),
  ]

  it('enlarge and turn the 3D object in use, and otherwise what else is in use', async () => {
    document.elementFromPoint = () => null
    const camera = inventCamera()
    await openSpace([CORE, NOTE, CUBE], READY)
    await act(async () => void (await startHands()))
    const pull = () => {
      act(() => camera.show(both(0.4, 0.6), 200))
      act(() => camera.show((part) => both(0.4 - 0.07 * part, 0.6 + 0.07 * part, 0.05 * part), 300))
      act(() => camera.show([], 400))
    }
    fireEvent.pointerDown(windowOf('Cube'))
    pull()
    const cube = item('cube') as Extract<SpaceItem, { kind: 'body' }>
    expect(cube).toMatchObject({ x: 860, y: 40, w: 320 })
    expect(cube.zoom).toBeGreaterThan(1.4)
    expect(Math.abs(cube.roll)).toBeGreaterThan(0.1)
    fireEvent.pointerDown(windowOf('Buy milk'))
    pull()
    expect(item('note').w).toBeGreaterThan(400)
    expect(stage.grip).toEqual({ scale: 1, turn: 0 })
    fireEvent.pointerDown(windowOf('Argus'))
    pull()
    expect(item('core').w).toBeGreaterThan(500)
    expect(stage.grip).toEqual({ scale: 1, turn: 0 })
    act(stopHands)
  })
})

describe('on a phone', () => {
  it('shows one panel at a time and leaves the arrangement as it is', async () => {
    window.matchMedia = ((usual) => (query: string) => ({ ...usual(query), matches: query.includes('max-width: 760px') }))(window.matchMedia)
    const { user } = await openSpace([CORE, NOTE, CUBE])
    expect(screen.getAllByRole('tab').map((tab) => tab.textContent)).toEqual(['Buy milk', 'Cube'])
    expect(screen.getByRole('tabpanel', { name: 'Buy milk' })).toBeInTheDocument()
    await user.click(screen.getByRole('tab', { name: 'Cube' }))
    expect(screen.getByRole('tabpanel', { name: 'Cube' })).toBeInTheDocument()
    expect(screen.queryByRole('tabpanel', { name: 'Buy milk' })).not.toBeInTheDocument()
    expect(item('note')).toEqual(NOTE)
    expect(screen.queryByRole('button', { name: t.arrange })).not.toBeInTheDocument()
    await user.click(button(t.close('Cube')))
    expect(screen.getAllByRole('tab')).toHaveLength(1)
    await user.click(button(t.close('Buy milk')))
    expect(screen.getByText(t.nothing)).toBeInTheDocument()
  })
})
