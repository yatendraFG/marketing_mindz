import { useEffect, useState } from 'react'
import {
  createBrowserRouter,
  createRoutesFromElements,
  Navigate,
  Outlet,
  Route,
  RouterProvider,
  useLocation,
} from 'react-router'
import { api } from './api.js'
import { AccountContext, canPublish, useAccount } from './hooks.js'
import Layout from './Layout.jsx'
import AcceptInvitation from './pages/AcceptInvitation.jsx'
import Accounts from './pages/Accounts.jsx'
import Analytics from './pages/Analytics.jsx'
import AuditLog from './pages/AuditLog.jsx'
import BrandGuidelines from './pages/BrandGuidelines.jsx'
import Business from './pages/Business.jsx'
import BusinessProfile from './pages/BusinessProfile.jsx'
import Companies from './pages/Companies.jsx'
import Competitor from './pages/Competitor.jsx'
import Competitors from './pages/Competitors.jsx'
import CompanySettings from './pages/CompanySettings.jsx'
import CreatePost from './pages/CreatePost.jsx'
import DocumentText from './pages/DocumentText.jsx'
import Documents from './pages/Documents.jsx'
import ForgotPassword from './pages/ForgotPassword.jsx'
import Home from './pages/Home.jsx'
import Ideas from './pages/Ideas.jsx'
import Login from './pages/Login.jsx'
import MarketResearch from './pages/MarketResearch.jsx'
import MyWeek from './pages/MyWeek.jsx'
import MyAccount from './pages/MyAccount.jsx'
import Publishing from './pages/Publishing.jsx'
import Register from './pages/Register.jsx'
import ResetPassword from './pages/ResetPassword.jsx'
import Search from './pages/Search.jsx'
import SocialCalendar from './pages/SocialCalendar.jsx'
import Status from './pages/Status.jsx'
import Strategies from './pages/Strategies.jsx'
import StrategyPage from './pages/StrategyPage.jsx'
import Team from './pages/Team.jsx'
import Contents from './pages/Contents.jsx'
import TopicContent from './pages/TopicContent.jsx'
import TopicPage from './pages/TopicPage.jsx'
import Topics from './pages/Topics.jsx'
import { Card, ErrorMessage } from './ui.jsx'

function AccountProvider({ children }) {
  const [state, setState] = useState({ loading: true, account: null })

  useEffect(() => {
    const setSignedOut = () => setState({ loading: false, account: null })
    api.get('/auth/me').then(
      (account) => setState({ loading: false, account }),
      (error) =>
        // 401: not signed in. 403: suspended or removed; signing in explains it.
        error.status === 401 || error.status === 403
          ? setSignedOut()
          : setState({ loading: false, account: null, error: error.message }),
    )
    window.addEventListener('signed-out', setSignedOut)
    return () => window.removeEventListener('signed-out', setSignedOut)
  }, [])

  if (state.loading) return <p className="loading">Loading…</p>
  if (state.error) {
    return (
      <Card title="Not available">
        <ErrorMessage>{state.error}</ErrorMessage>
        <button type="button" onClick={() => window.location.reload()}>
          Try again
        </button>
      </Card>
    )
  }
  const setAccount = (account) => setState({ loading: false, account })
  return (
    <AccountContext value={{ account: state.account, setAccount }}>
      {children}
    </AccountContext>
  )
}

function SignedInOnly() {
  const { account } = useAccount()
  const location = useLocation()
  return account ? (
    <Layout />
  ) : (
    <Navigate to="/login" replace state={{ from: location.pathname }} />
  )
}

function SignedOutOnly() {
  const { account } = useAccount()
  const location = useLocation()
  return account ? (
    <Navigate to={location.state?.from || '/'} replace />
  ) : (
    <Outlet />
  )
}

// Only hides pages. The backend checks every request by itself.
function Only({ allowed }) {
  const { account } = useAccount()
  return allowed(account) ? <Outlet /> : <Navigate to="/" replace />
}

function NotFound() {
  return (
    <Card title="Page not found">
      <a href="/">Go to the start page</a>
    </Card>
  )
}

// This kind of router can hold back a page change: see Layout.jsx.
const router = createBrowserRouter(
  createRoutesFromElements(
    <>
      <Route path="/status" element={<Status />} />
      <Route
        element={
          <AccountProvider>
            <Outlet />
          </AccountProvider>
        }
      >
        <Route element={<SignedOutOnly />}>
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/forgot-password" element={<ForgotPassword />} />
        </Route>
        <Route path="/reset-password" element={<ResetPassword />} />
        <Route path="/accept-invitation" element={<AcceptInvitation />} />
        <Route element={<SignedInOnly />}>
          <Route index element={<Home />} />
          <Route path="/account" element={<MyAccount />} />
          <Route element={<Only allowed={(a) => a.company} />}>
            <Route path="/profile" element={<BusinessProfile />} />
            <Route path="/brand" element={<BrandGuidelines />} />
            <Route path="/documents" element={<Documents />} />
            <Route path="/documents/:id" element={<DocumentText />} />
            <Route path="/search" element={<Search />} />
            <Route path="/business" element={<Business />} />
            <Route path="/market" element={<MarketResearch />} />
            <Route path="/competitors" element={<Competitors />} />
            <Route path="/competitors/:id" element={<Competitor />} />
            <Route path="/strategies" element={<Strategies />} />
            <Route path="/strategies/:id" element={<StrategyPage />} />
            <Route path="/ideas" element={<Ideas />} />
            <Route path="/topics" element={<Topics />} />
            <Route path="/topics/:id" element={<TopicPage />} />
            <Route path="/content/:id" element={<TopicContent />} />
            <Route path="/content" element={<Contents />} />
            <Route element={<Only allowed={canPublish} />}>
              <Route path="/create" element={<CreatePost />} />
              <Route path="/week" element={<MyWeek />} />
            </Route>
            <Route path="/calendar" element={<SocialCalendar />} />
            <Route path="/publishing" element={<Publishing />} />
            <Route path="/analytics" element={<Analytics />} />
            <Route path="/accounts" element={<Accounts />} />
          </Route>
          <Route
            element={<Only allowed={(a) => a.role === 'company_admin'} />}
          >
            <Route path="/settings" element={<CompanySettings />} />
            <Route path="/team" element={<Team />} />
            <Route path="/audit-log" element={<AuditLog />} />
          </Route>
          <Route element={<Only allowed={(a) => a.user.is_super_admin} />}>
            <Route path="/companies" element={<Companies />} />
          </Route>
        </Route>
        <Route path="*" element={<NotFound />} />
      </Route>
    </>,
  ),
)

export default function App() {
  return <RouterProvider router={router} />
}
