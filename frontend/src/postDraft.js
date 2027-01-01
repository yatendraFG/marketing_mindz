// What the pages that make posts share: Create post and My week.
import { useEffect, useState } from 'react'
import { api } from './api.js'

// Asks the backend, shortly after the last change, how the post looks.
export function useCheck(draft) {
  const [state, setState] = useState({ key: null, found: [], error: null })
  const key =
    draft.text.trim() && draft.platforms.length > 0 ? JSON.stringify(draft) : null
  useEffect(() => {
    if (!key) return
    let current = true
    const timer = setTimeout(async () => {
      try {
        const found = await api.post('/quick-posts/check', JSON.parse(key))
        if (current) setState({ key, found, error: null })
      } catch (error) {
        if (current) setState({ key, found: [], error: error.message })
      }
    }, 400)
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [key])
  return {
    found: key ? state.found : [],
    error: key && state.key === key ? state.error : null,
    isCurrent: key !== null && state.key === key,
  }
}

export const withSign = (names) => names.map((name) => `#${name}`).join(' ')
export const withoutSign = (text) => text.split(/[\s,#]+/).filter(Boolean)
