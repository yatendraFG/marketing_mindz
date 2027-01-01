// The pictures and videos of a post that is not made yet.
import { Trash2 } from 'lucide-react'
import { api } from './api.js'
import { useAction } from './hooks.js'
import { ErrorMessage } from './ui.jsx'
import Upload from './Upload.jsx'

export function Files({ files, onChange }) {
  const { busy, error, run } = useAction()
  const remove = (id) =>
    run(async () => {
      await api.delete(`/media/${id}`)
      onChange((others) => others.filter((file) => file.id !== id))
    })
  return (
    <>
      <Upload
        title="Add a picture or video"
        hint="JPG or PNG up to 10 MB, MP4 up to 100 MB. Instagram needs JPG or MP4."
        limits={{ jpg: 10, jpeg: 10, png: 10, mp4: 100 }}
        path="/media"
        onUploaded={(file) => onChange((others) => [...others, file])}
      />
      <ErrorMessage>{error}</ErrorMessage>
      <ul className="media">
        {files.map((file) => (
          <li key={file.id}>
            <Media file={file} />
            <div className="bar">
              <span className="grow">{file.name}</span>
              <button
                type="button"
                className="icon"
                aria-label={`Remove ${file.name}`}
                title={`Remove ${file.name}`}
                disabled={busy}
                onClick={() => remove(file.id)}
              >
                <Trash2 />
              </button>
            </div>
          </li>
        ))}
      </ul>
    </>
  )
}

export function Media({ file: { id, kind } }) {
  const address = `/api/media/${id}/file`
  return kind === 'mp4' ? (
    <video controls preload="metadata" src={address} />
  ) : (
    <img src={address} alt="" />
  )
}
