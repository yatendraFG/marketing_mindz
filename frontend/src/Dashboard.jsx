// The overview on the home page. The pages behind the links have everything.
import {
  CalendarDays,
  CircleAlert,
  FileText,
  PenLine,
  Send,
  Share2,
  Swords,
  Target,
  TrendingUp,
} from 'lucide-react'
import { Link } from 'react-router'
import { formatLocalTime, formatMonth } from './dates.js'
import { formatTime, PLATFORMS, TO_DECIDE } from './labels.js'
import { PostStatus } from './Post.jsx'
import { Badge } from './ui.jsx'

function ToDecide({ rows }) {
  if (rows.length === 0) return null
  return (
    <section className="panel" aria-label="Waiting for you">
      <h2>Waiting for you</h2>
      <ul className="tasks">
        {rows.map(({ kind, count, day }) => {
          const [name, path] = TO_DECIDE[kind]
          return (
            <li key={kind}>
              <CircleAlert />
              <span className="grow">
                {name}: <strong>{count}</strong>
              </span>
              <Link
                className="button"
                to={day ? `${path}?day=${day}` : path}
                aria-label={`Open: ${name}`}
              >
                Open
              </Link>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

function Area({ to, icon: Icon, title, isSample, children }) {
  return (
    <Link className="tile" to={to}>
      <Icon />
      <span>
        <strong>{title}</strong> {isSample && <Badge kind="sample">Sample</Badge>}
        <small>{children}</small>
      </span>
    </Link>
  )
}

const join = (...parts) => parts.filter(Boolean).join(', ')

function Areas({ data }) {
  const { documents, market, strategy, topics } = data
  const topicCount = Object.values(topics).reduce((sum, count) => sum + count, 0)
  return (
    <section aria-label="Overview">
      <h2>Overview</h2>
      <div className="areas">
        <Area to="/documents" icon={FileText} title="Knowledge">
          {join(
            `${documents.ready || 0} ready`,
            documents.failed && `${documents.failed} could not be read`,
          )}
        </Area>
        <Area
          to="/market"
          icon={TrendingUp}
          title="Market"
          isSample={market?.is_sample}
        >
          {market
            ? `${market.findings} findings, ${formatTime(market.finished_at)}`
            : 'No research yet'}
        </Area>
        <Area to="/competitors" icon={Swords} title="Competitors">
          {data.competitors} confirmed
        </Area>
        <Area
          to={strategy ? `/strategies/${strategy.id}` : '/strategies'}
          icon={Target}
          title="Strategy"
          isSample={strategy?.is_sample}
        >
          {strategy ? strategy.title : 'None approved yet'}
        </Area>
        <Area
          to={`/topics?day=${data.month}`}
          icon={CalendarDays}
          title={`Topics in ${formatMonth(data.month)}`}
        >
          {topicCount} in total, {topics.approved || 0} approved
        </Area>
        <Area to="/content" icon={PenLine} title="Content">
          {data.contents_to_schedule} approved and not scheduled
        </Area>
        <Area to="/accounts" icon={Share2} title="Social accounts">
          {data.accounts} of {Object.keys(PLATFORMS).length} connected
        </Area>
        <Area to="/analytics" icon={Send} title="Published in 30 days">
          {data.published} real, {data.published_mock} mock
        </Area>
      </div>
    </section>
  )
}

function Posts({ title, posts, empty, isDone }) {
  return (
    <section aria-label={title}>
      <h2>{title}</h2>
      {posts.length === 0 && <p className="muted">{empty}</p>}
      <ul className="list">
        {posts.map((post) => (
          <li key={post.id}>
            <div className="text">
              <div className="bar">
                <Link to={`/content/${post.topic_id}`}>
                  {post.topic_title}, {PLATFORMS[post.platform]}
                </Link>
                <span>
                  <PostStatus post={post} />
                </span>
              </div>
              <small className="muted">
                {formatLocalTime(isDone ? post.published_local : post.local_time)}
              </small>
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

export default function Dashboard({ data }) {
  return (
    <>
      <ToDecide rows={data.to_decide} />
      <Areas data={data} />
      <div className="cols even">
        <Posts
          title="Next posts"
          posts={data.next_posts}
          empty="Nothing is scheduled."
        />
        <Posts
          title="Last published"
          posts={data.last_posts}
          empty="Nothing was published yet."
          isDone
        />
      </div>
    </>
  )
}
