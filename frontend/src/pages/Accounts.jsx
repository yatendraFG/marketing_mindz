// The company's accounts on the social platforms.
import { useState } from 'react'
import { api } from '../api.js'
import BufferSignIn from '../BufferSignIn.jsx'
import { canConnectAccounts, useAccount, useAction, useLoad } from '../hooks.js'
import { formatTime, PLATFORMS } from '../labels.js'
import { Badge, ConfirmButton, ErrorMessage, Field, Page, SaveForm } from '../ui.jsx'

// The real accounts that are connected at Buffer. One of them is chosen.
function Channels({ platform, onCancel, onSave }) {
  const { data, error } = useLoad(`/accounts/${platform}/channels`)
  const name = PLATFORMS[platform]
  const usable = data?.filter((channel) => !channel.problem)
  return (
    <>
      <ErrorMessage>{error}</ErrorMessage>
      {!data && !error && <p role="status">Looking for your accounts…</p>}
      {data?.length === 0 && (
        <p className="notice">
          There is no {name} account in Buffer yet. Connect it there first, then come
          back.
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
          <a
            className="button"
            href="https://publish.buffer.com/channels/connect"
            target="_blank"
            rel="noreferrer"
          >
            Open Buffer
          </a>
          <button type="button" onClick={onCancel}>
            Cancel
          </button>
        </div>
      )}
    </>
  )
}

// canBeReal: false while nobody of the company is signed in to Buffer.
function Platform({ row, canEdit, canBeReal, onChanged }) {
  const [connecting, setConnecting] = useState(false)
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
    <li aria-label={name}>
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
          <p className="muted">Sign in to Buffer first, to connect {name}.</p>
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
  const canBeReal = ['key', 'signed_in'].includes(buffer.data?.state)
  const real = (data ?? [])
    .filter((row) => row.can_be_real)
    .map((row) => PLATFORMS[row.platform])
  return (
    <Page title="Social accounts">
      {real.length > 0 && (
        <p className="notice">
          {real.join(' and ')}: you sign in on buffer.com, and choose the account here.
          MarketMind uses the Buffer API and never sees your password. Posts on a real
          account are public.
        </p>
      )}
      {real.length > 0 && buffer.data && (
        <BufferSignIn
          status={buffer.data}
          canEdit={canEdit}
          onChanged={() => {
            buffer.reload()
            reload()
          }}
        />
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
      <ErrorMessage>{error ?? buffer.error}</ErrorMessage>
      <ul className="list" aria-label="Platforms">
        {data?.map((row) => (
          <Platform
            key={row.platform}
            row={row}
            canEdit={canEdit}
            canBeReal={canBeReal}
            onChanged={reload}
          />
        ))}
      </ul>
    </Page>
  )
}
