import { Download, Eye, Globe, Trash2, Upload as UploadIcon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { api } from '../api.js'
import {
  canEditProfile,
  useAccount,
  useAction,
  useLoad,
  usePolling,
  useUnsaved,
} from '../hooks.js'
import {
  DOCUMENT_STATUS,
  FILE_KINDS,
  formatSize,
  formatTime,
} from '../labels.js'
import { Badge, ConfirmButton, ErrorMessage, Page } from '../ui.jsx'

const MB = 1024 * 1024
const isBusy = ({ status }) => status === 'waiting' || status === 'reading'

// The backend checks this again. Here, the answer comes before the upload.
function problemWith(file) {
  const ending = file.name.split('.').pop().toLowerCase()
  if (!FILE_KINDS.includes(ending)) return 'This type of file cannot be used.'
  if (file.size > 20 * MB) return 'This file is too large. The limit is 20 MB.'
  return null
}

function Upload({ onUploaded }) {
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
        const problem = problemWith(file)
        if (problem) throw new Error(problem)
        await api.post(`/documents?name=${encodeURIComponent(file.name)}`, file)
        onUploaded()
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
          <strong>Add documents</strong>
          <small>
            PDF, Word, Excel, PowerPoint, CSV, JSON, Markdown or text, up to 20 MB
            each. Scanned pages cannot be read.
          </small>
        </span>
        <span className="button primary">Choose files</span>
        <input
          type="file"
          multiple
          accept={FILE_KINDS.map((kind) => `.${kind}`).join(',')}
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

const BADGES = { waiting: 'busy', reading: 'busy', ready: 'good', failed: 'bad' }

function Status({ document }) {
  return (
    <>
      <Badge kind={BADGES[document.status]}>
        {DOCUMENT_STATUS[document.status]}
      </Badge>
      {document.error && <small className="muted">{document.error}</small>}
    </>
  )
}

function Website({ website, address, canEdit, busy, onRead, onRemove }) {
  return (
    <section aria-label="Website">
      <h2>Website</h2>
      {website && (
        <ul className="list">
          <li>
            <Globe />
            <div className="grow">
              <strong>{website.url}</strong>
              <small className="muted">
                Asked for by {website.uploaded_by},{' '}
                {formatTime(website.created_at)}
              </small>
            </div>
            <div>
              <Status document={website} />
            </div>
            <span className="actions">
              <Link
                className="icon"
                to={`/documents/${website.id}`}
                aria-label="View text"
                title="View text"
              >
                <Eye />
              </Link>
              {canEdit && (
                <ConfirmButton
                  icon={Trash2}
                  question="Remove its text?"
                  disabled={busy}
                  onConfirm={() => onRemove(website)}
                >
                  Remove
                </ConfirmButton>
              )}
            </span>
          </li>
        </ul>
      )}
      {address && address !== website?.url && (
        <p>
          {website ? 'The business profile now has another website' : 'Not read yet'}
          : {address}
        </p>
      )}
      {!address && (
        <p className="muted">
          There is no website in the{' '}
          <Link to="/profile">business profile</Link>.
        </p>
      )}
      {canEdit && address && (
        <>
          <button
            type="button"
            className={website?.url === address ? undefined : 'primary'}
            disabled={busy || (website && isBusy(website))}
            onClick={onRead}
          >
            {website?.url === address ? 'Read again' : 'Read website'}
          </button>
          <p>
            <small className="muted">
              Reads up to 20 pages. This can take a few minutes.
            </small>
          </p>
        </>
      )}
    </section>
  )
}

function Files({ files, canEdit, busy, onRemove }) {
  if (files.length === 0) return <p className="muted">No documents yet</p>
  return (
    <div className="table">
      <table>
        <thead>
          <tr>
            <th>Name</th>
            <th>Size</th>
            <th>Uploaded</th>
            <th>Status</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {files.map((file) => (
            <tr key={file.id}>
              <td className="text">
                <strong>{file.name}</strong>
              </td>
              <td className="nowrap">{formatSize(file.size)}</td>
              <td className="nowrap">
                {file.uploaded_by}
                <br />
                <small className="muted">{formatTime(file.created_at)}</small>
              </td>
              <td>
                <Status document={file} />
              </td>
              <td className="actions">
                {file.status === 'ready' && (
                  <Link
                    className="icon"
                    to={`/documents/${file.id}`}
                    aria-label="View text"
                    title="View text"
                  >
                    <Eye />
                  </Link>
                )}
                <a
                  className="icon"
                  href={`/api/documents/${file.id}/file`}
                  download
                  aria-label="Download"
                  title="Download"
                >
                  <Download />
                </a>
                {canEdit && (
                  <ConfirmButton
                    icon={Trash2}
                    question="Remove for good?"
                    disabled={busy}
                    onConfirm={() => onRemove(file)}
                  >
                    Remove
                  </ConfirmButton>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export default function Documents() {
  const canEdit = canEditProfile(useAccount().account)
  const { data, error, reload } = useLoad('/documents')
  const profile = useLoad('/profile')
  const { busy, error: actionError, run } = useAction()
  // After an error too, so that the page recovers by itself.
  usePolling(Boolean(error) || Boolean(data?.some(isBusy)), reload)

  const update = (action) =>
    run(async () => {
      try {
        await action()
      } finally {
        reload()
      }
    })
  const remove = ({ id }) => update(() => api.delete(`/documents/${id}`))

  const files = data?.filter(({ kind }) => kind !== 'website')
  const used = files?.reduce((sum, { size }) => sum + size, 0)

  return (
    <Page title="Documents">
      <p className="muted">
        The AI will take facts about your company from these texts.
      </p>
      <ErrorMessage>{actionError || error || profile.error}</ErrorMessage>
      {/* Outside of the loaded part, so that a problem does not hide it. */}
      {canEdit && <Upload onUploaded={reload} />}
      {data && (
        <>
          <section aria-label="Files">
            <div className="bar">
              <h2>Files</h2>
              {files.length > 0 && (
                <span className="muted">{formatSize(used)} of 200 MB used</span>
              )}
            </div>
            <Files
              files={files}
              canEdit={canEdit}
              busy={busy}
              onRemove={remove}
            />
          </section>
          {profile.data && (
            <Website
              website={data.find(({ kind }) => kind === 'website')}
              address={profile.data.website}
              canEdit={canEdit}
              busy={busy}
              onRead={() => update(() => api.post('/knowledge/website'))}
              onRemove={remove}
            />
          )}
        </>
      )}
    </Page>
  )
}
