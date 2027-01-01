import { Link } from 'react-router'
import { api } from '../api.js'
import { useAccount, useLoad } from '../hooks.js'
import { FIELDS, PLATFORMS } from '../labels.js'
import { Badge, ErrorMessage, Field, Page, SaveForm } from '../ui.jsx'

function Connection({ name, isMock, children }) {
  return (
    <li>
      <div className="text">
        <div className="bar">
          <strong>{name}</strong>
          <Badge kind={isMock ? 'sample' : 'good'}>{isMock ? 'Mock' : 'Real'}</Badge>
        </div>
        <p>{children}</p>
      </div>
    </li>
  )
}

// The person who runs MarketMind chooses these in the .env file.
function Connections() {
  const { data, error } = useLoad('/company/connections')
  return (
    <section aria-label="Connections">
      <h2>Connections</h2>
      <ErrorMessage>{error}</ErrorMessage>
      {data && (
        <ul className="list">
          <Connection name="AI" isMock={data.ai_is_mock}>
            {data.ai_is_mock
              ? 'Research, strategies, topics and content are samples. Nothing is sent to an AI company.'
              : `Google Gemini (${data.ai_model}) writes for you. On its free plan, Google may use what it gets, and people may read it. Use it only with test data, never with private information.`}
          </Connection>
          {!data.ai_is_mock && (
            <Connection name="Internet search">
              {data.search_is_connected
                ? 'Research searches the internet with Tavily. It is told what you do and where, your products and the names of competitors.'
                : 'Not connected, so research cannot start. Enter TAVILY_API_KEY in .env.'}
            </Connection>
          )}
          <Connection name="Social media" isMock={data.social_is_mock}>
            {data.social_is_mock
              ? 'Nothing is posted on a real platform.'
              : `${data.real_platforms.map((name) => PLATFORMS[name]).join(' and ')}: approved content is posted on your real accounts, through Buffer. The other platforms are mocks.`}{' '}
            <Link to="/accounts">Social accounts</Link>
          </Connection>
          <Connection name="Search in your documents">
            Runs on the PC of MarketMind, with the model {data.search_model}.
          </Connection>
        </ul>
      )}
    </section>
  )
}

export default function CompanySettings() {
  const { account, setAccount } = useAccount()
  const settings = useLoad('/company')
  const zones = useLoad('/company/time-zones')

  async function save(values) {
    const saved = await api.put('/company', values)
    settings.reload()
    setAccount({ ...account, company: { ...account.company, ...saved } })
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
            hint="Calendars and scheduled posts use this. Posts that are scheduled already keep their moment."
          >
            {zones.data.map((zone) => (
              <option key={zone}>{zone}</option>
            ))}
          </Field>
        </SaveForm>
      )}
      <Connections />
    </Page>
  )
}
