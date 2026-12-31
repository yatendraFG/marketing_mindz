import { useState } from 'react'
import { api } from '../api.js'
import { useAccount, useAction } from '../hooks.js'
import {
  ErrorMessage,
  Field,
  NewPasswordField,
  Page,
  SuccessMessage,
} from '../ui.jsx'

export default function MyAccount() {
  const { user } = useAccount().account
  const { busy, error, run } = useAction()
  const [saved, setSaved] = useState(false)

  function submit(element) {
    setSaved(false)
    run(async () => {
      const data = Object.fromEntries(new FormData(element))
      await api.post('/auth/change-password', data)
      element.reset()
      setSaved(true)
    })
  }

  return (
    <Page title="My account">
      <dl className="facts panel">
        <dt>Name</dt>
        <dd>{user.full_name}</dd>
        <dt>Email</dt>
        <dd>{user.email}</dd>
      </dl>
      <h2>Change password</h2>
      <form
        className="panel narrow"
        onSubmit={(event) => {
          event.preventDefault()
          submit(event.target)
        }}
      >
        <Field
          label="Current password"
          name="current_password"
          type="password"
          autoComplete="current-password"
          maxLength={128}
        />
        <NewPasswordField label="New password" name="new_password" />
        <ErrorMessage>{error}</ErrorMessage>
        <SuccessMessage>
          {saved && 'Password changed. Your other browsers are signed out.'}
        </SuccessMessage>
        <button className="primary" disabled={busy}>
          Change password
        </button>
      </form>
    </Page>
  )
}
