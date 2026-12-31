import { useState } from 'react'
import { api } from '../api.js'
import { useAccount, useAction, useLoad } from '../hooks.js'
import { formatTime, PERMISSIONS, ROLES } from '../labels.js'
import {
  ConfirmButton,
  ErrorMessage,
  Field,
  Options,
  Page,
  SecretLink,
} from '../ui.jsx'

function Members({ members, busy, change }) {
  const { user } = useAccount().account
  return (
    <div className="table">
      <table>
        <thead>
          <tr>
            <th>Name</th>
            <th>Email</th>
            <th>Role</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {members.map((member) => {
            const isYou = member.id === user.id
            return (
              <tr key={member.id}>
                <td>
                  {member.full_name}
                  {isYou && ' (you)'}
                </td>
                <td>{member.email}</td>
                <td>
                  {isYou ? (
                    ROLES[member.role]
                  ) : (
                    <select
                      aria-label={`Role of ${member.full_name}`}
                      value={member.role}
                      disabled={busy}
                      onChange={(event) =>
                        change.role(member, event.target.value)
                      }
                    >
                      <Options labels={ROLES} />
                    </select>
                  )}
                </td>
                <td className="actions">
                  {!isYou && member.role !== 'company_admin' && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => change.resetLink(member)}
                    >
                      Reset link
                    </button>
                  )}
                  {!isYou && (
                    <ConfirmButton
                      question={`Remove ${member.full_name}?`}
                      disabled={busy}
                      onConfirm={() => change.remove(member)}
                    >
                      Remove
                    </ConfirmButton>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function RoleOverview() {
  const { data, error } = useLoad('/team/roles')
  return (
    <details className="panel">
      <summary>What each role may do</summary>
      <ErrorMessage>{error}</ErrorMessage>
      {data && (
        <div className="table">
          <table>
            <thead>
              <tr>
                <th>Work</th>
                {Object.entries(ROLES).map(([role, name]) => (
                  <th key={role}>{name}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Object.entries(PERMISSIONS).map(([permission, name]) => (
                <tr key={permission}>
                  <th scope="row">{name}</th>
                  {Object.entries(ROLES).map(([role, roleName]) => (
                    <td key={role} data-label={roleName}>
                      {data[role].includes(permission) ? (
                        'Yes'
                      ) : (
                        <span className="muted">No</span>
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </details>
  )
}

export default function Team() {
  const members = useLoad('/team')
  const invitations = useLoad('/team/invitations')
  const { busy, error, run } = useAction()
  const [link, setLink] = useState(null)

  // Reloads even after an error, so the page never shows an old state.
  const update = (action) => {
    setLink(null)
    run(async () => {
      try {
        await action()
      } finally {
        members.reload()
        invitations.reload()
      }
    })
  }

  const change = {
    role: (member, role) =>
      update(() => api.patch(`/team/${member.id}`, { role })),
    remove: (member) => update(() => api.delete(`/team/${member.id}`)),
    resetLink: (member) =>
      update(async () => {
        const created = await api.post(`/team/${member.id}/reset-link`)
        setLink({ title: `Password reset link for ${member.email}`, ...created })
      }),
  }

  function invite(element) {
    const data = Object.fromEntries(new FormData(element))
    update(async () => {
      const created = await api.post('/team/invitations', data)
      setLink({ title: `Invitation link for ${data.email}`, ...created })
      element.reset()
    })
  }

  return (
    <Page title="Team">
      <ErrorMessage>{error || members.error || invitations.error}</ErrorMessage>
      {link && <SecretLink key={link.url} title={link.title} link={link} />}

      <h2>Invite someone</h2>
      <form
        className="panel inline"
        onSubmit={(event) => {
          event.preventDefault()
          invite(event.target)
        }}
      >
        <Field label="Email" name="email" type="email" autoComplete="off" />
        <Field label="Role" name="role" options defaultValue="viewer">
          <Options labels={ROLES} />
        </Field>
        <button className="primary" disabled={busy}>
          Create link
        </button>
      </form>

      {invitations.data?.length > 0 && (
        <>
          <h2>Open invitations</h2>
          <ul className="list">
            {invitations.data.map((invitation) => (
              <li key={invitation.id}>
                <span>
                  {invitation.email}, {ROLES[invitation.role]}
                  <br />
                  <small className="muted">
                    Valid until {formatTime(invitation.expires_at)}
                  </small>
                </span>
                <button
                  type="button"
                  disabled={busy}
                  aria-label={`Cancel the invitation for ${invitation.email}`}
                  onClick={() =>
                    update(() =>
                      api.delete(`/team/invitations/${invitation.id}`),
                    )
                  }
                >
                  Cancel
                </button>
              </li>
            ))}
          </ul>
        </>
      )}

      <h2>Members</h2>
      {members.data && (
        <Members members={members.data} busy={busy} change={change} />
      )}
      <RoleOverview />
    </Page>
  )
}
