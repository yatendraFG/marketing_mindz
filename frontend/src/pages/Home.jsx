import {
  Building2,
  CircleAlert,
  CircleDashed,
  Search,
  Upload,
  UserPlus,
} from 'lucide-react'
import { Link } from 'react-router'
import Dashboard from '../Dashboard.jsx'
import { canEditProfile, useAccount, useLoad } from '../hooks.js'
import { MISSING, ROLES } from '../labels.js'
import { ErrorMessage, Page } from '../ui.jsx'

const pageOf = (name) => (name.startsWith('brand_') ? '/brand' : '/profile')

function MissingList({ title, names, icon: Icon, canEdit }) {
  if (names.length === 0) return null
  return (
    <>
      <h3>{title}</h3>
      <ul className="tasks">
        {names.map((name) => (
          <li key={name}>
            <Icon />
            <span className="grow">{MISSING[name]}</span>
            <Link
              className="button"
              to={pageOf(name)}
              aria-label={`${canEdit ? 'Fill in' : 'View'}: ${MISSING[name]}`}
            >
              {canEdit ? 'Fill in' : 'View'}
            </Link>
          </li>
        ))}
      </ul>
    </>
  )
}

function StillMissing({ missing, canEdit }) {
  const { required, recommended } = missing
  const complete = required.length + recommended.length === 0
  return (
    <section className="panel" aria-label="Your company's information">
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
      <MissingList
        title="Needed before the AI can start"
        names={required}
        icon={CircleAlert}
        canEdit={canEdit}
      />
      <MissingList
        title="Makes the results better"
        names={recommended}
        icon={CircleDashed}
        canEdit={canEdit}
      />
    </section>
  )
}

function Progress({ missing }) {
  const total = Object.keys(MISSING).length
  const done = total - missing.required.length - missing.recommended.length
  return (
    <div
      className="ring"
      role="img"
      aria-label={`${done} of ${total} filled in`}
      style={{ '--done': `${(done / total) * 100}%` }}
    >
      <span>
        <strong>{done}</strong> of {total}
        <br />
        filled in
      </span>
    </div>
  )
}

function Tile({ to, icon: Icon, title, text }) {
  return (
    <Link className="tile" to={to}>
      <Icon />
      <span>
        <strong>{title}</strong>
        <small>{text}</small>
      </span>
    </Link>
  )
}

function CompanyHome({ missing, canEdit, isAdmin }) {
  return (
    <div className="cols">
      {missing && <StillMissing missing={missing} canEdit={canEdit} />}
      <section aria-label="Next steps">
        <h2>Next steps</h2>
        {canEdit && (
          <Tile
            to="/documents"
            icon={Upload}
            title="Upload documents"
            text="Price lists, brochures, policies"
          />
        )}
        <Tile
          to="/search"
          icon={Search}
          title="Search your knowledge"
          text="Find a fact by its meaning"
        />
        {isAdmin && (
          <Tile
            to="/team"
            icon={UserPlus}
            title="Invite your team"
            text="Send a single-use link"
          />
        )}
      </section>
    </div>
  )
}

function Hero({ account, missing }) {
  const { company, role, user } = account
  return (
    <section className="hero">
      <div>
        <h1>Welcome, {user.full_name}</h1>
        <dl>
          {company && (
            <>
              <dt>Company</dt>
              <dd>{company.name}</dd>
            </>
          )}
          <dt>Your role</dt>
          <dd>{user.is_super_admin ? 'Super Admin' : ROLES[role]}</dd>
        </dl>
        {canEditProfile(account) && missing?.required.length > 0 && (
          <Link className="button" to={pageOf(missing.required[0])}>
            Continue filling in
          </Link>
        )}
      </div>
      {missing && <Progress missing={missing} />}
    </section>
  )
}

function WithProgress({ account }) {
  const { data, error } = useLoad('/profile/missing')
  const dashboard = useLoad('/dashboard')
  return (
    <>
      <Hero account={account} missing={data} />
      <ErrorMessage>{error || dashboard.error}</ErrorMessage>
      {dashboard.data && <Dashboard data={dashboard.data} />}
      <CompanyHome
        missing={data}
        canEdit={canEditProfile(account)}
        isAdmin={account.role === 'company_admin'}
      />
    </>
  )
}

export default function Home() {
  const { account } = useAccount()
  return (
    <Page title={`Welcome, ${account.user.full_name}`} ownHeading>
      {account.company ? (
        <WithProgress account={account} />
      ) : (
        <>
          <Hero account={account} />
          <Tile
            to="/companies"
            icon={Building2}
            title="Manage companies"
            text="Suspend or reopen a company"
          />
        </>
      )}
    </Page>
  )
}
