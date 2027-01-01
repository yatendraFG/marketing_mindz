import { useId, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { api } from '../api.js'
import { formatDate, isDay } from '../dates.js'
import {
  canEditProfile,
  canEditTopics,
  useAccount,
  useAction,
  useLoad,
  usePolling,
} from '../hooks.js'
import { evidenceText } from '../labels.js'
import { TopicForm } from '../Topic.jsx'
import {
  Badge,
  ConfirmButton,
  ErrorMessage,
  Field,
  Page,
  Source,
  SuccessMessage,
} from '../ui.jsx'

// Says whether a topic was saved already: the same title from the same source.
const keyOf = (sourceKey, title) => `${sourceKey ?? ''} ${title.trim().toLowerCase()}`
const keyOfIdea = ({ source, title }) => keyOf(Object.entries(source)[0]?.join(':'), title)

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

// Opens a ready post about an idea, or keeps the idea in "My topics" for later.
function Select({ name, idea, planner }) {
  const { busy, error, run } = useAction()
  const navigate = useNavigate()
  const { selected, onSelected } = planner
  const { title, text, source } = idea
  const save = () => api.post('/ideas/saved', { title, text, ...source })
  const open = (page) => () =>
    run(async () => {
      const { id } = await save() // the same one again, when it was saved
      navigate(`${page}?idea=${id}`)
    })
  return (
    <span className="actions">
      <button
        type="button"
        className="primary"
        aria-label={`Create post about “${name}”`}
        disabled={busy}
        onClick={open('/create')}
      >
        Create post
      </button>
      <button
        type="button"
        aria-label={`Several posts about “${name}”`}
        disabled={busy}
        onClick={open('/week')}
      >
        Several posts
      </button>
      {selected.has(keyOfIdea(idea)) ? (
        <Badge kind="good">Saved</Badge>
      ) : (
        <button
          type="button"
          aria-label={`Save “${name}” for later`}
          disabled={busy}
          onClick={() =>
            run(async () => {
              await save()
              onSelected()
            })
          }
        >
          Save for later
        </button>
      )}
      <ErrorMessage>{error}</ErrorMessage>
    </span>
  )
}

// One idea in a list. Either it goes to "My topics", or, when somebody came here
// from a day of the monthly plan, a button opens the form below it.
function Idea({ children, name, idea, planner }) {
  const { open, setOpen, canSelect, canAdd, day, today, onSaved } = planner
  const key = useId() // the same page can be in two lists
  return (
    <li>
      <div className="text">{children}</div>
      {canSelect && <Select name={name} idea={idea} planner={planner} />}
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
  const { open, setOpen, canSelect, canAdd, day, today, onSaved } = planner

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
        The internet is searched by <Link to="/market">Market research</Link>, when the
        real AI is connected.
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
                  text: section.text,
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
                  text: '', // only the idea, never their words
                  reasoning: `${page.competitor} writes about it.`,
                  source: { competitor_url: page.url },
                }}
              >
                <strong>{page.competitor}</strong>, <Source location={page.url} />
                <p>{page.text}</p>
              </Idea>
            ))}
          </ul>
          {canSelect && (
            <p>
              Your own topic “{title}”:{' '}
              <Select
                key={title}
                name={title}
                idea={{ title, text: '', source: {} }}
                planner={planner}
              />
            </p>
          )}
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
              text: '',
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

