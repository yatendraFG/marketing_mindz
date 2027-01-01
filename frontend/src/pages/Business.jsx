// The company's own numbers, side by side for each period, and reports about them.
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api.js'
import { formatDate } from '../dates.js'
import {
  canRunResearch,
  isBusy,
  useAccount,
  useAction,
  useLoad,
  usePolling,
} from '../hooks.js'
import {
  evidenceText,
  formatTime,
  GAPS,
  INSIGHTS,
  PERIODS,
  REPORT_STATUS,
} from '../labels.js'
import AddNumbers from '../AddNumbers.jsx'
import { ProfileNeeded } from '../Research.jsx'
import {
  Badge,
  ConfirmButton,
  ErrorMessage,
  Field,
  Options,
  Page,
} from '../ui.jsx'

const number = (value) =>
  value === null
    ? 'No data'
    : value.toLocaleString(undefined, { maximumFractionDigits: 2 })

function Change({ metric, period }) {
  const { change, percent, is_good: isGood } = metric
  if (change === null) return null
  const kind = isGood === null ? 'neutral' : isGood ? 'good' : 'bad'
  const size =
    percent === null ? number(Math.abs(change)) : `${Math.abs(percent)}%`
  const text =
    change === 0 ? 'No change' : `${change > 0 ? 'Up' : 'Down'} ${size}`
  return (
    <>
      <Badge kind={kind}>{text}</Badge>{' '}
      <small className="muted">
        {period} before: {number(metric.previous)}
      </small>
    </>
  )
}

// Point at a column to read it. The table below has the same numbers.
function Chart({ metric }) {
  const [chosen, setChosen] = useState(null)
  const { points } = metric
  const values = points.map(({ value }) => value ?? 0)
  const top = Math.max(0, ...values)
  const range = top - Math.min(0, ...values) || 1
  const shown = points[chosen] ?? points.at(-1)
  return (
    <div className="chart">
      <p>
        {shown.name}: <strong>{number(shown.value)}</strong>
        {!shown.is_complete && <span className="muted"> (not complete)</span>}
      </p>
      <div
        className="columns"
        style={{ '--zero': `${(top / range) * 100}%` }}
        role="img"
        aria-label={`Chart of ${metric.name}. The table below has the numbers.`}
        onPointerLeave={() => setChosen(null)}
      >
        {points.map(({ start, value, is_complete: isComplete }, index) => (
          <span key={start} onPointerEnter={() => setChosen(index)}>
            <span
              className={`${isComplete ? '' : 'open'} ${value < 0 ? 'below' : ''}`}
              style={{
                top: `${((top - Math.max(value ?? 0, 0)) / range) * 100}%`,
                height: `${(Math.abs(value ?? 0) / range) * 100}%`,
              }}
            />
          </span>
        ))}
      </div>
      <p className="ends muted">
        <small>{points[0].name}</small>
        {points.length > 1 && <small>{points.at(-1).name}</small>}
      </p>
    </div>
  )
}

function streakText({ streak }, period) {
  const times = Math.abs(streak)
  if (times < 2) return null
  return `${streak > 0 ? 'Up' : 'Down'} ${times} ${period}s in a row.`
}

