import { useEffect, useId, useState } from 'react'
import { Link } from 'react-router'
import { api, type OpenFolder, type PermissionOverview, type Permissions, type ToolInfo, type ToolSetting } from '../../api/client'
import { Confirm } from '../../design/Confirm'
import { Button, Chosen, IconButton, Segmented, Switch } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { adoptPastStep, pastSteps, wantEverything } from '../../state/deeds'
import { KINDS, levelOf, type Level } from '../../state/permissions'
import { useServer } from '../../state/server'
import { ComputerSwitches } from '../computer/Switches'
import page from '../page.module.css'
import { hasExtras } from '../../app/extras'
import { creator } from '../../state/creator'
import { Journal } from '../creator/Journal'
import { Lock } from '../creator/Lock'
import { Mode } from '../creator/Mode'
import { Page, Panel } from '../Page'
import { StepRow } from '../talk/Steps'
import { AllowedForGood } from './Always'
import { Asked } from './Asked'
import { FolderDialog } from './FolderDialog'
import { FullControl } from './FullControl'
import css from './Security.module.css'
import { usePermit, type Permit } from './usePermit'

/** From the least to the most. */
const LEVELS = ['advise', 'assist', 'alone', 'free', 'full', 'always'] as const satisfies readonly Level[]

function Main({ overview, set }: { overview: PermissionOverview; set: (wanted: Partial<Permissions>) => void }) {
  const t = useT()
  const ids = { acting: useId(), web: useId() }
  const { acting, autonomy, web, always } = overview.permissions
  const level = levelOf(overview.permissions)
  const [sure, setSure] = useState(false)
  const words = t.security.always
  return (
    <Panel>
      <div className={`${page.row} ${css.main}`}>
        <div>
          <h2 id={ids.acting}>{t.security.acting}</h2>
          <p className={page.muted}>{t.security.actingHint}</p>
        </div>
        <Switch labelledBy={ids.acting} checked={acting} onChange={(on) => set({ acting: on })} />
      </div>
      <div className={css.level}>
        <h3>{t.security.autonomy}</h3>
        <Segmented
          label={t.security.autonomy}
          value={level}
          disabled={!acting}
          even
          options={LEVELS.map((value) => ({ value, label: t.security.levels[value] }))}
          onChange={(wanted) => {
            if (wanted === 'always') setSure(true)
            else set({ autonomy: wanted, always: [] })
          }}
        />
        <p>{t.security.levelHints[level === 'full' && always.length > 0 ? 'some' : level]}</p>
        {autonomy === 'full' && <AllowedForGood given={overview.permissions} set={set} />}
        <Confirm
          open={sure}
          title={words.sure.title}
          action={words.sure.action}
          icon="lock"
          onClose={() => setSure(false)}
          onConfirm={async () => set({ autonomy: 'full', always: [...KINDS] })}
        >
          <p>{words.sure.text}</p>
          <ul className={page.list}>
            {KINDS.map((kind) => (
              <li key={kind}>{words.kinds[kind].name}</li>
            ))}
          </ul>
          <p>{words.stays}</p>
        </Confirm>
      </div>
      <div className={page.row}>
        <div>
          <h3 id={ids.web}>{t.security.web}</h3>
          <p className={page.muted}>{t.security.webHints[overview.search]}</p>
        </div>
        <Switch labelledBy={ids.web} checked={web} disabled={!acting} onChange={(on) => set({ web: on })} />
      </div>
      <ComputerSwitches given={overview.permissions} set={set} />
      <p className={css.more}>
        <Icon name="lock" size={16} />
        {t.security.more}
      </p>
    </Panel>
  )
}

function Tool({ tool, setting, onSet }: { tool: ToolInfo; setting: ToolSetting; onSet: (setting: ToolSetting) => void }) {
  const t = useT()
  const name = t.steps.names[tool.name]
  // Switched off here is shown by the choice itself.
  const missing = tool.missing === 'off' && setting === 'never' ? null : tool.missing
  return (
    <li data-missing={tool.missing !== null || undefined}>
      <span>
        {name}
        {missing && <small>{t.security.missing[missing]}</small>}
      </span>
      <Chosen label={name} value={setting} names={t.security.settings} onChange={onSet} />
    </li>
  )
}

