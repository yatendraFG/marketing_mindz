// For people without a connected account: they post it themselves in their own browser.
import { useState } from 'react'
import { api } from './api.js'
import { canPublish, useAccount, useAction } from './hooks.js'
import { PLATFORMS } from './labels.js'
import { ConfirmButton, ErrorMessage, Field } from './ui.jsx'

const ADDRESSES = {
  facebook: 'https://www.facebook.com/',
  instagram: 'https://www.instagram.com/',
}

// A real post that still goes out by itself would be there twice. See publishing.py.
const isPossible = ({ platform, status, is_mock }) =>
  platform in ADDRESSES &&
  (is_mock
    ? ['scheduled', 'failed', 'missed', 'published']
    : ['failed', 'missed']
  ).includes(status)

export default function ByHand({ post, onChanged }) {
  const { account } = useAccount()
  const [found, setFound] = useState(null)
  const [copied, setCopied] = useState(null) // true, or false when it did not work
  const { busy, error, run } = useAction()
  if (!canPublish(account)) return null
  const name = PLATFORMS[post.platform]
  if (post.is_by_hand)
    return (
      <>
        <ErrorMessage>{error}</ErrorMessage>
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            run(async () =>
              onChanged(
                await api.post(`/posts/${post.id}/not-by-hand`, { version: post.version }),
              ),
            )
          }
        >
          It is not on {name} yet
        </button>
      </>
    )
  if (!isPossible(post)) return null

  const copy = () =>
    Promise.resolve(navigator.clipboard?.writeText(found.text))
      .then(() => setCopied(Boolean(navigator.clipboard)))
      .catch(() => setCopied(false))
  const say = () =>
    run(async () => {
      try {
        const done = await api.post(`/posts/${post.id}/by-hand`, {
          version: found.version,
        })
        setFound(null)
        onChanged(done)
      } catch (problem) {
        setFound(null) // somebody changed it, so the text may be old
        throw problem
      }
    })

  if (!found)
    return (
      <>
        <ErrorMessage>{error}</ErrorMessage>
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            run(async () => {
              setCopied(null)
              setFound(await api.get(`/posts/${post.id}/by-hand`))
            })
          }
        >
          Post on {name} myself
        </button>
      </>
    )
  return (
    <section className="by-hand" aria-label={`Post on ${name} myself`}>
      {post.is_uncertain && (
        <p className="notice">
          It may have been posted already. Look at {name} first.
        </p>
      )}
      <p className="notice">
        MarketMind does not post it for you here. You post it on {name} yourself.
      </p>
      <ol>
        {found.files.length > 0 && (
          <li>
            Save the files:{' '}
            {found.files.map((file) => (
              <a key={file.id} href={`/api/media/${file.id}/file`} download={file.name}>
                {file.name}
              </a>
            ))}
          </li>
        )}
        <li>
          Copy the text and open {name}. Go to your business page there.
          <div className="row">
            <a
              className="button primary"
              href={ADDRESSES[post.platform]}
              target="_blank"
              rel="noreferrer"
              onClick={copy}
            >
              Copy text and open {name}
            </a>
          </div>
        </li>
        <li>Paste the text there, add the files, and post it.</li>
        <li>
          When you see your post on {name}, come back and press “I have posted it on{' '}
          {name}”. Then it does not go out again.
        </li>
      </ol>
      {copied === true && <p role="status">The text is copied.</p>}
      {copied === false && (
        <p className="notice">Your browser did not copy the text. Copy it from here.</p>
      )}
      <Field label="Text to copy" multiline rows={5} readOnly value={found.text} />
      <ErrorMessage>{error}</ErrorMessage>
      <div className="row">
        <ConfirmButton
          question={`Can you see the post on ${name}?`}
          disabled={busy}
          onConfirm={say}
        >
          I have posted it on {name}
        </ConfirmButton>
        <button type="button" disabled={busy} onClick={() => setFound(null)}>
          Back
        </button>
      </div>
    </section>
  )
}
