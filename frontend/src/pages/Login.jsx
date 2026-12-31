import { Link } from 'react-router'
import { api } from '../api.js'
import { useAccount, useAction } from '../hooks.js'
import { Card, ErrorMessage, Field } from '../ui.jsx'

export default function Login() {
  const { setAccount } = useAccount()
  const { busy, error, run } = useAction()

  function submit(form) {
    run(async () => {
      const data = Object.fromEntries(form)
      setAccount(await api.post('/auth/login', data))
    })
  }

  return (
    <Card title="Sign in">
      <form
        onSubmit={(event) => {
          event.preventDefault()
          submit(new FormData(event.target))
        }}
      >
        <Field label="Email" name="email" type="email" autoComplete="username" />
        <Field
          label="Password"
          name="password"
          type="password"
          autoComplete="current-password"
          maxLength={128}
        />
        <ErrorMessage>{error}</ErrorMessage>
        <button className="primary" disabled={busy}>
          Sign in
        </button>
      </form>
      <p>
        <Link to="/forgot-password">Forgot password?</Link>
      </p>
      <p>
        New here? <Link to="/register">Register your company</Link>
      </p>
    </Card>
  )
}
