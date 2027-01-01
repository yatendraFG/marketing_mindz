// Ready posts, for My week and for the titles of Create post.
// A person selects or rejects each one, and then schedules the selected ones.
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { api } from './api.js'
import { formatLocalTime } from './dates.js'
import {
  canConnectAccounts,
  useAccount,
  useAction,
  useLoad,
  useUnsaved,
} from './hooks.js'
import { PLATFORMS } from './labels.js'
import { useCheck, withoutSign, withSign } from './postDraft.js'
import { Files, Media } from './PostFiles.jsx'
import { Badge, ErrorMessage, Field, SuccessMessage } from './ui.jsx'

export const MAX_POSTS = 14 // as in ideas.py

export function Platforms({ legend, accounts, chosen, onChange }) {
  return (
    <fieldset className="options">
      <legend>{legend}</legend>
      {accounts.map(({ platform, is_mock }) => (
        <label key={platform}>
          <input
            type="checkbox"
            checked={chosen.includes(platform)}
            onChange={(event) =>
              onChange(
                event.target.checked
                  ? [...chosen, platform]
                  : chosen.filter((other) => other !== platform),
              )
            }
          />
          <span>{PLATFORMS[platform]}</span>
          {is_mock && <Badge kind="sample">Mock</Badge>}
        </label>
      ))}
    </fieldset>
  )
}

export function NoAccount() {
  const { account } = useAccount()
  return (
    <p className="notice">
      {canConnectAccounts(account) ? (
        <>
          First connect an account on <Link to="/accounts">Accounts</Link>.
        </>
      ) : (
        'No account is connected yet. Ask a Company Admin or Social Media Manager to do it.'
      )}
    </p>
  )
}

// What the API needs, from what is on the screen.
const toDraft = (post) => ({
  title: post.title,
  text: post.text,
  hashtags: withoutSign(post.hashtags),
  platforms: post.platforms,
  own_texts: Object.fromEntries(
    Object.entries(post.ownTexts).filter(([name]) => post.platforms.includes(name)),
  ),
  media_ids: post.files.map(({ id }) => id),
})

const NO_OTHER =
  'Your information about this topic has no other post, and the AI is not available.'

// Nothing for a person to look into first: no doubtful statement, no problem on a
// platform, and not the same text again because the AI stopped answering.
async function isFine(post, platforms, { is_by_ai }) {
  if (!post.text.trim() || post.isByAi !== is_by_ai) return false
  if (post.notes.some((note) => note.startsWith('Check before posting'))) return false
  const found = await api.post(
    '/quick-posts/check',
    toDraft({ ...post, platforms, files: [] }),
  )
  return found.every(({ problems, warnings }) => problems.length + warnings.length === 0)
}

const STATES = {
  waiting: ['neutral', 'Waiting'],
  writing: ['busy', 'Writing'],
  failed: ['bad', 'Not written'],
  ready: ['neutral', 'Your decision'],
  ok: ['good', 'Selected'],
  planned: ['good', 'Scheduled'],
}

