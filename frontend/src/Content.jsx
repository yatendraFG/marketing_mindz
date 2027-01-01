// The content of one topic for one platform: text, files, editing, writing again
// and approving.
import { useState } from 'react'
import { api } from './api.js'
import { isBusy, useAction, useLoad } from './hooks.js'
import {
  CONTENT_STATUS,
  contentColour,
  FIELDS,
  formatTime,
  PLATFORMS,
} from './labels.js'
import ByHand from './ByHand.jsx'
import { PostActions, PostStatus, PostText } from './Post.jsx'
import { ReviewHistory } from './Review.jsx'
import { Badge, ConfirmButton, ErrorMessage, Field, SaveForm } from './ui.jsx'

const LONG = ['caption', 'description', 'image_prompt', 'video_prompt']

const shownText = (content, field) =>
  field === 'hashtags'
    ? content.hashtags.map((name) => `#${name}`).join(' ')
    : content[field]

function Texts({ content, fields }) {
  return (
    <dl className="texts">
      {fields.map((field) => (
        <div key={field}>
          <dt>{FIELDS[field]}</dt>
          <dd>
            {shownText(content, field) || <span className="muted">Empty</span>}
          </dd>
        </div>
      ))}
    </dl>
  )
}

function Editor({ content, rules, onDone }) {
  // As it was when editing began. So a change by somebody else is noticed.
  const [start] = useState(content)
  const main = rules.fields.includes('caption') ? 'caption' : 'description'
  const hints = {
    [main]: `At most ${rules.limit.toLocaleString()} ${rules.unit}. The call to action and hashtags count too.`,
    title: `At most ${rules.title_limit} characters`,
    hashtags: 'With spaces between them',
    image_prompt: 'Describes a picture that you can make yourself',
    video_prompt: 'Describes a video that you can make yourself',
  }
  return (
    <SaveForm
      onCancel={onDone}
      onSave={async ({ hashtags, ...texts }) => {
        await api.put(`/contents/${start.id}`, {
          ...texts,
          hashtags: hashtags.split(/[\s,]+/).filter(Boolean),
          version: start.version,
        })
        onDone()
      }}
    >
      {rules.fields.map((field) => (
        <Field
          key={field}
          label={FIELDS[field]}
          name={field}
          multiline={LONG.includes(field)}
          required={false}
          maxLength={LONG.includes(field) ? 10000 : 500}
          defaultValue={shownText(start, field) ?? ''}
          hint={hints[field]}
        />
      ))}
    </SaveForm>
  )
}

function OlderTexts({ id, fields }) {
  const { data, error } = useLoad(`/contents/${id}`)
  if (!data) return <ErrorMessage>{error}</ErrorMessage>
  if (data.rewrites.length + data.reviews.length === 0) {
    return <p className="muted">None yet</p>
  }
  return (
    <>
      <ReviewHistory reviews={data.reviews} />
      {data.rewrites.length > 0 && <h2>Older texts</h2>}
      <ul className="plain history">
        {data.rewrites.toReversed().map((older) => (
          <li key={older.id}>
            <p className="text">
              <strong>Asked to change:</strong> {older.comment}
              <br />
              <small className="muted">
                {older.user_name}, {formatTime(older.created_at)}
              </small>
            </p>
            <Texts content={older} fields={fields} />
          </li>
        ))}
      </ul>
    </>
  )
}

// Which of the topic's files belong to this platform. Saved at once.
function Files({ files, chosen, canEdit, busy, endsReview, onChoose }) {
  const shown = canEdit ? files : files.filter(({ id }) => chosen.includes(id))
  if (shown.length === 0) return null
  return (
    <fieldset className="options" disabled={!canEdit || busy}>
      <legend>
        Pictures and videos
        {canEdit && endsReview && '. After a change, it needs a new review.'}
      </legend>
      {shown.map(({ id, name }) => (
        <label key={id}>
          <input
            type="checkbox"
            checked={chosen.includes(id)}
            onChange={(event) =>
              onChoose(
                event.target.checked
                  ? [...chosen, id]
                  : chosen.filter((other) => other !== id),
              )
            }
          />
          <span>{name}</span>
        </label>
      ))}
    </fieldset>
  )
}

