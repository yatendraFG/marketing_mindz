// The month and week view that topics and the social media calendar share.
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Link } from 'react-router'
import {
  addDays,
  addMonths,
  daysFrom,
  formatDate,
  formatLongDay,
  formatMonth,
  formatWeekday,
  weekday,
} from './dates.js'

export function CalendarBar({ period }) {
  const { day, start, end, isWeek, show } = period
  const move = (count) =>
    show(isWeek ? addDays(start, 7 * count) : addMonths(start, count))
  return (
    <div className="bar calendar-bar">
      <h2>
        {isWeek ? `${formatDate(start)} to ${formatDate(end)}` : formatMonth(start)}
      </h2>
      <div className="row">
        <button
          type="button"
          className="icon"
          aria-label={isWeek ? 'Previous week' : 'Previous month'}
          onClick={() => move(-1)}
        >
          <ChevronLeft />
        </button>
        <button
          type="button"
          className="icon"
          aria-label={isWeek ? 'Next week' : 'Next month'}
          onClick={() => move(1)}
        >
          <ChevronRight />
        </button>
        <button
          type="button"
          aria-pressed={!isWeek}
          onClick={() => show(day, false)}
        >
          Month
        </button>
        <button type="button" aria-pressed={isWeek} onClick={() => show(day, true)}>
          Week
        </button>
      </div>
    </div>
  )
}

// entries: { key, day, to, colour, title, note }. On a phone, days without
// entries are left out. With onOpenDay, every day is a button.
export function Calendar({ period, entries, today, openDay, onOpenDay }) {
  return (
    <ol className="calendar" aria-label="Calendar">
      {daysFrom(period.start, period.end).map((day, index) => {
        const own = entries.filter((entry) => entry.day === day)
        const classes = [own.length === 0 && 'empty', day === today && 'today']
        const date = (
          <time dateTime={day} aria-label={formatLongDay(day)}>
            <span className="muted">{formatWeekday(day)}</span>{' '}
            {Number(day.slice(8))}
          </time>
        )
        return (
          <li
            key={day}
            className={classes.filter(Boolean).join(' ')}
            style={index === 0 ? { gridColumnStart: weekday(day) } : undefined}
          >
            {onOpenDay ? (
              <button
                type="button"
                className="day"
                aria-label={`Open ${formatLongDay(day)}`}
                aria-pressed={day === openDay}
                onClick={() => onOpenDay(day)}
              >
                {date}
              </button>
            ) : (
              date
            )}
            {own.map(({ key, to, colour, title, note }) => (
              <Link key={key} className={`topic ${colour}`} to={to}>
                {title}
                <small>{note}</small>
              </Link>
            ))}
          </li>
        )
      })}
    </ol>
  )
}
