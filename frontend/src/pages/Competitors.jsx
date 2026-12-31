import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api } from '../api.js'
import {
  canRunResearch,
  isBusy,
  useAccount,
  useAction,
  useLoad,
  usePolling,
} from '../hooks.js'
import { FIELDS, RESEARCH_STATUS } from '../labels.js'
import { ProfileNeeded } from '../Research.jsx'
import {
  Badge,
  ConfirmButton,
  ErrorMessage,
  Field,
  Page,
  SaveForm,
} from '../ui.jsx'

const MAX = 10

function Inputs({ item }) {
  return (
    <>
      <Field
        label={FIELDS.name}
        name="name"
        maxLength={200}
        defaultValue={item?.name}
      />
      <Field
        label={FIELDS.website}
        name="website"
        required={false}
        maxLength={500}
        defaultValue={item?.website}
        hint="Up to 10 public pages are read when research starts"
      />
      <Field
        label={FIELDS.notes}
        name="notes"
        multiline
        required={false}
        maxLength={5000}
        defaultValue={item?.notes}
      />
    </>
  )
}

function About({ item }) {
  return (
    <div className="text">
      {item.is_confirmed ? (
        <Link to={`/competitors/${item.id}`}>
          <strong>{item.name}</strong>
        </Link>
      ) : (
        <strong>{item.name}</strong>
      )}{' '}
      {item.is_sample && <Badge kind="sample">Sample</Badge>}
      {item.website && <small className="muted">{item.website}</small>}
      {item.notes && <p>{item.notes}</p>}
    </div>
  )
}

export default function Competitors() {
  const canRun = canRunResearch(useAccount().account)
  const { data, error, reload } = useLoad('/competitors')
  const runs = useLoad('/research/suggestions?limit=1')
  const missing = useLoad('/profile/missing')
  const { busy, error: actionError, run: act } = useAction()
  const [open, setOpen] = useState(null) // the ID being edited, or 'new'

  const last = runs.data?.[0]
  usePolling(Boolean(runs.error) || isBusy(last), runs.reload)
  // The suggestions are in the list as soon as their research is finished.
  const finished = last?.finished_at
  useEffect(() => {
    if (finished) reload()
  }, [finished, reload])

  const update = (action) =>
    act(async () => {
      try {
        await action()
      } finally {
        reload()
      }
    })
  const remove = ({ id, version }) =>
    update(() => api.delete(`/competitors/${id}?version=${version}`))
  const confirm = ({ id, version }) =>
    update(() => api.post(`/competitors/${id}/confirm`, { version }))
  const suggest = () =>
    act(async () => {
      await api.post('/research/suggestions')
      runs.reload()
    })
  const save = (item) => async (values) => {
    if (item) {
      const change = { ...values, version: item.version }
      await api.put(`/competitors/${item.id}`, change)
    } else {
      await api.post('/competitors', values)
    }
    setOpen(null)
    reload()
  }

  const confirmed = data?.filter((item) => item.is_confirmed)
  const suggested = data?.filter((item) => !item.is_confirmed)
  const full = data?.length >= MAX
  const required = missing.data?.required

  return (
    <Page title="Competitors">
      <p className="muted">
        Companies that sell to the same customers as you. You can have up to {MAX},
        suggestions included.
      </p>
      <ErrorMessage>
        {actionError || error || runs.error || missing.error}
      </ErrorMessage>
      {data && (
        <section aria-label="Your competitors">
          <h2>Your competitors</h2>
          {confirmed.length === 0 && open !== 'new' && (
            <p className="muted">No competitors yet</p>
          )}
          <ul className="list">
            {confirmed.map((item) => (
              <li key={item.id}>
                {open === item.id ? (
                  <SaveForm onSave={save(item)} onCancel={() => setOpen(null)}>
                    <Inputs item={item} />
                  </SaveForm>
                ) : (
                  <>
                    <About item={item} />
                    {canRun && (
                      <span className="actions">
                        {!item.is_sample && (
                          <button
                            type="button"
                            disabled={busy || open !== null}
                            onClick={() => setOpen(item.id)}
                          >
                            Edit
                          </button>
                        )}
                        <ConfirmButton
                          question="Remove it and its research?"
                          disabled={busy}
                          onConfirm={() => remove(item)}
                        >
                          Remove
                        </ConfirmButton>
                      </span>
                    )}
                  </>
                )}
              </li>
            ))}
            {open === 'new' && (
              <li>
                <SaveForm onSave={save(null)} onCancel={() => setOpen(null)}>
                  <Inputs />
                </SaveForm>
              </li>
            )}
          </ul>
          {canRun && open === null && (
            <button type="button" disabled={full} onClick={() => setOpen('new')}>
              Add competitor
            </button>
          )}
        </section>
      )}
      {data && (canRun || suggested.length > 0) && (
        <section aria-label="Suggestions">
          <h2>Suggestions</h2>
          <p className="muted">
            The AI can suggest competitors. Nothing is used until someone confirms
            it.
          </p>
          <ul className="list">
            {suggested.map((item) => (
              <li key={item.id}>
                <About item={item} />
                {canRun && (
                  <span className="actions">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => confirm(item)}
                    >
                      Confirm
                    </button>
                    <button
                      type="button"
                      className="danger"
                      disabled={busy}
                      onClick={() => remove(item)}
                    >
                      Reject
                    </button>
                  </span>
                )}
              </li>
            ))}
          </ul>
          {isBusy(last) && (
            <p role="status">
              <Badge kind="busy">{RESEARCH_STATUS[last.status]}</Badge>
            </p>
          )}
          {last?.status === 'failed' && (
            <ErrorMessage>
              The last suggestions did not work. {last.error}
            </ErrorMessage>
          )}
          {canRun && (
            <>
              <ProfileNeeded required={required} />
              <button
                type="button"
                disabled={
                  busy ||
                  full ||
                  !runs.data ||
                  isBusy(last) ||
                  required?.length !== 0
                }
                onClick={suggest}
              >
                Suggest competitors
              </button>
            </>
          )}
        </section>
      )}
    </Page>
  )
}
