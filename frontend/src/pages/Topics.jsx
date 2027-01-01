import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api } from '../api.js'
import { Calendar, CalendarBar } from '../Calendar.jsx'
import Day from '../Day.jsx'
import { formatDate, formatMonth } from '../dates.js'
import {
  canEditTopics,
  isBusy,
  useAccount,
  useAction,
  useLoad,
  usePeriod,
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
import { ToReview } from '../Review.jsx'
import { TopicForm } from '../Topic.jsx'
import {
  Badge,
  ErrorMessage,
  Field,
  Options,
  Page,
} from '../ui.jsx'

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

function Planner({ planning, canEdit, required }) {
  const { today, months, strategy_id } = planning
  const [adding, setAdding] = useState(null) // the day of the new topic
  const [openDay, setOpenDay] = useState(null)
  const period = usePeriod(today)
  const { start, end, show } = period

  const plans = useLoad('/topics/plans?limit=1')
  const topics = useLoad(`/topics?start=${start}&end=${end}`)
  const plan = plans.data?.[0]
  const { reload } = topics
  usePolling(Boolean(plans.error) || isBusy(plan), plans.reload)
  usePolling(Boolean(topics.error) || topics.data?.some(isBusy), reload)
  useEffect(() => reload(), [plan?.status, reload]) // when the AI has finished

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
      <CalendarBar period={period} />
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
      <Calendar
        period={period}
        today={today}
        openDay={openDay}
        onOpenDay={(day) => setOpenDay(day === openDay ? null : day)}
        entries={shown.map((topic) => ({
          key: topic.id,
          day: topic.planned_on,
          to: `/topics/${topic.id}`,
          colour: topicColour(topic.status),
          title: topic.title,
          note: `${TOPIC_KINDS[topic.kind]}, ${TOPIC_STATUS[topic.status]}`,
        }))}
      />
      {openDay >= start && openDay <= end && (
        <Day
          key={openDay}
          day={openDay}
          topics={shown.filter(({ planned_on }) => planned_on === openDay)}
          today={today}
          canEdit={canEdit}
          onChanged={reload}
          onClose={() => setOpenDay(null)}
          actions={
            canEdit &&
            strategy_id &&
            openDay >= today &&
            !adding && (
              <>
                <button type="button" onClick={() => setAdding(openDay)}>
                  New topic for this day
                </button>
                <Link className="button" to={`/ideas?day=${openDay}`}>
                  Find ideas
                </Link>
              </>
            )
          }
        />
      )}
      {topics.data && shown.length === 0 && (
        <p className="muted">No topics here yet.</p>
      )}
      {canEdit && strategy_id && !adding && (
        <p>
          <button type="button" onClick={() => setAdding(start > today ? start : today)}>
            Add topic
          </button>
        </p>
      )}
      {adding && (
        <section aria-label="New topic">
          <h2>New topic</h2>
          <TopicForm
            topic={{ planned_on: adding }}
            today={today}
            onCancel={() => setAdding(null)}
            onSave={async (values) => {
              await api.post('/topics', values)
              setAdding(null)
              show(values.planned_on)
              reload()
            }}
          />
        </section>
      )}
      {canEdit && <ToReview
          rows={inReview.map((topic) => ({
            id: topic.id,
            name: topic.title,
            link: `/topics/${topic.id}`,
            note: `${formatDate(topic.planned_on)}, ${TOPIC_KINDS[topic.kind]}`,
            text: topic.text,
          }))}
          onApprove={(ids) =>
            api.post('/topics/decision', {
              topics: inReview
                .filter(({ id }) => ids.includes(id))
                .map(({ id, version }) => ({ id, version })),
              action: 'approved',
            })
          }
          onChanged={reload}
        />}
    </>
  )
}

export default function Topics() {
  const canEdit = canEditTopics(useAccount().account)
  const planning = useLoad('/topics/planning')
  const missing = useLoad('/profile/missing')
  const required = missing.data?.required
  return (
    <Page title="Monthly plan">
      <p className="muted">
        What to post about, and when. Open a day to choose its topic. Only approved
        topics are used for content.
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
