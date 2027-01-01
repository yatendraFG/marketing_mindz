import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { api } from '../api.js'
import { formatDate } from '../dates.js'
import {
  canEditTopics,
  isBusy,
  useAccount,
  useAction,
  useLoad,
  usePolling,
} from '../hooks.js'
import { evidenceText, TOPIC_KINDS } from '../labels.js'
import { ReviewHistory } from '../Review.jsx'
import { SuggestedFacts } from '../Suggested.jsx'
import { TopicForm, TopicStatus } from '../Topic.jsx'
import {
  Badge,
  ConfirmButton,
  ErrorMessage,
  Field,
  Page,
  Source,
} from '../ui.jsx'

// What can happen next. Every decision is about the version on the screen.
function Actions({ topic, onChanged, onEdit }) {
  const [comment, setComment] = useState('')
  const { busy, error, run } = useAction()
  const { id, version, status } = topic

  const decide = (action) =>
    run(async () => {
      const topics = [{ id, version }]
      await api.post('/topics/decision', { topics, action, comment })
      onChanged(await api.get(`/topics/${id}`))
      setComment('')
    })
  const rewrite = () =>
    run(async () =>
      onChanged(await api.post(`/topics/${id}/rewrite`, { version })),
    )

  return (
    <section className="panel" aria-label="Next step">
      <h2>Next step</h2>
      {status === 'in_review' && (
        <Field
          label="Comment"
          multiline
          required={false}
          maxLength={2000}
          value={comment}
          onChange={(event) => setComment(event.target.value)}
          hint="Needed when you ask for changes"
        />
      )}
      <ErrorMessage>{error}</ErrorMessage>
      <div className="row">
        {status === 'in_review' && (
          <>
            <button
              type="button"
              className="primary"
              disabled={busy}
              onClick={() => decide('approved')}
            >
              Approve
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => decide('revision_requested')}
            >
              Ask for changes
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
        {status === 'revision_requested' && (
          <button
            type="button"
            className="primary"
            disabled={busy}
            onClick={rewrite}
          >
            Let the AI write it again
          </button>
        )}
        <button type="button" disabled={busy} onClick={onEdit}>
          Edit
        </button>
      </div>
    </section>
  )
}

function Topic({ id }) {
  const canEdit = canEditTopics(useAccount().account)
  const planning = useLoad('/topics/planning')
  const { data, error, reload } = useLoad(`/topics/${id}`)
  const [changed, setChanged] = useState(null) // newer than what was loaded
  const [editing, setEditing] = useState(false)
  // While the AI works, what was loaded again can be newer.
  const topic = changed && !(data?.version > changed.version) ? changed : data
  usePolling(isBusy(topic), reload)
  const today = planning.data?.today
  const open =
    canEdit && today && topic && !isBusy(topic) && topic.status !== 'rejected'

  return (
    <Page title={topic?.title || 'Topic'}>
      <p>
        <Link to={topic ? `/topics?view=month&day=${topic.planned_on}` : '/topics'}>
          Back to the calendar
        </Link>
      </p>
      <ErrorMessage>{error || planning.error}</ErrorMessage>
      {topic && (
        <>
          <p role="status">
            <TopicStatus status={topic.status} />{' '}
            <span className="muted">
              {formatDate(topic.planned_on)}, {TOPIC_KINDS[topic.kind]}
              {topic.added_by && `, added by ${topic.added_by}`}
            </span>
          </p>
          {topic.status === 'approved' && (
            <p>
              <Link className="button" to={`/content/${id}`}>
                Platforms and content
              </Link>
            </p>
          )}
          {topic.error && (
            <ErrorMessage>
              The AI could not write it again. {topic.error}
            </ErrorMessage>
          )}
          {topic.is_sample && (
            <p className="notice">
              <Badge kind="sample">Sample</Badge>
              This is not a real topic. The AI did not use the evidence that is
              shown.
            </p>
          )}
          {!topic.from_current_strategy && (
            <p className="notice">This topic was made from an older strategy.</p>
          )}
          {editing && open ? (
            <>
              <p className="notice">After a change, the topic needs a new review.</p>
              <TopicForm
                topic={topic}
                today={today}
                onCancel={() => setEditing(false)}
                onSave={async (values) => {
                  const { version } = topic
                  const saved = await api.put(`/topics/${id}`, { ...values, version })
                  setChanged(saved)
                  setEditing(false)
                }}
              />
            </>
          ) : (
            <>
              {open && (
                <Actions
                  topic={topic}
                  onChanged={setChanged}
                  onEdit={() => setEditing(true)}
                />
              )}
              <section aria-label="Topic">
                <h2>Topic</h2>
                <p className="text">{topic.text}</p>
                <p className="text">
                  <strong>Why:</strong> {topic.reasoning}
                </p>
                <SuggestedFacts one={topic} />
                <small className="muted">{evidenceText(topic.evidence)}</small>
                {topic.evidence
                  .filter(({ url }) => url)
                  .map(({ url }) => (
                    <small key={url} className="muted">
                      <Source location={url} />
                    </small>
                  ))}
              </section>
            </>
          )}
          <ReviewHistory reviews={topic.reviews} />
        </>
      )}
    </Page>
  )
}

export default function TopicPage() {
  const { id } = useParams()
  return <Topic key={id} id={id} />
}
