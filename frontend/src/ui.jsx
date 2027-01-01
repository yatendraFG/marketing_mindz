import { Fragment, useId, useState } from 'react'
import { Check, FlaskConical, LoaderCircle, X } from 'lucide-react'
import { useAction, useUnsaved } from './hooks.js'
import { FIELDS, formatTime } from './labels.js'

// A label with an input. Use multiline for long text, and options for a
// list to choose from, with the <option>s as children.
export function Field({ label, hint, multiline, options, ...input }) {
  const id = useId()
  const Input = multiline ? 'textarea' : options ? 'select' : 'input'
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <Input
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

export function Options({ labels }) {
  return Object.entries(labels).map(([value, label]) => (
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

// A form that shows whether saving worked. onSave gets the typed values.
export function SaveForm({ children, onSave, onCancel }) {
  const { busy, error, run } = useAction()
  const [saves, setSaves] = useState(0)
  const [justSaved, setJustSaved] = useState(false)
  const markUnsaved = useUnsaved()

  function submit(event) {
    event.preventDefault()
    const values = Object.fromEntries(new FormData(event.target))
    setJustSaved(false)
    run(async () => {
      await onSave(values)
      markUnsaved(false)
      setSaves((number) => number + 1)
      setJustSaved(true)
    })
  }

  return (
    <form
      className="panel save"
      onSubmit={submit}
      onChange={() => {
        setJustSaved(false)
        markUnsaved(true)
      }}
    >
      {/* The new key shows the values as they were saved. Other forms on the
          page keep what was typed there. */}
      <fieldset key={saves} disabled={busy}>
        {children}
      </fieldset>
      <ErrorMessage>{error}</ErrorMessage>
      <div className="row">
        <button className="primary" disabled={busy}>
          Save
        </button>
        {onCancel && (
          <button type="button" disabled={busy} onClick={onCancel}>
            Cancel
          </button>
        )}
        {justSaved && (
          <span className="saved" role="status">
            Saved
          </span>
        )}
      </div>
    </form>
  )
}

// Saved values, for people who may only read them.
export function Facts({ values, fields }) {
  return (
    <dl className="facts panel">
      {fields.map((field) => (
        <Fragment key={field}>
          <dt>{FIELDS[field]}</dt>
          <dd>
            {values[field] || <span className="muted">Not filled in yet</span>}
          </dd>
        </Fragment>
      ))}
    </dl>
  )
}

// A small centred page for people who are not signed in.
export function Card({ title, children }) {
  return (
    <main className="welcome">
      <title>{`${title} · MarketMind`}</title>
      <Brand />
      <DemoNotice />
      <div className="card">
        <h1>{title}</h1>
        {children}
      </div>
    </main>
  )
}

// Only on the public demo. The value is fixed when the pages are built.
export function DemoNotice() {
  return import.meta.env.VITE_DEMO === 'true' ? (
    <p className="message demo" role="note">
      <strong>This is a demo.</strong> The AI gives samples, and nothing is posted
      on social media. Please do not enter real or private information. The demo
      sleeps when nobody uses it: then uploaded files are lost, and planned posts
      can miss their time.
    </p>
  ) : null
}

export function Brand() {
  return (
    <p className="brand">
      <span className="mark" aria-hidden="true">
        M
      </span>
      MarketMind
    </p>
  )
}

// A short state such as "Ready". Kinds: good, bad, busy, neutral, and sample
// for everything that is not real.
export function Badge({ kind, children }) {
  const Icon = {
    good: Check,
    bad: X,
    busy: LoaderCircle,
    sample: FlaskConical,
  }[kind]
  return (
    <span className={`badge ${kind}`}>
      {Icon && <Icon />}
      {children}
    </span>
  )
}

// With ownHeading, the page shows its title by itself.
export function Page({ title, ownHeading, children }) {
  return (
    <>
      <title>{`${title} · MarketMind`}</title>
      {!ownHeading && <h1>{title}</h1>}
      {children}
    </>
  )
}

// Where a text comes from: a page of a website, or a place in a file.
export function Source({ location }) {
  return /^https?:/.test(location) ? (
    <a href={location} target="_blank" rel="noreferrer">
      {location}
    </a>
  ) : (
    location
  )
}

// Asks once more before doing something important.
// With an icon, the text of the button is only read aloud and shown as a hint.
export function ConfirmButton({
  children,
  question,
  onConfirm,
  disabled,
  icon: Icon,
}) {
  const [asking, setAsking] = useState(false)
  if (!asking) {
    return (
      <button
        type="button"
        className={Icon ? 'icon' : 'danger'}
        aria-label={Icon && children}
        title={Icon && children}
        disabled={disabled}
        onClick={() => setAsking(true)}
      >
        {Icon ? <Icon /> : children}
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
