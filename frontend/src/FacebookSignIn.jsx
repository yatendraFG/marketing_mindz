// Connecting Facebook without Buffer, above the list of accounts.
import { api } from './api.js'
import { useAction } from './hooks.js'
import { formatTime } from './labels.js'
import PlatformMark from './PlatformMark.jsx'
import { Badge, ConfirmButton, ErrorMessage, SuccessMessage } from './ui.jsx'

// How it went on Facebook's page. Facebook sends the browser back with this.
const PROBLEMS = {
  refused: 'You did not allow it on Facebook, so nothing changed.',
  incomplete:
    'Facebook did not give all permissions, so nothing changed. Connect again, and leave everything switched on.',
  failed: 'Connecting Facebook did not work. Please try again.',
}

const STEPS = ['Sign in on Facebook', 'Choose your Page', 'Plan your posts here']

function Box({ badge, children }) {
  return (
    <section className="panel connect" aria-label="Your Facebook">
      <PlatformMark platform="facebook" />
      <div className="grow">
        <div className="bar">
          <h2>Your Facebook</h2>
          {badge}
        </div>
        {children}
      </div>
    </section>
  )
}

function Steps() {
  return (
    <ol className="steps">
      {STEPS.map((step, index) => (
        <li key={step}>
          <span className="number" aria-hidden="true">
            {index + 1}
          </span>
          {step}
        </li>
      ))}
    </ol>
  )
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
      <Box badge={<Badge kind="neutral">Not available yet</Badge>}>
        <Steps />
        <p className="muted">
          This is not switched on yet: our app at Meta is still being set up.
        </p>
        {canEdit && (
          <div className="row">
            <button type="button" disabled>
              Connect Facebook
            </button>
          </div>
        )}
      </Box>
    )
  }
  const isSignedIn = status.state === 'signed_in'
  const isNew = status.state === 'signed_out'
  return (
    <Box
      badge={
        <Badge kind={isSignedIn ? 'good' : 'neutral'}>
          {isSignedIn ? 'Signed in' : 'Not signed in'}
        </Badge>
      }
    >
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
        <>
          <Steps />
          <p className="muted">
            You need a Facebook Page. A personal profile or a group cannot be used.
          </p>
        </>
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
    </Box>
  )
}
