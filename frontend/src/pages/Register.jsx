import { Link } from 'react-router'
import { api } from '../api.js'
import { useAccount, useAction } from '../hooks.js'
import { Card, ErrorMessage, Field, NewPasswordField } from '../ui.jsx'

export default function Register() {
  const { setAccount } = useAccount()
  const { busy, error, run } = useAction()

  function submit(form) {
    run(async () => {
      const data = Object.fromEntries(form)
      setAccount(await api.post('/auth/register', data))
    })
  }

  return (
    <Card title="Register your company">
      <p className="muted">
        You become the Company Admin. To join an existing company, ask its admin
        for an invitation link.
      </p>
      <form
        onSubmit={(event) => {
          event.preventDefault()
          submit(new FormData(event.target))
        }}
      >
        <Field
          label="Company name"
          name="company_name"
          maxLength={200}
          autoComplete="organization"
        />
        <Field
          label="Your full name"
          name="full_name"
          maxLength={200}
          autoComplete="name"
        />
        <Field label="Email" name="email" type="email" autoComplete="username" />
        <NewPasswordField />
        <ErrorMessage>{error}</ErrorMessage>
        <button className="primary" disabled={busy}>
          Register
        </button>
      </form>
      <p>
        Already registered? <Link to="/login">Sign in</Link>
      </p>
    </Card>
  )
}
