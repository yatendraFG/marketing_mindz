// Parts that strategies, topics and content share, because people review them.
import { useState } from 'react'
import { Link } from 'react-router'
import { useAction } from './hooks.js'
import { formatTime, REVIEW_ACTIONS } from './labels.js'
import { ErrorMessage } from './ui.jsx'

// Approves several at once. rows: { id, name, link, note, text }, where note
// is shown below the name. onApprove gets the chosen IDs.
export function ToReview({ rows, onApprove, onChanged }) {
  const [chosen, setChosen] = useState([]) // IDs
  const { busy, error, run } = useAction()
  const selected = rows.map(({ id }) => id).filter((id) => chosen.includes(id))
  const all = selected.length === rows.length

  const approve = () =>
    run(async () => {
      try {
        await onApprove(selected)
        setChosen([])
      } finally {
        onChanged() // also shows what somebody else has changed
      }
    })

  if (rows.length === 0) return null
  return (
    <section aria-label="To review">
      <h2>To review</h2>
      <ErrorMessage>{error}</ErrorMessage>
      <div className="row">
        <button
          type="button"
          disabled={busy}
          onClick={() => setChosen(all ? [] : rows.map(({ id }) => id))}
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
        {rows.map(({ id, name, link, note, text }) => (
          <li key={id}>
            <input
              type="checkbox"
              aria-label={`Choose ${name}`}
              checked={chosen.includes(id)}
              disabled={busy}
              onChange={(event) =>
                setChosen(
                  event.target.checked
                    ? [...chosen, id]
                    : chosen.filter((other) => other !== id),
                )
              }
            />
            <div className="text">
              <Link to={link}>{name}</Link>
              <small className="muted">{note}</small>
              <p>{text}</p>
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

export function ReviewHistory({ reviews }) {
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
