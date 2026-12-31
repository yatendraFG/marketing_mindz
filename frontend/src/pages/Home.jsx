import { Link } from 'react-router'
import { canEditProfile, useAccount, useLoad } from '../hooks.js'
import { MISSING, ROLES } from '../labels.js'
import { ErrorMessage, Page } from '../ui.jsx'

function MissingList({ title, names }) {
  if (names.length === 0) return null
  return (
    <>
      <h3>{title}</h3>
      <ul>
        {names.map((name) => (
          <li key={name}>
            <Link to={name.startsWith('brand_') ? '/brand' : '/profile'}>
              {MISSING[name]}
            </Link>
          </li>
        ))}
      </ul>
    </>
  )
}

function ProfileProgress({ canEdit }) {
  const { data, error } = useLoad('/profile/missing')
  if (!data) return <ErrorMessage>{error}</ErrorMessage>
  const { required, recommended } = data
  const complete = required.length + recommended.length === 0
  return (
    <section aria-label="Your company's information">
      <h2>Your company&apos;s information</h2>
      {complete ? (
        <p>Everything is filled in.</p>
      ) : (
        <p className="muted">
          {canEdit
            ? 'Some information is still missing. You can add it at any time.'
            : 'Some information is still missing. A Company Admin or Marketing Manager can add it.'}
        </p>
      )}
      <MissingList title="Needed before the AI can start" names={required} />
      <MissingList title="Makes the results better" names={recommended} />
    </section>
  )
}

export default function Home() {
  const { account } = useAccount()
  const { user, company, role } = account
  return (
    <Page title={`Welcome, ${user.full_name}`}>
      <dl className="facts">
        {company && (
          <>
            <dt>Company</dt>
            <dd>{company.name}</dd>
          </>
        )}
        <dt>Your role</dt>
        <dd>{user.is_super_admin ? 'Super Admin' : ROLES[role]}</dd>
      </dl>
      {company && <ProfileProgress canEdit={canEditProfile(account)} />}
      {role === 'company_admin' && (
        <p>
          <Link to="/team">Invite your team</Link>
        </p>
      )}
      {user.is_super_admin && (
        <p>
          <Link to="/companies">Manage companies</Link>
        </p>
      )}
    </Page>
  )
}
