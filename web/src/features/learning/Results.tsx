import type { CheckResult, QuizSummary } from '../../api/client'
import { PRODUCT } from '../../app/product'
import { useT } from '../../i18n'
import css from './Tests.module.css'

function Result({ who, result }: { who: string; result: CheckResult | null }) {
  const t = useT()
  return (
    <span data-taken={result !== null || undefined}>
      {who}: {result ? t.learning.tests.result(result.right, result.asked) : t.learning.tests.untaken}
    </span>
  )
}

/** How the user and Argus did in a test. */
export function Results({ quiz: { user, zehn } }: { quiz: QuizSummary }) {
  const t = useT()
  return (
    <span className={css.results}>
      <Result who={t.learning.tests.you} result={user} />
      <Result who={PRODUCT.name} result={zehn} />
    </span>
  )
}
