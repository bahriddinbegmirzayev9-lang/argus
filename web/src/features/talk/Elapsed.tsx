import { useNow } from '../../app/hooks'
import { useT } from '../../i18n'
import { spent } from '../../i18n/formats'

/** Time since a moment, counted on screen. */
export function Elapsed({ since }: { since: number }) {
  const t = useT()
  return <>{spent(t, useNow() - since)}</>
}
