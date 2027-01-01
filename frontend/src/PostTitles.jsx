// The first view of Create post: five titles for each topic. The person selects the
// posts that they want, and the others are never written.
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api } from './api.js'
import { useAction } from './hooks.js'
import { MAX_POSTS, NoAccount, Platforms } from './PostMaker.jsx'
import { ConfirmButton, ErrorMessage, Field } from './ui.jsx'

const AT_ONCE = 5 // topics that get titles by themselves: the free AI is limited

// Kept until the page is loaded again, so that going back does not ask the AI again.
const known = new Map() // ID of the topic -> what the API answered

function Topic({ idea, found, chosen, disabled, onChoose, onAsk, onRemove }) {
  const { id, title } = idea
  return (
    <li className="panel" aria-label={title}>
      <div className="bar">
        <h2>{title}</h2>
        <small className="muted">
          {chosen.length === 0 ? 'No post' : `${chosen.length} selected`}
        </small>
      </div>
      {found?.titles && (
        <fieldset className="options titles">
          <legend>Which posts do you want?</legend>
          {found.titles.map((name) => (
            <label key={name}>
              <input
                type="checkbox"
                checked={chosen.includes(name)}
                disabled={disabled}
                onChange={(event) =>
                  onChoose(
                    event.target.checked
                      ? [...chosen, name]
                      : chosen.filter((other) => other !== name),
                  )
                }
              />
              <span>{name}</span>
            </label>
          ))}
        </fieldset>
      )}
      {found?.isLoading && <p role="status">Writing titles…</p>}
      {found?.note && <p className="notice">{found.note}</p>}
      <ErrorMessage>{found?.error}</ErrorMessage>
      <div className="row">
        <button type="button" disabled={disabled || found?.isLoading} onClick={onAsk}>
          {found?.titles ? 'Other titles' : 'Show 5 titles'}
        </button>
        <Link className="button" to={`/create?idea=${id}`}>
          Write one post
        </Link>
        <ConfirmButton
          question="Take this topic out of My topics?"
          disabled={disabled}
          onConfirm={onRemove}
        >
          Remove topic
        </ConfirmButton>
      </div>
    </li>
  )
}

export default function PostTitles({ connected, saved, busy, error, onStart, onSavedChange }) {
  const [found, setFound] = useState(() => Object.fromEntries(known))
  const [chosen, setChosen] = useState({}) // ID of the topic -> titles
  const [own, setOwn] = useState('')
  const [platforms, setPlatforms] = useState(connected.map((row) => row.platform))
  const change = useAction()

  const show = (id, values) =>
    setFound((all) => ({ ...all, [id]: { ...all[id], ...values } }))

  // Titles that the person selected stay in the list.
  async function ask(id, selected = []) {
    const seen = known.get(id)?.seen ?? []
    show(id, { isLoading: true, error: null })
    try {
      const answer = await api.post('/quick-posts/titles', {
        saved_idea_id: id,
        version: seen.length,
        already_written: seen.slice(-20),
      })
      const entry = {
        ...answer,
        titles: [...selected, ...answer.titles],
        byAi: {
          ...known.get(id)?.byAi,
          ...Object.fromEntries(answer.titles.map((name) => [name, answer.is_by_ai])),
        },
        seen: [...seen, ...answer.titles],
      }
      known.set(id, entry)
      show(id, { ...entry, isLoading: false })
    } catch (problem) {
      show(id, { isLoading: false, error: problem.message })
    }
  }

  // The newest topics get their titles by themselves, one after the other.
  useEffect(() => {
    let current = true
    async function askAll() {
      for (const { id } of saved.slice(0, AT_ONCE)) {
        if (!current) return
        if (!known.has(id)) await ask(id)
      }
    }
    askAll()
    return () => {
      current = false
    }
  }, [saved])

  const wanted = saved.flatMap((idea) =>
    (chosen[idea.id] ?? []).map((name) => ({
      saved_idea_id: idea.id,
      title: idea.title,
      source: idea.evidence.map(({ label }) => label).join(', ') || 'My topics',
      post_title: name,
      is_by_ai: known.get(idea.id).byAi[name],
    })),
  )
  const count = wanted.length
  const add = (event) => {
    event.preventDefault()
    change.run(async () => {
      await api.post('/ideas/saved', { title: own.trim() })
      setOwn('')
      onSavedChange()
    })
  }
  return (
    <>
      <p>
        Select the posts that you want. Titles without a tick are not posted.{' '}
        <Link to="/create?own=1">Write a post yourself</Link>
      </p>
      <form className="row" onSubmit={add}>
        <Field
          label="Add a topic"
          maxLength={200}
          value={own}
          onChange={(event) => setOwn(event.target.value)}
          placeholder="Such as: Diwali gift packs"
        />
        <button disabled={change.busy || !own.trim()}>Add</button>
        <Link to="/ideas">Find topics</Link>
      </form>
      <ErrorMessage>{change.error}</ErrorMessage>
      {saved.length === 0 && (
        <p className="muted">
          You have no topics now. Add one, or select some on Find topics.
        </p>
      )}
      <ul className="week-posts" aria-label="My topics">
        {saved.map((idea) => (
          <Topic
            key={idea.id}
            idea={idea}
            found={found[idea.id]}
            chosen={chosen[idea.id] ?? []}
            disabled={busy || change.busy}
            onChoose={(titles) => setChosen((all) => ({ ...all, [idea.id]: titles }))}
            onAsk={() => ask(idea.id, chosen[idea.id])}
            onRemove={() =>
              change.run(async () => {
                await api.delete(`/ideas/saved/${idea.id}`)
                onSavedChange()
              })
            }
          />
        ))}
      </ul>
      {saved.length > 0 && connected.length === 0 && <NoAccount />}
      {saved.length > 0 && connected.length > 0 && (
        <section className="panel step" aria-label="Selected posts">
          <Platforms
            legend="Where should they go?"
            accounts={connected}
            chosen={platforms}
            onChange={setPlatforms}
          />
          {count > MAX_POSTS && (
            <p className="message error">
              These are {count} posts. At most {MAX_POSTS} are possible at once.
            </p>
          )}
          <ErrorMessage>{error}</ErrorMessage>
          <button
            type="button"
            className="primary big"
            disabled={busy || platforms.length === 0 || count === 0 || count > MAX_POSTS}
            onClick={() => onStart({ count, platforms, withTitles: wanted })}
          >
            {`Write ${count} selected ${count === 1 ? 'post' : 'posts'}`}
          </button>
          <p className="muted">
            Next you see each post with its day, and schedule them with one button.
          </p>
        </section>
      )}
    </>
  )
}