// What the person has selected and not used yet, in one place.
function MyTopics({ ideas, canEdit, onChanged }) {
  const { busy, error, run } = useAction()
  const remove = (id) =>
    run(async () => {
      try {
        await api.delete(`/ideas/saved/${id}`)
      } finally {
        onChanged()
      }
    })
  return (
    <section aria-label="My topics">
      <h2>My topics</h2>
      {ideas.length === 0 && (
        <p className="muted">
          Nothing here yet. Topics that you save for later are collected here.
        </p>
      )}
      <ErrorMessage>{error}</ErrorMessage>
      <ul className="list">
        {ideas.map((idea) => (
          <li key={idea.id} aria-label={idea.title}>
            <div className="text">
              <strong>{idea.title}</strong>
              <small className="muted">
                {idea.evidence.length > 0 ? evidenceText(idea.evidence) : 'Own topic'},{' '}
                saved by {idea.added_by}
              </small>
            </div>
            {canEdit && (
              <span className="actions">
                <Link className="button primary" to={`/create?idea=${idea.id}`}>
                  Create post
                </Link>
                <Link className="button" to={`/week?idea=${idea.id}`}>
                  Several posts
                </Link>
                <ConfirmButton
                  question="Take it out?"
                  disabled={busy}
                  onConfirm={() => remove(idea.id)}
                >
                  Remove
                </ConfirmButton>
              </span>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

// The first ideas, and the others after a click.
function OwnIdeas({ label, ideas, planner }) {
  const [showAll, setShowAll] = useState(false)
  const shown = showAll ? ideas : ideas.slice(0, 6)
  return (
    <>
      <ul className="list" aria-label={label}>
        {shown.map((idea) => {
          const { title, text, product_id, document_section_id, source } = idea
          return (
            <Idea
              key={`${product_id} ${document_section_id} ${title}`}
              name={title}
              planner={planner}
              idea={{
                title,
                text,
                reasoning: `From our own information: ${source}.`,
                source: product_id ? { product_id } : { document_section_id },
              }}
            >
              <strong>{title}</strong>
              <small className="muted">
                <Source location={source} />
              </small>
              {text && <p className="clamp">{text}</p>}
            </Idea>
          )
        })}
      </ul>
      {shown.length < ideas.length && (
        <button type="button" onClick={() => setShowAll(true)}>
          Show all {ideas.length}
        </button>
      )}
    </>
  )
}

const isReading = (website) => ['waiting', 'reading'].includes(website?.status)

// Topics from the company's own website, and the button that reads it.
function WebsiteIdeas({ found, canRead, planner, onChanged }) {
  const { busy, error, run } = useAction()
  const { address, website, pages, ideas } = found
  const wasRead = website?.url === address
  return (
    <section aria-label="From your website">
      <h2>From your website</h2>
      {!address && (
        <p>
          Enter your website in the <Link to="/profile">business profile</Link>, and
          its pages become topics.
        </p>
      )}
      {address && (
        <p className="muted">
          Goes through up to 20 pages of {address}, articles first. Each page and its
          headings become topics.
        </p>
      )}
      <ErrorMessage>{error}</ErrorMessage>
      {isReading(website) && (
        <p role="status">
          <Badge kind="busy">Reading your website</Badge> This can take a few minutes.
          You can go on working.
        </p>
      )}
      {!isReading(website) && website?.error && (
        <p className="message error">{website.error}</p>
      )}
      {website?.status === 'ready' && !website.error && ideas.length === 0 && (
        <p>No page has enough text for a topic.</p>
      )}
      {address &&
        !isReading(website) &&
        (canRead ? (
          <p>
            <button
              type="button"
              className={wasRead ? undefined : 'primary'}
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await api.post('/knowledge/website')
                  onChanged()
                })
              }
            >
              {wasRead ? 'Read my website again' : 'Get topics from my website'}
            </button>{' '}
            {pages > 0 && <small className="muted">Pages with text: {pages}</small>}
          </p>
        ) : (
          !wasRead && (
            <p>A Company Admin or Marketing Manager can have it read here.</p>
          )
        ))}
      <OwnIdeas label="Topics from your website" ideas={ideas} planner={planner} />
    </section>
  )
}

function KnowledgeIdeas({ ideas, planner }) {
  return (
    <section aria-label="From your knowledge base">
      <h2>From your knowledge base</h2>
      <p className="muted">
        Topics for posts, from your own products and{' '}
        <Link to="/documents">documents</Link>.
      </p>
      {ideas.length === 0 && (
        <p>
          Nothing yet. Add <Link to="/documents">documents</Link> or{' '}
          <Link to="/profile">products</Link>, and topics appear here.
        </p>
      )}
      <OwnIdeas
        label="Topics from your knowledge base"
        ideas={ideas}
        planner={planner}
      />
    </section>
  )
}

export default function Ideas() {
  const { account } = useAccount()
  const canEdit = canEditTopics(account)
  const planning = useLoad('/topics/planning')
  const pages = useLoad('/ideas/competitors')
  const knowledge = useLoad('/ideas/knowledge')
  const website = useLoad('/ideas/website')
  const mine = useLoad('/ideas/saved')
  usePolling(isReading(website.data?.website), website.reload)
  const [parameters] = useSearchParams()
  const [open, setOpen] = useState(null) // which idea has its form open
  const [saved, setSaved] = useState(null)
  const today = planning.data?.today
  const wanted = parameters.get('day')
  const isForDay = Boolean(wanted && isDay(wanted))
  const day = isForDay ? wanted : today
  const planner = {
    open,
    setOpen: (key) => {
      setSaved(null)
      setOpen(key)
    },
    canSelect: canEdit && !isForDay && Boolean(mine.data),
    selected: new Set((mine.data || []).map((idea) => keyOf(idea.source_key, idea.title))),
    onSelected: mine.reload,
    canAdd: canEdit && isForDay && Boolean(planning.data?.strategy_id),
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
    <Page title="Find topics">
      <p className="muted">
        {isForDay
          ? 'Find something for this day of your monthly plan. It then waits for approval.'
          : 'Choose a topic. Its title, text and hashtags are written for you, and you choose where and when it is posted.'}
      </p>
      <ErrorMessage>
        {planning.error ||
          pages.error ||
          knowledge.error ||
          website.error ||
          mine.error}
      </ErrorMessage>
      {canEdit && isForDay && today && day >= today && (
        <p className="notice">Ideas for {formatDate(day)}</p>
      )}
      {canEdit && isForDay && planning.data && !planning.data.strategy_id && (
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
      {!isForDay && mine.data && (
        <MyTopics ideas={mine.data} canEdit={canEdit} onChanged={mine.reload} />
      )}
      <SubjectSearch planner={planner} />
      {knowledge.data && (
        <KnowledgeIdeas ideas={knowledge.data} planner={planner} />
      )}
      {website.data && (
        <WebsiteIdeas
          found={website.data}
          canRead={canEditProfile(account)}
          planner={planner}
          onChanged={website.reload}
        />
      )}
      {pages.data && <CompetitorIdeas pages={pages.data} planner={planner} />}
      {!isForDay && (
        <p>
          The AI can also plan a whole month: <Link to="/topics">Monthly plan</Link>.
        </p>
      )}
    </Page>
  )
}
