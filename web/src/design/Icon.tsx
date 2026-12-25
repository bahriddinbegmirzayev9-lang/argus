import type { ReactNode } from 'react'
import { rosettePath } from '../core3d/star'

/**
 * Drawn for this product on a 24-unit grid with one stroke width. Every section
 * icon carries a single solid point: the light at the centre of the instrument.
 */
const dot = (x = 12, y = 12) => <circle className="dot" cx={x} cy={y} r={1.75} fill="currentColor" stroke="none" />

const ticks = Array.from({ length: 8 }, (_, i) => {
  const a = (i * Math.PI) / 4
  const at = (r: number) => `${(12 + Math.cos(a) * r).toFixed(2)} ${(12 + Math.sin(a) * r).toFixed(2)}`
  return `M${at(7.3)}L${at(9.2)}`
}).join('')

const ICONS = {
  home: (<><circle cx="12" cy="12" r="8.4" /><ellipse cx="12" cy="12" rx="8.4" ry="3.1" transform="rotate(-28 12 12)" />{dot()}</>),
  conversations: (<><path d="M12 4a8 8 0 1 1-3.9 15L4.3 20l1-3.7A8 8 0 0 1 12 4Z" />{dot()}</>),
  command: (<><path d="M5.7 18.4a8.7 8.7 0 1 1 12.6 0" /><path d="m13.4 11.3 2.8-3.6" />{dot(12, 13)}</>),
  tasks: (<><path d="M10.2 6H19M10.2 12H19M10.2 18h5.6" /><circle cx="5.6" cy="6" r="1.5" /><circle cx="5.6" cy="18" r="1.5" />{dot(5.6, 12)}</>),
  eye: (<><path d="M2.8 12c2.2-4 5.4-6 9.2-6s7 2 9.2 6c-2.2 4-5.4 6-9.2 6s-7-2-9.2-6z" /><circle cx="12" cy="12" r="3.1" />{dot(12, 12)}</>),
  computer: (<><rect x="3.5" y="4.5" width="17" height="11.8" rx="2.4" /><path d="M9 19.8h6" />{dot(12, 10.4)}</>),
  memory: (<><path d="M12 3.7A8.3 8.3 0 1 1 3.7 12" /><path d="M12 7.5A4.5 4.5 0 1 1 7.5 12" />{dot()}</>),
  skills: (<><path d={rosettePath(8, 50, 8.6)} transform="translate(12 12)" />{dot()}</>),
  learning: (<><path d="M12 6.6C10 5.1 7 4.6 3.9 5v13.1c3.1-.4 6.1 0 8.1 1.5 2-1.5 5-1.9 8.1-1.5V5C17 4.6 14 5.1 12 6.6Z" /><path d="M12 6.6v2.6" />{dot(12, 12.6)}</>),
  spatial: (<><path d="m12 3.5 7.4 4.25v8.5L12 20.5l-7.4-4.25v-8.5Z" /><path d="M12 14v6.5M13.7 11l5.7-3.25M10.3 11 4.6 7.75" />{dot()}</>),
  gesture: (<><path d="M9 20.8v-3.5l-3.3-3.6a1.55 1.55 0 0 1 2.2-2.2l1.9 1.7V8.6a1.55 1.55 0 0 1 3.1 0v4.2l4 .9a2.1 2.1 0 0 1 1.6 2.3l-.6 4.8" />{dot(11.35, 3.9)}</>),
  voice: (<><path d="M4.4 10v4M8.2 6.8v10.4M12 3.8v4.6M12 15.6v4.6M15.8 6.8v10.4M19.6 10v4" />{dot()}</>),
  creator: (<><path d="M11.1 7.3 6.4 19.8M12.9 7.3l4.7 12.5M8.3 14.8a8.6 8.6 0 0 0 7.4 0M12 3.9V3" />{dot(12, 5.8)}</>),
  security: (<><path d="m12 3.4 7.1 2.6v5.3c0 4.5-2.8 7.8-7.1 9.3-4.3-1.5-7.1-4.8-7.1-9.3V6Z" />{dot(12, 11.6)}</>),
  settings: (<><circle cx="12" cy="12" r="5.2" /><path d={ticks} />{dot()}</>),
  camera: (<><path d="M4 9.2a2 2 0 0 1 2-2h2l1.5-2.1h5L16 7.2h2a2 2 0 0 1 2 2v7.2a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2Z" /><circle cx="12" cy="12.6" r="3.2" /></>),
  mic: (<><rect x="9" y="3.6" width="6" height="10.6" rx="3" /><path d="M5.8 11.6a6.2 6.2 0 0 0 12.4 0M12 17.8v2.8" /></>),
  micOff: <path d="M9 9.4v1.8a3 3 0 0 0 4.7 2.5M15 10.4V6.6a3 3 0 0 0-5.7-1.3M5.9 11.4a6.1 6.1 0 0 0 9.7 4.9m2.5-4.9a6 6 0 0 1-.5 2.2M12 17.6v2.8M4.6 4.2l14.8 15.6" />,
  stop: <rect x="6.5" y="6.5" width="11" height="11" rx="2.4" fill="currentColor" stroke="none" />,
  pause: <path d="M7 5.6h3.4v12.8H7ZM13.6 5.6H17v12.8h-3.4Z" fill="currentColor" stroke="none" />,
  play: <path d="M8 5.6v12.8L18.4 12Z" fill="currentColor" strokeLinejoin="round" />,
  search: (<><circle cx="10.8" cy="10.8" r="6.3" /><path d="m15.5 15.5 4.3 4.3" /></>),
  close: <path d="m6.5 6.5 11 11m0-11-11 11" />,
  chevron: <path d="m9.5 6 6 6-6 6" />,
  all: (<><circle cx="6.5" cy="6.5" r="2" /><circle cx="17.5" cy="6.5" r="2" /><circle cx="6.5" cy="17.5" r="2" />{dot(17.5, 17.5)}</>),
  enter: <path d="M19 6v5.5a2.5 2.5 0 0 1-2.5 2.5H5.5m4-4-4 4 4 4" />,
  new: (<><path d="M12 4a8 8 0 1 1-3.9 15L4.3 20l1-3.7A8 8 0 0 1 12 4Z" /><path d="M12 8.7v6.6M8.7 12h6.6" /></>),
  attach: <path d="m18.6 11.3-6.8 6.8a4.2 4.2 0 0 1-6-6l7.3-7.2a2.8 2.8 0 0 1 4 4l-7.2 7.1a1.4 1.4 0 0 1-2-2l6.6-6.5" />,
  send: <path d="M12 19V5.6m-6 6 6-6 6 6" />,
  down: <path d="M12 5v13.4m-6-6 6 6 6-6" />,
  copy: (<><rect x="8.5" y="8.5" width="11" height="11" rx="2.6" /><path d="M15.5 8.5V6.6a2.1 2.1 0 0 0-2.1-2.1H6.6a2.1 2.1 0 0 0-2.1 2.1v6.8a2.1 2.1 0 0 0 2.1 2.1h1.9" /></>),
  check: <path d="m5.5 12.6 4.2 4.2 8.8-9.4" />,
  again: <path d="M19 12a7 7 0 1 1-2.2-5.1m2.4-2.6v4h-4" />,
  edit: <path d="m5 19 .9-3.7 9.7-9.7a2 2 0 0 1 2.8 2.8l-9.7 9.7Zm9-11.8 2.8 2.8" />,
  more: (<>{dot(6)}{dot()}{dot(18)}</>),
  pin: <path transform="rotate(42 12 12)" d="M8.7 3.6h6.6m-5.6 0 .3 6.2-3.2 3.1v1.5h10.4v-1.5L14 9.8l.3-6.2M12 14.4v6.4" />,
  archive: (<><rect x="4" y="5" width="16" height="4.2" rx="1.4" /><path d="M5.6 9.2v8.2a2 2 0 0 0 2 2h8.8a2 2 0 0 0 2-2V9.2M10 13h4" /></>),
  trash: <path d="M5 7.2h14M9.6 7.2V5.6a1.2 1.2 0 0 1 1.2-1.2h2.4a1.2 1.2 0 0 1 1.2 1.2v1.6m-7.6 0 .8 10.5a2 2 0 0 0 2 1.9h4.8a2 2 0 0 0 2-1.9l.8-10.5M10.3 11v5m3.4-5v5" />,
  group: <path d="M4 7.4a2 2 0 0 1 2-2h3.4l2 2.2H18a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2Z" />,
  download: <path d="M12 4.5v10.2m-4.4-4.2 4.4 4.3 4.4-4.3M5 19.3h14" />,
  image: (<><rect x="4" y="5" width="16" height="14" rx="2.4" /><path d="m5 17 4.4-4.2 3 2.7 3.4-3.6 3.9 4" /><circle cx="9" cy="9.7" r="1.3" /></>),
  file: <path d="M13.4 3.8H7.6a2 2 0 0 0-2 2v12.4a2 2 0 0 0 2 2h8.8a2 2 0 0 0 2-2V8.8Zm0 0v5h5M9 12.8h6M9 16h4" />,
  web: (<><circle cx="12" cy="12" r="8" /><path d="M4 12h16M12 4c2.4 2.2 3.6 4.9 3.6 8s-1.2 5.8-3.6 8c-2.4-2.2-3.6-4.9-3.6-8s1.2-5.8 3.6-8Z" /></>),
  code: <path d="m8.4 7.6-4.6 4.6 4.6 4.6m7.2-9.2 4.6 4.6-4.6 4.6M13.4 5.4l-2.8 13.4" />,
  film: (<><rect x="3.8" y="5.4" width="16.4" height="13.2" rx="2.4" /><path d="M10.4 9.4v5.2l4.4-2.6Z" /></>),
  words: <path d="M5 6.4h14M5 11h14M5 15.6h8.4" />,
  test: (<><path d="M4.4 7.4 6 9l2.8-3.2M4.4 15.4 6 17l2.8-3.2M12.4 7.6h7.2M12.4 15.6h7.2" /></>),
  cloud: <path d="M7.4 18.2a4 4 0 0 1-.5-7.9 5.2 5.2 0 0 1 10-1.1 4.5 4.5 0 0 1-.3 9Z" />,
  memoryOff: <path d="M12 3.7a8.3 8.3 0 0 1 7.4 12M17 18.6A8.3 8.3 0 0 1 3.7 12M12 7.5a4.5 4.5 0 0 1 4.4 5.4M13.6 16.2A4.5 4.5 0 0 1 7.5 12M5 5l14 14" />,
  plus: <path d="M12 5.5v13M5.5 12h13" />,
  enlarge: <path d="M13.8 4.8h5.4v5.4M19 5l-6.6 6.6M10.2 19.2H4.8v-5.4M5 19l6.6-6.6" />,
  undo: <path d="M7.4 9.2h6.9a4.9 4.9 0 0 1 0 9.8H9.6M7.4 9.2l3.7-3.7M7.4 9.2l3.7 3.7" />,
  lock: (<><rect x="5.5" y="10.6" width="13" height="9" rx="2.3" /><path d="M8.6 10.6V8.1a3.4 3.4 0 0 1 6.8 0v2.5" /></>),
  upload: <path d="M12 19.4V9.2m-4.4 4.2L12 9.1l4.4 4.3M5 4.7h14" />,
  clock: (<><circle cx="12" cy="12" r="8" /><path d="M12 7.6V12l2.9 1.9" /></>),
  warning: <path d="M12 4.8 20.2 19H3.8ZM12 10.2v3.6m0 2.4v.1" />,
} satisfies Record<string, ReactNode>

export type IconName = keyof typeof ICONS

export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      style={{ flex: 'none' }}
    >
      {ICONS[name]}
    </svg>
  )
}

const MARK = rosettePath(10, 54, 12, -Math.PI / 2)

/** The mark: a ten-pointed girih star around a point of light. */
export function Mark({ size = 26 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="-13.5 -13.5 27 27" aria-hidden="true" style={{ flex: 'none' }}>
      <path d={MARK} fill="none" stroke="currentColor" strokeWidth={1.35} strokeLinejoin="round" />
      <circle r={3} fill="var(--light)" />
    </svg>
  )
}