function Ready({ post, accounts, onChange, onSelect, disabled }) {
  const [isEditing, setIsEditing] = useState(false)
  const check = useCheck(toDraft(post))
  const problems = check.found.filter((found) => found.problems.length > 0)
  const canSelect =
    check.isCurrent && !check.error && problems.length === 0 && Boolean(post.at)
  // The shorter texts that the app made belong to the text that it wrote.
  const write = (name) => (event) =>
    onChange({ [name]: event.target.value, ownTexts: {} })
  return (
    <>
      {post.notes.map((note) => (
        <p key={note} className="notice">
          {note}
        </p>
      ))}
      {isEditing ? (
        <fieldset disabled={disabled}>
          <Field
            label="Title"
            required={false}
            maxLength={500}
            value={post.title}
            onChange={write('title')}
          />
          <Field
            label="Text"
            multiline
            rows={8}
            maxLength={10000}
            value={post.text}
            onChange={write('text')}
          />
          <Field
            label="Hashtags"
            required={false}
            maxLength={1000}
            value={post.hashtags}
            onChange={write('hashtags')}
          />
          <Field
            label="Day and time"
            type="datetime-local"
            value={post.at}
            onChange={(event) => onChange({ at: event.target.value })}
          />
          <Platforms
            legend="Where should it go?"
            accounts={accounts}
            chosen={post.platforms}
            onChange={(platforms) => onChange({ platforms })}
          />
          <Files
            files={post.files}
            onChange={(update) => onChange((old) => ({ files: update(old.files) }))}
          />
        </fieldset>
      ) : (
        <>
          <div className="post-text">
            {post.title && <strong>{post.title}</strong>}
            <p>{post.text}</p>
            <p className="muted">{post.hashtags}</p>
          </div>
          {post.files.length > 0 && (
            <ul className="media">
              {post.files.map((file) => (
                <li key={file.id}>
                  <Media file={file} />
                </li>
              ))}
            </ul>
          )}
          <p className="muted">
            {post.platforms.map((name) => PLATFORMS[name]).join(', ') || 'No platform'}
          </p>
        </>
      )}
      {post.platforms.length === 0 && (
        <p className="message error">Choose at least one platform.</p>
      )}
      {problems.map((found) => (
        <p key={found.platform} className="message error">
          {PLATFORMS[found.platform]}: {found.problems.join(' ')}
        </p>
      ))}
      {check.found.flatMap((found) =>
        found.warnings.map((warning) => (
          <p key={found.platform + warning} className="notice">
            {PLATFORMS[found.platform]}: {warning}
          </p>
        )),
      )}
      <ErrorMessage>{check.error || post.error}</ErrorMessage>
      <small className="muted">
        {post.isByAi
          ? 'Written by AI from your information. It can make mistakes, so check every fact.'
          : 'Put together from your own information, without AI.'}
      </small>
      <div className="row">
        {post.state === 'ok' ? (
          <button type="button" disabled={disabled} onClick={() => onChange({})}>
            Take out again
          </button>
        ) : (
          <button
            type="button"
            className="primary"
            disabled={disabled || !canSelect}
            onClick={() => {
              setIsEditing(false)
              onSelect()
            }}
          >
            Select
          </button>
        )}
        <button
          type="button"
          disabled={disabled}
          aria-expanded={isEditing}
          onClick={() => setIsEditing(!isEditing)}
        >
          {isEditing ? 'Close' : 'Change or add a picture'}
        </button>
      </div>
    </>
  )
}

function Post({ post, number, hasSpare, disabled, onOther, onVersion, onReject, ...actions }) {
  const [kind, state] = STATES[post.state]
  return (
    <li className="panel" aria-label={`Post ${number}`}>
      <div className="bar">
        <h2>{formatLocalTime(`${post.at || post.firstAt}:00`)}</h2>
        <span role="status">
          <Badge kind={kind}>{state}</Badge>
        </span>
      </div>
      <p className="muted">
        Topic: {post.topic.title} <small>({post.topic.source})</small>
      </p>
      {['ready', 'ok'].includes(post.state) && (
        <Ready post={post} disabled={disabled} {...actions} />
      )}
      {post.state === 'failed' && <ErrorMessage>{post.error}</ErrorMessage>}
      {['ready', 'ok', 'failed'].includes(post.state) && (
        <div className="row">
          <button type="button" disabled={disabled} onClick={onVersion}>
            {post.state === 'failed' ? 'Try again' : 'Another version'}
          </button>
          {hasSpare && (
            <button type="button" disabled={disabled} onClick={onOther}>
              Another topic
            </button>
          )}
          <button
            type="button"
            className="danger"
            disabled={disabled}
            onClick={onReject}
          >
            Reject
          </button>
        </div>
      )}
    </li>
  )
}

