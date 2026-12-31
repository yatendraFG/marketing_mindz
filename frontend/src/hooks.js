import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useState,
} from 'react'
import { useSearchParams } from 'react-router'
import { api } from './api.js'
import { addDays, addMonths, isDay, monthStart, weekStart } from './dates.js'

export const AccountContext = createContext(null)

// { account, setAccount }: account is null when nobody is signed in.
export const useAccount = () => useContext(AccountContext)

// Only hides what a role cannot use. The backend checks every request by itself.
export const canEditProfile = ({ role }) =>
  role === 'company_admin' || role === 'marketing_manager'

// The same people as in permissions.py: RUN_RESEARCH.
export const canRunResearch = canEditProfile

// EDIT_STRATEGIES and REVIEW_STRATEGIES.
export const canEditStrategies = canEditProfile

// EDIT_TOPICS and REVIEW_TOPICS.
export const canEditTopics = ({ role }) =>
  canEditProfile({ role }) || role === 'social_media_manager'

// EDIT_CONTENT and REVIEW_CONTENT: platforms, content, files and approvals.
export const canEditContent = canEditTopics

// PUBLISH: schedule, publish and cancel.
export const canPublish = canEditTopics

// CONNECT_ACCOUNTS: not the Marketing Manager.
export const canConnectAccounts = ({ role }) =>
  role === 'company_admin' || role === 'social_media_manager'

// Is the worker still busy with this research, strategy, topic or content?
export const isBusy = (row) =>
  ['waiting', 'running', 'writing'].includes(row?.status)

// A post that the worker can finish at any moment.
export const isBusyPost = (post) =>
  ['scheduled', 'publishing'].includes(post?.status)

// Loads data for a page. Call reload() after changing something.
export function useLoad(path) {
  const [state, setState] = useState({ data: null, error: null })
  const [version, setVersion] = useState(0)

  useEffect(() => {
    let current = true
    api.get(path).then(
      (data) => current && setState({ data, error: null }),
      (error) => current && setState({ data: null, error: error.message }),
    )
    return () => {
      current = false
    }
  }, [path, version])

  const reload = useCallback(() => setVersion((number) => number + 1), [])
  return { ...state, reload }
}

// Loads again every 3 seconds, as long as active is true.
export function usePolling(active, reload) {
  useEffect(() => {
    if (!active) return
    const timer = setInterval(reload, 3000)
    return () => clearInterval(timer)
  }, [active, reload])
}

// The forms on this page with changes that are not saved yet.
const unsavedForms = new Set()
export const hasUnsavedChanges = () => unsavedForms.size > 0

// Returns a function that marks this form as unsaved (true) or saved (false).
export function useUnsaved() {
  const id = useId()
  useEffect(() => () => void unsavedForms.delete(id), [id])
  return useCallback(
    (unsaved) =>
      unsaved ? unsavedForms.add(id) : unsavedForms.delete(id),
    [id],
  )
}

// Runs a change, and keeps track of whether it is busy or failed.
export function useAction() {
  const [state, setState] = useState({ busy: false, error: null })

  async function run(action) {
    setState({ busy: true, error: null })
    try {
      await action()
      setState({ busy: false, error: null })
    } catch (error) {
      setState({ busy: false, error: error.message })
    }
  }

  return { ...state, run }
}

// The address keeps the view and the day. show(day, isWeek) opens another one.
export function usePeriod(today) {
  const [parameters, setParameters] = useSearchParams()
  const isWeek = parameters.get('view') === 'week'
  const wanted = parameters.get('day')
  const day = wanted && isDay(wanted) ? wanted : today
  const start = isWeek ? weekStart(day) : monthStart(day)
  const end = isWeek ? addDays(start, 6) : addDays(addMonths(start, 1), -1)
  const show = (nextDay, week = isWeek) =>
    setParameters({ view: week ? 'week' : 'month', day: nextDay })
  return { day, start, end, isWeek, show }
}
