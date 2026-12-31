export const ROLES = {
  company_admin: 'Company Admin',
  marketing_manager: 'Marketing Manager',
  social_media_manager: 'Social Media Manager',
  viewer: 'Viewer',
}

export const PRODUCT_KINDS = { product: 'Product', service: 'Service' }

// The files that can be uploaded, by the end of their name.
export const FILE_KINDS = ['pdf', 'docx', 'txt', 'xlsx', 'csv', 'pptx', 'json', 'md']

export const DOCUMENT_STATUS = {
  waiting: 'Waiting to be read',
  reading: 'Being read…',
  ready: 'Ready',
  failed: 'Could not be read',
}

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
  category: 'Business category',
  target_market: 'Target market',
  description: 'Description',
  needs: 'Needs',
  voice: 'Brand voice',
  dos: 'Do',
  donts: "Don't",
  preferred_words: 'Preferred words',
  banned_words: 'Banned words',
  question: 'Question',
  notes: 'Notes',
}

// What GET /api/profile/missing can report.
export const MISSING = {
  about: FIELDS.about,
  industry: FIELDS.industry,
  target_market: FIELDS.target_market,
  products: 'At least one product or service',
  audiences: 'At least one audience',
  objectives: 'At least one objective',
  category: FIELDS.category,
  website: FIELDS.website,
  location: FIELDS.location,
  marketing_goals: 'At least one marketing goal',
  brand_voice: FIELDS.voice,
  brand_dos: 'What your content should do',
  brand_donts: 'What your content should not do',
}

// What research or a strategy can report as missing.
export const GAPS = {
  ...MISSING,
  competitor_website: "Text from the competitor's website",
  competitor_research: 'Research about competitors',
}

export const PERIODS = { week: 'Weekly', month: 'Monthly', quarter: 'Quarterly' }

export const RESEARCH_STATUS = {
  waiting: 'Waiting to start',
  running: 'Researching…',
  ready: 'Ready',
  failed: 'Did not work',
}

// The kinds of findings, in the order in which they are shown.
export const CATEGORIES = {
  trend: 'Trends',
  development: 'Market developments',
  event: 'Upcoming events',
  innovation: 'Innovations',
  opportunity: 'Opportunities',
  news: 'News',
  products: 'Products',
  services: 'Services',
  positioning: 'Positioning',
  marketing: 'Marketing',
  social_media: 'Public social media',
  launches: 'New launches',
  business_news: 'Business developments',
  market_moves: 'Market moves',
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
  marketing_goals_added: 'Added a marketing goal',
  marketing_goals_changed: 'Changed a marketing goal',
  marketing_goals_removed: 'Removed a marketing goal',
  document_uploaded: 'Uploaded a document',
  document_removed: 'Removed a document or website',
  section_switched_off: 'Switched off a section',
  section_switched_on: 'Switched on a section',
  website_read_requested: 'Asked to read the website',
  competitors_added: 'Added a competitor',
  competitors_changed: 'Changed a competitor',
  competitors_removed: 'Removed a competitor',
  competitors_confirmed: 'Confirmed a suggested competitor',
  competitor_suggestions_requested: 'Asked for competitor suggestions',
  competitor_research_requested: 'Asked for research about a competitor',
  market_research_requested: 'Asked for market research',
  finding_switched_off: 'Switched off a finding',
  finding_switched_on: 'Switched on a finding',
  strategy_requested: 'Asked for a strategy',
  strategy_new_version_requested: 'Asked the AI for a new version of a strategy',
  strategy_edited: 'Changed a strategy',
  strategy_submitted: 'Sent a strategy for review',
  strategy_approved: 'Approved a strategy',
  strategy_rejected: 'Rejected a strategy',
  strategy_revision_requested: 'Asked for changes to a strategy',
}

export const actionLabel = (action) => ACTIONS[action] || action

export function detailsText(details) {
  if (!details) return ''
  const { name, period, section, email, role, from, to, by, fields = [] } = details
  return [
    name,
    period && PERIODS[period],
    section && `section ${section}`,
    email,
    role && (ROLES[role] || role),
    from && to && `${ROLES[from] || from} to ${ROLES[to] || to}`,
    by && `from the ${by}`,
    ...fields.map((field) => FIELDS[field] || field),
  ]
    .filter(Boolean)
    .join(', ')
}

export const formatSize = (bytes) =>
  bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / 1024 / 1024).toFixed(1)} MB`

export const formatDate = (value) =>
  new Date(value).toLocaleDateString(undefined, { dateStyle: 'medium' })

export const formatTime = (value) =>
  new Date(value).toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
