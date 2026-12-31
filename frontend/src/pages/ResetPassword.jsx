import { useState } from 'react'
import { Link, useLocation } from 'react-router'
import { api } from '../api.js'
import { useAccount, useAction } from '../hooks.js'
import { Card, ErrorMessage, NewPasswordField, SuccessMessage } from '../ui.jsx'

export default function ResetPassword() {
  const token = new URLSearchParams(useLocation().hash.slice(1)).get('token')
  const { setAccount } = useAccount()
  const { busy, error, run } = useAction()
  const [done, setDone] = useState(false)

  function submit(form) {
    run(async () => {
      await api.post('/auth/reset-password', {
        token,
        password: form.get('password'),
      })
      setAccount(null) // the user was signed out everywhere
      setDone(true)
    })
  }

  if (done) {
    return (
      <Card title="Set a new password">
        <SuccessMessage>Your new password is saved.</SuccessMessage>
        <Link to="/login">Sign in</Link>
      </Card>
    )
  }
  if (!token) {
    return (
      <Card title="Set a new password">
        <ErrorMessage>This link is not complete. Please copy all of it.</ErrorMessage>
      </Card>
    )
  }
  return (
    <Card title="Set a new password">
      <form
        onSubmit={(event) => {
          event.preventDefault()
          submit(new FormData(event.target))
        }}
      >
        <NewPasswordField label="New password" />
        <ErrorMessage>{error}</ErrorMessage>
        <button className="primary" disabled={busy}>
          Save new password
        </button>
      </form>
    </Card>
  )
}
