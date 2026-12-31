import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api } from '../api.js'
import {
  canEditStrategies,
  isBusy,
  useAccount,
  useAction,
  useLoad,
  usePolling,
} from '../hooks.js'
import {
  formatTime,
  GAPS,
  REVIEW_ACTIONS,
  STRATEGY_LENGTHS,
  strategyName,
} from '../labels.js'
import { StrategyEditor, StrategyStatus, StrategyText } from '../Strategy.jsx'
import { Badge, ConfirmButton, ErrorMessage, Field, Page } from '../ui.jsx'

const EDITABLE = ['draft', 'in_review', 'revision_requested', 'approved']
const EDIT_HINTS = {
  approved:
    'Your changes are saved as a new draft. This strategy stays in use until the new one is approved.',
  in_review: 'After a change, the strategy is a draft again and needs a new review.',
}

// What can happen next. Every decision is about the version on the screen.
function Actions({ strategy, onChanged, onEdit }) {
  const navigate = useNavigate()
  const [comment, setComment] = useState('')
  const { busy, error, run } = useAction()
  const { id, version, status } = strategy
  const url = `/strategies/${id}`

  const send = (path, action) =>
    run(async () => {
      const body = { version, comment, ...(action && { action }) }
      onChanged(await api.post(`${url}/${path}`, body))
      setComment('')
    })
  const rewrite = () =>
    run(async () => {
      const next = await api.post(`${url}/new-version`, { version })
      navigate(`/strategies/${next.id}`)
    })

  return (
    <section className="panel" aria-label="Next step">
      <h2>Next step</h2>
      {status !== 'approved' && (
        <Field
          label="Comment"
          multiline
          required={false}
          maxLength={2000}
          value={comment}
          onChange={(event) => setComment(event.target.value)}
          hint={
            status === 'in_review'
              ? 'Needed when you ask for changes'
              : 'Optional, for the person who reviews it'
          }
        />
      )}
      <ErrorMessage>{error}</ErrorMessage>
      <div className="row">
        {(status === 'draft' || status === 'revision_requested') && (
          <button
            type="button"
            className="primary"
            disabled={busy}
            onClick={() => send('submit')}
          >
            Send for review
          </button>
        )}
        {status === 'in_review' && (
          <>
            <button
              type="button"
              className="primary"
              disabled={busy}
              onClick={() => send('decision', 'approved')}
            >
              Approve
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => send('decision', 'revision_requested')}
            >
              Ask for changes
            </button>
            <ConfirmButton
              question="Reject and close this strategy?"
              disabled={busy}
              onConfirm={() => send('decision', 'rejected')}
            >
              Reject
            </ConfirmButton>
          </>
        )}
        {status === 'revision_requested' && (
          <button type="button" disabled={busy} onClick={rewrite}>
            Let the AI write a new version
          </button>
        )}
        <button type="button" disabled={busy} onClick={onEdit}>
          Edit
        </button>
      </div>
    </section>
  )
}

function History({ reviews }) {
  if (reviews.length === 0) return null
  return (
    <section aria-label="History">
      <h2>History</h2>
      <ul className="list">
        {reviews.map((review) => (
          <li key={review.created_at}>
            <div className="text">
              <strong>{REVIEW_ACTIONS[review.action]}</strong>
              <small className="muted">
                {review.user_name}, {formatTime(review.created_at)}
              </small>
              {review.comment && <p>{review.comment}</p>}
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Strategy({ id }) {
  const navigate = useNavigate()
  const canEdit = canEditStrategies(useAccount().account)
  const { data, error, reload } = useLoad(`/strategies/${id}`)
  const [changed, setChanged] = useState(null) // newer than what was loaded
  const [editing, setEditing] = useState(false)
  const strategy = changed || data
  usePolling(isBusy(strategy), reload)

  function saved(next) {
    setEditing(false)
    if (next.id === strategy.id) setChanged(next)
    else navigate(`/strategies/${next.id}`) // a copy of the approved one
  }

  return (
    <Page title={strategy ? strategyName(strategy) : 'Strategy'}>
      <p>
        <Link to="/strategies">Back to all strategies</Link>
      </p>
      <ErrorMessage>{error}</ErrorMessage>
      {strategy && (
        <>
          <p role="status">
            <StrategyStatus status={strategy.status} />{' '}
            <span className="muted">
              {STRATEGY_LENGTHS[strategy.months]}, {strategy.requested_by},{' '}
              {formatTime(strategy.created_at)}
            </span>
          </p>
          {strategy.based_on_id && (
            <p>
              <Link to={`/strategies/${strategy.based_on_id}`}>
                Made from an earlier strategy
              </Link>
            </p>
          )}
          {strategy.error && <ErrorMessage>{strategy.error}</ErrorMessage>}
          {strategy.is_sample && (
            <p className="notice">
              <Badge kind="sample">Sample</Badge>
              This is not real advice. The AI did not use the evidence that is
              shown. It is only an example until the real AI is connected.
            </p>
          )}
          {strategy.gaps.length > 0 && (
            <p className="muted">
              Would make the results better:{' '}
              {strategy.gaps.map((name) => GAPS[name] || name).join(', ')}.
            </p>
          )}
          {editing ? (
            <>
              {EDIT_HINTS[strategy.status] && (
                <p className="notice">{EDIT_HINTS[strategy.status]}</p>
              )}
              <StrategyEditor
                strategy={strategy}
                onSaved={saved}
                onCancel={() => setEditing(false)}
              />
            </>
          ) : (
            <>
              {canEdit && EDITABLE.includes(strategy.status) && (
                <Actions
                  strategy={strategy}
                  onChanged={setChanged}
                  onEdit={() => setEditing(true)}
                />
              )}
              {strategy.summary && <StrategyText strategy={strategy} />}
            </>
          )}
          <History reviews={strategy.reviews} />
        </>
      )}
    </Page>
  )
}

export default function StrategyPage() {
  const { id } = useParams()
  return <Strategy key={id} id={id} />
}
