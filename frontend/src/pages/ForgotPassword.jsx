import { Link } from 'react-router'
import { Card } from '../ui.jsx'

export default function ForgotPassword() {
  return (
    <Card title="Forgot password?">
      <p>
        Ask your Company Admin for a <strong>password reset link</strong>. They
        can create one on the Team page. The link works once, for 24 hours.
      </p>
      <p>
        If you are the Company Admin, ask the person who runs MarketMind to
        create the link for you.
      </p>
      <p>
        <Link to="/login">Back to sign in</Link>
      </p>
    </Card>
  )
}
