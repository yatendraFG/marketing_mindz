// Everything that is planned, went wrong, or was posted.
import { PostRow } from '../Post.jsx'
import { useLoad, usePolling } from '../hooks.js'
import { ErrorMessage, Page } from '../ui.jsx'

function Group({ title, posts, empty, onChanged }) {
  return (
    <section aria-label={title}>
      <h2>{title}</h2>
      {posts.length === 0 && <p className="muted">{empty}</p>}
      <ul className="list posts">
        {posts.map((post) => (
          <PostRow key={post.id} post={post} onChanged={onChanged} />
        ))}
      </ul>
    </section>
  )
}

export default function Publishing() {
  const attention = useLoad('/posts?group=attention')
  const upcoming = useLoad('/posts?group=upcoming')
  const history = useLoad('/posts?group=history')
  const loads = [attention, upcoming, history]
  const reload = () => loads.forEach((load) => load.reload())
  const error = loads.find((load) => load.error)?.error
  // The worker can post something at any moment.
  usePolling(Boolean(error) || upcoming.data?.length > 0, reload)
  if (!loads.every((load) => load.data)) {
    return (
      <Page title="Publishing">
        <ErrorMessage>{error}</ErrorMessage>
      </Page>
    )
  }
  const all = loads.flatMap((load) => load.data)
  return (
    <Page title="Publishing">
      <p className="muted">
        Only approved content is posted, and only when a person asked for it. The
        worker must be running at that time.
      </p>
      {all.some((post) => post.is_mock) && (
        <p className="notice">
          Posts with the label “Mock” are only for trying out. Nothing is posted on a
          real platform.
        </p>
      )}
      {attention.data.length > 0 && (
        <Group
          title="Needs your decision"
          posts={attention.data}
          onChanged={reload}
        />
      )}
      <Group
        title="Planned"
        posts={upcoming.data}
        empty="Nothing is planned. Open approved content to schedule it."
        onChanged={reload}
      />
      <Group
        title="History"
        posts={history.data}
        empty="Nothing was posted yet."
        onChanged={reload}
      />
    </Page>
  )
}
