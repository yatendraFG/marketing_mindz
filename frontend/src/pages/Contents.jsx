// All approved topics of a month, with the content for each platform.
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api.js'
import {
  addDays,
  addMonths,
  formatDate,
  formatMonth,
  isDay,
  monthStart,
} from '../dates.js'
import {
  canEditContent,
  isBusy,
  useAccount,
  useLoad,
  usePolling,
} from '../hooks.js'
import {
  CONTENT_STATUS,
  contentColour,
  PLATFORMS,
  POST_STATUS,
  postColour,
} from '../labels.js'
import { ToReview } from '../Review.jsx'
import { TopicStatus } from '../Topic.jsx'
import { Badge, ErrorMessage, Page } from '../ui.jsx'

function state(content) {
  const { status, from_older_topic: isOld, post } = content
  if (post) return [postColour(post.status), POST_STATUS[post.status]]
  if (status === 'approved' && isOld) return ['bad', 'Needs a new approval']
  if (content.problems.length > 0 && status !== 'rejected') {
    return ['bad', 'Has problems']
  }
  return [contentColour(status), CONTENT_STATUS[status]]
}

const mainText = (content) => content.caption || content.description

function Month({ start, onMove }) {
  const canReview = canEditContent(useAccount().account)
  const period = `start=${start}&end=${addDays(addMonths(start, 1), -1)}`
  const topics = useLoad(`/topics?${period}`)
  const contents = useLoad(`/contents?${period}`)
  usePolling(
    Boolean(contents.error) || Boolean(contents.data?.some(isBusy)),
    contents.reload,
  )
  const ready = topics.data && contents.data
  const own = (topic) =>
    contents.data.filter(({ topic_id }) => topic_id === topic.id)
  // Also topics that are in review again, when they have content already.
  const shown = ready
    ? topics.data.filter(
        (topic) => topic.status === 'approved' || own(topic).length > 0,
      )
    : []
  const inReview = (contents.data || []).filter(
    ({ status }) => status === 'in_review',
  )

  return (
    <>
      <div className="bar calendar-bar">
        <h2>{formatMonth(start)}</h2>
        <div className="row">
          <button
            type="button"
            className="icon"
            aria-label="Previous month"
            onClick={() => onMove(-1)}
          >
            <ChevronLeft />
          </button>
          <button
            type="button"
            className="icon"
            aria-label="Next month"
            onClick={() => onMove(1)}
          >
            <ChevronRight />
          </button>
        </div>
      </div>
      <ErrorMessage>{topics.error || contents.error}</ErrorMessage>
      {ready && shown.length === 0 && (
        <p className="muted">
          No approved topics in this month. Approve some in the{' '}
          <Link to={`/topics?view=month&day=${start}`}>calendar</Link> first.
        </p>
      )}
      <ul className="list" aria-label="Topics">
        {shown.map((topic) => (
          <li key={topic.id}>
            <div className="text">
              <Link to={`/content/${topic.id}`}>{topic.title}</Link>
              <small className="muted">{formatDate(topic.planned_on)}</small>
              {topic.status !== 'approved' && (
                <TopicStatus status={topic.status} />
              )}
            </div>
            <div className="row">
              {own(topic).length === 0 && (
                <span className="muted">No platforms yet</span>
              )}
              {own(topic).map((content) => {
                const [colour, text] = state(content)
                return (
                  <Badge key={content.id} kind={colour}>
                    {PLATFORMS[content.platform]}: {text}
                  </Badge>
                )
              })}
            </div>
          </li>
        ))}
      </ul>
      {canReview && (
        <ToReview
          rows={inReview.map((content) => ({
            id: content.id,
            name: `${content.topic_title}, ${PLATFORMS[content.platform]}`,
            link: `/content/${content.topic_id}`,
            note: [
              formatDate(content.planned_on),
              content.is_sample && 'Sample',
              content.from_older_topic && 'Written for an older topic',
              ...content.warnings,
            ]
              .filter(Boolean)
              .join('. '),
            text: mainText(content),
          }))}
          onApprove={(ids) =>
            api.post('/contents/decision', {
              contents: inReview
                .filter(({ id }) => ids.includes(id))
                .map(({ id, version, topic_version }) => ({
                  id,
                  version,
                  topic_version,
                })),
              action: 'approved',
            })
          }
          onChanged={() => {
            topics.reload()
            contents.reload()
          }}
        />
      )}
    </>
  )
}

export default function Contents() {
  const planning = useLoad('/topics/planning')
  const [parameters, setParameters] = useSearchParams()
  const wanted = parameters.get('day')
  const day = wanted && isDay(wanted) ? wanted : planning.data?.today
  const start = day && monthStart(day)
  return (
    <Page title="Content">
      <p className="muted">
        What to post on each platform. Open a topic to choose platforms, and to
        change and review its texts. Only approved content can be posted.
      </p>
      <ErrorMessage>{planning.error}</ErrorMessage>
      {start && (
        <Month
          start={start}
          onMove={(count) => setParameters({ day: addMonths(start, count) })}
        />
      )}
    </Page>
  )
}
