import { useState } from 'react'
import { api } from '../api.js'
import { useAction, useLoad } from '../hooks.js'
import { actionLabel, detailsText, formatTime } from '../labels.js'
import { ErrorMessage, Page } from '../ui.jsx'

const PAGE_SIZE = 50

export default function AuditLog() {
  const latest = useLoad(`/audit-log?limit=${PAGE_SIZE}`)
  const [older, setOlder] = useState([])
  const [finished, setFinished] = useState(false)
  const { busy, error, run } = useAction()

  const entries = [...(latest.data || []), ...older]
  const mayHaveMore = !finished && latest.data?.length === PAGE_SIZE

  const loadOlder = () =>
    run(async () => {
      const page = await api.get(
        `/audit-log?limit=${PAGE_SIZE}&before_id=${entries.at(-1).id}`,
      )
      setOlder([...older, ...page])
      setFinished(page.length < PAGE_SIZE)
    })

  return (
    <Page title="Audit log">
      <p className="muted">Important actions in your company, newest first.</p>
      <ErrorMessage>{error || latest.error}</ErrorMessage>
      {latest.data && (
        <div className="table">
          <table>
            <thead>
              <tr>
                <th>Time</th>
                <th>Person</th>
                <th>Action</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((entry) => (
                <tr key={entry.id}>
                  <td>{formatTime(entry.created_at)}</td>
                  <td>{entry.user_name || 'Not signed in'}</td>
                  <td>{actionLabel(entry.action)}</td>
                  <td>{detailsText(entry.details)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {mayHaveMore && (
        <button type="button" disabled={busy} onClick={loadOlder}>
          Show older entries
        </button>
      )}
    </Page>
  )
}
