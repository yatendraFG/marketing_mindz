// Parts of the topic pages.
import { TOPIC_KINDS, TOPIC_STATUS, topicColour } from './labels.js'
import { SuggestedFields } from './Suggested.jsx'
import { Badge, Field, Options, SaveForm } from './ui.jsx'

export function TopicStatus({ status }) {
  return <Badge kind={topicColour(status)}>{TOPIC_STATUS[status]}</Badge>
}

export function TopicForm({ topic = {}, today, onSave, onCancel }) {
  return (
    <SaveForm onSave={onSave} onCancel={onCancel}>
      <div className="inline">
        <Field
          label="Day"
          name="planned_on"
          type="date"
          // An old topic may keep its day in the past.
          min={topic.planned_on < today ? topic.planned_on : today}
          defaultValue={topic.planned_on || today}
        />
        <Field
          label="Time"
          name="planned_time"
          type="time"
          required={false}
          defaultValue={topic.planned_time?.slice(0, 5)}
        />
        <Field label="Kind" name="kind" options defaultValue={topic.kind}>
          <Options labels={TOPIC_KINDS} />
        </Field>
      </div>
      <Field
        label="Title"
        name="title"
        maxLength={200}
        defaultValue={topic.title}
      />
      <Field
        label="Text"
        name="text"
        multiline
        maxLength={5000}
        defaultValue={topic.text}
      />
      <Field
        label="Why"
        name="reasoning"
        multiline
        maxLength={5000}
        defaultValue={topic.reasoning}
      />
      <SuggestedFields one={topic} />
    </SaveForm>
  )
}
