import { PERIODS } from '../labels.js'
import Research from '../Research.jsx'
import { Field, Options, Page } from '../ui.jsx'

export default function MarketResearch() {
  return (
    <Page title="Market research">
      <p className="muted">
        Trends, developments, events, innovations, opportunities and news that
        matter for your company.
      </p>
      <Research
        path="/research/market"
        toBody={({ period }) => ({ period })}
        controls={
          <Field label="Period" name="period" options defaultValue="month">
            <Options labels={PERIODS} />
          </Field>
        }
      />
    </Page>
  )
}
