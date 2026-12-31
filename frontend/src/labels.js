export const ROLES = {
  company_admin: 'Company Admin',
  marketing_manager: 'Marketing Manager',
  social_media_manager: 'Social Media Manager',
  viewer: 'Viewer',
}

const ACTIONS = {
  company_registered: 'Company registered',
  login: 'Signed in',
  login_failed: 'Wrong password',
  logout: 'Signed out',
  member_invited: 'Invited a team member',
  invitation_cancelled: 'Cancelled an invitation',
  invitation_accepted: 'Joined the team',
  role_changed: 'Changed a role',
  member_removed: 'Removed a team member',
  reset_link_created: 'Created a password reset link',
  password_reset: 'Set a new password with a link',
  password_changed: 'Changed their password',
}

export const actionLabel = (action) => ACTIONS[action] || action

export function detailsText(details) {
  if (!details) return ''
  const { email, role, from, to, by } = details
  return [
    email,
    role && (ROLES[role] || role),
    from && to && `${ROLES[from] || from} to ${ROLES[to] || to}`,
    by && `from the ${by}`,
  ]
    .filter(Boolean)
    .join(', ')
}

export const formatTime = (value) =>
  new Date(value).toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
