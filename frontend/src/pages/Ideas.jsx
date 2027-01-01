import { useId, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api.js'
import { formatDate, isDay } from '../dates.js'
import { canEditTopics, useAccount, useAction, useLoad } from '../hooks.js'
import { TopicForm } from '../Topic.jsx'
import { ErrorMessage, Field, Page, Source, SuccessMessage } from '../ui.jsx'

// The form for a topic from one idea. Only the source is sent along: the text
// has to be written by the person.
function NewTopic({ idea, day, today, onCancel, onSaved }) {
  return (
    <div className="idea-form">
      {idea.source.competitor_url && (
        <p className="muted">
          Use only the idea. Write the title and the text in your own words.
        </p>
      )}
      <TopicForm
        topic={{
          planned_on: day >= today ? day : today,
          title: idea.title,
          reasoning: idea.reasoning,
        }}
        today={today}
        onCancel={onCancel}
        onSave={async (values) =>
          onSaved(await api.post('/topics', { ...values, ...idea.source }))
        }
      />
    </div>
  )
}

// One idea in a list, with a button that opens the form below it.
function Idea({ children, name, idea, planner }) {
  const { open, setOpen, canAdd, day, today, onSaved } = planner
  const key = useId() // the same page can be in two lists
  return (
    <li>
      <div className="text">{children}</div>
      {canAdd && open !== key && (
        <span className="actions">
          <button
            type="button"
            aria-label={`Use “${name}” for a topic`}
            disabled={open !== null}
            onClick={() => setOpen(key)}
          >
            Use for a topic
          </button>
        </span>
      )}
      {open === key && (
        <NewTopic
          idea={idea}
          day={day}
          today={today}
          onCancel={() => setOpen(null)}
          onSaved={onSaved}
        />
      )}
    </li>
  )
}

function SubjectSearch({ planner }) {
  const [found, setFound] = useState(null) // { question, own, competitors }
  const { busy, error, run } = useAction()
  const { open, setOpen, canAdd, day, today, onSaved } = planner

  function search(event) {
    event.preventDefault()
    const question = new FormData(event.target).get('question').trim()
    setFound(null)
    setOpen(null)
    run(async () =>
      setFound({
        question,
        ...(await api.post('/ideas/search', { question, limit: 5 })),
      }),
    )
  }

  const title = found?.question.slice(0, 200)
  return (
    <section aria-label="Research a subject">
      <h2>Research a subject</h2>
      <p className="muted">
        Shows what your own documents and your competitors’ websites say about it.
        The internet is not searched yet: that needs the real AI.
      </p>
      <form className="panel inline" onSubmit={search}>
        <Field
          label="Subject"
          name="question"
          type="search"
          maxLength={500}
          autoComplete="off"
          placeholder="Such as: Diwali gift packs"
        />
        <button className="primary" disabled={busy}>
          Research
        </button>
      </form>
      <ErrorMessage>{error}</ErrorMessage>
      {busy && <p role="status">Searching…</p>}
      {found && (
        <>
          <h3>In your documents</h3>
          {found.own.length === 0 && (
            <p className="muted">
              Nothing fits. You can add a <Link to="/documents">document</Link>{' '}
              about it.
            </p>
          )}
          <ul className="list" aria-label="In your documents">
            {found.own.map((section) => (
              <Idea
                key={section.id}
                name={section.document_name}
                planner={planner}
                idea={{
                  title,
                  reasoning: `Our document “${section.document_name}” says something about it.`,
                  source: { document_section_id: section.id },
                }}
              >
                <Link to={`/documents/${section.document_id}`}>
                  {section.document_name}
                </Link>
                {section.location && ', '}
                <Source location={section.location} />
                <p>{section.text}</p>
              </Idea>
            ))}
          </ul>
          <h3>On competitors’ websites</h3>
          {found.competitors.length === 0 && (
            <p className="muted">Nothing fits.</p>
          )}
          <ul className="list" aria-label="On competitors’ websites">
            {found.competitors.map((page) => (
              <Idea
                key={page.text}
                name={page.competitor}
                planner={planner}
                idea={{
                  title,
                  reasoning: `${page.competitor} writes about it.`,
                  source: { competitor_url: page.url },
                }}
              >
                <strong>{page.competitor}</strong>, <Source location={page.url} />
                <p>{page.text}</p>
              </Idea>
            ))}
          </ul>
          {canAdd && open === null && (
            <button type="button" onClick={() => setOpen('subject')}>
              Add “{title}” as a topic
            </button>
          )}
          {open === 'subject' && (
            <NewTopic
              idea={{ title, source: {} }}
              day={day}
              today={today}
              onCancel={() => setOpen(null)}
              onSaved={onSaved}
            />
          )}
        </>
      )}
    </section>
  )
}

function CompetitorIdeas({ pages, planner }) {
  const [chosen, setChosen] = useState('')
  const names = new Map(pages.map((page) => [page.competitor_id, page.competitor]))
  const shown = pages.filter(
    ({ competitor_id }) => !chosen || String(competitor_id) === chosen,
  )
  return (
    <section aria-label="From your competitors">
      <h2>From your competitors</h2>
      <p className="muted">
        Real pages from their websites, articles first. Each time you start{' '}
        <Link to="/competitors">research about a competitor</Link>, up to 10 of
        their pages are read again. Their social media posts are not read.
      </p>
      {pages.length === 0 && (
        <p>
          No pages yet. Add a competitor with a website, and start the research
          about it.
        </p>
      )}
      {names.size > 1 && (
        <Field
          label="Competitor"
          options
          value={chosen}
          onChange={(event) => setChosen(event.target.value)}
        >
          <option value="">All</option>
          {[...names].map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </Field>
      )}
      <ul className="list" aria-label="Pages of competitors">
        {shown.map((page) => (
          <Idea
            key={`${page.competitor_id} ${page.url}`}
            name={page.title}
            planner={planner}
            idea={{
              title: page.title,
              reasoning: `${page.competitor} writes about it.`,
              source: { competitor_url: page.url },
            }}
          >
            <strong>{page.title}</strong>
            <small className="muted">
              {page.competitor}, <Source location={page.url} />
            </small>
            {page.text && <p>{page.text}</p>}
            {page.topic_id && (
              <Link to={`/topics/${page.topic_id}`}>Already used for a topic</Link>
            )}
          </Idea>
        ))}
      </ul>
    </section>
  )
}

export default function Ideas() {
  const canEdit = canEditTopics(useAccount().account)
  const planning = useLoad('/topics/planning')
  const pages = useLoad('/ideas/competitors')
  const [parameters] = useSearchParams()
  const [open, setOpen] = useState(null) // which idea has its form open
  const [saved, setSaved] = useState(null)
  const today = planning.data?.today
  const wanted = parameters.get('day')
  const day = wanted && isDay(wanted) ? wanted : today
  const planner = {
    open,
    setOpen: (key) => {
      setSaved(null)
      setOpen(key)
    },
    canAdd: canEdit && Boolean(planning.data?.strategy_id),
    day,
    today,
    onSaved: (topic) => {
      setOpen(null)
      setSaved(topic)
      pages.reload()
      window.scrollTo(0, 0) // where the message is
    },
  }

  return (
    <Page title="Topic ideas">
      <p className="muted">
        Find something to post about, and choose a day for it. It then waits for
        approval in your <Link to="/topics">topics</Link>.
      </p>
      <ErrorMessage>{planning.error || pages.error}</ErrorMessage>
      {canEdit && wanted && today && day >= today && (
        <p className="notice">Ideas for {formatDate(day)}</p>
      )}
      {canEdit && planning.data && !planning.data.strategy_id && (
        <p className="notice">
          To add topics, you need an approved <Link to="/strategies">strategy</Link>
          .
        </p>
      )}
      {saved && (
        <SuccessMessage>
          Added to {formatDate(saved.planned_on)}.{' '}
          <Link to={`/topics?view=month&day=${saved.planned_on}`}>
            Open the calendar
          </Link>
        </SuccessMessage>
      )}
      <SubjectSearch planner={planner} />
      {pages.data && <CompetitorIdeas pages={pages.data} planner={planner} />}
    </Page>
  )
}
