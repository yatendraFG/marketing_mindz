// The company's accounts on the social platforms.
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { api } from '../api.js'
import BufferSignIn from '../BufferSignIn.jsx'
import FacebookSignIn from '../FacebookSignIn.jsx'
import { canConnectAccounts, useAccount, useAction, useLoad } from '../hooks.js'
import { formatTime, PLATFORMS } from '../labels.js'
import PlatformMark from '../PlatformMark.jsx'
import { Badge, ConfirmButton, ErrorMessage, Field, Page, SaveForm } from '../ui.jsx'

// The most important ones first.
const ORDER = ['facebook', 'instagram', 'linkedin', 'youtube', 'x', 'pinterest']

// The real accounts to choose from: of Buffer, of the person's Facebook, or both.
function Channels({ platform, hasBuffer, onCancel, onSave }) {
  const { data, error } = useLoad(`/accounts/${platform}/channels`)
  const name = PLATFORMS[platform]
  const usable = data?.filter((channel) => !channel.problem)
  return (
    <>
      <ErrorMessage>{error}</ErrorMessage>
      {!data && !error && <p role="status">Looking for your accounts…</p>}
      {data?.length === 0 && (
        <p className="notice">
          {hasBuffer
            ? `There is no ${name} account in Buffer yet. Connect it there first, then come back.`
            : 'Facebook showed no Page. Sign in to Facebook again, and choose the Page that MarketMind may use. You need a role on that Page.'}
        </p>
      )}
      {data
        ?.filter((channel) => channel.problem)
        .map((channel) => (
          <p className="notice" key={channel.id}>
            {channel.name} ({channel.kind}): {channel.problem}
          </p>
        ))}
      {usable?.length > 0 ? (
        <SaveForm onCancel={onCancel} onSave={onSave}>
          <Field label={`Your ${name} account`} name="channel_id" options>
            {usable.map((channel) => (
              <option key={channel.id} value={channel.id}>
                {channel.name} ({channel.kind})
              </option>
            ))}
          </Field>
        </SaveForm>
      ) : (
        <div className="row">
          {hasBuffer && (
            <a
              className="button"
              href="https://publish.buffer.com/channels/connect"
              target="_blank"
              rel="noreferrer"
            >
              Open Buffer
            </a>
          )}
          <button type="button" onClick={onCancel}>
            Cancel
          </button>
        </div>
      )}
    </>
  )
}

// canBeReal: false while nobody of the company is signed in where it is needed.
function Platform({ row, canEdit, canBeReal, hasBuffer, signInFirst, isOpen, onChanged }) {
  const [connecting, setConnecting] = useState(isOpen)
  const { busy, error, run } = useAction()
  const name = PLATFORMS[row.platform]
  const disconnect = () =>
    run(async () => {
      try {
        await api.post(`/accounts/${row.platform}/disconnect`, {
          version: row.version,
        })
      } finally {
        onChanged()
      }
    })
  const waiting = row.scheduled_posts
  const connect = async (values) => {
    await api.post(`/accounts/${row.platform}/connect`, values)
    setConnecting(false)
    onChanged()
  }
  return (
    <li aria-label={name} className={row.is_connected ? 'on' : undefined}>
      <PlatformMark platform={row.platform} />
      <div className="text">
        <div className="bar">
          <strong>{name}</strong>
          <span role="status">
            {row.is_connected && row.is_mock && <Badge kind="sample">Mock</Badge>}{' '}
            <Badge kind={row.is_connected ? 'good' : 'neutral'}>
              {row.is_connected ? 'Connected' : 'Not connected'}
            </Badge>{' '}
            {row.is_connected && !row.is_mock && <Badge kind="good">Real</Badge>}
          </span>
        </div>
        {row.name && (
          <p>
            {row.name}{' '}
            <small className="muted">
              Connected by {row.connected_by}, {formatTime(row.connected_at)}
            </small>
          </p>
        )}
        {!row.is_connected && waiting > 0 && (
          <p className="notice">
            {waiting} planned {waiting === 1 ? 'post' : 'posts'} will fail, unless you
            connect it again in time.
          </p>
        )}
        {row.is_connected && row.is_mock && row.can_be_real && (
          <p className="notice">
            This is only a mock: nothing is posted on {name}. Connect your real account
            to post there.
          </p>
        )}
        <ErrorMessage>{error}</ErrorMessage>
        {connecting && row.can_be_real && (
          <Channels
            platform={row.platform}
            hasBuffer={hasBuffer}
            onCancel={() => setConnecting(false)}
            onSave={connect}
          />
        )}
        {connecting && !row.can_be_real && (
          <SaveForm
            onCancel={() => setConnecting(false)}
            onSave={connect}
          >
            <Field
              label="Name of the mock account"
              name="name"
              maxLength={200}
              defaultValue={row.name ?? ''}
              hint="Any name. Never type a password here."
            />
          </SaveForm>
        )}
        {canEdit && !connecting && row.can_be_real && !canBeReal && !row.is_connected && (
          <p className="muted">{signInFirst}</p>
        )}
        {canEdit && !connecting && (
          <div className="row">
            {row.is_connected && row.is_mock && row.can_be_real && canBeReal && (
              <button
                type="button"
                className="primary"
                onClick={() => setConnecting(true)}
              >
                Connect real account
              </button>
            )}
            {row.is_connected ? (
              <ConfirmButton
                question={
                  waiting > 0
                    ? `Disconnect it? ${waiting} planned ${waiting === 1 ? 'post' : 'posts'} will fail.`
                    : 'Disconnect it?'
                }
                disabled={busy}
                onConfirm={disconnect}
              >
                Disconnect
              </ConfirmButton>
            ) : (
              (canBeReal || !row.can_be_real) && (
                <button type="button" onClick={() => setConnecting(true)}>
                  {row.name ? 'Connect again' : 'Connect'}
                </button>
              )
            )}
          </div>
        )}
      </div>
    </li>
  )
}

