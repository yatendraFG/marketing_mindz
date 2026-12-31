import { NavLink, Outlet } from 'react-router'
import { api } from './api.js'
import { useAccount, useAction } from './hooks.js'
import { ErrorMessage } from './ui.jsx'

export default function Layout() {
  const { account, setAccount } = useAccount()
  const { busy, error, run } = useAction()
  const signOut = () =>
    run(async () => {
      await api.post('/auth/logout')
      setAccount(null)
    })

  return (
    <>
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
        <button type="button" disabled={busy} onClick={signOut}>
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
