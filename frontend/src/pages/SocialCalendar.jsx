// Planned, approved, scheduled, published and rejected content, day by day.
import { useState } from 'react'
import { Link } from 'react-router'
import { Calendar, CalendarBar } from '../Calendar.jsx'
import Day from '../Day.jsx'
import { canPublish, useAccount, useLoad, usePeriod } from '../hooks.js'
import { CALENDAR_STATES, calendarColour, PLATFORMS } from '../labels.js'
import { PostRow } from '../Post.jsx'
import { Badge, ErrorMessage, Field, Options, Page } from '../ui.jsx'

// Content that waits for somebody, before it can become a post.
function ContentRow({ item }) {
  return (
    <li>
      <div className="text">
        <Link to={`/content/${item.topic_id}`}>
          {item.title}, {PLATFORMS[item.platform]}
        </Link>{' '}
        <Badge kind={calendarColour(item.state)}>{CALENDAR_STATES[item.state]}</Badge>{' '}
        {item.is_sample && <Badge kind="sample">Sample</Badge>}
      </div>
    </li>
  )
}

function Overview({ today }) {
  const canEdit = canPublish(useAccount().account)
  const period = usePeriod(today)
  const [openDay, setOpenDay] = useState(null)
  const range = `start=${period.start}&end=${period.end}`
  const { data, error, reload } = useLoad(`/calendar?${range}`)
  const topics = useLoad(`/topics?${range}`)
  const ofDay = (data || []).filter(({ day }) => day === openDay)
  const withoutContent = ofDay
    .filter((item) => !item.platform)
    .map((item) => item.topic_id)
  const changed = () => {
    reload()
    topics.reload()
  }
  const [platform, setPlatform] = useState('')
  const [state, setState] = useState('')
  const items = (data || []).filter(
    (item) =>
      item.day >= period.start &&
      item.day <= period.end &&
      (!platform || item.platform === platform) &&
      (!state || item.state === state),
  )
  const entries = items.map((item) => ({
    key: `${item.topic_id} ${item.platform}`,
    day: item.day,
    to: item.platform ? `/content/${item.topic_id}` : `/topics/${item.topic_id}`,
    colour: calendarColour(item.state),
    title: item.title,
    note: [
      item.time?.slice(0, 5),
      PLATFORMS[item.platform] || 'No platform yet',
      CALENDAR_STATES[item.state] + (item.is_mock ? ' (mock)' : ''),
    ]
      .filter(Boolean)
      .join(', '),
  }))
  return (
    <>
      <div className="inline">
        <Field
          label="Platform"
          options
          required={false}
          value={platform}
          onChange={(event) => setPlatform(event.target.value)}
        >
          <option value="">All platforms</option>
          <Options labels={PLATFORMS} />
        </Field>
        <Field
          label="Status"
          options
          required={false}
          value={state}
          onChange={(event) => setState(event.target.value)}
        >
          <option value="">Every status</option>
          <Options labels={CALENDAR_STATES} />
        </Field>
      </div>
      <CalendarBar period={period} />
      <ErrorMessage>{error || topics.error}</ErrorMessage>
      <Calendar
        period={period}
        entries={entries}
        today={today}
        openDay={openDay}
        onOpenDay={(day) => setOpenDay(day === openDay ? null : day)}
      />
      {openDay >= period.start && openDay <= period.end && (
        <Day
          key={openDay}
          day={openDay}
          today={today}
          topics={(topics.data || []).filter(({ id }) => withoutContent.includes(id))}
          isEmpty={ofDay.length === 0}
          canEdit={canEdit}
          onChanged={changed}
          onClose={() => setOpenDay(null)}
          actions={
            canEdit &&
            openDay >= today && (
              <Link className="button primary" to={`/create?day=${openDay}`}>
                Create post for this day
              </Link>
            )
          }
        >
          {ofDay.map((item) =>
            item.post ? (
              <PostRow key={item.post.id} post={item.post} onChanged={changed} />
            ) : (
              item.platform && (
                <ContentRow key={`${item.topic_id} ${item.platform}`} item={item} />
              )
            ),
          )}
        </Day>
      )}
      {data && items.length === 0 && (
        <p className="muted">
          {data.length === 0 ? 'Nothing here yet.' : 'Nothing with this filter.'}
        </p>
      )}
    </>
  )
}

export default function SocialCalendar() {
  const planning = useLoad('/topics/planning')
  return (
    <Page title="Calendar">
      <p className="muted">
        Choose a day to approve, move, cancel or add posts. Scheduled posts go out by
        themselves.
      </p>
      <ErrorMessage>{planning.error}</ErrorMessage>
      {planning.data && <Overview today={planning.data.today} />}
    </Page>
  )
}
