import { useEffect, useRef, useState } from 'react'
import {
  Briefcase,
  Building2,
  CalendarCheck,
  CalendarClock,
  CalendarDays,
  ChartColumn,
  ChartNoAxesCombined,
  ChevronDown,
  ChevronRight,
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
  SquarePen,
  Swords,
  Target,
  TrendingUp,
  Users,
} from 'lucide-react'
import { NavLink, Outlet, useBlocker, useLocation } from 'react-router'
import { api } from './api.js'
import { canPublish, hasUnsavedChanges, useAccount, useAction } from './hooks.js'
import { Brand, DemoNotice, ErrorMessage } from './ui.jsx'

// The pages for every day. Add new pages to one of these two lists.
const mainPages = (account) =>
  account.company
    ? [
        ['/', 'Home', House],
        ['/ideas', 'Find topics', Lightbulb],
        canPublish(account) && ['/create', 'Create post', SquarePen],
        canPublish(account) && ['/week', 'My week', CalendarCheck],
        ['/calendar', 'Calendar', CalendarClock],
        ['/analytics', 'Analytics', ChartColumn],
        ['/accounts', 'Accounts', Share2],
      ].filter(Boolean)
    : [
        ['/', 'Home', House],
        account.user.is_super_admin && ['/companies', 'Companies', Building2],
      ].filter(Boolean)

// Everything else, in groups behind "More".
const morePages = ({ company, role }) =>
  company
    ? [
        {
          title: 'Company',
          pages: [
            ['/profile', 'Business profile', Briefcase],
            ['/brand', 'Brand guidelines', Megaphone],
            ['/documents', 'Documents', FileText],
            ['/search', 'Search', Search],
          ],
        },
        {
          title: 'Research',
          pages: [
            ['/business', 'Business reports', ChartNoAxesCombined],
            ['/market', 'Market research', TrendingUp],
            ['/competitors', 'Competitors', Swords],
          ],
        },
        {
          title: 'Planning with AI',
          pages: [
            ['/strategies', 'Strategy', Target],
            ['/topics', 'Monthly plan', CalendarDays],
            ['/content', 'Content', PenLine],
            ['/publishing', 'Publishing', Send],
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
      ].filter(Boolean)
    : []

function MenuLinks({ pages, onOpened }) {
  return pages.map(([path, name, Icon]) => (
    <NavLink key={path} to={path} end={path === '/'} onClick={onOpened}>
      <Icon />
      {name}
    </NavLink>
  ))
}

function Navigation({ account, onOpened }) {
  const { pathname } = useLocation()
  const groups = morePages(account)
  // Open when the page on the screen is one of these.
  const isInside = groups.some(({ pages }) =>
    pages.some(([path]) => pathname === path || pathname.startsWith(`${path}/`)),
  )
  const [chosen, setChosen] = useState(null)
  const isOpen = chosen ?? isInside
  return (
    <nav aria-label="Main">
      <div className="group">
        <MenuLinks pages={mainPages(account)} onOpened={onOpened} />
      </div>
      {groups.length > 0 && (
        <button
          type="button"
          className="more"
          aria-expanded={isOpen}
          onClick={() => setChosen(!isOpen)}
        >
          {isOpen ? <ChevronDown /> : <ChevronRight />}
          More
        </button>
      )}
      {isOpen &&
        groups.map(({ title, pages }) => (
          <div key={title} className="group">
            <p>{title}</p>
            <MenuLinks pages={pages} onOpened={onOpened} />
          </div>
        ))}
    </nav>
  )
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
            <Navigation account={account} onOpened={() => setMenuOpen(false)} />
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
          <DemoNotice />
          <ErrorMessage>{error}</ErrorMessage>
          <Outlet />
        </main>
      </div>
    </>
  )
}
