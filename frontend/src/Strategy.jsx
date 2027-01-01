// Parts of the strategy pages.
import { useState } from 'react'
import { api } from './api.js'
import { useUnsaved } from './hooks.js'
import {
  evidenceText,
  FIELDS,
  STRATEGY_SECTIONS,
  STRATEGY_STATUS,
  suggestedValues,
} from './labels.js'
import { SuggestedFacts, SuggestedFields } from './Suggested.jsx'
import { Badge, Field, Options, SaveForm } from './ui.jsx'

const KINDS = {
  waiting: 'busy',
  writing: 'busy',
  approved: 'good',
  failed: 'bad',
  rejected: 'bad',
}

export function StrategyStatus({ status }) {
  return (
    <Badge kind={KINDS[status] || 'neutral'}>{STRATEGY_STATUS[status]}</Badge>
  )
}

export function StrategyText({ strategy }) {
  const top = strategy.items
    .filter((item) => item.top_rank)
    .sort((a, b) => a.top_rank - b.top_rank)
  return (
    <>
      <section aria-label="Summary">
        <h2>Summary</h2>
        <p className="text">{strategy.summary}</p>
      </section>
      {top.length > 0 && (
        <section className="panel" aria-label="Top opportunities">
          <h2>Top opportunities</h2>
          <ol>
            {top.map((item) => (
              <li key={item.id}>
                <strong>{item.title}</strong>{' '}
                <span className="muted">{STRATEGY_SECTIONS[item.section]}</span>
              </li>
            ))}
          </ol>
        </section>
      )}
      {Object.entries(STRATEGY_SECTIONS).map(([section, title]) => {
        const items = strategy.items.filter((item) => item.section === section)
        if (items.length === 0) return null
        return (
          <section key={section} aria-label={title}>
            <h2>{title}</h2>
            <ul className="list">
              {items.map((item) => (
                <li key={item.id}>
                  <div className="text">
                    <strong>{item.title}</strong>
                    <p>{item.text}</p>
                    <p>
                      <strong>Why:</strong> {item.reasoning}
                    </p>
                    <SuggestedFacts one={item} />
                    <small className="muted">
                      {evidenceText(item.evidence)}
                    </small>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        )
      })}
    </>
  )
}

const ORDER = Object.keys(STRATEGY_SECTIONS)

// Changes the whole text at once. onSaved gets the saved strategy.
export function StrategyEditor({ strategy, onSaved, onCancel }) {
  const [items, setItems] = useState(() =>
    strategy.items.map((item) => ({ ...item, key: `old-${item.id}` })),
  )
  const [added, setAdded] = useState(0)
  const markUnsaved = useUnsaved() // for adding and removing; SaveForm sees typing

  function add() {
    const item = { key: `new-${added}`, section: ORDER[0] }
    setAdded(added + 1)
    setItems([...items, item])
    markUnsaved(true)
  }

  function remove(key) {
    setItems(items.filter((item) => item.key !== key))
    markUnsaved(true)
  }

  async function save(values) {
    const saved = await api.put(`/strategies/${strategy.id}`, {
      version: strategy.version,
      title: values.title,
      summary: values.summary,
      items: items
        .map(({ key, id }) => ({
          id,
          section: values[`${key}-section`],
          title: values[`${key}-title`],
          text: values[`${key}-text`],
          reasoning: values[`${key}-reasoning`],
          top_rank: values[`${key}-top_rank`],
          period: values[`${key}-period`],
          ...suggestedValues(values, `${key}-`),
        }))
        .sort((a, b) => ORDER.indexOf(a.section) - ORDER.indexOf(b.section)),
    })
    markUnsaved(false)
    // Afterwards, because the form first has to notice that it is saved.
    setTimeout(() => onSaved(saved))
  }

  return (
    <SaveForm onSave={save} onCancel={onCancel}>
      <Field
        label="Title"
        name="title"
        maxLength={200}
        defaultValue={strategy.title}
      />
      <Field
        label="Summary"
        name="summary"
        multiline
        maxLength={5000}
        defaultValue={strategy.summary}
      />
      {items.map(({ key, section, title, text, reasoning, ...rest }, index) => (
        <section key={key} aria-label={`Item ${index + 1}`}>
          <div className="bar">
            <h2>Item {index + 1}</h2>
            <button
              type="button"
              className="danger"
              disabled={items.length === 1}
              onClick={() => remove(key)}
            >
              Remove item
            </button>
          </div>
          <Field
            label="Part"
            name={`${key}-section`}
            options
            defaultValue={section}
          >
            <Options labels={STRATEGY_SECTIONS} />
          </Field>
          <Field
            label="Item title"
            name={`${key}-title`}
            maxLength={200}
            defaultValue={title}
          />
          <Field
            label="Text"
            name={`${key}-text`}
            multiline
            maxLength={5000}
            defaultValue={text}
          />
          <Field
            label="Why"
            name={`${key}-reasoning`}
            multiline
            maxLength={5000}
            defaultValue={reasoning}
          />
          <SuggestedFields one={rest} prefix={`${key}-`} />
          <div className="inline">
            <Field
              label={FIELDS.period}
              name={`${key}-period`}
              required={false}
              maxLength={100}
              defaultValue={rest.period ?? ''}
              hint="For example: Weeks 1 to 4"
            />
            <Field
              label={FIELDS.top_rank}
              name={`${key}-top_rank`}
              options
              required={false}
              defaultValue={rest.top_rank ?? ''}
            >
              <option value="">No</option>
              <Options labels={{ 1: '1', 2: '2', 3: '3', 4: '4', 5: '5' }} />
            </Field>
          </div>
        </section>
      ))}
      <p>
        <button type="button" disabled={items.length >= 60} onClick={add}>
          Add item
        </button>
      </p>
    </SaveForm>
  )
}
