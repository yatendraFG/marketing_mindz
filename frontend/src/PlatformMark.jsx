// A coloured square with letters, to find a platform at a glance. These are not the
// logos of the platforms. The name always stands beside it.
const LETTERS = {
  facebook: 'f',
  instagram: 'Ig',
  linkedin: 'in',
  x: 'X',
  youtube: 'Yt',
  pinterest: 'P',
}

export default function PlatformMark({ platform }) {
  return (
    <span className={`platform-mark ${platform}`} aria-hidden="true">
      {LETTERS[platform]}
    </span>
  )
}