function Messages({ title, kind, lines }) {
  if (lines.length === 0) return null
  return (
    <div className={kind}>
      <strong>{title}</strong>
      <ul>
        {lines.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </div>
  )
}

// What can happen next. Every decision is about the versions on the screen.
function Actions({ content, name, busy, change, onEdit }) {
  const [comment, setComment] = useState('')
  const { id, version, topic_version, status } = content
  const inReview = status === 'in_review'
  const canSubmit =
    status === 'draft' || (status === 'approved' && content.from_older_topic)

  const act = (path, body) =>
    change(async () => {
      await api.post(`/contents/${path}`, body)
      setComment('')
    })
  const decide = (action) =>
    act('decision', {
      contents: [{ id, version, topic_version }],
      action,
      comment,
    })

  return (
    <>
      {status !== 'failed' && (
        <Field
          label={inReview ? 'Comment' : 'What should change?'}
          multiline
          required={false}
          maxLength={2000}
          value={comment}
          onChange={(event) => setComment(event.target.value)}
          hint={
            {
              in_review: 'Needed when you ask for changes',
              revision_requested:
                'Leave it empty to let the AI follow the request above',
            }[status] || 'Needed to let the AI write it again'
          }
        />
      )}
      <div className="row">
        {canSubmit && (
          <button
            type="button"
            className="primary"
            disabled={busy || content.problems.length > 0}
            onClick={() => act(`${id}/submit`, { version })}
          >
            Send to review
          </button>
        )}
        {inReview && (
          <>
            <button
              type="button"
              className="primary"
              disabled={busy}
              onClick={() => decide('approved')}
            >
              Approve
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => decide('revision_requested')}
            >
              Ask for changes
            </button>
            <ConfirmButton
              question={`Reject and close the content for ${name}?`}
              disabled={busy}
              onConfirm={() => decide('rejected')}
            >
              Reject
            </ConfirmButton>
          </>
        )}
        <button type="button" disabled={busy} onClick={onEdit}>
          {status === 'failed' ? 'Write it yourself' : 'Edit'}
        </button>
        {!inReview && (
          <button
            type="button"
            disabled={busy}
            onClick={() => act(`${id}/rewrite`, { version, comment })}
          >
            Let the AI write it again
          </button>
        )}
        {!content.is_decided && (
          <ConfirmButton
            question={`Take away ${name}, with its text and history?`}
            disabled={busy}
            onConfirm={() =>
              change(() => api.delete(`/contents/${id}?version=${version}`))
            }
          >
            Take away
          </ConfirmButton>
        )}
      </div>
    </>
  )
}

// onChanged loads everything on the page again.
export default function Content({
  content,
  rules,
  files,
  canEdit,
  time,
  onChanged,
}) {
  const [editing, setEditing] = useState(false)
  const [showOlder, setShowOlder] = useState(false)
  const { busy, error, run } = useAction()
  const { id, version, status } = content
  // The files just chosen, shown until the page has loaded the new version.
  const [pending, setPending] = useState(null)
  const isPending = pending?.version === version
  const name = PLATFORMS[content.platform]
  // Content cannot change as long as it has a post.
  const { post } = content
  const open = canEdit && !isBusy(content) && status !== 'rejected' && !post
  const isReady = status === 'approved' && !content.from_older_topic

  const change = (action) =>
    run(async () => {
      try {
        await action()
      } finally {
        onChanged() // also shows what somebody else has changed
      }
    })
  const chooseFiles = (media_ids) => {
    setPending({ version, media_ids })
    change(async () => {
      try {
        await api.put(`/contents/${id}/media`, { version, media_ids })
      } catch (problem) {
        setPending(null)
        throw problem
      }
    })
  }

  return (
    <section className="panel" aria-label={name}>
      <div className="bar">
        <h2>{name}</h2>
        <span role="status">
          {content.is_sample && <Badge kind="sample">Sample</Badge>}{' '}
          <Badge kind={contentColour(status)}>{CONTENT_STATUS[status]}</Badge>
        </span>
      </div>
      <ErrorMessage>{error}</ErrorMessage>
      {content.error && (
        <ErrorMessage>The AI could not write it. {content.error}</ErrorMessage>
      )}
      {content.from_older_topic && (
        <p className="notice">
          The topic was changed after this was written.
          {status === 'approved' &&
            post?.status !== 'published' &&
            ' The approval does not count any more. Check the text, and send it to review again.'}
        </p>
      )}
      {content.requested_changes && (
        <p className="notice text">
          <strong>Asked to change:</strong> {content.requested_changes}
        </p>
      )}
      {editing && open ? (
        <Editor
          content={content}
          rules={rules}
          onDone={() => {
            setEditing(false)
            onChanged()
          }}
        />
      ) : (
        <>
          <Messages
            title="Cannot be posted like this"
            kind="message error"
            lines={content.problems}
          />
          <Messages
            title="Please check"
            kind="notice"
            lines={content.warnings}
          />
          {content.is_sample !== null && (
            <>
              <Texts content={content} fields={rules.fields} />
              <p>
                <small className="muted">
                  Length: {content.length.toLocaleString()} of{' '}
                  {rules.limit.toLocaleString()}
                </small>
              </p>
            </>
          )}
          {content.is_sample !== null && (
            <Files
              files={files}
              chosen={(isPending ? pending : content).media_ids}
              canEdit={open}
              endsReview={status === 'in_review' || status === 'approved'}
              busy={busy || isPending}
              onChoose={chooseFiles}
            />
          )}
          {(post || (isReady && canEdit)) && (
            <section className="post" aria-label="Publishing">
              <h3>Publishing</h3>
              {post && (
                <>
                  <p role="status">
                    <PostStatus post={post} />
                  </p>
                  <PostText post={post} />
                </>
              )}
              <PostActions
                content={content}
                post={post}
                day={content.planned_on}
                time={time}
                onChanged={onChanged}
              />
              {post && <ByHand post={post} onChanged={onChanged} />}
            </section>
          )}
          {open && (
            <Actions
              content={content}
              name={name}
              busy={busy}
              change={change}
              onEdit={() => setEditing(true)}
            />
          )}
          {content.is_sample !== null && (
            <details onToggle={(event) => setShowOlder(event.target.open)}>
              <summary>Older texts and history</summary>
              {showOlder && (
                <OlderTexts key={version} id={id} fields={rules.fields} />
              )}
            </details>
          )}
        </>
      )}
    </section>
  )
}
