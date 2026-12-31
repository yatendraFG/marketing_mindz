import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { api } from '../api.js'
import { canEditProfile, useAccount, useAction, useLoad } from '../hooks.js'
import { ErrorMessage, Page, Source } from '../ui.jsx'

const PAGE_SIZE = 50

function Sections({ path, canEdit }) {
  const first = useLoad(`${path}?limit=${PAGE_SIZE}`)
  const [more, setMore] = useState([])
  const [finished, setFinished] = useState(false)
  const [changed, setChanged] = useState({}) // by ID
  const { busy, error, run } = useAction()

  if (!first.data) return <ErrorMessage>{first.error}</ErrorMessage>
  const sections = [...first.data, ...more]
  const mayHaveMore = !finished && first.data.length === PAGE_SIZE

  const loadMore = () =>
    run(async () => {
      const after = sections.at(-1).position
      const page = await api.get(`${path}?limit=${PAGE_SIZE}&after=${after}`)
      setMore([...more, ...page])
      setFinished(page.length < PAGE_SIZE)
    })
  const change = ({ id, is_used }) =>
    run(async () => {
      const section = await api.patch(`${path}/${id}`, { is_used: !is_used })
      setChanged((others) => ({ ...others, [id]: section }))
    })

  return (
    <>
      <ErrorMessage>{error}</ErrorMessage>
      {sections.length === 0 && <p className="muted">There is no text yet.</p>}
      <ol className="list">
        {sections
          .map((section) => changed[section.id] || section)
          .map((section) => (
            <li key={section.id} className={section.is_used ? '' : 'off'}>
              <div className="text">
                <small className="muted">
                  Section {section.position}
                  {section.location && ', '}
                  <Source location={section.location} />
                  {!section.is_used && ' (not used)'}
                </small>
                <p>{section.text}</p>
              </div>
              {canEdit && (
                <span className="actions">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => change(section)}
                  >
                    {section.is_used ? 'Do not use' : 'Use again'}
                  </button>
                </span>
              )}
            </li>
          ))}
      </ol>
      {mayHaveMore && (
        <button type="button" disabled={busy} onClick={loadMore}>
          Show more
        </button>
      )}
    </>
  )
}

export default function DocumentText() {
  const { id } = useParams()
  const canEdit = canEditProfile(useAccount().account)
  const { data, error } = useLoad('/documents')
  const document = data?.find((item) => String(item.id) === id)

  return (
    <Page title={document?.name || 'Document'}>
      <p>
        <Link to="/documents">Back to all documents</Link>
      </p>
      <ErrorMessage>
        {error || (data && !document && 'Document not found.')}
      </ErrorMessage>
      {document && (
        <>
          <p className="muted">
            This is the text that was found.
            {canEdit &&
              ' Switch off a section that is wrong or out of date: the search and the AI will then ignore it.'}
          </p>
          <Sections
            key={id}
            path={`/documents/${id}/sections`}
            canEdit={canEdit}
          />
        </>
      )}
    </Page>
  )
}