function Folder({ folder, permit: change }: { folder: OpenFolder; permit: Permit }) {
  const t = useT()
  const { path, label, access, local_only: local, own, present } = folder
  const alter = (wanted: Partial<OpenFolder>, more: boolean) =>
    change(() => api.changeFolder(path, { access, local_only: local, ...wanted }), more)
  const rights = Object.keys(t.security.accesses) as OpenFolder['access'][]
  return (
    <li>
      <div>
        <strong>{label}</strong>
        <small className={css.path}>{own ? t.security.own : path}</small>
        {!present && <small className={page.failed}>{t.security.gone}</small>}
      </div>
      {!own && (
        <div className={css.rights}>
          <Chosen
            label={`${label}: ${t.security.rights}`}
            value={access}
            names={t.security.accesses}
            onChange={(wanted) => alter({ access: wanted }, rights.indexOf(wanted) > rights.indexOf(access))}
          />
          <Chosen
            label={`${label}: ${t.security.readers}`}
            value={local ? 'local' : 'every'}
            names={{ local: t.security.localModels, every: t.security.everyModel }}
            onChange={(who) => alter({ local_only: who === 'local' }, who === 'every')}
          />
          <IconButton
            icon="close"
            label={`${t.security.close}: ${label}`}
            onClick={() => change(() => api.closeFolder(path), false)}
          />
        </div>
      )}
    </li>
  )
}

/** Everything that was done. Nothing in it can be changed or deleted. */
function History() {
  const t = useT()
  const f = useFormats()
  const { items, next, failed } = pastSteps.use()
  const online = useServer((s) => s.online)
  const [all, setAll] = useState(false)
  const id = useId()
  useEffect(() => {
    if (online !== false) void pastSteps.load()
  }, [online, all])
  // The next visit begins with what matters again.
  useEffect(() => () => wantEverything(false), [])
  return (
    <Panel title={t.security.history}>
      <p className={page.muted}>{items?.length === 0 ? t.security.historyNone : t.security.historyHint}</p>
      <div className={css.everything}>
        <span id={id}>{t.security.everything}</span>
        <Switch
          labelledBy={id}
          checked={all}
          onChange={(wanted) => {
            setAll(wanted)
            wantEverything(wanted)
          }}
        />
      </div>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <ol className={css.history}>
        {items?.map(({ step, conversation }) => (
          <StepRow key={step.id} step={step} onChanged={adoptPastStep}>
            <small>
              <Link to={`/c/${conversation.id}`}>{conversation.title}</Link>, {f.moment(step.began_at)}
            </small>
          </StepRow>
        ))}
      </ol>
      {next && <Button onClick={() => void pastSteps.loadOlder()}>{t.security.older}</Button>}
    </Panel>
  )
}

/** Without a section for the creator, what protects the permissions has its place here. */
function Guard() {
  const { value } = creator.useLoaded()
  const on = value?.until != null
  return (
    value && (
      <>
        <Mode until={value.until} />
        <Lock locked={value.locked} on={on} />
        <Journal on={on} />
      </>
    )
  )
}

/** What the assistant may do, what it asks for, and what it did. */
export function SecurityPage() {
  const t = useT()
  const { overview: value, trouble, change, set, dialog } = usePermit()
  const [opening, setOpening] = useState(false)
  return (
    <Page title={t.nav.security} lead={t.security.lead} wide>
      {trouble && (
        <p role="alert" className={page.failed}>
          {errorText(t, trouble)}
        </p>
      )}
      <div className={page.beside}>
        <div className={page.stack}>
          <Asked />
          {value && (
            <>
              <FullControl overview={value} permit={change} />
              <Main overview={value} set={set} />
              <Panel title={t.security.folders}>
                <p className={page.muted}>{t.security.foldersHint}</p>
                <ul className={css.folders}>
                  {value.folders.map((folder) => (
                    <Folder key={folder.path} folder={folder} permit={change} />
                  ))}
                </ul>
                <Button icon="plus" onClick={() => setOpening(true)}>
                  {t.security.openFolder}
                </Button>
              </Panel>
              <Panel title={t.security.tools}>
                <p className={page.muted}>{t.security.toolsHint}</p>
                <ul className={css.tools}>
                  {value.tools
                    .filter((tool) => tool.name !== 'plan')
                    .map((tool) => (
                      <Tool
                        key={tool.name}
                        tool={tool}
                        setting={value.permissions.tools[tool.name] ?? 'allow'}
                        onSet={(setting) => set({ tools: { ...value.permissions.tools, [tool.name]: setting } })}
                      />
                    ))}
                </ul>
              </Panel>
            </>
          )}
        </div>
        <div className={page.stack}>
          {!hasExtras() && <Guard />}
          <History />
        </div>
      </div>
      <FolderDialog
        open={opening}
        onClose={() => setOpening(false)}
        onChosen={(folder) => {
          setOpening(false)
          change(() => api.openFolder(folder), true)
        }}
      />
      {dialog}
    </Page>
  )
}
