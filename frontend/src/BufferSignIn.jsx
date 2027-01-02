// The company's own sign-in at Buffer, above the list of accounts.
import { useSearchParams } from 'react-router'
import { api } from './api.js'
import { useAction } from './hooks.js'
import { formatTime } from './labels.js'
import { Badge, ConfirmButton, ErrorMessage, SuccessMessage } from './ui.jsx'

// How it went on Buffer's page. Buffer sends the browser back with this.
function Result() {
  const result = useSearchParams()[0].get('buffer')
  if (result === 'done') {
    return (
      <SuccessMessage>
        You are signed in to Buffer. Now connect Facebook or Instagram below.
      </SuccessMessage>
    )
  }
  if (result === 'refused') {
    return <ErrorMessage>You did not allow it on Buffer, so nothing changed.</ErrorMessage>
  }
  return result ? (
    <ErrorMessage>The sign-in did not work. Please try again.</ErrorMessage>
  ) : null
}

export default function BufferSignIn({ status, canEdit, onChanged }) {
  const { busy, error, run } = useAction()
  const signIn = () =>
    run(async () => {
      const { url } = await api.post('/accounts/buffer/sign-in')
      window.location.assign(url)
    })
  const signOut = () =>
    run(async () => {
      try {
        await api.post('/accounts/buffer/sign-out')
      } finally {
        onChanged()
      }
    })

  if (status.state === 'key') return null
  if (status.state === 'not_offered') {
    return (
      <p className="notice">
        Real accounts are not available for your company yet. The person who runs
        MarketMind has to set up the sign-in at Buffer first.
      </p>
    )
  }
  const isSignedIn = status.state === 'signed_in'
  return (
    <section className="panel" aria-label="Buffer">
      <div className="bar">
        <h2>Your Buffer account</h2>
        <Badge kind={isSignedIn ? 'good' : 'neutral'}>
          {isSignedIn ? 'Signed in' : 'Not signed in'}
        </Badge>
      </div>
      <Result />
      {status.state === 'ended' && (
        <p className="notice">
          The sign-in has ended, so planned posts on real accounts will fail. Please
          sign in again.
        </p>
      )}
      {isSignedIn ? (
        <p>
          <small className="muted">
            Signed in by {status.signed_in_by}, {formatTime(status.signed_in_at)}. Likes
            and views cannot be shown for accounts that are connected this way.
          </small>
        </p>
      ) : (
        <ol>
          <li>
            Make a free account on{' '}
            <a href="https://buffer.com" target="_blank" rel="noreferrer">
              buffer.com
            </a>{' '}
            and connect your Facebook Page or Instagram business account there.
          </li>
          <li>Press the button below, sign in at Buffer, and allow MarketMind.</li>
          <li>Back here, choose the account for each platform.</li>
        </ol>
      )}
      <ErrorMessage>{error}</ErrorMessage>
      {canEdit ? (
        <div className="row">
          {isSignedIn ? (
            <ConfirmButton
              question="Sign out? Facebook and Instagram are disconnected, and their planned posts will fail."
              disabled={busy}
              onConfirm={signOut}
            >
              Sign out of Buffer
            </ConfirmButton>
          ) : (
            <button type="button" className="primary" disabled={busy} onClick={signIn}>
              Sign in to Buffer
            </button>
          )}
        </div>
      ) : (
        !isSignedIn && <p>Ask your Company Admin or Social Media Manager to sign in.</p>
      )}
    </section>
  )
}
