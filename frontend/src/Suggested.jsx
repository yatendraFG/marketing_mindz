// For whom, why, where and how: shared by strategies and topics.
import { Fragment } from 'react'
import {
  FIELDS,
  PLATFORMS,
  POST_TYPES,
  PRIORITIES,
  SUGGESTED_CHOICES,
} from './labels.js'
import { Field, Options } from './ui.jsx'

// Only what is filled in, in one line for each part.
export function SuggestedFacts({ one }) {
  const facts = [
    ['audience', one.audience],
    ['objective', one.objective],
    ['platform', PLATFORMS[one.platform]],
    ['post_type', POST_TYPES[one.post_type]],
    ['period', one.period],
    ['planned_time', one.planned_time?.slice(0, 5)],
    ['priority', PRIORITIES[one.priority]],
  ].filter(([, value]) => value)
  if (facts.length === 0) return null
  return (
    <dl className="facts">
      {facts.map(([name, value]) => (
        <Fragment key={name}>
          <dt>{FIELDS[name]}</dt>
          <dd>{value}</dd>
        </Fragment>
      ))}
    </dl>
  )
}

// All of them may stay empty. With a prefix, several can be in one form.
export function SuggestedFields({ one = {}, prefix = '' }) {
  return (
    <>
      <div className="inline">
        {['audience', 'objective'].map((name) => (
          <Field
            key={name}
            label={FIELDS[name]}
            name={prefix + name}
            required={false}
            maxLength={200}
            defaultValue={one[name] ?? ''}
          />
        ))}
      </div>
      <div className="inline">
        {Object.entries(SUGGESTED_CHOICES).map(([name, labels]) => (
          <Field
            key={name}
            label={FIELDS[name]}
            name={prefix + name}
            options
            required={false}
            defaultValue={one[name] ?? ''}
          >
            <option value="">Not chosen</option>
            <Options labels={labels} />
          </Field>
        ))}
      </div>
    </>
  )
}
