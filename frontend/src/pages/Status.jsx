import { useEffect, useState } from 'react'
import { Card } from '../ui.jsx'

const CHECKING = { backend: 'checking', database: 'checking' }
const BACKEND_DOWN = { backend: 'down', database: 'unknown' }

const LABELS = {
  checking: 'Checking…',
  connected: 'connected',
  down: 'not connected',
  unknown: 'cannot be checked while the backend is off',
}

async function fetchStatus() {
  try {
    // The backend answers with 503 and a normal body when MySQL is off,
    // so the body is read whatever the status code is.
    const response = await fetch('/health', {
      signal: AbortSignal.timeout(10000),
    })
    const body = await response.json()
    if (body.backend !== 'connected') return BACKEND_DOWN
    return {
      backend: 'connected',
      database: body.database === 'connected' ? 'connected' : 'down',
    }
  } catch {
    return BACKEND_DOWN
  }
}

function StatusRow({ name, state }) {
  return (
    <li className={`status ${state}`}>
      <span className="dot" aria-hidden="true" />
      {name} {LABELS[state]}
    </li>
  )
}

export default function Status() {
  const [status, setStatus] = useState(CHECKING)

  useEffect(() => {
    fetchStatus().then(setStatus)
  }, [])

  return (
    <Card title="System status">
      <ul className="plain" aria-live="polite">
        <StatusRow name="Backend" state={status.backend} />
        <StatusRow name="MySQL" state={status.database} />
      </ul>
      <button
        type="button"
        disabled={status.backend === 'checking'}
        onClick={() => {
          setStatus(CHECKING)
          fetchStatus().then(setStatus)
        }}
      >
        Check again
      </button>
    </Card>
  )
}
