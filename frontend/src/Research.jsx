// Starting research, its history and its findings: the same for the market and
// for one competitor.
import { Link, useSearchParams } from 'react-router'
import { useState } from 'react'
import { api } from './api.js'
import { formatDate } from './dates.js'
import {
  canRunResearch,
  isBusy,
  useAccount,
  useAction,
  useLoad,
  usePolling,
} from './hooks.js'
import {
  CATEGORIES,
  formatTime,
  GAPS,
  MISSING,
  PERIODS,
  RESEARCH_STATUS,
} from './labels.js'
import { Badge, ErrorMessage, Source } from './ui.jsx'

// Says why the AI cannot start yet. Shows nothing when it can.
export function ProfileNeeded({ required, what = 'Research' }) {
  return required?.length > 0 ? (
    <p className="notice">
      {what} needs a complete <Link to="/profile">business profile</Link>. Still
      missing: {required.map((name) => MISSING[name]).join(', ')}.
    </p>
  ) : null
}

function FindingSource({ finding, isSample }) {
  if (isSample) return 'No real source'
  const { source_name, source_url, published_on } = finding
  return (
    <>
      Source:{' '}
      {source_url && source_name ? (
        <a href={source_url} target="_blank" rel="noreferrer">
          {source_name}
        </a>
      ) : (
        <Source location={source_url || source_name} />
      )}
      {published_on && `, ${formatDate(published_on)}`}
    </>
  )
}

function Findings({ id, canRun }) {
  const { data: run, error } = useLoad(`/research/runs/${id}`)
  const [changed, setChanged] = useState({}) // by ID
  const { busy, error: actionError, run: act } = useAction()

  if (!run) return <ErrorMessage>{error}</ErrorMessage>
  const findings = run.findings.map((finding) => changed[finding.id] || finding)
  const change = ({ id: findingId, is_used }) =>
    act(async () => {
      const finding = await api.patch(`/research/findings/${findingId}`, {
        is_used: !is_used,
      })
      setChanged((others) => ({ ...others, [findingId]: finding }))
    })

  return (
    <>
      {run.is_sample && (
        <p className="notice">
          <Badge kind="sample">Sample</Badge>
          These findings are not real. They only show what research will look like
          once the real AI is connected.
        </p>
      )}
      {run.error && <p className="notice">{run.error}</p>}
      {run.gaps.length > 0 && (
        <p className="muted">
          Would make the results better:{' '}
          {run.gaps.map((name) => GAPS[name] || name).join(', ')}.
        </p>
      )}
      <ErrorMessage>{actionError}</ErrorMessage>
      {Object.entries(CATEGORIES).map(([category, title]) => {
        const group = findings.filter((item) => item.category === category)
        if (group.length === 0) return null
        return (
          <section key={category} aria-label={title}>
            <h3>{title}</h3>
            <ul className="list">
              {group.map((finding) => (
                <li key={finding.id} className={finding.is_used ? '' : 'off'}>
                  <div className="text">
                    <strong>{finding.title}</strong>
                    {!finding.is_used && ' (not used)'}
                    <p>{finding.summary}</p>
                    <p>
                      <strong>Why it matters:</strong> {finding.relevance}
                    </p>
                    <small className="muted">
                      <FindingSource finding={finding} isSample={run.is_sample} />
                    </small>
                  </div>
                  {canRun && (
                    <span className="actions">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => change(finding)}
                      >
                        {finding.is_used ? 'Do not use' : 'Use again'}
                      </button>
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )
      })}
    </>
  )
}

const nameOf = (run) =>
  `${run.period ? `${PERIODS[run.period]}, ` : ''}${formatTime(run.created_at)}`

function History({ runs, shown }) {
  if (runs.length < 2) return null
  return (
    <section aria-label="History">
      <h2>History</h2>
      <ul className="plain history">
        {runs.map((run) => (
          <li key={run.id}>
            <Link
              to={`?run=${run.id}`}
              aria-current={run.id === shown.id ? 'true' : undefined}
            >
              {nameOf(run)}
            </Link>{' '}
            <small className="muted">
              {run.requested_by}
              {run.status !== 'ready' && `, ${RESEARCH_STATUS[run.status]}`}
            </small>
          </li>
        ))}
      </ul>
    </section>
  )
}

// path: where this research starts, and where its list is.
// controls: fields for the start form. toBody makes the request from them.
export default function Research({ path, controls, toBody, blocked }) {
  const canRun = canRunResearch(useAccount().account)
  const [parameters, setParameters] = useSearchParams()
  const { data: runs, error, reload } = useLoad(`${path}?limit=100`)
  const missing = useLoad('/profile/missing')
  const { busy, error: startError, run: act } = useAction()
  const newest = runs?.[0]
  usePolling(Boolean(error) || isBusy(newest), reload)

  function start(event) {
    event.preventDefault()
    const values = Object.fromEntries(new FormData(event.target))
    act(async () => {
      await api.post(path, toBody?.(values))
      setParameters({}) // the new one, not an older one that was open
      reload()
    })
  }

  const required = missing.data?.required
  const wanted = runs?.find(({ id }) => String(id) === parameters.get('run'))
  const shown =
    wanted || runs?.find(({ status }) => status === 'ready') || newest

  return (
    <>
      <ErrorMessage>{startError || error || missing.error}</ErrorMessage>
      {canRun && <ProfileNeeded required={required} />}
      {canRun && !blocked && (
        <form className="inline narrow" onSubmit={start}>
          {controls}
          <button
            className="primary"
            disabled={busy || !runs || isBusy(newest) || required?.length !== 0}
          >
            Start research
          </button>
        </form>
      )}
      {isBusy(newest) && (
        <p role="status">
          <Badge kind="busy">{RESEARCH_STATUS[newest.status]}</Badge>
        </p>
      )}
      {newest?.status === 'failed' && newest !== shown && (
        <ErrorMessage>The last research did not work. {newest.error}</ErrorMessage>
      )}
      {runs?.length === 0 && <p className="muted">No research yet</p>}
      {shown && !isBusy(shown) && (
        <section aria-label="Findings">
          <h2>{nameOf(shown)}</h2>
          {shown.status === 'failed' ? (
            <ErrorMessage>{shown.error}</ErrorMessage>
          ) : (
            <Findings key={shown.id} id={shown.id} canRun={canRun} />
          )}
        </section>
      )}
      {runs && <History runs={runs} shown={shown} />}
    </>
  )
}
