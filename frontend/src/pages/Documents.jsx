import { Download, Eye, Globe, Trash2 } from 'lucide-react'
import { Link } from 'react-router'
import { api } from '../api.js'
import {
  canEditProfile,
  useAccount,
  useAction,
  useLoad,
  usePolling,
} from '../hooks.js'
import {
  DOCUMENT_STATUS,
  FILE_KINDS,
  formatSize,
  formatTime,
} from '../labels.js'
import { Badge, ConfirmButton, ErrorMessage, Page } from '../ui.jsx'
import Upload from '../Upload.jsx'

const isBusy = ({ status }) => status === 'waiting' || status === 'reading'

// Up to 20 MB for each kind.
const LIMITS = Object.fromEntries(FILE_KINDS.map((kind) => [kind, 20]))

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
      {canEdit && (
        <Upload
          title="Add documents"
          hint="PDF, Word, Excel, PowerPoint, CSV, JSON, Markdown or text, up to 20 MB each. Scanned pages cannot be read."
          limits={LIMITS}
          path="/documents"
          onUploaded={reload}
        />
      )}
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
