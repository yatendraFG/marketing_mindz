// Posts for a week: about different topics, or several about the same one.
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { useLoad } from '../hooks.js'
import PostMaker, { MAX_POSTS, NoAccount, Platforms } from '../PostMaker.jsx'
import { ErrorMessage, Field, Page } from '../ui.jsx'

const COUNTS = [3, 5, 7]
const FOR_EACH = [1, 2, 3, 5] // posts about one topic

function Choice({ legend, name, options, value, onChange }) {
  return (
    <fieldset className="options">
      <legend>{legend}</legend>
      {options.map(([option, label]) => (
        <label key={option}>
          <input
            type="radio"
            name={name}
            checked={value === option}
            onChange={() => onChange(option)}
          />
          <span>{label}</span>
        </label>
      ))}
    </fieldset>
  )
}

// Which topics of My topics, or a new one.
function ChooseTopics({ saved, chosen, onChange, own, onOwn }) {
  return (
    <>
      {saved.length > 0 && (
        <fieldset className="options choose-topics">
          <legend>My topics</legend>
          {saved.map(({ id, title }) => (
            <label key={id}>
              <input
                type="checkbox"
                checked={chosen.includes(id)}
                onChange={(event) =>
                  onChange(
                    event.target.checked
                      ? [...chosen, id]
                      : chosen.filter((other) => other !== id),
                  )
                }
              />
              <span>{title}</span>
            </label>
          ))}
        </fieldset>
      )}
      <Field
        label="A topic of your own"
        required={false}
        maxLength={200}
        value={own}
        onChange={(event) => onOwn(event.target.value)}
        placeholder="Such as: Diwali gift packs"
      />
      <p className="muted">
        You can collect more on <Link to="/ideas">Find topics</Link>.
      </p>
    </>
  )
}

function Start({ connected, saved, onStart, busy, error }) {
  const [parameters] = useSearchParams()
  const wanted = saved.filter(({ id }) => String(id) === parameters.get('idea'))
  const [isOwnChoice, setIsOwnChoice] = useState(wanted.length > 0)
  const [chosen, setChosen] = useState(wanted.map(({ id }) => id))
  const [own, setOwn] = useState('')
  const [count, setCount] = useState(5)
  const [forEach, setForEach] = useState(3)
  const [platforms, setPlatforms] = useState(connected.map((row) => row.platform))
  if (connected.length === 0) {
    return <NoAccount />
  }
  const topics = saved.filter(({ id }) => chosen.includes(id))
  const total = isOwnChoice
    ? (topics.length + (own.trim() ? 1 : 0)) * forEach
    : count
  return (
    <section className="panel step" aria-label="Prepare the posts">
      <p>
        MarketMind writes the posts from your own information. Nothing goes out before
        you select it.
      </p>
      <Choice
        legend="What should they be about?"
        name="about"
        options={[
          [false, 'Different topics, chosen for me'],
          [true, 'Topics that I choose'],
        ]}
        value={isOwnChoice}
        onChange={setIsOwnChoice}
      />
      {isOwnChoice ? (
        <>
          <ChooseTopics
            saved={saved}
            chosen={chosen}
            onChange={setChosen}
            own={own}
            onOwn={setOwn}
          />
          <Choice
            legend="How many posts about each topic?"
            name="each"
            options={FOR_EACH.map((number) => [
              number,
              `${number} ${number === 1 ? 'post' : 'posts'}`,
            ])}
            value={forEach}
            onChange={setForEach}
          />
        </>
      ) : (
        <Choice
          legend="How many posts?"
          name="count"
          options={COUNTS.map((number) => [number, `${number} posts`])}
          value={count}
          onChange={setCount}
        />
      )}
      <Platforms
        legend="Where should they go?"
        accounts={connected}
        chosen={platforms}
        onChange={setPlatforms}
      />
      {platforms.includes('instagram') && (
        <p className="notice">
          Instagram needs a picture or video for every post. You add it before you
          select the post.
        </p>
      )}
      {total > MAX_POSTS && (
        <p className="message error">
          These are {total} posts. At most {MAX_POSTS} are possible at once.
        </p>
      )}
      <ErrorMessage>{error}</ErrorMessage>
      <button
        type="button"
        className="primary big"
        disabled={busy || platforms.length === 0 || total === 0 || total > MAX_POSTS}
        onClick={() =>
          onStart({
            count: total,
            platforms,
            topics: isOwnChoice ? topics : null,
            own: isOwnChoice ? own.trim() : '',
            forEach,
          })
        }
      >
        {total === 1 ? 'Prepare 1 post' : `Prepare ${total || ''} posts`}
      </button>
    </section>
  )
}

export default function MyWeek() {
  const { data, error } = useLoad('/accounts')
  return (
    <Page title="My week">
      <ErrorMessage>{error}</ErrorMessage>
      {data && (
        <PostMaker connected={data.filter((row) => row.is_connected)} Start={Start} />
      )}
    </Page>
  )
}
