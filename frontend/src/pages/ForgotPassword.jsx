import { useState } from 'react'
import { Link } from 'react-router'
import { api } from '../api.js'
import { useAction, useLoad } from '../hooks.js'
import { Card, ErrorMessage, Field, SuccessMessage } from '../ui.jsx'

export default function ForgotPassword() {
  const { data, error } = useLoad('/auth/forgot-password')

  return (
    <Card title="Forgot password?">
      {data?.by_email && <ByEmail />}
      {data && !data.by_email && <ByPerson />}
      <ErrorMessage>{error}</ErrorMessage>
      <p>
        <Link to="/login">Back to sign in</Link>
      </p>
    </Card>
  )
}

function ByEmail() {
  const { busy, error, run } = useAction()
  const [sentTo, setSentTo] = useState(null)

  function submit(form) {
    const email = form.get('email').trim()
    run(async () => {
      await api.post('/auth/forgot-password', { email })
      setSentTo(email)
    })
  }

  // The page cannot say whether the account exists: anyone can type any email.
  if (sentTo) {
    return (
      <>
        <SuccessMessage>
          If {sentTo} has an account, a link is on its way. It works once, for one
          hour.
        </SuccessMessage>
        <p>
          No email after a few minutes? Look in the spam folder, and check the
          address. You can ask for a new link after five minutes.
        </p>
      </>
    )
  }
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        submit(new FormData(event.target))
      }}
    >
      <p>Type the email of your account. We send you a link for a new password.</p>
      <Field label="Email" name="email" type="email" autoComplete="username" />
      <ErrorMessage>{error}</ErrorMessage>
      <button className="primary" disabled={busy}>
        Send the link
      </button>
    </form>
  )
}

// As long as MarketMind cannot send emails.
function ByPerson() {
  return (
    <>
      <p>
        Ask your Company Admin for a <strong>password reset link</strong>. They
        can create one on the Team page. The link works once, for 24 hours.
      </p>
      <p>
        If you are the Company Admin, ask the person who runs MarketMind to
        create the link for you.
      </p>
    </>
  )
}
