import { useId, useState } from 'react'
import { formatTime } from './labels.js'

export function Field({ label, hint, ...input }) {
  const id = useId()
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        required
        aria-describedby={hint && `${id}-hint`}
        {...input}
      />
      {hint && (
        <small id={`${id}-hint`} className="muted">
          {hint}
        </small>
      )}
    </div>
  )
}

export function NewPasswordField({ label = 'Password', ...input }) {
  return (
    <Field
      label={label}
      name="password"
      type="password"
      autoComplete="new-password"
      minLength={10}
      maxLength={128}
      hint="At least 10 characters"
      {...input}
    />
  )
}

export function RoleOptions({ roles }) {
  return Object.entries(roles).map(([value, label]) => (
    <option key={value} value={value}>
      {label}
    </option>
  ))
}

export function ErrorMessage({ children }) {
  return children ? (
    <p className="message error" role="alert">
      {children}
    </p>
  ) : null
}

export function SuccessMessage({ children }) {
  return children ? (
    <p className="message success" role="status">
      {children}
    </p>
  ) : null
}

// A small centred page for people who are not signed in.
export function Card({ title, children }) {
  return (
    <main className="card">
      <title>{`${title} · MarketMind`}</title>
      <p className="brand">MarketMind</p>
      <h1>{title}</h1>
      {children}
    </main>
  )
}

export function Page({ title, children }) {
  return (
    <>
      <title>{`${title} · MarketMind`}</title>
      <h1>{title}</h1>
      {children}
    </>
  )
}

// Asks once more before doing something important.
export function ConfirmButton({ children, question, onConfirm, disabled }) {
  const [asking, setAsking] = useState(false)
  if (!asking) {
    return (
      <button
        type="button"
        className="danger"
        disabled={disabled}
        onClick={() => setAsking(true)}
      >
        {children}
      </button>
    )
  }
  return (
    <span className="confirm">
      {question}
      <button
        type="button"
        className="danger"
        onClick={() => {
          setAsking(false)
          onConfirm()
        }}
      >
        Yes
      </button>
      <button type="button" autoFocus onClick={() => setAsking(false)}>
        No
      </button>
    </span>
  )
}

// A single-use link that the admin copies and sends to someone.
export function SecretLink({ title, link }) {
  const [copied, setCopied] = useState(false)
  const id = useId()

  async function copy() {
    try {
      await navigator.clipboard.writeText(link.url)
      setCopied(true)
    } catch {
      document.getElementById(id).select() // the user can press Ctrl+C
    }
  }

  return (
    <div className="message success" role="status">
      <label htmlFor={id}>{title}</label>
      <div className="row">
        <input id={id} readOnly value={link.url} onFocus={(e) => e.target.select()} />
        <button type="button" onClick={copy}>
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <small>
        Works once, until {formatTime(link.expires_at)}. Send it only to this
        person. It is not shown again.
      </small>
    </div>
  )
}
