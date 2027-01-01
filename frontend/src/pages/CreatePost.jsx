// One page to write a post and to post or schedule it.
import { useEffect, useEffectEvent, useState } from 'react'
import { Trash2 } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api.js'
import { addDays, formatDate, formatLocalTime, isDay } from '../dates.js'
import {
  canConnectAccounts,
  useAccount,
  useAction,
  useLoad,
  useUnsaved,
} from '../hooks.js'
import { PLATFORMS } from '../labels.js'
import {
  Badge,
  ConfirmButton,
  ErrorMessage,
  Field,
  Page,
  SuccessMessage,
} from '../ui.jsx'
import Upload from '../Upload.jsx'

const IDEAS_SHOWN = 62 // days, as many as the calendar gives at once

function Step({ number, title, children }) {
  return (
    <section className="panel step" aria-label={title}>
      <h2>
        <span className="number" aria-hidden="true">
          {number}
        </span>
        {title}
      </h2>
      {children}
    </section>
  )
}

// What the person selected before, and what the AI has planned.
function IdeaList({ today, onChosen }) {
  const range = `start=${today}&end=${addDays(today, IDEAS_SHOWN)}`
  const saved = useLoad('/ideas/saved')
  const topics = useLoad(`/topics?${range}`)
  const calendar = useLoad(`/calendar?${range}`)
  const withoutContent = new Set(
    calendar.data?.filter((item) => !item.platform).map((item) => item.topic_id),
  )
  const planned = (topics.data || []).filter(
    ({ id, status }) =>
      withoutContent.has(id) && ['in_review', 'approved'].includes(status),
  )
  const isReady = saved.data && topics.data && calendar.data
  return (
    <div>
      <ErrorMessage>{saved.error || topics.error || calendar.error}</ErrorMessage>
      {isReady && saved.data.length + planned.length === 0 && (
        <p className="muted">
          You have no topics yet. Select some on <Link to="/ideas">Find topics</Link>,
          or just write your own text.
        </p>
      )}
      {saved.data?.length > 0 && <h3>My topics</h3>}
      <ul className="list" aria-label="My topics">
        {saved.data?.map((idea) => (
          <li key={idea.id}>
            <div className="text">{idea.title}</div>
            <button
              type="button"
              aria-label={`Use ${idea.title}`}
              onClick={() => onChosen(fromSaved(idea))}
            >
              Use
            </button>
          </li>
        ))}
      </ul>
      {planned.length > 0 && <h3>From the monthly plan</h3>}
      <ul className="list" aria-label="From the monthly plan">
        {planned.map((topic) => (
          <li key={topic.id}>
            <div className="text">
              {topic.title}{' '}
              {topic.is_sample && <Badge kind="sample">Sample</Badge>}
              <small className="muted">{formatDate(topic.planned_on)}</small>
            </div>
            <button
              type="button"
              aria-label={`Use ${topic.title}`}
              onClick={() => onChosen(fromTopic(topic))}
            >
              Use
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

const fromTopic = (topic) => ({
  ...topic,
  body: { topic: { id: topic.id, version: topic.version } },
  draft: { topic_id: topic.id },
})

const fromSaved = (idea) => ({
  ...idea,
  body: { saved_idea_id: idea.id },
  draft: { saved_idea_id: idea.id },
})

function Files({ files, onChange }) {
  const { busy, error, run } = useAction()
  const remove = (id) =>
    run(async () => {
      await api.delete(`/media/${id}`)
      onChange((others) => others.filter((file) => file.id !== id))
    })
  return (
    <>
      <Upload
        title="Add a picture or video"
        hint="JPG or PNG up to 10 MB, MP4 up to 100 MB. Instagram needs JPG or MP4."
        limits={{ jpg: 10, jpeg: 10, png: 10, mp4: 100 }}
        path="/media"
        onUploaded={(file) => onChange((others) => [...others, file])}
      />
      <ErrorMessage>{error}</ErrorMessage>
      <ul className="media">
        {files.map((file) => (
          <li key={file.id}>
            <Media file={file} />
            <div className="bar">
              <span className="grow">{file.name}</span>
              <button
                type="button"
                className="icon"
                aria-label={`Remove ${file.name}`}
                title={`Remove ${file.name}`}
                disabled={busy}
                onClick={() => remove(file.id)}
              >
                <Trash2 />
              </button>
            </div>
          </li>
        ))}
      </ul>
    </>
  )
}

function Media({ file: { id, kind } }) {
  const address = `/api/media/${id}/file`
  return kind === 'mp4' ? (
    <video controls preload="metadata" src={address} />
  ) : (
    <img src={address} alt="" />
  )
}

// How it will look on one platform, and another text only for this one.
function Preview({ found, account, files, ownText, text, onOwnText }) {
  const name = PLATFORMS[found.platform]
  return (
    <li className="preview" aria-label={`Preview for ${name}`}>
      <div className="bar">
        <strong>{name}</strong>
        <small className="muted">{account?.name}</small>
      </div>
      {files[0] && <Media file={files[0]} />}
      {files.length > 1 && (
        <small className="muted">and {files.length - 1} more</small>
      )}
      {found.title && <strong className="text">{found.title}</strong>}
      <p className="text">{found.text}</p>
      <small className="muted">
        Length: {found.length.toLocaleString()} of {found.limit.toLocaleString()}
      </small>
      {found.problems.map((problem) => (
        <p key={problem} className="message error">
          {problem}
        </p>
      ))}
      {found.warnings.map((warning) => (
        <p key={warning} className="notice">
          {warning}
        </p>
      ))}
      {ownText === undefined ? (
        <button
          type="button"
          aria-label={`Another text for ${name}`}
          onClick={() => onOwnText(text)}
        >
          Another text here
        </button>
      ) : (
        <>
          <Field
            label={`Text for ${name}`}
            multiline
            required={false}
            maxLength={10000}
            value={ownText}
            onChange={(event) => onOwnText(event.target.value)}
          />
          <button type="button" onClick={() => onOwnText(undefined)}>
            Use the same text again
          </button>
        </>
      )}
    </li>
  )
}

// Asks the backend, shortly after the last change, how the post looks.
function useCheck(draft) {
  const [state, setState] = useState({ key: null, found: [], error: null })
  const key =
    draft.text.trim() && draft.platforms.length > 0 ? JSON.stringify(draft) : null
  useEffect(() => {
    if (!key) return
    let current = true
    const timer = setTimeout(async () => {
      try {
        const found = await api.post('/quick-posts/check', JSON.parse(key))
        if (current) setState({ key, found, error: null })
      } catch (error) {
        if (current) setState({ key, found: [], error: error.message })
      }
    }, 400)
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [key])
  return {
    found: key ? state.found : [],
    error: key && state.key === key ? state.error : null,
    isCurrent: key !== null && state.key === key,
  }
}

function Result({ posts, wasNow, onAgain }) {
  return (
    <>
      <SuccessMessage>
        {wasNow
          ? 'Done. Your post goes out within a few seconds.'
          : `Done. Your post goes out by itself on ${formatLocalTime(posts[0].local_time)}.`}{' '}
        {posts.some((post) => post.is_mock) &&
          'With a mock account, nothing is really posted.'}
      </SuccessMessage>
      <ul className="list" aria-label="Your posts">
        {posts.map((post) => (
          <li key={post.id}>
            <div className="text">
              {PLATFORMS[post.platform]}, {post.account_name}{' '}
              {post.is_mock && <Badge kind="sample">Mock</Badge>}
            </div>
          </li>
        ))}
      </ul>
      <div className="row">
        <button type="button" className="primary" onClick={onAgain}>
          Create another post
        </button>
        <Link
          className="button"
          to={`/calendar?view=month&day=${posts[0].local_time.slice(0, 10)}`}
        >
          Open the calendar
        </Link>
      </div>
    </>
  )
}

// Asks for a ready post each time that `wanted` changes.
function useDraft(wanted, onWritten) {
  const [state, setState] = useState({ wanted: null, error: null })
  const use = useEffectEvent(onWritten)
  useEffect(() => {
    if (!wanted) return
    let current = true
    api.post('/quick-posts/draft', wanted).then(
      (draft) => {
        if (!current) return
        use(draft)
        setState({ wanted, error: null })
      },
      (error) => current && setState({ wanted, error: error.message }),
    )
    return () => {
      current = false
    }
  }, [wanted])
  return { isWriting: wanted !== state.wanted, error: state.error }
}

const withSign = (names) => names.map((name) => `#${name}`).join(' ')
const withoutSign = (text) => text.split(/[\s,#]+/).filter(Boolean)

function Editor({ accounts, rules, today, day, startIdea, onDone }) {
  const { account } = useAccount()
  const connected = accounts.filter((row) => row.is_connected)
  const [idea, setIdea] = useState(startIdea)
  const [choosing, setChoosing] = useState(false)
  const [text, setText] = useState('')
  const [title, setTitle] = useState('')
  const [hashtags, setHashtags] = useState('')
  const [written, setWritten] = useState(null) // what the app wrote, to see changes
  const [wanted, setWanted] = useState(
    startIdea ? { ...startIdea.draft, version: 0 } : null,
  )
  const [files, setFiles] = useState([])
  const [platforms, setPlatforms] = useState(
    connected.length === 1 ? [connected[0].platform] : [],
  )
  const [ownTexts, setOwnTexts] = useState({})
  const [when, setWhen] = useState(day || startIdea ? 'later' : 'now')
  const [at, setAt] = useState(`${day || addDays(today, 1)}T10:00`)
  const { busy, error, run } = useAction()
  const markUnsaved = useUnsaved()
  const isChanged =
    written === null
      ? Boolean(text || title || hashtags)
      : text !== written.text ||
        title !== written.title ||
        hashtags !== withSign(written.hashtags)
  useEffect(() => {
    markUnsaved(isChanged)
  }, [isChanged, markUnsaved])
  const writing = useDraft(wanted, (found) => {
    setTitle(found.title)
    setText(found.text)
    setHashtags(withSign(found.hashtags))
    setOwnTexts(found.own_texts)
    setWritten(found)
    if (wanted.version === 0) setAt(`${day || found.day}T${found.time}`)
  })
  // A shorter text that the app made belongs to the text that it wrote.
  const change = (set) => (event) => {
    set(event.target.value)
    setOwnTexts((texts) =>
      Object.fromEntries(
        Object.entries(texts).filter(
          ([platform, own]) => own !== written?.own_texts[platform],
        ),
      ),
    )
  }
  const writeAgain = () => setWanted({ ...wanted, version: wanted.version + 1 })

  const needsTitle = rules.some(
    (rule) => rule.title_limit && platforms.includes(rule.platform),
  )
  const draft = {
    text,
    title,
    hashtags: withoutSign(hashtags),
    platforms,
    own_texts: Object.fromEntries(
      Object.entries(ownTexts).filter(([name]) => platforms.includes(name)),
    ),
    media_ids: files.map(({ id }) => id),
  }
  const check = useCheck(draft)
  const hasProblem = check.found.some(({ problems }) => problems.length > 0)
  const choose = (chosen) => {
    setIdea(chosen)
    setChoosing(false)
    setWhen('later')
    setWanted({ ...chosen.draft, version: 0 })
  }

  function submit(event) {
    event.preventDefault()
    const time = when === 'later' ? at : null
    run(async () => {
      const posts = await api.post('/quick-posts', { ...draft, ...idea?.body, at: time })
      markUnsaved(false)
      onDone({ posts, wasNow: time === null })
    })
  }

  return (
    <form onSubmit={submit}>
      <Step number={1} title="What do you want to say?">
        {idea ? (
          <div className="notice">
            <strong>{idea.title}</strong>{' '}
            {idea.is_sample && <Badge kind="sample">Sample</Badge>}
            <div className="row">
              <button type="button" onClick={() => setIdea(null)}>
                Without this topic
              </button>
              {idea.body.topic && (
                <Link to={`/topics/${idea.id}`}>Let the AI write it instead</Link>
              )}
            </div>
          </div>
        ) : (
          <p>
            <button
              type="button"
              aria-expanded={choosing}
              onClick={() => setChoosing(!choosing)}
            >
              Choose one of my topics
            </button>
          </p>
        )}
        {choosing && !idea && <IdeaList today={today} onChosen={choose} />}
        <Field
          label="Title"
          required={needsTitle}
          maxLength={500}
          value={title}
          onChange={change(setTitle)}
          hint="The first line of your post. YouTube and Pinterest show it as the title, with at most 100 characters."
        />
        {!idea && (
          <p>
            <button
              type="button"
              disabled={!title.trim() || Boolean(text.trim()) || writing.isWriting}
              onClick={() => setWanted({ title: title.trim().slice(0, 200), version: 0 })}
            >
              Write the post for me
            </button>
          </p>
        )}
        {writing.isWriting && <p role="status">Writing your post…</p>}
        <ErrorMessage>{writing.error}</ErrorMessage>
        {written?.notes.map((note) => (
          <p key={note} className="notice">
            {note}
          </p>
        ))}
        <Field
          label="Text"
          multiline
          rows={8}
          maxLength={10000}
          value={text}
          onChange={change(setText)}
        />
        <Field
          label="Hashtags"
          required={false}
          maxLength={1000}
          value={hashtags}
          onChange={change(setHashtags)}
          hint="They go below the text."
        />
        {written && (
          <div className="row">
            {isChanged ? (
              <ConfirmButton
                question="Your changes are lost. Go on?"
                disabled={writing.isWriting}
                onConfirm={writeAgain}
              >
                Another version
              </ConfirmButton>
            ) : (
              <button type="button" disabled={writing.isWriting} onClick={writeAgain}>
                Another version
              </button>
            )}
            <small className="muted">
              {written.is_by_ai
                ? 'Written by AI from your information. It can make mistakes, so check every fact before you post.'
                : 'Put together from your own information, without AI. Read it before you post.'}
            </small>
          </div>
        )}
      </Step>

      <Step number={2} title="Picture or video">
        <Files files={files} onChange={setFiles} />
      </Step>

      <Step number={3} title="Where should it go?">
        {connected.length === 0 && (
          <p className="notice">
            {canConnectAccounts(account) ? (
              <>
                First connect an account on <Link to="/accounts">Accounts</Link>.
              </>
            ) : (
              'No account is connected yet. Ask a Company Admin or Social Media Manager to do it.'
            )}
          </p>
        )}
        {connected.length > 0 && (
          <fieldset className="options">
            <legend>Your connected accounts</legend>
            {connected.map(({ platform, is_mock }) => (
              <label key={platform}>
                <input
                  type="checkbox"
                  checked={platforms.includes(platform)}
                  onChange={(event) =>
                    setPlatforms(
                      event.target.checked
                        ? [...platforms, platform]
                        : platforms.filter((other) => other !== platform),
                    )
                  }
                />
                <span>{PLATFORMS[platform]}</span>
                {is_mock && <Badge kind="sample">Mock</Badge>}
              </label>
            ))}
          </fieldset>
        )}
        <ErrorMessage>{check.error}</ErrorMessage>
        {platforms.length > 0 && !text.trim() && (
          <p className="muted">Write a text to see how it will look.</p>
        )}
        <ul className="media" aria-label="Previews">
          {check.found
            .filter(({ platform }) => platforms.includes(platform))
            .map((found) => (
              <Preview
                key={found.platform}
                found={found}
                files={files}
                account={accounts.find((row) => row.platform === found.platform)}
                text={text}
                ownText={ownTexts[found.platform]}
                onOwnText={(own) => {
                  const { [found.platform]: _, ...others } = ownTexts
                  setOwnTexts(
                    own === undefined ? others : { ...others, [found.platform]: own },
                  )
                }}
              />
            ))}
        </ul>
      </Step>

      <Step number={4} title="When?">
        <fieldset className="options">
          <legend>Scheduled posts go out by themselves.</legend>
          {[
            ['now', 'Now'],
            ['later', 'On a day and time'],
          ].map(([value, name]) => (
            <label key={value}>
              <input
                type="radio"
                name="when"
                checked={when === value}
                onChange={() => setWhen(value)}
              />
              <span>{name}</span>
            </label>
          ))}
        </fieldset>
        {when === 'later' && (
          <Field
            label="Day and time"
            name="at"
            type="datetime-local"
            value={at}
            onChange={(event) => setAt(event.target.value)}
            hint={`In the time zone of your company: ${account.company.time_zone}. Look at the calendar to see your other posts.`}
          />
        )}
        <ErrorMessage>{error}</ErrorMessage>
        <div className="row">
          <button
            className="primary big"
            disabled={busy || writing.isWriting || !check.isCurrent || Boolean(check.error) || hasProblem}
          >
            {when === 'now' ? 'Post now' : 'Schedule'}
          </button>
          <small className="muted">
            With this button you also approve the post. Your name is saved with it.
          </small>
        </div>
      </Step>
    </form>
  )
}

// The topic in the address, when somebody came here from a list of topics.
function useStartIdea(parameters) {
  const [topicId, savedId] = [parameters.get('topic'), parameters.get('idea')]
  const path = topicId
    ? `/topics/${encodeURIComponent(topicId)}`
    : '/ideas/saved'
  const { data, error } = useLoad(path)
  if (!data) return { idea: null, error }
  if (topicId) return { isReady: true, idea: fromTopic(data) }
  if (!Array.isArray(data)) return { idea: null } // the address just changed
  const saved = data.find(({ id }) => String(id) === savedId)
  return {
    isReady: true,
    idea: saved ? fromSaved(saved) : null,
  }
}

export default function CreatePost() {
  const [parameters, setParameters] = useSearchParams()
  const [result, setResult] = useState(null)
  const planning = useLoad('/topics/planning')
  const accounts = useLoad('/accounts')
  const platforms = useLoad('/platforms')
  const start = useStartIdea(parameters)
  const loads = [planning, accounts, platforms]
  const today = planning.data?.today
  const wanted = parameters.get('day')
  const day = wanted && isDay(wanted) && wanted >= today ? wanted : null

  return (
    <Page title="Create post">
      <ErrorMessage>
        {start.error || loads.find((load) => load.error)?.error}
      </ErrorMessage>
      {result ? (
        <Result
          {...result}
          onAgain={() => {
            setParameters({})
            setResult(null)
          }}
        />
      ) : (
        start.isReady &&
        loads.every((load) => load.data) && (
          <Editor
            key={parameters.toString()}
            accounts={accounts.data}
            rules={platforms.data}
            today={today}
            day={day}
            startIdea={start.idea}
            onDone={(answer) => {
              setResult(answer)
              window.scrollTo(0, 0)
            }}
          />
        )
      )}
    </Page>
  )
}
