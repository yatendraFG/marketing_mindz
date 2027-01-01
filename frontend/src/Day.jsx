// Everything that is planned for one day, shared by the topics and the calendar.
import { useState } from 'react'
import { Link } from 'react-router'
import { api } from './api.js'
import { formatLongDay } from './dates.js'
import { useAction } from './hooks.js'
import { TOPIC_KINDS, topicOrigin } from './labels.js'
import { TopicStatus } from './Topic.jsx'
import { Badge, ConfirmButton, ErrorMessage, Field } from './ui.jsx'

const FIELDS = ['version', 'kind', 'title', 'text', 'reasoning']

function DayTopic({ topic, today, canEdit, onChanged }) {
  const [moving, setMoving] = useState(false)
  const { busy, error, run } = useAction()
  const { id, version, status } = topic
  const change = (action) =>
    run(async () => {
      try {
        await action()
        setMoving(false)
      } finally {
        onChanged() // also shows what somebody else has changed
      }
    })
  const decide = (action) =>
    change(() =>
      api.post('/topics/decision', { topics: [{ id, version }], action }),
    )
  const move = (event) => {
    event.preventDefault()
    const planned_on = new FormData(event.target).get('planned_on')
    const same = Object.fromEntries(FIELDS.map((name) => [name, topic[name]]))
    change(() => api.put(`/topics/${id}`, { ...same, planned_on }))
  }
  const isOpen = ['in_review', 'approved'].includes(status)

  return (
    <li>
      <div className="text">
        <Link to={`/topics/${id}`}>{topic.title}</Link> <TopicStatus status={status} />{' '}
        {topic.is_sample && <Badge kind="sample">Sample</Badge>}
        <small className="muted">
          {topicOrigin(topic)}, {TOPIC_KINDS[topic.kind]}
        </small>
        <p>{topic.text}</p>
        <ErrorMessage>{error}</ErrorMessage>
        {moving && (
          <form className="inline" onSubmit={move}>
            <Field
              label="New day"
              name="planned_on"
              type="date"
              min={today}
              defaultValue={topic.planned_on}
              hint={
                status === 'approved' ? 'It then needs a new approval.' : undefined
              }
            />
            <button className="primary" disabled={busy}>
              Move
            </button>
            <button type="button" disabled={busy} onClick={() => setMoving(false)}>
              Back
            </button>
          </form>
        )}
        {canEdit && isOpen && !moving && (
          <div className="row">
            {status === 'in_review' && (
              <>
                <button
                  type="button"
                  className="primary"
                  aria-label={`Approve ${topic.title}`}
                  disabled={busy}
                  onClick={() => decide('approved')}
                >
                  Approve
                </button>
                <ConfirmButton
                  question="Reject and close this topic?"
                  disabled={busy}
                  onConfirm={() => decide('rejected')}
                >
                  Reject
                </ConfirmButton>
              </>
            )}
            <button
              type="button"
              aria-label={`Move ${topic.title} to another day`}
              disabled={busy}
              onClick={() => setMoving(true)}
            >
              Another day
            </button>
            <Link className="button" to={`/create?topic=${id}&day=${topic.planned_on}`}>
              Create post
            </Link>
          </div>
        )}
      </div>
    </li>
  )
}

// children: more rows of the list. actions: buttons at the end.
export default function Day({
  day,
  today,
  topics,
  canEdit,
  onChanged,
  onClose,
  isEmpty = topics.length === 0,
  children,
  actions,
}) {
  return (
    <section className="panel" aria-label="Chosen day">
      <h2>{formatLongDay(day)}</h2>
      {isEmpty && <p className="muted">Nothing is planned.</p>}
      <ul className="list">
        {children}
        {topics.map((topic) => (
          <DayTopic
            key={topic.id}
            topic={topic}
            today={today}
            canEdit={canEdit}
            onChanged={onChanged}
          />
        ))}
      </ul>
      <div className="row">
        {actions}
        <button type="button" onClick={onClose}>
          Close
        </button>
      </div>
    </section>
  )
}
