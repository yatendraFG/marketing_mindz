import { useState } from 'react'
import { Link } from 'react-router'
import { api } from '../api.js'
import { useAction } from '../hooks.js'
import { ErrorMessage, Field, Page, Source } from '../ui.jsx'

export default function Search() {
  const [found, setFound] = useState(null)
  const { busy, error, run } = useAction()

  function search(event) {
    event.preventDefault()
    const question = new FormData(event.target).get('question')
    setFound(null)
    run(async () =>
      setFound(await api.post('/knowledge/search', { question, limit: 10 })),
    )
  }

  return (
    <Page title="Search">
      <p className="muted">
        Finds the parts of your documents and website that fit your question,
        even if they use other words. It does not write an answer.
      </p>
      <form className="panel inline" onSubmit={search}>
        <Field
          label="Question"
          name="question"
          type="search"
          maxLength={500}
          autoComplete="off"
        />
        <button className="primary" disabled={busy}>
          Search
        </button>
      </form>
      <ErrorMessage>{error}</ErrorMessage>
      {busy && <p role="status">Searching…</p>}
      {found?.length === 0 && (
        <p role="status">
          Nothing fits this question. Try other words, or add a{' '}
          <Link to="/documents">document</Link> about it.
        </p>
      )}
      <ol className="list" aria-label="Results">
        {found?.map((section) => (
          <li key={section.id}>
            <div className="text">
              <Link to={`/documents/${section.document_id}`}>
                {section.document_name}
              </Link>
              {section.location && ', '}
              <Source location={section.location} />
              <p>{section.text}</p>
            </div>
          </li>
        ))}
      </ol>
    </Page>
  )
}
