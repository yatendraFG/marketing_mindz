import {
  Building2,
  Check,
  CircleAlert,
  CircleDashed,
  Search,
  Upload,
  UserPlus,
} from 'lucide-react'
import { Link } from 'react-router'
import { Areas, Posts, ToDecide } from '../Dashboard.jsx'
import {
  canConnectAccounts,
  canEditProfile,
  canPublish,
  useAccount,
  useLoad,
} from '../hooks.js'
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
      <div className="bar">
        <h2>Your company&apos;s information</h2>
        <Progress missing={missing} />
      </div>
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

// The first steps, until the first post is made.
function GettingStarted({ account, missing, dashboard }) {
  const hasPost =
    dashboard.next_posts.length + dashboard.last_posts.length > 0 ||
    dashboard.to_decide.some(({ kind }) => kind.startsWith('posts_'))
  const steps = [
    {
      name: 'Tell us about your company',
      text: 'Products and documents give you topics to post about.',
      isDone: missing.required.length === 0,
      path: canEditProfile(account) && pageOf(missing.required[0] ?? ''),
    },
    {
      name: 'Connect a social media account',
      text: 'Your posts go out there.',
      isDone: dashboard.accounts > 0,
      path: canConnectAccounts(account) && '/accounts',
    },
    {
      name: 'Choose a topic',
      text: 'The title, text and hashtags are written for you.',
      isDone: hasPost,
      path: '/ideas',
    },
    {
      name: 'Create your first post',
      text: 'Post it now, or choose a day and time in the calendar.',
      isDone: hasPost,
      path: '/create',
    },
  ]
  if (!canPublish(account) || (hasPost && dashboard.accounts > 0)) return null
  return (
    <section className="panel" aria-label="Getting started">
      <h2>Getting started</h2>
      <ol className="tasks">
        {steps.map(({ name, text, isDone, path }, index) => (
          <li key={name}>
            {isDone ? (
              <Check aria-label="Done" />
            ) : (
              <span className="number" aria-hidden="true">
                {index + 1}
              </span>
            )}
            <span className="grow">
              {name}
              <small className="muted">{text}</small>
            </span>
            {!isDone &&
              (path ? (
                <Link className="button" to={path} aria-label={`Start: ${name}`}>
                  Start
                </Link>
              ) : (
                <small className="muted">Ask a Company Admin</small>
              ))}
          </li>
        ))}
      </ol>
    </section>
  )
}

function Hero({ account }) {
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
        {company && canPublish(account) && (
          <div className="row">
            <Link className="button" to="/week">
              Plan my week
            </Link>
            <Link className="button" to="/create">
              Create post
            </Link>
          </div>
        )}
      </div>
    </section>
  )
}

function WithProgress({ account }) {
  const { data, error } = useLoad('/profile/missing')
  const dashboard = useLoad('/dashboard')
  return (
    <>
      <Hero account={account} />
      <ErrorMessage>{error || dashboard.error}</ErrorMessage>
      {data && dashboard.data && (
        <GettingStarted account={account} missing={data} dashboard={dashboard.data} />
      )}
      {dashboard.data && (
        <>
          <ToDecide rows={dashboard.data.to_decide} />
          <Posts data={dashboard.data} />
        </>
      )}
      <details className="company">
        <summary>More about your company</summary>
        {dashboard.data && <Areas data={dashboard.data} />}
        <CompanyHome
          missing={data}
          canEdit={canEditProfile(account)}
          isAdmin={account.role === 'company_admin'}
        />
      </details>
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
