// Parts that strategies and topics share, because people review both.
import { formatTime, REVIEW_ACTIONS } from './labels.js'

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
