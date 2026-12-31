// The company's accounts on the social platforms.
import { useState } from 'react'
import { api } from '../api.js'
import { canConnectAccounts, useAccount, useAction, useLoad } from '../hooks.js'
import { formatTime, PLATFORMS } from '../labels.js'
import { Badge, ConfirmButton, ErrorMessage, Field, Page, SaveForm } from '../ui.jsx'

function Platform({ row, canEdit, onChanged }) {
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
  return (
    <li aria-label={name}>
      <div className="text">
        <div className="bar">
          <strong>{name}</strong>
          <span role="status">
            {row.is_connected && row.is_mock && <Badge kind="sample">Mock</Badge>}{' '}
            <Badge kind={row.is_connected ? 'good' : 'neutral'}>
              {row.is_connected ? 'Connected' : 'Not connected'}
            </Badge>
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
        <ErrorMessage>{error}</ErrorMessage>
        {connecting && (
          <SaveForm
            onCancel={() => setConnecting(false)}
            onSave={async (values) => {
              await api.post(`/accounts/${row.platform}/connect`, values)
              setConnecting(false)
              onChanged()
            }}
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
        {canEdit && !connecting && (
          <div className="row">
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
              <button type="button" onClick={() => setConnecting(true)}>
                {row.name ? 'Connect again' : 'Connect'}
              </button>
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
  return (
    <Page title="Social accounts">
      <p className="notice">
        <Badge kind="sample">Mock</Badge>
        Real accounts cannot be connected yet. A mock account lets you try out
        scheduling and publishing, and nothing is posted anywhere.
      </p>
      <ErrorMessage>{error}</ErrorMessage>
      <ul className="list" aria-label="Platforms">
        {data?.map((row) => (
          <Platform
            key={row.platform}
            row={row}
            canEdit={canEdit}
            onChanged={reload}
          />
        ))}
      </ul>
    </Page>
  )
}
