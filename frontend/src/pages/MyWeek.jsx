// Ready posts for a week: about different topics, or several about the same one.
// A person selects or rejects each one, and then schedules the selected ones.
import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api.js'
import { formatLocalTime } from '../dates.js'
import {
  canConnectAccounts,
  useAccount,
  useAction,
  useLoad,
  useUnsaved,
} from '../hooks.js'
import { PLATFORMS } from '../labels.js'
import { useCheck, withoutSign, withSign } from '../postDraft.js'
import { Files, Media } from '../PostFiles.jsx'
import { Badge, ErrorMessage, Field, Page, SuccessMessage } from '../ui.jsx'

const COUNTS = [3, 5, 7]
const FOR_EACH = [1, 2, 3, 5] // posts about one topic
const MAX_POSTS = 14 // as in ideas.py

function Platforms({ legend, accounts, chosen, onChange }) {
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

function Choice({ legend, name, options, value, onChange }) {
  return (
    <fieldset className="options">
      <legend>{legend}</legend>
      {options.map(([option, label]) => (
        <label key={option}>
          <input
            type="radio"
            name={name}
            checked={value === option}
            onChange={() => onChange(option)}
          />
          <span>{label}</span>
        </label>
      ))}
    </fieldset>
  )
}

// Which topics of My topics, or a new one.
function ChooseTopics({ saved, chosen, onChange, own, onOwn }) {
  return (
    <>
      {saved.length > 0 && (
        <fieldset className="options choose-topics">
          <legend>My topics</legend>
          {saved.map(({ id, title }) => (
            <label key={id}>
              <input
                type="checkbox"
                checked={chosen.includes(id)}
                onChange={(event) =>
                  onChange(
                    event.target.checked
                      ? [...chosen, id]
                      : chosen.filter((other) => other !== id),
                  )
                }
              />
              <span>{title}</span>
            </label>
          ))}
        </fieldset>
      )}
      <Field
        label="A topic of your own"
        required={false}
        maxLength={200}
        value={own}
        onChange={(event) => onOwn(event.target.value)}
        placeholder="Such as: Diwali gift packs"
      />
      <p className="muted">
        You can collect more on <Link to="/ideas">Find topics</Link>.
      </p>
    </>
  )
}

function Start({ connected, saved, onStart, busy, error }) {
  const { account } = useAccount()
  const [parameters] = useSearchParams()
  const wanted = saved.filter(({ id }) => String(id) === parameters.get('idea'))
  const [isOwnChoice, setIsOwnChoice] = useState(wanted.length > 0)
  const [chosen, setChosen] = useState(wanted.map(({ id }) => id))
  const [own, setOwn] = useState('')
  const [count, setCount] = useState(5)
  const [forEach, setForEach] = useState(3)
  const [platforms, setPlatforms] = useState(connected.map((row) => row.platform))
  if (connected.length === 0) {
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
  const topics = saved.filter(({ id }) => chosen.includes(id))
  const total = isOwnChoice
    ? (topics.length + (own.trim() ? 1 : 0)) * forEach
    : count
  return (
    <section className="panel step" aria-label="Prepare the posts">
      <p>
        MarketMind writes the posts from your own information. Nothing goes out before
        you select it.
      </p>
      <Choice
        legend="What should they be about?"
        name="about"
        options={[
          [false, 'Different topics, chosen for me'],
          [true, 'Topics that I choose'],
        ]}
        value={isOwnChoice}
        onChange={setIsOwnChoice}
      />
      {isOwnChoice ? (
        <>
          <ChooseTopics
            saved={saved}
            chosen={chosen}
            onChange={setChosen}
            own={own}
            onOwn={setOwn}
          />
          <Choice
            legend="How many posts about each topic?"
            name="each"
            options={FOR_EACH.map((number) => [
              number,
              `${number} ${number === 1 ? 'post' : 'posts'}`,
            ])}
            value={forEach}
            onChange={setForEach}
          />
        </>
      ) : (
        <Choice
          legend="How many posts?"
          name="count"
          options={COUNTS.map((number) => [number, `${number} posts`])}
          value={count}
          onChange={setCount}
        />
      )}
      <Platforms
        legend="Where should they go?"
        accounts={connected}
        chosen={platforms}
        onChange={setPlatforms}
      />
      {platforms.includes('instagram') && (
        <p className="notice">
          Instagram needs a picture or video for every post. You add it before you
          select the post.
        </p>
      )}
      {total > MAX_POSTS && (
        <p className="message error">
          These are {total} posts. At most {MAX_POSTS} are possible at once.
        </p>
      )}
      <ErrorMessage>{error}</ErrorMessage>
      <button
        type="button"
        className="primary big"
        disabled={busy || platforms.length === 0 || total === 0 || total > MAX_POSTS}
        onClick={() =>
          onStart({
            count: total,
            platforms,
            topics: isOwnChoice ? topics : null,
            own: isOwnChoice ? own.trim() : '',
            forEach,
          })
        }
      >
        {total === 1 ? 'Prepare 1 post' : `Prepare ${total || ''} posts`}
      </button>
    </section>
  )
}

function Week({ connected }) {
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
  async function write({ key, topic, before }) {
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
      const others = titles.current.get(id) ?? []
      const found = await api.post('/quick-posts/draft', {
        saved_idea_id: id,
        version: others.length,
        already_written: others.filter(Boolean).slice(-20),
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
      titles.current.set(id, [...others, found.title])
      change(key, {
        state: 'ready',
        title: found.title,
        text: found.text,
        hashtags: withSign(found.hashtags),
        ownTexts: found.own_texts,
        notes: found.notes,
        isByAi: found.is_by_ai,
        error: null,
      })
    } catch (problem) {
      change(key, before?.text
        ? { ...before, state: 'ready', error: problem.message }
        : { state: 'failed', error: problem.message })
    }
  }

  const prepare = ({ count, platforms, topics, own, forEach }) =>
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
      setNotEnough(!topics && made.length < count)
      setSpare(topics ? [] : found.topics.slice(count))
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
      await write({ key: post.key, topic })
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
          is_one_of_several: same.length > 1,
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
          <ul className="week-posts" aria-label="Posts of my week">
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
                  run(() => write({ key: post.key, topic: post.topic, before: post }))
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

export default function MyWeek() {
  const { data, error } = useLoad('/accounts')
  return (
    <Page title="My week">
      <ErrorMessage>{error}</ErrorMessage>
      {data && <Week connected={data.filter((row) => row.is_connected)} />}
    </Page>
  )
}
