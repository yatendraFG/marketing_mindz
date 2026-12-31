import { Link } from 'react-router'
import { useAccount } from '../hooks.js'
import { ROLES } from '../labels.js'
import { Page } from '../ui.jsx'

export default function Home() {
  const { user, company, role } = useAccount().account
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
