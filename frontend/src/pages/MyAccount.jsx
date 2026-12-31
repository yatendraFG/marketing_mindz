import { useState } from 'react'
import { api } from '../api.js'
import { useAccount, useAction } from '../hooks.js'
import { savedTheme, showTheme, THEMES } from '../theme.js'
import {
  ErrorMessage,
  Field,
  NewPasswordField,
  Options,
  Page,
  SaveForm,
  SuccessMessage,
} from '../ui.jsx'

export default function MyAccount() {
  const { account, setAccount } = useAccount()
  const { user } = account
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
      <SaveForm
        onSave={async (values) => setAccount(await api.put('/auth/me', values))}
      >
        <Field
          label="Your full name"
          name="full_name"
          autoComplete="name"
          maxLength={200}
          defaultValue={user.full_name}
        />
        <p className="muted">
          You sign in with {user.email}. This cannot be changed here.
        </p>
      </SaveForm>
      <h2>Preferences</h2>
      <div className="panel narrow">
        <Field
          label="Appearance"
          options
          defaultValue={savedTheme()}
          hint="Only for this browser"
          onChange={(event) => showTheme(event.target.value)}
        >
          <Options labels={THEMES} />
        </Field>
      </div>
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
