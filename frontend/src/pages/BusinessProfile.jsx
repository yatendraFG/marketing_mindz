import { useState } from 'react'
import { api } from '../api.js'
import { canEditProfile, useAccount, useAction, useLoad } from '../hooks.js'
import { FIELDS, LANGUAGES, PLATFORMS, PRODUCT_KINDS } from '../labels.js'
import {
  ConfirmButton,
  ErrorMessage,
  Facts,
  Field,
  Options,
  Page,
  SaveForm,
} from '../ui.jsx'

// The parts of the profile that are saved one by one.
const PARTS = [
  {
    title: 'Identity',
    fields: ['about', 'website', 'location'],
    inputs: (profile) => (
      <>
        <Field
          label={FIELDS.about}
          name="about"
          multiline
          required={false}
          maxLength={5000}
          defaultValue={profile.about}
          hint="What does your company do, and what makes it special?"
        />
        <Field
          label={FIELDS.website}
          name="website"
          required={false}
          maxLength={500}
          defaultValue={profile.website}
          hint="For example https://example.com"
        />
        <Field
          label={FIELDS.location}
          name="location"
          required={false}
          maxLength={200}
          defaultValue={profile.location}
        />
      </>
    ),
  },
  {
    title: 'Business',
    fields: ['industry', 'category', 'target_market'],
    inputs: (profile) => (
      <>
        <Field
          label={FIELDS.industry}
          name="industry"
          required={false}
          maxLength={200}
          defaultValue={profile.industry}
          hint="For example: Food"
        />
        <Field
          label={FIELDS.category}
          name="category"
          required={false}
          maxLength={200}
          defaultValue={profile.category}
          hint="Your kind of business within the industry. For example: Artisan bakery"
        />
        <Field
          label={FIELDS.target_market}
          name="target_market"
          multiline
          required={false}
          maxLength={5000}
          defaultValue={profile.target_market}
          hint="Places or groups of customers that you sell to"
        />
      </>
    ),
  },
  {
    title: 'Social media',
    fields: ['platforms', 'language'],
    // Boxes that are not ticked are missing in a form, so all are looked up.
    read: (values) => ({
      language: values.language,
      platforms: Object.keys(PLATFORMS).filter((name) => values[`on-${name}`]),
    }),
    show: (profile) => ({
      platforms: profile.platforms?.map((name) => PLATFORMS[name]).join(', '),
      language: profile.language || 'English',
    }),
    inputs: (profile) => (
      <>
        <fieldset className="options">
          <legend>Where do you want to post?</legend>
          {Object.entries(PLATFORMS).map(([name, label]) => (
            <label key={name}>
              <input
                type="checkbox"
                name={`on-${name}`}
                defaultChecked={profile.platforms?.includes(name)}
              />
              <span>{label}</span>
            </label>
          ))}
        </fieldset>
        <Field
          label={FIELDS.language}
          name="language"
          options
          defaultValue={profile.language || 'English'}
          hint="The AI writes posts in this language. Strategies and topics stay in English."
        >
          {LANGUAGES.map((name) => (
            <option key={name}>{name}</option>
          ))}
        </Field>
      </>
    ),
  },
]

const LISTS = [
  {
    path: '/profile/products',
    title: 'Products and services',
    one: 'product or service',
    name: (item) => item.name,
    text: (item) => item.description,
    label: (item) => PRODUCT_KINDS[item.kind],
    inputs: (item) => (
      <>
        <Field label="Type" name="kind" options defaultValue={item?.kind}>
          <Options labels={PRODUCT_KINDS} />
        </Field>
        <Field
          label="Name"
          name="name"
          maxLength={200}
          defaultValue={item?.name}
        />
        <Field
          label="Description"
          name="description"
          multiline
          required={false}
          maxLength={5000}
          defaultValue={item?.description}
        />
      </>
    ),
  },
  {
    path: '/profile/audiences',
    title: 'Audiences',
    one: 'audience',
    name: (item) => item.name,
    text: (item) => item.needs,
    inputs: (item) => (
      <>
        <Field
          label="Who are they?"
          name="name"
          maxLength={200}
          defaultValue={item?.name}
        />
        <Field
          label="What do they need?"
          name="needs"
          multiline
          required={false}
          maxLength={5000}
          defaultValue={item?.needs}
        />
      </>
    ),
  },
  {
    path: '/profile/objectives',
    title: 'Objectives',
    one: 'objective',
    name: (item) => item.description,
    inputs: (item) => (
      <Field
        label="Business goal"
        name="description"
        multiline
        maxLength={5000}
        defaultValue={item?.description}
        hint="What the business wants to reach. For example: Open a second shop"
      />
    ),
  },
  {
    path: '/profile/marketing_goals',
    title: 'Marketing goals',
    one: 'marketing goal',
    name: (item) => item.description,
    inputs: (item) => (
      <Field
        label="Marketing goal"
        name="description"
        multiline
        maxLength={5000}
        defaultValue={item?.description}
        hint="What marketing should do for that. For example: Get more orders from Instagram"
      />
    ),
  },
]

