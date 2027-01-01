import { useEffect, useRef, useState } from 'react'
import {
  Briefcase,
  Building2,
  CalendarClock,
  CalendarDays,
  ChartColumn,
  FileText,
  House,
  Lightbulb,
  LogOut,
  Megaphone,
  Menu,
  PenLine,
  ScrollText,
  Search,
  Send,
  Settings,
  Share2,
  Swords,
  Target,
  TrendingUp,
  Users,
} from 'lucide-react'
import { NavLink, Outlet, useBlocker } from 'react-router'
import { api } from './api.js'
import { hasUnsavedChanges, useAccount, useAction } from './hooks.js'
import { Brand, ErrorMessage } from './ui.jsx'

// The pages in the menu, in groups. Add new pages here.
function menuFor({ company, role, user }) {
  return [
    { pages: [['/', 'Home', House]] },
    company && {
      title: 'Company',
      pages: [
        ['/profile', 'Business profile', Briefcase],
        ['/brand', 'Brand guidelines', Megaphone],
      ],
    },
    company && {
      title: 'Knowledge',
      pages: [
        ['/documents', 'Documents', FileText],
        ['/search', 'Search', Search],
      ],
    },
    company && {
      title: 'Research',
      pages: [
        ['/market', 'Market research', TrendingUp],
        ['/competitors', 'Competitors', Swords],
      ],
    },
    company && {
      title: 'Planning',
      pages: [
        ['/strategies', 'Strategy', Target],
        ['/ideas', 'Topic ideas', Lightbulb],
        ['/topics', 'Topics', CalendarDays],
        ['/content', 'Content', PenLine],
      ],
    },
    company && {
      title: 'Publishing',
      pages: [
        ['/calendar', 'Calendar', CalendarClock],
        ['/publishing', 'Publishing', Send],
        ['/analytics', 'Analytics', ChartColumn],
        ['/accounts', 'Social accounts', Share2],
      ],
    },
    role === 'company_admin' && {
      title: 'Manage',
      pages: [
        ['/team', 'Team', Users],
        ['/audit-log', 'Audit log', ScrollText],
        ['/settings', 'Company settings', Settings],
      ],
    },
    user.is_super_admin && {
      title: 'Platform',
      pages: [['/companies', 'Companies', Building2]],
    },
  ].filter(Boolean)
}

const initials = (name) =>
  name
    .split(/\s+/)
    .map((word) => [...word][0])
    .slice(0, 2)
    .join('')
    .toUpperCase()

function LeaveDialog({ onStay, onLeave }) {
  const dialog = useRef(null)
  useEffect(() => dialog.current.showModal(), [])
  return (
    <dialog ref={dialog} aria-labelledby="leave-title" onClose={onStay}>
      <h2 id="leave-title">Leave without saving?</h2>
      <p>Your changes on this page are not saved yet.</p>
      <div className="row">
        <button type="button" className="primary" onClick={onStay}>
          Stay on this page
        </button>
        <button type="button" className="danger" onClick={onLeave}>
          Leave without saving
        </button>
      </div>
    </dialog>
  )
}

export default function Layout() {
  const { account, setAccount } = useAccount()
  const { busy, error, run } = useAction()
  const [menuOpen, setMenuOpen] = useState(false) // only matters on a phone
  const signOut = () =>
    run(async () => {
      await api.post('/auth/logout')
      setAccount(null)
    })

  // Asks before typed text is lost: on another page, when signing out, and
  // (with the browser's own message) when the tab is closed or reloaded.
  const [askSignOut, setAskSignOut] = useState(false)
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      hasUnsavedChanges() && currentLocation.pathname !== nextLocation.pathname,
  )
  useEffect(() => {
    const warn = (event) => hasUnsavedChanges() && event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [])

  return (
    <>
      {blocker.state === 'blocked' && (
        <LeaveDialog onStay={blocker.reset} onLeave={blocker.proceed} />
      )}
      {askSignOut && (
        <LeaveDialog
          onStay={() => setAskSignOut(false)}
          onLeave={() => {
            setAskSignOut(false)
            signOut()
          }}
        />
      )}
      <div className="shell">
        <header className="side">
          <Brand />
          <button
            type="button"
            className="menu icon"
            aria-label="Menu"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen(!menuOpen)}
          >
            <Menu />
          </button>
          <div className={menuOpen ? 'drawer open' : 'drawer'}>
            <nav aria-label="Main">
              {menuFor(account).map(({ title, pages }) => (
                <div key={pages[0][0]} className="group">
                  {title && <p>{title}</p>}
                  {pages.map(([path, name, Icon]) => (
                    <NavLink
                      key={path}
                      to={path}
                      end={path === '/'}
                      onClick={() => setMenuOpen(false)}
                    >
                      <Icon />
                      {name}
                    </NavLink>
                  ))}
                </div>
              ))}
            </nav>
            <div className="me">
              <NavLink to="/account" onClick={() => setMenuOpen(false)}>
                <span className="avatar" aria-hidden="true">
                  {initials(account.user.full_name)}
                </span>
                <span className="who">
                  <strong>{account.user.full_name}</strong>
                  <small>My account</small>
                </span>
              </NavLink>
              <button
                type="button"
                className="icon"
                aria-label="Sign out"
                title="Sign out"
                disabled={busy}
                onClick={() =>
                  hasUnsavedChanges() ? setAskSignOut(true) : signOut()
                }
              >
                <LogOut />
              </button>
            </div>
          </div>
        </header>
        <main className="page">
          <ErrorMessage>{error}</ErrorMessage>
          <Outlet />
        </main>
      </div>
    </>
  )
}