function Metric({ metric, period }) {
  const { current, groups, points } = metric
  const lastYear = metric.last_year_percent
  return (
    <section className="panel" aria-label={metric.name}>
      <h2>
        {metric.name}
        {metric.how === 'average' && <small className="muted"> (average)</small>}
      </h2>
      {current && (
        <ul className="numbers">
          <li>
            <strong>{number(current.value)}</strong>
            <span>{current.name}</span>
            <br />
            <Change metric={metric} period={PERIOD_NAMES[period]} />
          </li>
        </ul>
      )}
      <p>
        {metric.is_important && <strong>Important change. </strong>}
        {streakText(metric, period)}{' '}
        {lastYear !== null &&
          `${lastYear >= 0 ? '+' : ''}${lastYear}% compared with the same ${period} last year.`}
      </p>
      {metric.notes.map((note) => (
        <p key={note} className="muted">
          {note}
        </p>
      ))}
      {points.length > 0 && <Chart metric={metric} />}
      {groups.length > 0 && (
        <>
          <h3>What changed most</h3>
          <ul className="plain">
            {groups.map((group) => (
              <li key={group.name}>
                {group.name}: {number(group.previous)} → {number(group.current)}
                {group.percent !== null &&
                  ` (${group.percent > 0 ? '+' : ''}${group.percent}%)`}
              </li>
            ))}
          </ul>
        </>
      )}
      {points.length > 0 && (
        <details>
          <summary>Show as a table</summary>
          <table>
            <thead>
              <tr>
                <th>{PERIOD_NAMES[period]}</th>
                <th>{metric.name}</th>
              </tr>
            </thead>
            <tbody>
              {points.map((point) => (
                <tr key={point.start}>
                  <th scope="row">{point.name}</th>
                  <td>
                    {number(point.value)}
                    {!point.is_complete && (
                      <small className="muted"> (not complete)</small>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </section>
  )
}

const PERIOD_NAMES = { week: 'Week', month: 'Month', quarter: 'Quarter' }

function ReportText({ id }) {
  const { data: report, error } = useLoad(`/business/reports/${id}`)
  if (!report) return <ErrorMessage>{error}</ErrorMessage>
  return (
    <>
      {report.is_sample && (
        <p className="notice">
          <Badge kind="sample">Sample</Badge>
          These texts are not real. They only show what a report will look like with
          the real AI. Your numbers are real.
        </p>
      )}
      {report.gaps.length > 0 && (
        <p className="muted">
          Would make the report better:{' '}
          {report.gaps.map((name) => GAPS[name] || name).join(', ')}.
        </p>
      )}
      <p>{report.summary}</p>
      {Object.entries(INSIGHTS).map(([kind, title]) => {
        const insights = report.insights.filter((one) => one.kind === kind)
        return (
          <section key={kind} aria-label={title}>
            <h3>{title}</h3>
            {insights.length === 0 && (
              <p className="muted">
                Nothing found in the information that MarketMind has.
              </p>
            )}
            <ul className="list">
              {insights.map((insight) => (
                <li key={insight.title}>
                  <div className="text">
                    <strong>{insight.title}</strong>
                    <p>{insight.text}</p>
                    {insight.action && (
                      <p>
                        <strong>What to do:</strong> {insight.action}
                      </p>
                    )}
                    <small className="muted">{evidenceText(insight.evidence)}</small>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        )
      })}
      <a className="button" href={`/api/business/reports/${id}/file`} download>
        Download as Word
      </a>
    </>
  )
}

const nameOf = (report) =>
  `${PERIODS[report.period]} report, ${formatTime(report.created_at)}`

function Reports({ period, canRun }) {
  const [parameters, setParameters] = useSearchParams()
  const { data: reports, error, reload } = useLoad('/business/reports?limit=100')
  const missing = useLoad('/profile/missing')
  const { busy, error: startError, run } = useAction()
  const newest = reports?.[0]
  usePolling(Boolean(error) || isBusy(newest), reload)

  const show = (id) =>
    setParameters((old) => {
      if (id) old.set('report', id)
      else old.delete('report')
      return old
    })
  const start = () =>
    run(async () => {
      await api.post('/business/reports', { period })
      show(null) // the new one, not an older one that was open
      reload()
    })

  const required = missing.data?.required
  const wanted = reports?.find(({ id }) => String(id) === parameters.get('report'))
  const shown =
    wanted || reports?.find(({ status }) => status === 'ready') || newest
  return (
    <section aria-label="Report">
      <h2>Report of the AI</h2>
      <p className="muted">
        What changed, opportunities, risks and what to do next, from your numbers,
        your research and your business profile.
      </p>
      <ErrorMessage>{startError || error || missing.error}</ErrorMessage>
      {canRun && <ProfileNeeded required={required} what="A report" />}
      {canRun && (
        <p>
          <button
            type="button"
            className="primary"
            disabled={busy || !reports || isBusy(newest) || required?.length !== 0}
            onClick={start}
          >
            Write a {PERIODS[period].toLowerCase()} report
          </button>
        </p>
      )}
      {isBusy(newest) && (
        <p role="status">
          <Badge kind="busy">{REPORT_STATUS[newest.status]}</Badge>
        </p>
      )}
      {newest?.status === 'failed' && newest !== shown && (
        <ErrorMessage>The last report did not work. {newest.error}</ErrorMessage>
      )}
      {reports?.length === 0 && <p className="muted">No report yet</p>}
      {shown && !isBusy(shown) && (
        <>
          <h3>{nameOf(shown)}</h3>
          {shown.status === 'failed' ? (
            <ErrorMessage>{shown.error}</ErrorMessage>
          ) : (
            <ReportText key={shown.id} id={shown.id} />
          )}
        </>
      )}
      {reports?.length > 1 && (
        <>
          <h3>Older and newer reports</h3>
          <ul className="plain history">
            {reports.map((report) => (
              <li key={report.id}>
                <Link
                  to={`?period=${period}&report=${report.id}`}
                  aria-current={report.id === shown.id ? 'true' : undefined}
                >
                  {nameOf(report)}
                </Link>{' '}
                <small className="muted">
                  {report.requested_by}
                  {report.status !== 'ready' && `, ${REPORT_STATUS[report.status]}`}
                </small>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}

function Tables({ imports, canRun, onChanged }) {
  const { busy, error, run } = useAction()
  const remove = (id) =>
    run(async () => {
      await api.delete(`/business/imports/${id}`)
      onChanged()
    })
  return (
    <section aria-label="Your tables">
      <h2>Your tables</h2>
      <ErrorMessage>{error}</ErrorMessage>
      {imports.length === 0 && <p className="muted">No tables yet</p>}
      <ul className="list">
        {imports.map((one) => (
          <li key={one.id}>
            <div className="text">
              <strong>{one.file_name}</strong>
              <p>
                {one.metrics.length > 0
                  ? one.metrics.join(', ')
                  : 'Newer tables replaced all of its numbers.'}
              </p>
              <small className="muted">
                {formatDate(one.first_day)} to {formatDate(one.last_day)}, added by{' '}
                {one.uploaded_by}
              </small>
            </div>
            {canRun && (
              <span className="actions">
                <ConfirmButton
                  disabled={busy}
                  question="Remove these numbers for good?"
                  onConfirm={() => remove(one.id)}
                >
                  Remove
                </ConfirmButton>
              </span>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

export default function Business() {
  const canRun = canRunResearch(useAccount().account)
  const [parameters, setParameters] = useSearchParams()
  const wanted = parameters.get('period')
  const period = wanted in PERIODS ? wanted : 'month'
  const { data, error, reload } = useLoad(`/business?period=${period}`)
  const imports = useLoad('/business/imports')
  const reloadAll = () => {
    reload()
    imports.reload()
  }
  // While another period is loading, the old numbers are still here.
  const metrics = data?.period === period ? data.metrics : null
  return (
    <Page title="Business reports">
      <p className="muted">
        Bring in a table with your sales or other numbers, and see how each week,
        month and quarter went.
      </p>
      {canRun && data?.is_free_ai && (
        <p className="notice">
          The AI is connected to a free service for tests. It may keep and read what
          it gets. When you ask for a report or a strategy, your numbers are sent to
          it, so use test numbers only.
        </p>
      )}
      <div className="inline">
        <Field
          label="Period"
          options
          value={period}
          onChange={(event) => setParameters({ period: event.target.value })}
        >
          <Options labels={PERIODS} />
        </Field>
        {metrics?.length > 0 && (
          <a
            className="button"
            href={`/api/business/file?period=${period}`}
            download
          >
            Download as Excel
          </a>
        )}
      </div>
      <ErrorMessage>{error || imports.error}</ErrorMessage>
      {metrics?.length === 0 && (
        <p className="notice">
          There are no numbers yet, so nothing can be compared. MarketMind never makes
          up numbers.
        </p>
      )}
      <div className="metrics">
        {metrics?.map((metric) => (
          <Metric key={metric.id} metric={metric} period={period} />
        ))}
      </div>
      {canRun && <AddNumbers onAdded={reloadAll} />}
      <Reports period={period} canRun={canRun} />
      {imports.data && (
        <Tables imports={imports.data} canRun={canRun} onChanged={reloadAll} />
      )}
    </Page>
  )
}
