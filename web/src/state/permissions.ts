import { api, type Always, type PermissionOverview, type Permissions, type ToolName, type ToolSetting } from '../api/client'
import { asCreator } from './creator'
import { loadJournal } from './journal'
import { resource } from './resource'

/** What the assistant may do, and which folders are open to it. */
export const permissions = resource(api.permissions)

/** Kinds of things that can be allowed for good, in the order in which they are shown. */
export const KINDS = ['commands', 'files', 'erase', 'internet', 'buttons', 'system'] as const satisfies readonly Always[]

/** How much is asked, as the user chooses it: full control without any of these kinds, or with all of them. */
export type Level = Permissions['autonomy'] | 'always'

export const levelOf = ({ autonomy, always }: Permissions): Level =>
  autonomy === 'full' && KINDS.every((kind) => always.includes(kind)) ? 'always' : autonomy

const AUTONOMY: readonly Permissions['autonomy'][] = ['advise', 'assist', 'alone', 'free', 'full']
const SETTINGS: readonly ToolSetting[] = ['never', 'ask', 'allow']

/** Whether the assistant could do more afterwards. The server decides; this is only to ask for Creator Mode in time. */
export const loosens = (before: Permissions, after: Permissions): boolean =>
  (after.acting && !before.acting) ||
  (['web', 'screen', 'control', 'commands'] as const).some((name) => after[name] && !before[name]) ||
  AUTONOMY.indexOf(after.autonomy) > AUTONOMY.indexOf(before.autonomy) ||
  (after.autonomy === 'full' && after.always.some((kind) => !before.always.includes(kind))) ||
  (Object.keys({ ...before.tools, ...after.tools }) as ToolName[]).some(
    (tool) => SETTINGS.indexOf(after.tools[tool] ?? 'allow') > SETTINGS.indexOf(before.tools[tool] ?? 'allow'),
  )

/** What is allowed now, and these kinds of things for good besides. Another page may have changed something meanwhile. */
export async function allowForGood(kinds: readonly Always[]): Promise<PermissionOverview> {
  const { permissions: now } = await api.permissions()
  return api.setPermissions({ ...now, always: [...new Set([...now.always, ...kinds])] })
}

/** Carries out a change and shows what holds now. With `creator`, it needs Creator Mode. */
export async function permit(change: () => Promise<unknown>, creator: boolean): Promise<void> {
  await permissions.alter(creator ? asCreator(change()) : change())
  if (!creator) void loadJournal()
}
