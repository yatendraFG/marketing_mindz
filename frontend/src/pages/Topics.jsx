import { useEffect, useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api.js'
import {
  addDays,
  addMonths,
  daysFrom,
  formatDate,
  formatLongDay,
  formatMonth,
  formatWeekday,
  isDay,
  monthStart,
  weekday,
  weekStart,
} from '../dates.js'
import {
  canEditTopics,
  isBusy,
  useAccount,
  useAction,
  useLoad,
  usePolling,
} from '../hooks.js'
import {
  GAPS,
  RESEARCH_STATUS,
  TOPIC_KINDS,
  TOPIC_STATUS,
  topicColour,
  TOPICS_PER_WEEK,
} from '../labels.js'
import { ProfileNeeded } from '../Research.jsx'
import { TopicForm } from '../Topic.jsx'
import { Badge, ErrorMessage, Field, Options, Page } from '../ui.jsx'

function PlanForm({ months, blocked, onStarted }) {
  const { busy, error, run } = useAction()

  function start(event) {
    event.preventDefault()
    const values = new FormData(event.target)
    const month = values.get('month')
    run(async () => {
      const per_week = Number(values.get('per_week'))
      await api.post('/topics/plans', { month, per_week })
      onStarted(month)
    })
  }

  return (
    <>
      <form className="inline save" onSubmit={start}>
        <Field label="Month" name="month" options>
          {months.map((month) => (
            <option key={month} value={month}>
              {formatMonth(month)}
            </option>
          ))}
        </Field>
        <Field label="Topics" name="per_week" options defaultValue="3">
          <Options labels={TOPICS_PER_WEEK} />
        </Field>
        <button className="primary" disabled={busy || blocked}>
          Plan topics
        </button>
      </form>
      <ErrorMessage>{error}</ErrorMessage>
    </>
  )
}

// What the last request to the AI has led to.
function LastPlan({ plan }) {
  if (!plan) return null
  if (isBusy(plan)) {
    return (
      <p role="status">
        <Badge kind="busy">
          {plan.status === 'waiting'
            ? RESEARCH_STATUS.waiting
            : 'Topics are being written…'}
        </Badge>
      </p>
    )
  }
  if (plan.status === 'failed') {
    return (
      <ErrorMessage>
        Planning {formatMonth(plan.month)} did not work. {plan.error}
      </ErrorMessage>
    )
  }
  return (
    <>
      {plan.error && <p className="notice">{plan.error}</p>}
      {plan.gaps.length > 0 && (
        <p className="muted">
          Would make the results better:{' '}
          {plan.gaps.map((name) => GAPS[name] || name).join(', ')}.
        </p>
      )}
    </>
  )
}

// A month or a week. On a phone, days without topics are left out.
function Calendar({ days, topics, today }) {
  return (
    <ol className="calendar" aria-label="Calendar">
      {days.map((day, index) => {
        const own = topics.filter((topic) => topic.planned_on === day)
        const classes = [own.length === 0 && 'empty', day === today && 'today']
        return (
          <li
            key={day}
            className={classes.filter(Boolean).join(' ')}
            style={index === 0 ? { gridColumnStart: weekday(day) } : undefined}
          >
            <time dateTime={day} aria-label={formatLongDay(day)}>
              <span className="muted">{formatWeekday(day)}</span>{' '}
              {Number(day.slice(8))}
            </time>
            {own.map((topic) => (
              <Link
                key={topic.id}
                className={`topic ${topicColour(topic.status)}`}
                to={`/topics/${topic.id}`}
              >
                {topic.title}
                <small>
                  {TOPIC_KINDS[topic.kind]}, {TOPIC_STATUS[topic.status]}
                </small>
              </Link>
            ))}
          </li>
        )
      })}
    </ol>
  )
}

function ToReview({ topics, onChanged }) {
  const [chosen, setChosen] = useState([]) // IDs
  const { busy, error, run } = useAction()
  const selected = topics.filter(({ id }) => chosen.includes(id))
  const all = selected.length === topics.length

  const approve = () =>
    run(async () => {
      const versions = selected.map(({ id, version }) => ({ id, version }))
      try {
        await api.post('/topics/decision', {
          topics: versions,
          action: 'approved',
        })
        setChosen([])
      } finally {
        onChanged() // also shows what somebody else has changed
      }
    })

  if (topics.length === 0) return null
  return (
    <section aria-label="To review">
      <h2>To review</h2>
      <ErrorMessage>{error}</ErrorMessage>
      <div className="row">
        <button
          type="button"
          disabled={busy}
          onClick={() => setChosen(all ? [] : topics.map(({ id }) => id))}
        >
          {all ? 'Choose none' : 'Choose all'}
        </button>
        <button
          type="button"
          className="primary"
          disabled={busy || selected.length === 0}
          onClick={approve}
        >
          Approve chosen ({selected.length})
        </button>
      </div>
      <ul className="list choices">
        {topics.map((topic) => (
          <li key={topic.id}>
            <input
              type="checkbox"
              aria-label={`Choose ${topic.title}`}
              checked={chosen.includes(topic.id)}
              disabled={busy}
              onChange={(event) =>
                setChosen(
                  event.target.checked
                    ? [...chosen, topic.id]
                    : chosen.filter((id) => id !== topic.id),
                )
              }
            />
            <div className="text">
              <Link to={`/topics/${topic.id}`}>{topic.title}</Link>
              <small className="muted">
                {formatDate(topic.planned_on)}, {TOPIC_KINDS[topic.kind]}
              </small>
              <p>{topic.text}</p>
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Planner({ planning, canEdit, required }) {
  const { today, months, strategy_id } = planning
  const [parameters, setParameters] = useSearchParams()
  const [adding, setAdding] = useState(false)
  const isWeek = parameters.get('view') === 'week'
  const wanted = parameters.get('day')
  const day = wanted && isDay(wanted) ? wanted : today
  const start = isWeek ? weekStart(day) : monthStart(day)
  const end = isWeek ? addDays(start, 6) : addDays(addMonths(start, 1), -1)

  const plans = useLoad('/topics/plans?limit=1')
  const topics = useLoad(`/topics?start=${start}&end=${end}`)
  const plan = plans.data?.[0]
  const { reload } = topics
  usePolling(Boolean(plans.error) || isBusy(plan), plans.reload)
  usePolling(Boolean(topics.error) || topics.data?.some(isBusy), reload)
  useEffect(() => reload(), [plan?.status, reload]) // when the AI has finished

  const show = (nextDay, week = isWeek) =>
    setParameters({ view: week ? 'week' : 'month', day: nextDay })
  const move = (count) =>
    show(isWeek ? addDays(start, 7 * count) : addMonths(start, count))

  const shown = (topics.data || []).filter(
    ({ planned_on }) => planned_on >= start && planned_on <= end,
  )
  const inReview = shown.filter(({ status }) => status === 'in_review')
  const isOld = shown.some((topic) => !topic.from_current_strategy)

  return (
    <>
      <ErrorMessage>{plans.error || topics.error}</ErrorMessage>
      {canEdit && (
        <PlanForm
          months={months}
          blocked={
            !strategy_id || !plans.data || isBusy(plan) || required?.length !== 0
          }
          onStarted={(month) => {
            show(month, false)
            plans.reload()
          }}
        />
      )}
      <LastPlan plan={plan} />
      <div className="bar calendar-bar">
        <h2>
          {isWeek
            ? `${formatDate(start)} to ${formatDate(end)}`
            : formatMonth(start)}
        </h2>
        <div className="row">
          <button
            type="button"
            className="icon"
            aria-label={isWeek ? 'Previous week' : 'Previous month'}
            onClick={() => move(-1)}
          >
            <ChevronLeft />
          </button>
          <button
            type="button"
            className="icon"
            aria-label={isWeek ? 'Next week' : 'Next month'}
            onClick={() => move(1)}
          >
            <ChevronRight />
          </button>
          <button
            type="button"
            aria-pressed={!isWeek}
            onClick={() => show(day, false)}
          >
            Month
          </button>
          <button
            type="button"
            aria-pressed={isWeek}
            onClick={() => show(day, true)}
          >
            Week
          </button>
        </div>
      </div>
      {shown.some((topic) => topic.is_sample) && (
        <p className="notice">
          <Badge kind="sample">Sample</Badge>
          Topics from the AI are not real yet. They only show what planning will
          look like once the real AI is connected.
        </p>
      )}
      {isOld && (
        <p className="notice">
          Some of these topics were made from an older strategy.
        </p>
      )}
      <Calendar days={daysFrom(start, end)} topics={shown} today={today} />
      {topics.data && shown.length === 0 && (
        <p className="muted">No topics here yet.</p>
      )}
      {canEdit && strategy_id && !adding && (
        <p>
          <button type="button" onClick={() => setAdding(true)}>
            Add topic
          </button>
        </p>
      )}
      {adding && (
        <section aria-label="New topic">
          <h2>New topic</h2>
          <TopicForm
            topic={{ planned_on: start > today ? start : today }}
            today={today}
            onCancel={() => setAdding(false)}
            onSave={async (values) => {
              await api.post('/topics', values)
              setAdding(false)
              show(values.planned_on)
              reload()
            }}
          />
        </section>
      )}
      {canEdit && <ToReview topics={inReview} onChanged={reload} />}
    </>
  )
}

export default function Topics() {
  const canEdit = canEditTopics(useAccount().account)
  const planning = useLoad('/topics/planning')
  const missing = useLoad('/profile/missing')
  const required = missing.data?.required
  return (
    <Page title="Topics">
      <p className="muted">
        What to post about, and when. Only approved topics are used for content.
      </p>
      <ErrorMessage>{planning.error || missing.error}</ErrorMessage>
      {canEdit && <ProfileNeeded required={required} what="Topic planning" />}
      {planning.data && !planning.data.strategy_id && (
        <p className="notice">
          Topics need an approved <Link to="/strategies">strategy</Link>.
        </p>
      )}
      {planning.data && (
        <Planner planning={planning.data} canEdit={canEdit} required={required} />
      )}
    </Page>
  )
}
