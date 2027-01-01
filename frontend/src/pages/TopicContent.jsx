// Platforms, files and content of one topic.
import { useState } from 'react'
import { Trash2 } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { api } from '../api.js'
import Content from '../Content.jsx'
import { formatDate } from '../dates.js'
import {
  canEditContent,
  isBusy,
  useAccount,
  useAction,
  useLoad,
  isBusyPost,
  usePolling,
} from '../hooks.js'
import { formatSize, PLATFORMS } from '../labels.js'
import { TopicStatus } from '../Topic.jsx'
import { ConfirmButton, ErrorMessage, Page } from '../ui.jsx'
import Upload from '../Upload.jsx'

function ChoosePlatforms({ topic, taken, onChosen }) {
  // What the topic suggests is ticked already, until a platform was chosen.
  const [chosen, setChosen] = useState(
    topic.platform && taken.length === 0 ? [topic.platform] : [],
  )
  const { busy, error, run } = useAction()
  const free = Object.keys(PLATFORMS).filter((name) => !taken.includes(name))
  if (free.length === 0) return null

  const start = () =>
    run(async () => {
      await api.post(`/topics/${topic.id}/contents`, {
        version: topic.version,
        platforms: chosen,
      })
      setChosen([])
      onChosen()
    })

  return (
    <section className="panel" aria-label="Platforms">
      <h2>{taken.length > 0 ? 'More platforms' : 'Choose platforms'}</h2>
      <fieldset className="options" disabled={busy}>
        <legend>The AI writes a separate text for each one.</legend>
        {free.map((name) => (
          <label key={name}>
            <input
              type="checkbox"
              checked={chosen.includes(name)}
              onChange={(event) =>
                setChosen(
                  event.target.checked
                    ? [...chosen, name]
                    : chosen.filter((other) => other !== name),
                )
              }
            />
            <span>{PLATFORMS[name]}</span>
          </label>
        ))}
      </fieldset>
      <ErrorMessage>{error}</ErrorMessage>
      <button
        type="button"
        className="primary"
        disabled={busy || chosen.length === 0}
        onClick={start}
      >
        Write content
      </button>
    </section>
  )
}

function Files({ topicId, files, canEdit, onChanged }) {
  const { busy, error, run } = useAction()
  if (!canEdit && files.length === 0) return null
  const remove = (id) =>
    run(async () => {
      try {
        await api.delete(`/media/${id}`)
      } finally {
        onChanged()
      }
    })
  return (
    <section aria-label="Files">
      <h2>Pictures and videos</h2>
      {canEdit && (
        <Upload
          title="Add pictures and videos"
          hint="JPG or PNG up to 10 MB, MP4 up to 100 MB. Then choose them at each platform."
          limits={{ jpg: 10, jpeg: 10, png: 10, mp4: 100 }}
          path={`/topics/${topicId}/media`}
          onUploaded={onChanged}
        />
      )}
      <ErrorMessage>{error}</ErrorMessage>
      <ul className="media">
        {files.map(({ id, name, kind, size }) => (
          <li key={id}>
            {kind === 'mp4' ? (
              <video controls preload="metadata" src={`/api/media/${id}/file`} />
            ) : (
              <img src={`/api/media/${id}/file`} alt="" loading="lazy" />
            )}
            <div className="bar">
              <span className="grow">
                <a href={`/api/media/${id}/file`} download={name}>
                  {name}
                </a>
                <br />
                <small className="muted">{formatSize(size)}</small>
              </span>
              {canEdit && (
                <ConfirmButton
                  icon={Trash2}
                  question="Remove for good?"
                  disabled={busy}
                  onConfirm={() => remove(id)}
                >
                  {`Remove ${name}`}
                </ConfirmButton>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

function TopicContentOf({ id }) {
  const canEdit = canEditContent(useAccount().account)
  const topic = useLoad(`/topics/${id}`)
  const contents = useLoad(`/topics/${id}/contents`)
  const media = useLoad(`/topics/${id}/media`)
  const platforms = useLoad('/platforms')
  usePolling(
    Boolean(contents.error) || Boolean(contents.data?.some((c) => isBusy(c) || isBusyPost(c.post))),
    contents.reload,
  )
  const loads = [topic, contents, media, platforms]
  const error = loads.find((load) => load.error)?.error
  const ready = loads.every((load) => load.data)
  const reload = () => {
    topic.reload()
    contents.reload()
    media.reload()
  }

  return (
    <Page title={topic.data ? `Content: ${topic.data.title}` : 'Content'}>
      <p>
        <Link
          to={topic.data ? `/content?day=${topic.data.planned_on}` : '/content'}
        >
          Back to all content
        </Link>
      </p>
      <ErrorMessage>{error}</ErrorMessage>
      {ready && (
        <>
          <p>
            <TopicStatus status={topic.data.status} />{' '}
            <span className="muted">{formatDate(topic.data.planned_on)}.</span>{' '}
            <Link to={`/topics/${id}`}>Read the topic</Link>
          </p>
          {topic.data.status !== 'approved' && (
            <p className="notice">
              The AI only writes content for approved topics. Approve this topic
              first.
            </p>
          )}
          {contents.data.some((content) => content.is_sample) && (
            <p className="notice">
              Texts with the label “Sample” are not real. They only show what
              content will look like once the real AI is connected.
            </p>
          )}
          {canEdit && topic.data.status === 'approved' && (
            <ChoosePlatforms
              topic={topic.data}
              taken={contents.data.map(({ platform }) => platform)}
              onChosen={reload}
            />
          )}
          {!canEdit && contents.data.length === 0 && (
            <p className="muted">No platforms were chosen yet.</p>
          )}
          <Files
            topicId={id}
            files={media.data}
            canEdit={canEdit}
            onChanged={reload}
          />
          {contents.data.length > 0 && <h2>Content</h2>}
          {contents.data.map((content) => (
            <Content
              key={content.id}
              content={content}
              rules={platforms.data.find(
                ({ platform }) => platform === content.platform,
              )}
              files={media.data}
              canEdit={canEdit}
              time={topic.data.planned_time}
              onChanged={reload}
            />
          ))}
        </>
      )}
    </Page>
  )
}

export default function TopicContent() {
  const { id } = useParams()
  return <TopicContentOf key={id} id={id} />
}
