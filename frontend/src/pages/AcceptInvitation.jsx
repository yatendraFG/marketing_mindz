import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { api } from '../api.js'
import { useAccount, useAction } from '../hooks.js'
import { ROLES } from '../labels.js'
import { Card, ErrorMessage, Field, NewPasswordField } from '../ui.jsx'

function JoinForm({ token, invitation }) {
  const { account, setAccount } = useAccount()
  const { busy, error, run } = useAction()
  const navigate = useNavigate()

  function submit(form) {
    run(async () => {
      const joined = await api.post('/auth/accept-invitation', {
        token,
        ...Object.fromEntries(form),
      })
      setAccount(joined)
      navigate('/', { replace: true })
    })
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        submit(new FormData(event.target))
      }}
    >
      <p>
        <strong>{invitation.company_name}</strong> invites{' '}
        <strong>{invitation.email}</strong> to join as{' '}
        <strong>{ROLES[invitation.role]}</strong>.
      </p>
      {account && (
        <p className="muted">
          You are signed in as {account.user.email}. Joining signs you out of
          that account in this browser.
        </p>
      )}
      {invitation.has_account ? (
        <Field
          label="Your existing password"
          name="password"
          type="password"
          autoComplete="current-password"
          minLength={10}
          maxLength={128}
        />
      ) : (
        <>
          <Field
            label="Your full name"
            name="full_name"
            maxLength={200}
            autoComplete="name"
          />
          <NewPasswordField label="Choose a password" />
        </>
      )}
      <ErrorMessage>{error}</ErrorMessage>
      <button className="primary" disabled={busy}>
        Join
      </button>
    </form>
  )
}

export default function AcceptInvitation() {
  const token = new URLSearchParams(useLocation().hash.slice(1)).get('token')
  const [state, setState] = useState({})

  useEffect(() => {
    let current = true
    api.post('/auth/invitation', { token: token || '' }).then(
      (invitation) => current && setState({ invitation }),
      (error) => current && setState({ error: error.message }),
    )
    return () => {
      current = false
    }
  }, [token])

  return (
    <Card title="Join your team">
      <ErrorMessage>{state.error}</ErrorMessage>
      {state.invitation && (
        <JoinForm key={token} token={token} invitation={state.invitation} />
      )}
    </Card>
  )
}