export default function Accounts() {
  const canEdit = canConnectAccounts(useAccount().account)
  const { data, error, reload } = useLoad('/accounts')
  const buffer = useLoad('/accounts/buffer')
  const meta = useLoad('/accounts/meta')
  const result = useSearchParams()[0].get('facebook')
  const hasBuffer = ['key', 'signed_in'].includes(buffer.data?.state)
  const hasFacebook = meta.data?.state === 'signed_in'
  const offersFacebook = Boolean(meta.data) && meta.data.state !== 'not_offered'
  const reloadAll = () => {
    buffer.reload()
    meta.reload()
    reload()
  }
  const real = (data ?? [])
    .filter((row) => row.can_be_real)
    .map((row) => PLATFORMS[row.platform])
  return (
    <Page title="Social accounts">
      {data && (
        <p className="muted">
          {data.filter((row) => row.is_connected).length} of {data.length} connected
        </p>
      )}
      {real.length > 0 && (
        <p>
          {real.join(' and ')}: you sign in on{' '}
          {offersFacebook ? 'the website of the platform or on buffer.com' : 'buffer.com'},
          and choose the account here. MarketMind never sees your password. Posts on a
          real account are public.
        </p>
      )}
      {meta.data && (
        <FacebookSignIn
          status={meta.data}
          result={result}
          canEdit={canEdit}
          onChanged={reloadAll}
        />
      )}
      {real.length > 0 &&
        buffer.data &&
        meta.data &&
        !(offersFacebook && buffer.data.state === 'not_offered') && (
          <BufferSignIn status={buffer.data} canEdit={canEdit} onChanged={reloadAll} />
        )}
      {data?.some((row) => !row.can_be_real) && (
        <p className="notice">
          <Badge kind="sample">Mock</Badge>
          {real.length > 0
            ? 'The other platforms cannot be connected for real yet.'
            : 'Real accounts cannot be connected yet.'}{' '}
          A mock account lets you try out scheduling and publishing, and nothing is
          posted anywhere.
        </p>
      )}
      <ErrorMessage>{error ?? buffer.error ?? meta.error}</ErrorMessage>
      <ul className="list accounts" aria-label="Platforms">
        {buffer.data &&
          meta.data &&
          data
            ?.toSorted((a, b) => ORDER.indexOf(a.platform) - ORDER.indexOf(b.platform))
            .map((row) => {
            const isFacebook = row.platform === 'facebook'
            const isReady = isFacebook && hasFacebook
            return (
              <Platform
                key={row.platform}
                row={row}
                canEdit={canEdit}
                canBeReal={hasBuffer || isReady}
                hasBuffer={hasBuffer}
                signInFirst={
                  isFacebook && offersFacebook
                    ? 'Press “Connect Facebook” above first.'
                    : `Sign in to Buffer first, to connect ${PLATFORMS[row.platform]}.`
                }
                isOpen={
                  isReady && canEdit && result === 'done' && (!row.is_connected || row.is_mock)
                }
                onChanged={reload}
              />
            )
          })}
      </ul>
    </Page>
  )
}
