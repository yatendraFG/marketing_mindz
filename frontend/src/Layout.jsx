import { useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useBlocker } from 'react-router'
import { api } from './api.js'
import { hasUnsavedChanges, useAccount, useAction } from './hooks.js'
import { ErrorMessage } from './ui.jsx'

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
      <header className="top">
        <span className="brand">MarketMind</span>
        <nav aria-label="Main">
          <NavLink to="/" end>
            Home
          </NavLink>
          {account.company && (
            <>
              <NavLink to="/profile">Business profile</NavLink>
              <NavLink to="/brand">Brand guidelines</NavLink>
              <NavLink to="/documents">Documents</NavLink>
              <NavLink to="/search">Search</NavLink>
            </>
          )}
          {account.role === 'company_admin' && (
            <>
              <NavLink to="/team">Team</NavLink>
              <NavLink to="/audit-log">Audit log</NavLink>
              <NavLink to="/settings">Company settings</NavLink>
            </>
          )}
          {account.user.is_super_admin && (
            <NavLink to="/companies">Companies</NavLink>
          )}
          <NavLink to="/account">My account</NavLink>
        </nav>
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            hasUnsavedChanges() ? setAskSignOut(true) : signOut()
          }
        >
          Sign out
        </button>
      </header>
      <main className="page">
        <ErrorMessage>{error}</ErrorMessage>
        <Outlet />
      </main>
    </>
  )
}
