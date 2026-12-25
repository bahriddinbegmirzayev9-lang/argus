import { useNow } from '../../app/hooks'
import { shortGpuName } from '../../core3d/gpu'
import { useFlat } from '../../core3d/flat'
import { detailText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { useAssistant } from '../../state/assistant'
import { useTelemetry } from '../../state/telemetry'
import { Page, Panel } from '../Page'
import css from '../page.module.css'
import { Asked } from '../security/Asked'
import { Activity, Connections, LatestSteps, Problems, ServerFacts, spentLong, TokenUse, useServerFacts } from './Chat'
import own from './CommandCenter.module.css'

/** Only measured or recorded values. Anything unknown is shown as unknown. */
export function CommandCenter() {
  const t = useT()
  const now = useNow()
  const { state, since, detail, log } = useAssistant()
  const { gpu, tier, fps, webglFailed } = useTelemetry()
  const flat = useFlat()
  const f = useFormats()
  const facts = useServerFacts()
  return (
    <Page title={t.nav.command} lead={t.center.lead}>
      <div className={own.layout}>
        <div className={css.stack}>
          <Panel title={t.center.now}>
            <div className={own.now}>
              <span className={own.light} aria-hidden="true" />
              <strong>{t.states[state]}</strong>
              <span className={own.timer}>
                <span className={css.muted}>{t.center.since}</span>{' '}
                <span className="reading">{spentLong(now - since)}</span>
              </span>
            </div>
            {detail && <p className={own.detail}>{detailText(t, detail)}</p>}
          </Panel>
          <Asked />
          <Activity now={now} />
          <LatestSteps />
          <TokenUse usage={facts.usage} />
          <Panel title={t.center.history}>
            {log.length === 0 ? (
              <p className={css.muted}>{t.center.historyEmpty}</p>
            ) : (
              <div className={own.tableWrap}>
                <table className={own.table}>
                  <thead>
                    <tr>
                      <th scope="col">{t.center.time}</th>
                      <th scope="col">{t.center.change}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {log.map((entry) => (
                      <tr key={entry.id}>
                        <td className="reading">{f.clock(entry.at)}</td>
                        <td>
                          <span className={css.muted}>{t.states[entry.from]} → </span>
                          {t.states[entry.to]}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </div>
        <div className={css.stack}>
          <ServerFacts status={facts.status} now={now} />
          <Connections />
          <Panel title={t.center.renderer}>
            {flat ? (
              <p>{webglFailed ? t.center.noWebgl : t.center.noCard}</p>
            ) : (
              <dl className={css.facts}>
                <div>
                  <dt>{t.center.gpu}</dt>
                  <dd title={gpu ?? undefined}>{gpu ? shortGpuName(gpu) : t.center.unknown}</dd>
                </div>
                <div>
                  <dt>{t.center.tier}</dt>
                  <dd>{tier ? t.settings.qualities[tier] : t.center.unknown}</dd>
                </div>
                <div>
                  <dt>{t.center.fps}</dt>
                  <dd>{fps === null ? t.center.unknown : t.center.fpsValue(fps)}</dd>
                </div>
              </dl>
            )}
            {!flat && (
              <p className={css.muted} style={{ marginTop: 12 }}>
                {t.center.fpsNote}
              </p>
            )}
          </Panel>
          <Problems usage={facts.usage} />
        </div>
      </div>
    </Page>
  )
}
