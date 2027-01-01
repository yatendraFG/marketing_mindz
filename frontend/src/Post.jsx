// Publishing one piece of content: its state, and what people can decide.
import { useState } from 'react'
import { Link } from 'react-router'
import { api } from './api.js'
import ByHand from './ByHand.jsx'
import { formatLocalTime } from './dates.js'
import { canPublish, useAccount, useAction } from './hooks.js'
import { PLATFORMS, POST_STATUS, postColour } from './labels.js'
import { Badge, ConfirmButton, ErrorMessage, Field } from './ui.jsx'

export function PostStatus({ post }) {
  return (
    <>
      {post.is_mock && <Badge kind="sample">Mock</Badge>}{' '}
      <Badge kind={postColour(post.status)}>{POST_STATUS[post.status]}</Badge>
    </>
  )
}

// What happened, in words. Never says that a mock was really posted.
export function PostText({ post }) {
  const done = post.status === 'published'
  return (
    <>
      <p>
        {done ? 'Published' : 'Planned for'}{' '}
        {formatLocalTime(done ? post.published_local : post.local_time)}, account “
        {post.account_name}”.
        {post.is_by_hand && ' A person posted it themselves and said so here.'}
        {done && post.is_mock && ' This was a mock: nothing was really posted.'}
        {done && post.url && (
          <>
            {' '}
            <a href={post.url} target="_blank" rel="noreferrer">
              Open the post
            </a>
          </>
        )}
      </p>
      {post.error && post.status !== 'cancelled' && (
        <p className={post.status === 'scheduled' ? 'notice' : 'message error'}>
          {post.error}
          {post.status === 'scheduled' && ' It is tried again soon.'}
        </p>
      )}
    </>
  )
}

// post is the one that is planned. Without it, this plans the first one.
export function PostActions({ content, post, day, time, onChanged }) {
  const { account } = useAccount()
  const [choosing, setChoosing] = useState(false)
  const { busy, error, run } = useAction()
  if (!canPublish(account)) return null
  if (post && !['scheduled', 'failed', 'missed'].includes(post.status)) return null

  const change = (action) =>
    run(async () => {
      try {
        await action()
        setChoosing(false)
      } finally {
        onChanged() // also shows what somebody else has changed
      }
    })
  const plan = (at) =>
    change(() =>
      post
        ? api.put(`/posts/${post.id}`, { version: post.version, at })
        : api.post(`/contents/${content.id}/post`, {
            version: content.version,
            at,
          }),
    )
  const question = post?.is_uncertain
    ? 'It may have been posted already. Did you look at the platform, and is it not there?'
    : 'Publish it now?'

  return (
    <>
      <ErrorMessage>{error}</ErrorMessage>
      {choosing ? (
        <form
          onSubmit={(event) => {
            event.preventDefault()
            plan(new FormData(event.target).get('at'))
          }}
        >
          <Field
            label="Day and time"
            name="at"
            type="datetime-local"
            defaultValue={post ? post.local_time.slice(0, 16) : `${day}T${time?.slice(0, 5) || '10:00'}`}
            hint={`In the time zone of your company: ${account.company.time_zone}`}
          />
          {post?.is_uncertain && (
            <p className="notice">
              It may have been posted already. Look at the platform first.
            </p>
          )}
          <div className="row">
            <button className="primary" disabled={busy}>
              Schedule
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => setChoosing(false)}
            >
              Back
            </button>
          </div>
        </form>
      ) : (
        <div className="row">
          <button type="button" disabled={busy} onClick={() => setChoosing(true)}>
            {post ? 'Another time' : 'Schedule…'}
          </button>
          <ConfirmButton
            question={question}
            disabled={busy}
            onConfirm={() => plan(null)}
          >
            {post && post.status !== 'scheduled' ? 'Try again now' : 'Publish now'}
          </ConfirmButton>
          {post && (
            <ConfirmButton
              question="Cancel this post? The content stays approved."
              disabled={busy}
              onConfirm={() =>
                change(() =>
                  api.post(`/posts/${post.id}/cancel`, { version: post.version }),
                )
              }
            >
              Cancel post
            </ConfirmButton>
          )}
        </div>
      )}
    </>
  )
}

export function PostRow({ post, onChanged }) {
  return (
    <li aria-label={`${post.topic_title}, ${PLATFORMS[post.platform]}`}>
      <div className="text">
        <div className="bar">
          <Link to={`/content/${post.topic_id}`}>
            {post.topic_title}, {PLATFORMS[post.platform]}
          </Link>
          <span role="status">
            <PostStatus post={post} />
          </span>
        </div>
        <PostText post={post} />
        {post.status === 'published' && (
          <details>
            <summary>What was posted</summary>
            {post.title && <p className="text">{post.title}</p>}
            <p className="text">{post.text}</p>
            {post.files.length > 0 && (
              <small className="muted">{post.files.join(', ')}</small>
            )}
          </details>
        )}
        <PostActions post={post} onChanged={onChanged} />
        <ByHand post={post} onChanged={onChanged} />
      </div>
    </li>
  )
}
