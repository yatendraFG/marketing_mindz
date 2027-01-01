// Uploads one or more files, one after the other.
import { useState } from 'react'
import { Upload as UploadIcon } from 'lucide-react'
import { api } from './api.js'
import { useUnsaved } from './hooks.js'
import { ErrorMessage } from './ui.jsx'

const MB = 1024 * 1024

// limits: for each ending of a file name, how many MB are allowed.
// The backend checks this again. Here, the answer comes before the upload.
function problemWith(file, limits) {
  const limit = limits[file.name.split('.').pop().toLowerCase()]
  if (!limit) return 'This type of file cannot be used.'
  if (file.size > limit * MB)
    return `This file is too large. The limit is ${limit} MB.`
  return null
}

export default function Upload({ title, hint, limits, path, onUploaded }) {
  const [current, setCurrent] = useState(null) // the name of the file
  const [problems, setProblems] = useState([])
  const markUnsaved = useUnsaved() // warns when the page is left too early

  async function upload(input) {
    const files = [...input.files]
    setProblems([])
    markUnsaved(true)
    for (const file of files) {
      setCurrent(file.name)
      try {
        const problem = problemWith(file, limits)
        if (problem) throw new Error(problem)
        const query = `?name=${encodeURIComponent(file.name)}`
        onUploaded(await api.post(path + query, file))
      } catch (error) {
        const text = `${file.name}: ${error.message}`
        setProblems((others) => [...others, text])
      }
    }
    markUnsaved(false)
    setCurrent(null)
    input.value = '' // so that the same file can be chosen again
  }

  return (
    <div>
      {/* The invisible input covers all of it, so files can be dropped here. */}
      <label className="drop">
        <UploadIcon />
        <span className="grow">
          <strong>{title}</strong>
          <small>{hint}</small>
        </span>
        <span className="button primary">Choose files</span>
        <input
          type="file"
          multiple
          accept={Object.keys(limits)
            .map((ending) => `.${ending}`)
            .join(',')}
          disabled={current !== null}
          onChange={(event) => upload(event.target)}
        />
      </label>
      {current && <p role="status">Uploading {current}…</p>}
      {problems.map((problem, index) => (
        <ErrorMessage key={index}>{problem}</ErrorMessage>
      ))}
    </div>
  )
}
