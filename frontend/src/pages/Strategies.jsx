import { Link, useNavigate } from 'react-router'
import { api } from '../api.js'
import {
  canEditStrategies,
  isBusy,
  useAccount,
  useAction,
  useLoad,
  usePolling,
} from '../hooks.js'
import { formatTime, STRATEGY_LENGTHS, strategyName } from '../labels.js'
import { ProfileNeeded } from '../Research.jsx'
import { StrategyStatus } from '../Strategy.jsx'
import { Badge, ErrorMessage, Field, Options, Page } from '../ui.jsx'

function StartForm({ blocked }) {
  const navigate = useNavigate()
  const { busy, error, run } = useAction()

  function start(event) {
    event.preventDefault()
    const months = Number(new FormData(event.target).get('months'))
    run(async () => {
      const strategy = await api.post('/strategies', { months })
      navigate(`/strategies/${strategy.id}`)
    })
  }

  return (
    <>
      <form className="inline narrow" onSubmit={start}>
        <Field label="Length" name="months" options defaultValue="3">
          <Options labels={STRATEGY_LENGTHS} />
        </Field>
        <button className="primary" disabled={busy || blocked}>
          Write a strategy
        </button>
      </form>
      <ErrorMessage>{error}</ErrorMessage>
    </>
  )
}

export default function Strategies() {
  const canEdit = canEditStrategies(useAccount().account)
  const { data, error, reload } = useLoad('/strategies?limit=100')
  const missing = useLoad('/profile/missing')
  const working = data?.some(isBusy)
  usePolling(Boolean(error) || Boolean(working), reload)
  const required = missing.data?.required
  const inUse = data?.find(({ status }) => status === 'approved')

  return (
    <Page title="Strategy">
      <p className="muted">
        A marketing plan made from your business profile, documents and research.
        Only an approved strategy is used for topics.
      </p>
      <ErrorMessage>{error || missing.error}</ErrorMessage>
      {canEdit && <ProfileNeeded required={required} what="A strategy" />}
      {canEdit && <StartForm blocked={!data || working || required?.length !== 0} />}
      {data && (
        <section aria-label="In use">
          <h2>In use</h2>
          {inUse ? (
            <p>
              <Link to={`/strategies/${inUse.id}`}>{strategyName(inUse)}</Link>
            </p>
          ) : (
            <p className="muted">No strategy is approved yet.</p>
          )}
        </section>
      )}
      {data?.length > 0 && (
        <section aria-label="All strategies">
          <h2>All strategies</h2>
          <ul className="list">
            {data.map((strategy) => (
              <li key={strategy.id}>
                <div className="text">
                  <Link to={`/strategies/${strategy.id}`}>
                    {strategyName(strategy)}
                  </Link>
                  <small className="muted">
                    {STRATEGY_LENGTHS[strategy.months]},{' '}
                    {formatTime(strategy.created_at)}, {strategy.requested_by}
                  </small>
                </div>
                <span className="row">
                  {strategy.is_sample && <Badge kind="sample">Sample</Badge>}
                  <StrategyStatus status={strategy.status} />
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </Page>
  )
}
