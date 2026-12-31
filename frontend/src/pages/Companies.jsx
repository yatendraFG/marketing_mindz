import { api } from '../api.js'
import { useAction, useLoad } from '../hooks.js'
import { formatTime } from '../labels.js'
import { Badge, ConfirmButton, ErrorMessage, Page } from '../ui.jsx'

export default function Companies() {
  const companies = useLoad('/companies')
  const { busy, error, run } = useAction()

  const setStatus = (company, status) =>
    run(async () => {
      await api.patch(`/companies/${company.id}`, { status })
      companies.reload()
    })

  return (
    <Page title="Companies">
      <p className="muted">
        Suspending a company locks out its whole team at once. Nothing is
        deleted.
      </p>
      <ErrorMessage>{error || companies.error}</ErrorMessage>
      {companies.data?.length === 0 && <p>No company has registered yet.</p>}
      {companies.data?.length > 0 && (
        <div className="table">
          <table>
            <thead>
              <tr>
                <th>Company</th>
                <th>Registered</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {companies.data.map((company) => (
                <tr key={company.id}>
                  <td>{company.name}</td>
                  <td>{formatTime(company.created_at)}</td>
                  <td>
                    {company.status === 'active' ? (
                      <Badge kind="good">Active</Badge>
                    ) : (
                      <Badge kind="bad">Suspended</Badge>
                    )}
                  </td>
                  <td className="actions">
                    {company.status === 'active' ? (
                      <ConfirmButton
                        question={`Suspend ${company.name}?`}
                        disabled={busy}
                        onConfirm={() => setStatus(company, 'suspended')}
                      >
                        Suspend
                      </ConfirmButton>
                    ) : (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => setStatus(company, 'active')}
                      >
                        Reopen
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Page>
  )
}
