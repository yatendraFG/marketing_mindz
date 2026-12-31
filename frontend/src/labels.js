export const ROLES = {
  company_admin: 'Company Admin',
  marketing_manager: 'Marketing Manager',
  social_media_manager: 'Social Media Manager',
  viewer: 'Viewer',
}

export const PRODUCT_KINDS = { product: 'Product', service: 'Service' }

// Names of the fields that the backend mentions in errors and the audit log.
export const FIELDS = {
  company_name: 'Company name',
  full_name: 'Full name',
  email: 'Email',
  password: 'Password',
  new_password: 'New password',
  name: 'Name',
  time_zone: 'Time zone',
  about: 'About the company',
  website: 'Website',
  location: 'Location',
  industry: 'Industry',
  target_market: 'Target market',
  description: 'Description',
  needs: 'Needs',
  voice: 'Brand voice',
  dos: 'Do',
  donts: "Don't",
  preferred_words: 'Preferred words',
  banned_words: 'Banned words',
}

// What GET /api/profile/missing can report.
export const MISSING = {
  about: FIELDS.about,
  industry: FIELDS.industry,
  target_market: FIELDS.target_market,
  products: 'At least one product or service',
  audiences: 'At least one audience',
  objectives: 'At least one objective',
  website: FIELDS.website,
  location: FIELDS.location,
  brand_voice: FIELDS.voice,
  brand_dos: 'What your content should do',
  brand_donts: 'What your content should not do',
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
  company_settings_changed: 'Changed the company settings',
  profile_changed: 'Changed the business profile',
  brand_changed: 'Changed the brand guidelines',
  products_added: 'Added a product or service',
  products_changed: 'Changed a product or service',
  products_removed: 'Removed a product or service',
  audiences_added: 'Added an audience',
  audiences_changed: 'Changed an audience',
  audiences_removed: 'Removed an audience',
  objectives_added: 'Added an objective',
  objectives_changed: 'Changed an objective',
  objectives_removed: 'Removed an objective',
}

export const actionLabel = (action) => ACTIONS[action] || action

export function detailsText(details) {
  if (!details) return ''
  const { email, role, from, to, by, fields = [] } = details
  return [
    email,
    role && (ROLES[role] || role),
    from && to && `${ROLES[from] || from} to ${ROLES[to] || to}`,
    by && `from the ${by}`,
    ...fields.map((field) => FIELDS[field] || field),
  ]
    .filter(Boolean)
    .join(', ')
}

export const formatTime = (value) =>
  new Date(value).toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
