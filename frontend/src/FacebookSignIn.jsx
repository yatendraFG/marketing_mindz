// Connecting Facebook without Buffer, above the list of accounts.
import { api } from './api.js'
import { useAction } from './hooks.js'
import { formatTime } from './labels.js'
import { Badge, ConfirmButton, ErrorMessage, SuccessMessage } from './ui.jsx'

// How it went on Facebook's page. Facebook sends the browser back with this.
const PROBLEMS = {
  refused: 'You did not allow it on Facebook, so nothing changed.',
  incomplete:
    'Facebook did not give all permissions, so nothing changed. Connect again, and leave everything switched on.',
  failed: 'Connecting Facebook did not work. Please try again.',
}

export default function FacebookSignIn({ status, result, canEdit, onChanged }) {
  const { busy, error, run } = useAction()
  const signIn = () =>
    run(async () => {
      const { url } = await api.post('/accounts/meta/sign-in')
      window.location.assign(url)
    })
  const signOut = () =>
    run(async () => {
      try {
        await api.post('/accounts/meta/sign-out')
      } finally {
        onChanged()
      }
    })
  if (status.state === 'not_offered') {
    return (
      <section className="card" aria-label="Your Facebook">
        <div className="bar">
          <h2>Your Facebook</h2>
          <Badge kind="neutral">Not available yet</Badge>
        </div>
        <p>
          Soon you can sign in on Facebook here, and choose the Page that MarketMind may
          post on. It is not switched on yet, because our app at Meta is still being set
          up.
        </p>
        {canEdit && (
          <div className="row">
            <button type="button" disabled>
              Connect Facebook
            </button>
          </div>
        )}
      </section>
    )
  }
  const isSignedIn = status.state === 'signed_in'
  const isNew = status.state === 'signed_out'
  return (
    <section className="card" aria-label="Your Facebook">
      <div className="bar">
        <h2>Your Facebook</h2>
        <Badge kind={isSignedIn ? 'good' : 'neutral'}>
          {isSignedIn ? 'Signed in' : 'Not signed in'}
        </Badge>
      </div>
      {result === 'done' && isSignedIn && (
        <SuccessMessage>You are signed in. Now choose your Page below.</SuccessMessage>
      )}
      <ErrorMessage>{PROBLEMS[result]}</ErrorMessage>
      {status.state === 'ended' && (
        <p className="notice">
          Facebook ended the sign-in, so planned posts will fail. Please connect it
          again.
        </p>
      )}
      {isNew ? (
        <p>
          Press the button, sign in on Facebook, and choose the Page that MarketMind may
          post on. You need a Facebook Page; a personal profile or a group cannot be
          used.
        </p>
      ) : (
        <p>
          <small className="muted">
            Signed in by {status.signed_in_by}, {formatTime(status.signed_in_at)}
          </small>
        </p>
      )}
      {!status.is_live && (
        <p className="notice">
          Test phase: Meta has not reviewed this app yet. Only people who were added to
          it as testers can connect, and only they can see the posts on Facebook.
        </p>
      )}
      <ErrorMessage>{error}</ErrorMessage>
      {canEdit ? (
        <div className="row">
          <button
            type="button"
            className={isSignedIn ? undefined : 'primary'}
            disabled={busy}
            onClick={signIn}
          >
            {isNew ? 'Connect Facebook' : 'Sign in to Facebook again'}
          </button>
          {!isNew && (
            <ConfirmButton
              question="Sign out? The Page is disconnected, and its planned posts will fail."
              disabled={busy}
              onConfirm={signOut}
            >
              Sign out of Facebook
            </ConfirmButton>
          )}
        </div>
      ) : (
        !isSignedIn && (
          <p>Ask your Company Admin or Social Media Manager to connect it.</p>
        )
      )}
    </section>
  )
}
