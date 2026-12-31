// Days as text such as "2027-02-01", without times and time zones.
const toDate = (day) => new Date(`${day}T00:00:00Z`)
const toDay = (date) => date.toISOString().slice(0, 10)

export function addDays(day, count) {
  const date = toDate(day)
  date.setUTCDate(date.getUTCDate() + count)
  return toDay(date)
}

export const monthStart = (day) => `${day.slice(0, 7)}-01`

export function addMonths(day, count) {
  const date = toDate(monthStart(day))
  date.setUTCMonth(date.getUTCMonth() + count)
  return toDay(date)
}

// 1 for Monday, 7 for Sunday.
export const weekday = (day) => toDate(day).getUTCDay() || 7

export const weekStart = (day) => addDays(day, 1 - weekday(day))

export function daysFrom(start, end) {
  const days = []
  for (let day = start; day <= end; day = addDays(day, 1)) days.push(day)
  return days
}

export const isDay = (text) =>
  /^\d{4}-\d{2}-\d{2}$/.test(text) &&
  !Number.isNaN(toDate(text).getTime()) &&
  toDay(toDate(text)) === text

const format = (options) => (day) =>
  toDate(day).toLocaleDateString(undefined, { ...options, timeZone: 'UTC' })

export const formatDate = format({ dateStyle: 'medium' })
export const formatMonth = format({ month: 'long', year: 'numeric' })
export const formatWeekday = format({ weekday: 'short' })
export const formatLongDay = format({ dateStyle: 'full' })

// A moment in the company's time zone, such as "2027-02-01T10:00:00".
export const formatLocalTime = (text) =>
  new Date(`${text}Z`).toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone: 'UTC',
  })
