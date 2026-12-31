import { useState } from 'react'
import { api } from '../api.js'
import { canEditProfile, useAccount, useLoad } from '../hooks.js'
import { FIELDS } from '../labels.js'
import { ErrorMessage, Facts, Field, Page, SaveForm } from '../ui.jsx'

const TEXTS = {
  voice: 'How should your company sound? For example warm, simple and honest.',
  dos: 'What your content should always do',
  donts: 'What your content should never do',
}
const WORDS = {
  preferred_words: 'Words to use. Separate them with commas or new lines.',
  banned_words: 'Words that must not be used',
}

const splitWords = (text) =>
  text
    .split(/[,\n]/)
    .map((word) => word.trim())
    .filter(Boolean)

export default function BrandGuidelines() {
  const canEdit = canEditProfile(useAccount().account)
  const loaded = useLoad('/brand')
  const [saved, setSaved] = useState(null)
  const brand = saved || loaded.data

  async function save(values) {
    const words = Object.fromEntries(
      Object.keys(WORDS).map((name) => [name, splitWords(values[name])]),
    )
    setSaved(
      await api.put('/brand', { ...values, ...words, version: brand.version }),
    )
  }

  return (
    <Page title="Brand guidelines">
      <p className="muted">All content for your company will follow these.</p>
      <ErrorMessage>{loaded.error}</ErrorMessage>
      {brand && canEdit && (
        <SaveForm onSave={save}>
          {Object.entries(TEXTS).map(([name, hint]) => (
            <Field
              key={name}
              label={FIELDS[name]}
              name={name}
              multiline
              required={false}
              maxLength={5000}
              defaultValue={brand[name]}
              hint={hint}
            />
          ))}
          {Object.entries(WORDS).map(([name, hint]) => (
            <Field
              key={name}
              label={FIELDS[name]}
              name={name}
              multiline
              required={false}
              defaultValue={brand[name].join(', ')}
              hint={hint}
            />
          ))}
        </SaveForm>
      )}
      {brand && !canEdit && (
        <Facts
          values={{
            ...brand,
            preferred_words: brand.preferred_words.join(', '),
            banned_words: brand.banned_words.join(', '),
          }}
          fields={[...Object.keys(TEXTS), ...Object.keys(WORDS)]}
        />
      )}
    </Page>
  )
}
