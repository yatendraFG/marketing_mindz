import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { api } from '../api.js'
import { useAction, useLoad } from '../hooks.js'
import Research from '../Research.jsx'
import { Badge, ErrorMessage, Page, Source } from '../ui.jsx'

const PAGE_SIZE = 20

// Loaded only when somebody asks, because it can be long.
function WebsiteText({ id }) {
  const path = `/competitors/${id}/website?limit=${PAGE_SIZE}`
  const [sections, setSections] = useState(null)
  const [finished, setFinished] = useState(false)
  const { busy, error, run } = useAction()

  const load = (known) =>
    run(async () => {
      const page = await api.get(`${path}&after=${known.at(-1)?.position || 0}`)
      setSections([...known, ...page])
      setFinished(page.length < PAGE_SIZE)
    })

  return (
    <section aria-label="Text from their website">
      <h2>Text from their website</h2>
      <p className="muted">
        This is real text from their public pages, kept apart from your own
        documents. It is read again each time research starts.
      </p>
      <ErrorMessage>{error}</ErrorMessage>
      {sections?.length === 0 && <p>Nothing has been read yet.</p>}
      <ol className="list">
        {sections?.map((section) => (
          <li key={section.position}>
            <div className="text">
              <small className="muted">
                <Source location={section.location} />
              </small>
              <p>{section.text}</p>
            </div>
          </li>
        ))}
      </ol>
      <div className="row">
        {(!sections || !finished) && (
          <button
            type="button"
            disabled={busy}
            onClick={() => load(sections || [])}
          >
            {sections ? 'Show more' : 'Show text'}
          </button>
        )}
        {sections && (
          <button type="button" onClick={() => setSections(null)}>
            Hide text
          </button>
        )}
      </div>
    </section>
  )
}

export default function Competitor() {
  const { id } = useParams()
  const { data, error } = useLoad('/competitors')
  const competitor = data?.find((item) => String(item.id) === id)

  return (
    <Page title={competitor?.name || 'Competitor'}>
      <p>
        <Link to="/competitors">Back to all competitors</Link>
      </p>
      <ErrorMessage>
        {error || (data && !competitor && 'Competitor not found.')}
      </ErrorMessage>
      {competitor && (
        <>
          {competitor.is_sample && (
            <p className="notice">
              <Badge kind="sample">Sample</Badge>
              This company does not exist.
            </p>
          )}
          {competitor.website && (
            <p>
              <Source location={competitor.website} />
            </p>
          )}
          {competitor.notes && <p className="text">{competitor.notes}</p>}
          {!competitor.is_confirmed && (
            <p className="notice">
              This is only a suggestion. Confirm it in the list of competitors
              first.
            </p>
          )}
          <Research
            key={id}
            path={`/research/competitors/${id}`}
            blocked={!competitor.is_confirmed}
          />
          {competitor.website && <WebsiteText key={competitor.website} id={id} />}
        </>
      )}
    </Page>
  )
}
