// How published posts did. Shows only numbers that a platform really reported.
import { useState } from 'react'
import { Link } from 'react-router'
import { formatLocalTime } from '../dates.js'
import { useLoad } from '../hooks.js'
import { formatTime, METRICS, PLATFORMS, POST_STATUS } from '../labels.js'
import { Badge, ErrorMessage, Field, Options, Page } from '../ui.jsx'

const PERIODS = { 30: 'Last 30 days', 90: 'Last 90 days', 365: 'Last 12 months' }

// A number, or why there is none. Never 0 for something that is not known.
function Value({ value, isOffered = true }) {
  if (value !== undefined) return value.toLocaleString()
  return <span className="muted">{isOffered ? 'No data' : 'Not offered'}</span>
}

function PlatformRow({ row }) {
  return (
    <tr>
      <th scope="row">
        {PLATFORMS[row.platform]}{' '}
        {row.is_connected && row.is_mock && <Badge kind="sample">Mock</Badge>}
        {!row.is_connected && <small className="muted">Not connected</small>}
      </th>
      <td data-label="Real posts">
        {row.posts}
        {row.measured_posts < row.posts && (
          <small className="muted"> ({row.measured_posts} with numbers)</small>
        )}
      </td>
      <td data-label="Mock posts">{row.mock_posts}</td>
      {Object.entries(METRICS).map(([metric, name]) => (
        <td key={metric} data-label={name}>
          <Value
            value={row.numbers[metric]}
            isOffered={!row.not_offered.includes(metric)}
          />
        </td>
      ))}
    </tr>
  )
}

function PostNumbers({ row: { post, numbers, measured_at: measuredAt } }) {
  const known = Object.keys(METRICS).filter((metric) => metric in numbers)
  return (
    <li aria-label={`${post.topic_title}, ${PLATFORMS[post.platform]}`}>
      <div className="text">
        <div className="bar">
          <Link to={`/content/${post.topic_id}`}>
            {post.topic_title}, {PLATFORMS[post.platform]}
          </Link>
          {post.is_mock && <Badge kind="sample">Mock</Badge>}
        </div>
        <p>Published {formatLocalTime(post.published_local)}</p>
        {known.length > 0 ? (
          <p>
            {known
              .map((metric) => `${METRICS[metric]}: ${numbers[metric].toLocaleString()}`)
              .join(', ')}{' '}
            <small className="muted">Measured {formatTime(measuredAt)}</small>
          </p>
        ) : (
          <p className="muted">
            {post.is_mock
              ? 'No numbers, because this was never on a real platform.'
              : 'The platform has not reported numbers yet.'}
          </p>
        )}
      </div>
    </li>
  )
}

const SEEN = {
  views: 'times seen',
  likes: 'likes',
  comments: 'comments',
  shares: 'shares',
  saves: 'saves',
  clicks: 'clicks',
}

// The results in a few words. Only for real posts with real numbers.
function InShort({ data, real }) {
  const sum = (metric) => {
    const known = data.platforms.filter((row) => metric in row.numbers)
    return known.length > 0
      ? known.reduce((total, row) => total + row.numbers[metric], 0)
      : null
  }
  const totals = Object.keys(SEEN)
    .map((metric) => [metric, sum(metric)])
    .filter(([, total]) => total !== null)
  if (totals.length === 0) return null
  const best = data.posts
    .filter(({ post, numbers }) => !post.is_mock && 'views' in numbers)
    .toSorted((a, b) => b.numbers.views - a.numbers.views)[0]
  return (
    <section className="panel" aria-label="In short">
      <h2>In short</h2>
      <p>
        {real} real {real === 1 ? 'post was' : 'posts were'} published in this time.
      </p>
      <ul className="numbers">
        {totals.map(([metric, total]) => (
          <li key={metric}>
            <strong>{total.toLocaleString()}</strong> {SEEN[metric]}
          </li>
        ))}
      </ul>
      {best && (
        <p>
          Seen most often:{' '}
          <Link to={`/content/${best.post.topic_id}`}>{best.post.topic_title}</Link>,{' '}
          {PLATFORMS[best.post.platform]}, {best.numbers.views.toLocaleString()} times.
        </p>
      )}
    </section>
  )
}

// How many posts are in each state. Every bar has its name and number.
function StatusChart({ rows }) {
  const most = Math.max(...rows.map(({ real, mock }) => real + mock), 1)
  const total = rows.reduce((sum, { real, mock }) => sum + real + mock, 0)
  return (
    <section className="panel" aria-label="Status of your posts">
      <h2>Status of your posts</h2>
      <p className="muted">
        {total === 0
          ? 'There are no posts in this time.'
          : 'Posts of this time, and everything that is still planned.'}
      </p>
      {total > 0 && (
        <ul className="bars">
          {rows.map(({ status, real, mock }) => (
            <li key={status}>
              <span>{POST_STATUS[status]}</span>
              <span className="track" aria-hidden="true">
                <span
                  className="fill"
                  style={{ width: `${((real + mock) / most) * 100}%` }}
                />
              </span>
              <span>
                <strong>{real + mock}</strong>
                {mock > 0 && (
                  <small className="muted">
                    {real === 0 ? ' mock' : ` (${mock} mock)`}
                  </small>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function Results({ data }) {
  const count = (name) =>
    data.platforms.reduce((sum, platform) => sum + platform[name], 0)
  const [real, mock] = [count('posts'), count('mock_posts')]
  return (
    <>
      <StatusChart rows={data.statuses} />
      {real === 0 && (
        <p className="notice">
          There are no performance numbers yet, because nothing was posted on a real
          platform.
          {mock > 0 &&
            ` The ${mock} ${mock === 1 ? 'post' : 'posts'} in this time ${mock === 1 ? 'was a mock' : 'were mocks'}, and MarketMind does not make up numbers for mocks.`}
        </p>
      )}
      <InShort data={data} real={real} />
      <section aria-label="Platforms">
        <h2>Platforms</h2>
        <div className="table">
          <table>
            <thead>
              <tr>
                <th>Platform</th>
                <th>Real posts</th>
                <th>Mock posts</th>
                {Object.entries(METRICS).map(([metric, name]) => (
                  <th key={metric}>{name}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.platforms.map((row) => (
                <PlatformRow key={row.platform} row={row} />
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted">
          “No data”: nothing was reported. “Not offered”: the platform does not give
          this number for a post. Platforms count in different ways, so compare a
          platform with itself.
        </p>
      </section>
      <section aria-label="Published posts">
        <h2>Published posts</h2>
        {data.posts.length === 0 && (
          <p className="muted">Nothing was published in this time.</p>
        )}
        <ul className="list">
          {data.posts.map((row) => (
            <PostNumbers key={row.post.id} row={row} />
          ))}
        </ul>
        {data.posts.length === 100 && (
          <p className="muted">These are the newest 100 posts.</p>
        )}
      </section>
    </>
  )
}

export default function Analytics() {
  const [days, setDays] = useState('30')
  const { data, error } = useLoad(`/analytics?days=${days}`)
  return (
    <Page title="Analytics">
      <div className="inline">
        <Field
          label="Time"
          options
          value={days}
          onChange={(event) => setDays(event.target.value)}
        >
          <Options labels={PERIODS} />
        </Field>
      </div>
      <ErrorMessage>{error}</ErrorMessage>
      {data && <Results data={data} />}
    </Page>
  )
}
