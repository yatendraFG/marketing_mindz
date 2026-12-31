import { createContext, useContext, useEffect, useState } from 'react'
import { api } from './api.js'

export const AccountContext = createContext(null)

// { account, setAccount }: account is null when nobody is signed in.
export const useAccount = () => useContext(AccountContext)

// Only hides what a role cannot use. The backend checks every request by itself.
export const canEditProfile = ({ role }) =>
  role === 'company_admin' || role === 'marketing_manager'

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

  return { ...state, reload: () => setVersion((number) => number + 1) }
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
