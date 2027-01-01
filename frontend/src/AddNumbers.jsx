// Brings in a table: choose a file, say what its columns mean, and add the numbers.
import { useState } from 'react'
import { Upload as UploadIcon } from 'lucide-react'
import { api } from './api.js'
import { useAction, useUnsaved } from './hooks.js'
import { ErrorMessage, Field, Options, SuccessMessage } from './ui.jsx'

const HOW = { total: 'Add up', average: 'Average' }
const BETTER = {
  more: 'More is better',
  less: 'Less is better',
  neither: 'Neither',
}
const DAY_FIRST = { true: 'Day first (31/12)', false: 'Month first (12/31)' }

// Only a first guess. The person sees it and can change it.
const usualHow = (name) =>
  /price|rate|rating|average|avg|margin|%|percent/i.test(name) ? 'average' : 'total'
const usualBetter = (name) =>
  /cost|expense|spend|complaint|refund|return/i.test(name) ? 'less' : 'more'

function NumberColumn({ column }) {
  const [isUsed, setUsed] = useState(true)
  const field = (name) => `${name}-${column.position}`
  return (
    <fieldset className="number-column">
      <label className="check">
        <input
          type="checkbox"
          name={field('use')}
          checked={isUsed}
          onChange={(event) => setUsed(event.target.checked)}
        />
        <span>
          {column.name}{' '}
          <small className="muted">such as {column.examples.join(', ')}</small>
        </span>
      </label>
      {isUsed && (
        <div className="inline">
          <Field
            label="Name"
            name={field('name')}
            defaultValue={column.name}
            maxLength={200}
          />
          <Field
            label="For a period"
            name={field('how')}
            options
            defaultValue={usualHow(column.name)}
          >
            <Options labels={HOW} />
          </Field>
          <Field
            label="Good news"
            name={field('better')}
            options
            defaultValue={usualBetter(column.name)}
          >
            <Options labels={BETTER} />
          </Field>
        </div>
      )}
    </fieldset>
  )
}

function choicesOf(values, numbers) {
  return {
    date: Number(values.date),
    day_first: values.day_first !== 'false',
    group: values.group === '' ? null : Number(values.group),
    metrics: numbers
      .filter(({ position }) => values[`use-${position}`])
      .map(({ position }) => ({
        column: position,
        name: values[`name-${position}`],
        how: values[`how-${position}`],
        better: values[`better-${position}`],
      })),
  }
}

const namesOf = (columns) =>
  Object.fromEntries(columns.map(({ position, name }) => [position, name]))

function Choose({ table, busy, onAdd, onCancel }) {
  const of = (kind) => table.columns.filter((column) => column.kind === kind)
  const [dates, numbers, texts] = [of('date'), of('number'), of('text')]
  const [date, setDate] = useState(dates[0]?.position)
  const [problem, setProblem] = useState(null)

  if (dates.length === 0 || numbers.length === 0) {
    return (
      <>
        <ErrorMessage>
          {dates.length === 0
            ? 'No column with dates was found. Every row needs a day or month, such as 2026-12-31.'
            : 'No column with numbers was found.'}
        </ErrorMessage>
        <button type="button" onClick={onCancel}>
          Choose another file
        </button>
      </>
    )
  }

  function submit(event) {
    event.preventDefault()
    const values = Object.fromEntries(new FormData(event.target))
    const choices = choicesOf(values, numbers)
    const count = choices.metrics.length
    const wrong =
      count === 0
        ? 'Choose at least one number.'
        : count > 10
          ? 'Choose at most 10 numbers.'
          : null
    setProblem(wrong)
    if (!wrong) onAdd(choices)
  }

  const isOpen = dates.find(({ position }) => position === date).day_first === null
  return (
    <form onSubmit={submit}>
      <p>
        <strong>{table.file.name}</strong> has {table.rows.toLocaleString()} rows. What
        do its columns mean?
      </p>
      <div className="inline">
        <Field
          label="Date"
          name="date"
          options
          value={date}
          onChange={(event) => setDate(Number(event.target.value))}
        >
          <Options labels={namesOf(dates)} />
        </Field>
        {isOpen && (
          <Field
            label="How are the dates written?"
            name="day_first"
            options
            defaultValue="true"
          >
            <Options labels={DAY_FIRST} />
          </Field>
        )}
        <Field label="Split by" name="group" options required={false} defaultValue="">
          <option value="">Nothing</option>
          <Options labels={namesOf(texts)} />
        </Field>
      </div>
      {!isOpen && (
        <input
          type="hidden"
          name="day_first"
          value={String(
            dates.find(({ position }) => position === date).day_first,
          )}
        />
      )}
      <h3>Numbers</h3>
      {numbers.map((column) => (
        <NumberColumn key={column.position} column={column} />
      ))}
      <ErrorMessage>{problem}</ErrorMessage>
      <div className="row">
        <button className="primary" disabled={busy}>
          Add these numbers
        </button>
        <button type="button" disabled={busy} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  )
}

export default function AddNumbers({ onAdded }) {
  const [table, setTable] = useState(null) // the preview, with its file
  const [result, setResult] = useState(null)
  const { busy, error, run } = useAction()
  const markUnsaved = useUnsaved()

  function close() {
    setTable(null)
    markUnsaved(false)
  }

  function choose(input) {
    const [file] = input.files
    input.value = '' // so that the same file can be chosen again
    setResult(null)
    run(async () => {
      if (!file) return
      const query = `?name=${encodeURIComponent(file.name)}`
      const found = await api.post(`/business/preview${query}`, file)
      setTable({ ...found, file })
      markUnsaved(true)
    })
  }

  const add = (choices) =>
    run(async () => {
      const query = new URLSearchParams({
        name: table.file.name,
        choices: JSON.stringify(choices),
      })
      setResult(await api.post(`/business/imports?${query}`, table.file))
      close()
      onAdded()
    })

  return (
    <section className="panel" aria-label="Add numbers">
      <h2>Add numbers</h2>
      <p className="muted">
        The first row has the names of the columns, and every other row has a date. For
        the same number and the same days, a newer table replaces the older one. The
        file itself is not kept.
      </p>
      {table ? (
        <Choose table={table} busy={busy} onAdd={add} onCancel={close} />
      ) : (
        <label className="drop">
          <UploadIcon />
          <span className="grow">
            <strong>A table with numbers</strong>
            <small>CSV or XLSX, up to 5 MB</small>
          </span>
          <span className="button primary">Choose file</span>
          <input
            type="file"
            accept=".csv,.xlsx"
            disabled={busy}
            onChange={(event) => choose(event.target)}
          />
        </label>
      )}
      {busy && <p role="status">Reading the table…</p>}
      <ErrorMessage>{error}</ErrorMessage>
      {result && (
        <SuccessMessage>
          Added {result.metrics.join(', ')}.
          {result.notes.length > 0 && ` Left out: ${result.notes.join('; ')}.`}
        </SuccessMessage>
      )}
    </section>
  )
}