function ProfileParts({ canEdit }) {
  const loaded = useLoad('/profile')
  const [saved, setSaved] = useState(null)
  const profile = saved || loaded.data

  if (!profile) return <ErrorMessage>{loaded.error}</ErrorMessage>
  return PARTS.map(({ title, fields, inputs, read, show }) => (
    <section key={title} aria-label={title}>
      <h2>{title}</h2>
      {canEdit ? (
        <SaveForm
          onSave={async (values) =>
            setSaved(
              await api.put('/profile', {
                ...profile,
                ...(read ? read(values) : values),
              }),
            )
          }
        >
          {inputs(profile)}
        </SaveForm>
      ) : (
        <Facts values={show ? show(profile) : profile} fields={fields} />
      )}
    </section>
  ))
}

function ItemList({ list, canEdit }) {
  const { data, error, reload } = useLoad(list.path)
  const { busy, error: removeError, run } = useAction()
  const [open, setOpen] = useState(null) // the ID being edited, or 'new'

  const save = (item) => async (values) => {
    if (item) {
      const change = { ...values, version: item.version }
      await api.put(`${list.path}/${item.id}`, change)
    } else {
      await api.post(list.path, values)
    }
    setOpen(null)
    reload()
  }
  const remove = (item) =>
    run(async () => {
      try {
        await api.delete(`${list.path}/${item.id}?version=${item.version}`)
      } finally {
        reload()
      }
    })

  return (
    <section aria-label={list.title}>
      <h2>{list.title}</h2>
      <ErrorMessage>{removeError || error}</ErrorMessage>
      {data?.length === 0 && open !== 'new' && (
        <p className="muted">Not filled in yet</p>
      )}
      <ul className="list">
        {data?.map((item) => (
          <li key={item.id}>
            {open === item.id ? (
              <SaveForm onSave={save(item)} onCancel={() => setOpen(null)}>
                {list.inputs(item)}
              </SaveForm>
            ) : (
              <>
                <div className="text">
                  <strong>{list.name(item)}</strong>
                  {list.label && (
                    <span className="muted"> ({list.label(item)})</span>
                  )}
                  {list.text?.(item) && <p>{list.text(item)}</p>}
                </div>
                {canEdit && (
                  <span className="actions">
                    <button
                      type="button"
                      disabled={busy || open !== null}
                      onClick={() => setOpen(item.id)}
                    >
                      Edit
                    </button>
                    <ConfirmButton
                      question="Remove this?"
                      disabled={busy}
                      onConfirm={() => remove(item)}
                    >
                      Remove
                    </ConfirmButton>
                  </span>
                )}
              </>
            )}
          </li>
        ))}
        {open === 'new' && (
          <li>
            <SaveForm onSave={save(null)} onCancel={() => setOpen(null)}>
              {list.inputs()}
            </SaveForm>
          </li>
        )}
      </ul>
      {canEdit && data && open === null && (
        <button type="button" onClick={() => setOpen('new')}>
          Add {list.one}
        </button>
      )}
    </section>
  )
}

export default function BusinessProfile() {
  const canEdit = canEditProfile(useAccount().account)
  return (
    <Page title="Business profile">
      <p className="muted">
        The AI will base its suggestions for your company on this.
        {canEdit && ' Each part is saved separately.'}
      </p>
      <ProfileParts canEdit={canEdit} />
      {LISTS.map((list) => (
        <ItemList key={list.path} list={list} canEdit={canEdit} />
      ))}
    </Page>
  )
}
