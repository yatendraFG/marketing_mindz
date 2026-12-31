import { api } from '../api.js'
import { useAccount, useLoad } from '../hooks.js'
import { FIELDS } from '../labels.js'
import { ErrorMessage, Field, Page, SaveForm } from '../ui.jsx'

export default function CompanySettings() {
  const { account, setAccount } = useAccount()
  const settings = useLoad('/company')
  const zones = useLoad('/company/time-zones')

  async function save(values) {
    const { name } = await api.put('/company', values)
    settings.reload()
    setAccount({ ...account, company: { ...account.company, name } })
  }

  return (
    <Page title="Company settings">
      <ErrorMessage>{settings.error || zones.error}</ErrorMessage>
      {settings.data && zones.data && (
        <SaveForm onSave={save}>
          <Field
            label={FIELDS.company_name}
            name="name"
            maxLength={200}
            defaultValue={settings.data.name}
          />
          <Field
            label={FIELDS.time_zone}
            name="time_zone"
            options
            defaultValue={settings.data.time_zone}
            hint="Calendars and scheduled posts will use this"
          >
            {zones.data.map((zone) => (
              <option key={zone}>{zone}</option>
            ))}
          </Field>
        </SaveForm>
      )}
    </Page>
  )
}
