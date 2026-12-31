// Every call to the backend goes through here.
import { FIELDS } from './labels.js'

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

function errorMessage(detail) {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length > 0) {
    const { field, message } = detail[0]
    return FIELDS[field] ? `${FIELDS[field]}: ${message}` : message
  }
  return 'The server is not answering. Please try again in a moment.'
}

// The body is sent as JSON, except for a file, which is sent as it is.
async function send(method, path, body) {
  const isFile = body instanceof Blob
  let response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body && {
        'Content-Type': isFile ? 'application/octet-stream' : 'application/json',
      },
      body: body && !isFile ? JSON.stringify(body) : body,
    })
  } catch {
    throw new ApiError(errorMessage(), 0)
  }
  if (response.status === 204) return null
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    if (response.status === 401 && path !== '/auth/login') {
      window.dispatchEvent(new Event('signed-out'))
    }
    throw new ApiError(errorMessage(data.detail), response.status)
  }
  return data
}

export const api = {
  get: (path) => send('GET', path),
  post: (path, body) => send('POST', path, body),
  put: (path, body) => send('PUT', path, body),
  patch: (path, body) => send('PATCH', path, body),
  delete: (path) => send('DELETE', path),
}
