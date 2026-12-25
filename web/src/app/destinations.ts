import { hasExtras } from './extras'

export const DESTINATIONS = [
  { id: 'home', path: '/', key: 'h', group: 'talk' },
  { id: 'conversations', path: '/conversations', key: 'c', group: 'talk' },
  { id: 'command', path: '/command-center', key: 'o', group: 'work' },
  { id: 'tasks', path: '/tasks', key: 't', group: 'work' },
  { id: 'computer', path: '/computer', key: 'p', group: 'work' },
  { id: 'memory', path: '/memory', key: 'm', group: 'know' },
  { id: 'skills', path: '/skills', key: 's', group: 'know' },
  { id: 'learning', path: '/learning', key: 'l', group: 'know' },
  { id: 'spatial', path: '/spatial', key: 'w', group: 'sense' },
  { id: 'gesture', path: '/gesture', key: 'g', group: 'sense' },
  { id: 'voice', path: '/voice', key: 'v', group: 'sense' },
  { id: 'creator', path: '/creator', key: 'r', group: 'system' },
  { id: 'security', path: '/security', key: 'x', group: 'system' },
  { id: 'settings', path: '/settings', key: ',', group: 'system' },
] as const

export type Destination = (typeof DESTINATIONS)[number]
export type DestinationId = Destination['id']
const EXTRAS: readonly DestinationId[] = ['skills', 'learning', 'creator']

/** The sections that this Argus has. */
export const destinations = (): readonly Destination[] => (hasExtras() ? DESTINATIONS : DESTINATIONS.filter((d) => !EXTRAS.includes(d.id)))

export const GROUPS = ['talk', 'work', 'know', 'sense', 'system'] as const

export const pathOf = (id: DestinationId) => DESTINATIONS.find((d) => d.id === id)!.path

export const isConversation = (path: string) => path.startsWith('/c/')

/** The section an address belongs to. A single conversation belongs to the conversations. */
export const sectionOf = (path: string): DestinationId | undefined =>
  isConversation(path)
    ? 'conversations'
    : DESTINATIONS.find((d) => d.path === path || (d.path !== '/' && path.startsWith(`${d.path}/`)))?.id