// Start is what the person sees first: it says which posts they want.
export default function PostMaker({ connected, Start }) {
  const saved = useLoad('/ideas/saved')
  const { account } = useAccount()
  const [posts, setPosts] = useState([])
  const [spare, setSpare] = useState([])
  const [isPlanning, setIsPlanning] = useState(false)
  const [notEnough, setNotEnough] = useState(false)
  const [repeated, setRepeated] = useState(new Set()) // topics without another post
  const titles = useRef(new Map()) // what was written about each topic
  const { busy, error, run } = useAction()
  const markUnsaved = useUnsaved()
  // Stops writing when the person leaves the page.
  const isOpen = useRef(true)
  useEffect(() => {
    isOpen.current = true
    return () => {
      isOpen.current = false
    }
  }, [])
  const open = posts.filter(({ state }) => state !== 'planned')
  const agreed = posts.filter(({ state }) => state === 'ok')
  const planned = posts.filter(({ state }) => state === 'planned')
  const isWriting = posts.some(({ state }) => ['waiting', 'writing'].includes(state))
  const hasWork = open.length > 0
  useEffect(() => {
    markUnsaved(hasWork)
  }, [hasWork, markUnsaved])

  const change = (key, changes) =>
    setPosts((all) =>
      all.map((post) =>
        post.key === key
          ? { ...post, ...(typeof changes === 'function' ? changes(post) : changes) }
          : post,
      ),
    )

  // The topic is kept in My topics, so that the post names where it came from.
  // With "before", it is another version of a post that is there already.
  async function write({ key, topic, platforms, before }) {
    change(key, { state: 'writing', topic })
    try {
      let { saved_idea_id: id } = topic
      if (!id) {
        const { title, text, product_id, document_section_id } = topic
        const source = product_id ? { product_id } : { document_section_id }
        const saved = await api.post('/ideas/saved', { title, text, ...source })
        id = saved.id
        change(key, { addedIdea: id })
      }
      change(key, { topic: { ...topic, saved_idea_id: id } })
      const { post_title } = topic // chosen on Create post
      const name = `${id} ${post_title ?? ''}`
      const others = titles.current.get(name) ?? []
      const found = await api.post('/quick-posts/draft', {
        saved_idea_id: id,
        version: others.length,
        already_written: others.filter(Boolean).slice(-20),
        post_title,
      })
      if (found.is_repeat && before?.text) {
        change(key, { ...before, state: 'ready', error: NO_OTHER })
        return
      }
      if (found.is_repeat) {
        setRepeated((all) => new Set([...all, topic.title]))
        setPosts((all) => all.filter((post) => post.key !== key))
        return
      }
      titles.current.set(name, [...others, found.title])
      const post = {
        state: 'ready',
        title: found.title,
        text: found.text,
        hashtags: withSign(found.hashtags),
        ownTexts: found.own_texts,
        notes: found.notes,
        isByAi: found.is_by_ai,
        error: null,
      }
      // Its title was selected already, so it stays selected when nothing is wrong.
      if (post_title && !before && (await isFine(post, platforms, topic)))
        post.state = 'ok'
      change(key, post)
    } catch (problem) {
      change(key, before?.text
        ? { ...before, state: 'ready', error: problem.message }
        : { state: 'failed', error: problem.message })
    }
  }

  const prepare = ({ count, platforms, topics, own, forEach = 1, withTitles }) =>
    run(async () => {
      let chosen = topics?.map(({ id, title, evidence }) => ({
        saved_idea_id: id,
        title,
        source: evidence.map(({ label }) => label).join(', ') || 'My topics',
      }))
      if (own) {
        const { id, title } = await api.post('/ideas/saved', { title: own })
        // It can be one of My topics that was chosen as well.
        if (!chosen.some((topic) => topic.saved_idea_id === id))
          chosen.push({ saved_idea_id: id, title, source: 'My topics' })
        saved.reload()
      }
      if (withTitles) chosen = withTitles
      const found = await api.get(`/ideas/week?count=${count}`)
      // The topics take turns, so that the same one is not on days in a row.
      chosen = chosen
        ? Array.from({ length: forEach }, () => chosen).flat()
        : found.topics.slice(0, count)
      const made = chosen.map((topic, index) => {
        const at = `${found.days[index].day}T${found.days[index].time}`
        return {
          key: `${Date.now()}-${index}`,
          state: 'waiting',
          topic,
          at,
          firstAt: at,
          platforms,
          title: '',
          text: '',
          hashtags: '',
          ownTexts: {},
          notes: [],
          files: [],
          addedIdea: null,
          error: null,
        }
      })
      titles.current = new Map()
      setRepeated(new Set())
      setNotEnough(!topics && !withTitles && made.length < count)
      setSpare(topics || withTitles ? [] : found.topics.slice(count))
      setPosts(made)
      // One after the other, because the free AI allows only a few at once.
      for (const post of made) {
        if (!isOpen.current) return
        await write(post)
      }
    })

  // A topic that this page added to My topics is taken out again.
  const forget = async ({ addedIdea }) => {
    if (addedIdea) await api.delete(`/ideas/saved/${addedIdea}`).catch(() => {})
  }
  const other = (post) =>
    run(async () => {
      const [topic, ...rest] = spare
      setSpare(rest)
      await forget(post)
      change(post.key, { addedIdea: null })
      await write({ ...post, topic })
    })
  const reject = (post) =>
    run(async () => {
      await forget(post)
      setPosts((all) => all.filter(({ key }) => key !== post.key))
    })

  // Each one is all or nothing. When one is refused, the others still go on.
  async function plan() {
    setIsPlanning(true)
    const done = new Set(planned.map(({ key }) => key))
    for (const post of agreed) {
      const same = posts.filter(
        ({ topic }) => topic.saved_idea_id === post.topic.saved_idea_id,
      )
      try {
        await api.post('/quick-posts', {
          ...toDraft(post),
          saved_idea_id: post.topic.saved_idea_id,
          is_one_of_several: same.length > 1 || Boolean(post.topic.post_title),
          // The others on this page still need the topic.
          keep_idea: same.some(({ key }) => key !== post.key && !done.has(key)),
          at: post.at,
        })
        done.add(post.key)
        change(post.key, { state: 'planned', error: null })
      } catch (problem) {
        change(post.key, { state: 'ready', error: problem.message })
      }
    }
    setIsPlanning(false)
    saved.reload()
    window.scrollTo(0, 0)
  }

  const isReal = agreed.some((post) =>
    connected.some((row) => !row.is_mock && post.platforms.includes(row.platform)),
  )
  const disabled = busy || isPlanning
  return (
    <>
      {planned.length > 0 && !isPlanning && (
        <SuccessMessage>
          {planned.length} {planned.length === 1 ? 'post is' : 'posts are'} scheduled and
          will go out by themselves.{' '}
          <Link to={`/calendar?view=week&day=${planned[0].at.slice(0, 10)}`}>
            Open the calendar
          </Link>
        </SuccessMessage>
      )}
      {open.length === 0 && <ErrorMessage>{saved.error}</ErrorMessage>}
      {open.length === 0 && !isWriting && saved.data && (
        <Start
          connected={connected}
          saved={saved.data}
          busy={busy}
          error={error}
          onStart={prepare}
          onSavedChange={saved.reload}
        />
      )}
      {notEnough && (
        <p className="notice">
          There are not enough new topics for the whole week. Add products, documents or
          your website, or select some on <Link to="/ideas">Find topics</Link>.
        </p>
      )}
      {repeated.size > 0 && (
        <p className="notice">
          There are fewer posts than you asked for about {[...repeated].join(', ')}.
          Without the AI, posts use only your own sentences, and there are no more. Add a
          document about it, or try again later when the AI is available.
        </p>
      )}
      {posts.length > 0 && (
        <>
          {isWriting && (
            <p role="status">Writing your posts. You can read the first ones already.</p>
          )}
          {open.length > 0 && <ErrorMessage>{error}</ErrorMessage>}
          <ul className="week-posts" aria-label="Ready posts">
            {posts.map((post, index) => (
              <Post
                key={post.key}
                post={post}
                number={index + 1}
                accounts={connected}
                hasSpare={spare.length > 0 && !isWriting}
                disabled={isPlanning || (busy && !isWriting)}
                onChange={(changes) =>
                  // A changed post must be selected again.
                  change(post.key, (old) => ({
                    ...(typeof changes === 'function' ? changes(old) : changes),
                    state: 'ready',
                  }))
                }
                onSelect={() => change(post.key, { state: 'ok', error: null })}
                onOther={() => other(post)}
                onVersion={() =>
                  run(() => write({ ...post, before: post }))
                }
                onReject={() => reject(post)}
              />
            ))}
          </ul>
          {open.length > 0 && (
            <div className="panel step">
              <button
                type="button"
                className="primary big"
                disabled={disabled || agreed.length === 0}
                onClick={plan}
              >
                {isPlanning
                  ? 'Scheduling…'
                  : `Schedule ${agreed.length} selected ${agreed.length === 1 ? 'post' : 'posts'}`}
              </button>
              <p className="muted">
                Only selected posts are scheduled. With this button you approve them,
                and your name is saved. Times are in the time zone of your company:{' '}
                {account.company.time_zone}.
              </p>
              {isReal && (
                <p className="notice">Posts on your real accounts will be public.</p>
              )}
            </div>
          )}
        </>
      )}
    </>
  )
}

