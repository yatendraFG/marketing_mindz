// Planned, approved, scheduled, published and rejected content, day by day.
import { useState } from 'react'
import { Calendar, CalendarBar } from '../Calendar.jsx'
import { useLoad, usePeriod } from '../hooks.js'
import { CALENDAR_STATES, calendarColour, PLATFORMS } from '../labels.js'
import { ErrorMessage, Field, Options, Page } from '../ui.jsx'

function Overview({ today }) {
  const period = usePeriod(today)
  const { data, error } = useLoad(
    `/calendar?start=${period.start}&end=${period.end}`,
  )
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
      <ErrorMessage>{error}</ErrorMessage>
      <Calendar period={period} entries={entries} today={today} />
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
        Posts are on the day that they are scheduled for. Everything else is on the
        day that its topic is planned for.
      </p>
      <ErrorMessage>{planning.error}</ErrorMessage>
      {planning.data && <Overview today={planning.data.today} />}
    </Page>
  )
}
