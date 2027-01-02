import { formatMonth } from './dates.js'

export const ROLES = {
  company_admin: 'Company Admin',
  marketing_manager: 'Marketing Manager',
  social_media_manager: 'Social Media Manager',
  viewer: 'Viewer',
}

// What roles may do. The backend decides it: see permissions.py.
export const PERMISSIONS = {
  view_company: 'See the profile, documents, calendar and analytics',
  view_intelligence: 'See research, strategies, topics and content',
  edit_profile: 'Change the profile, brand and documents',
  run_research: 'Run research and manage competitors',
  edit_strategies: 'Write strategies',
  review_strategies: 'Approve strategies',
  edit_topics: 'Write topics',
  review_topics: 'Approve topics',
  edit_content: 'Write content and upload media',
  review_content: 'Approve content',
  publish: 'Schedule and publish',
  connect_accounts: 'Connect social accounts',
  manage_company: 'Manage the team and company settings',
  view_audit_log: 'Read the audit log',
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
  platforms: 'Social media platforms',
  language: 'Language of your posts',
  audience: 'Audience',
  objective: 'Objective',
  platform: 'Platform',
  post_type: 'Type of post',
  priority: 'Priority',
  planned_time: 'Time',
  period: 'When',
  top_rank: 'Top five',
  description: 'Description',
  needs: 'Needs',
  voice: 'Brand voice',
  dos: 'Do',
  donts: "Don't",
  preferred_words: 'Preferred words',
  banned_words: 'Banned words',
  question: 'Question',
  notes: 'Notes',
  title: 'Title',
  summary: 'Summary',
  text: 'Text',
  reasoning: 'Why',
  comment: 'Comment',
  planned_on: 'Day',
  kind: 'Kind',
  caption: 'Caption',
  hashtags: 'Hashtags',
  call_to_action: 'Call to action',
  image_prompt: 'Image prompt',
  video_prompt: 'Video prompt',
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
  market_research: 'Market research',
  business_numbers: 'Your own numbers',
}

export const PERIODS = { week: 'Weekly', month: 'Monthly', quarter: 'Quarterly' }

// The parts of a business report, in this order.
export const INSIGHTS = {
  change: 'Important changes',
  opportunity: 'Opportunities',
  risk: 'Risks',
  competitor: 'Competitors',
  event: 'Market events',
  customer: 'Customers',
  recommendation: 'Recommendations',
}

export const REPORT_STATUS = {
  waiting: 'Waiting to start',
  running: 'Writing the report…',
  ready: 'Ready',
  failed: 'Did not work',
}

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

export const STRATEGY_LENGTHS = { 1: '1 month', 3: '3 months', 6: '6 months' }

export const STRATEGY_STATUS = {
  waiting: 'Waiting to start',
  writing: 'Being written…',
  failed: 'Did not work',
  draft: 'Draft',
  in_review: 'In review',
  revision_requested: 'Changes requested',
  rejected: 'Rejected',
  approved: 'Approved',
  replaced: 'Replaced by a newer one',
}

// The parts of a strategy, in the order in which they are shown and saved.
export const STRATEGY_SECTIONS = {
  growth: 'Growth opportunities',
  recommendation: 'Marketing recommendations',
  campaign: 'Campaign ideas',
  audience: 'Audience opportunities',
  social_media: 'Social media strategy',
  business: 'Advice for your business',
}

export const PLATFORMS = {
  linkedin: 'LinkedIn',
  instagram: 'Instagram',
  facebook: 'Facebook',
  x: 'X',
  youtube: 'YouTube',
  pinterest: 'Pinterest',
}

export const POST_TYPES = {
  picture: 'Picture',
  carousel: 'Several pictures',
  video: 'Video',
  text: 'Only text',
}

export const PRIORITIES = { high: 'High', medium: 'Medium', low: 'Low' }

// Parts of a strategy item and a topic that are chosen from a list.
export const SUGGESTED_CHOICES = {
  platform: PLATFORMS,
  post_type: POST_TYPES,
  priority: PRIORITIES,
}

// What a form says about them. With a prefix, several can be in one form.
export const suggestedValues = (values, prefix = '') =>
  Object.fromEntries(
    ['audience', 'objective', ...Object.keys(SUGGESTED_CHOICES)].map((name) => [
      name,
      values[prefix + name],
    ]),
  )

// The same list as Language in schemas.py.
export const LANGUAGES = [
  'English',
  'Hindi',
  'Hinglish (Hindi in English letters)',
  'Bengali',
  'Gujarati',
  'Kannada',
  'Malayalam',
  'Marathi',
  'Punjabi',
  'Tamil',
  'Telugu',
  'Urdu',
  'Arabic',
  'French',
  'German',
  'Portuguese',
  'Spanish',
]

export const CONTENT_STATUS = {
  waiting: 'Waiting to be written',
  writing: 'Being written…',
  failed: 'Did not work',
  draft: 'Draft',
  in_review: 'In review',
  revision_requested: 'Changes requested',
  rejected: 'Rejected',
  approved: 'Approved',
}

const CONTENT_COLOURS = {
  waiting: 'busy',
  writing: 'busy',
  failed: 'bad',
  rejected: 'bad',
  approved: 'good',
}
export const contentColour = (status) => CONTENT_COLOURS[status] || 'neutral'

export const POST_STATUS = {
  scheduled: 'Scheduled',
  publishing: 'Being published…',
  published: 'Published',
  failed: 'Did not work',
  missed: 'Missed',
  cancelled: 'Cancelled',
}

const POST_COLOURS = {
  scheduled: 'busy',
  publishing: 'busy',
  published: 'good',
  failed: 'bad',
  missed: 'bad',
}
export const postColour = (status) => POST_COLOURS[status] || 'neutral'

export const CALENDAR_STATES = {
  planned: 'Planned',
  in_review: 'In review',
  approved: 'Approved',
  scheduled: 'Scheduled',
  published: 'Published',
  attention: 'Needs a decision',
  rejected: 'Rejected',
}

const CALENDAR_COLOURS = {
  approved: 'good',
  scheduled: 'busy',
  published: 'good',
  attention: 'bad',
  rejected: 'bad',
}
export const calendarColour = (state) => CALENDAR_COLOURS[state] || 'neutral'

export const METRICS = {
  views: 'Views',
  likes: 'Likes',
  comments: 'Comments',
  shares: 'Shares',
  saves: 'Saves',
  clicks: 'Clicks',
}

// What can wait for a decision on the home page, and where to decide it.
export const TO_DECIDE = {
  posts_failed: ['Posts that did not work', '/publishing'],
  posts_missed: ['Posts that missed their time', '/publishing'],
  strategies_in_review: ['Strategies to review', '/strategies'],
  strategies_revision_requested: ['Strategies to change', '/strategies'],
  topics_in_review: ['Topics to review', '/topics'],
  topics_revision_requested: ['Topics to change', '/topics'],
  contents_in_review: ['Content to review', '/content'],
  contents_revision_requested: ['Content to change', '/content'],
  competitors_suggested: ['Suggested competitors to check', '/competitors'],
}

export const TOPICS_PER_WEEK = { 2: '2 a week', 3: '3 a week', 5: '5 a week' }

export const TOPIC_KINDS = {
  business: 'About the business',
  event: 'Event',
  trend: 'Trend',
  product: 'Product or service',
  educational: 'Educational',
  promotional: 'Promotional',
}

// Where a topic came from.
export const topicOrigin = ({ added_by, evidence }) =>
  !added_by
    ? 'From the AI'
    : evidence.some(({ kind }) => kind === 'competitor')
      ? 'Idea from a competitor'
      : 'Your own'

export const TOPIC_STATUS = {
  waiting: 'Waiting to be written again',
  writing: 'Being written again…',
  in_review: 'In review',
  revision_requested: 'Changes requested',
  rejected: 'Rejected',
  approved: 'Approved',
}

const TOPIC_COLOURS = {
  waiting: 'busy',
  writing: 'busy',
  approved: 'good',
  rejected: 'bad',
}
export const topicColour = (status) => TOPIC_COLOURS[status] || 'neutral'

export const REVIEW_ACTIONS = {
  submitted: 'Sent for review',
  approved: 'Approved',
  rejected: 'Rejected',
  revision_requested: 'Asked for changes',
}

// Before the AI has written it, a strategy has no title.
export const strategyName = ({ title, months }) =>
  title || `Strategy for ${STRATEGY_LENGTHS[months]}`

const EVIDENCE = {
  profile: 'Business profile',
  document: 'Document',
  finding: 'Market research',
  competitor: 'Competitor',
  strategy: 'Strategy',
  numbers: 'Your numbers',
}
const PROFILE_PARTS = {
  products: 'Products and services',
  audiences: 'Audiences',
  objectives: 'Objectives',
  marketing_goals: 'Marketing goals',
  brand: 'Brand guidelines',
}

function evidenceLabel({ kind, label }) {
  const name =
    kind === 'profile' ? PROFILE_PARTS[label] || FIELDS[label] || label : label
  return `${EVIDENCE[kind] || kind}: ${name}`
}

export const evidenceText = (evidence) =>
  evidence.length > 0
    ? `Based on: ${evidence.map(evidenceLabel).join('; ')}`
    : 'Added by a person, without evidence'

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
  name_changed: 'Changed their name',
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
  business_numbers_added: 'Added business numbers',
  business_numbers_removed: 'Removed business numbers',
  business_report_requested: 'Asked for a business report',
  finding_switched_off: 'Switched off a finding',
  finding_switched_on: 'Switched on a finding',
  strategy_requested: 'Asked for a strategy',
  strategy_new_version_requested: 'Asked the AI for a new version of a strategy',
  strategy_edited: 'Changed a strategy',
  strategy_submitted: 'Sent a strategy for review',
  strategy_approved: 'Approved a strategy',
  strategy_rejected: 'Rejected a strategy',
  strategy_revision_requested: 'Asked for changes to a strategy',
  topics_requested: 'Asked for topics',
  topic_added: 'Added a topic',
  topic_edited: 'Changed a topic',
  topic_approved: 'Approved a topic',
  topic_rejected: 'Rejected a topic',
  topic_revision_requested: 'Asked for changes to a topic',
  topic_rewrite_requested: 'Asked the AI to write a topic again',
  content_requested: 'Asked for content',
  content_edited: 'Changed content',
  content_removed: 'Took away a platform',
  content_submitted: 'Sent content to review',
  account_connected: 'Connected a social account',
  account_disconnected: 'Disconnected a social account',
  buffer_signed_in: 'Signed in to Buffer',
  buffer_signed_out: 'Signed out of Buffer',
  facebook_signed_in: 'Connected Facebook',
  facebook_signed_out: 'Signed out of Facebook',
  post_requested: 'Asked to publish now',
  post_scheduled: 'Scheduled a post',
  post_rescheduled: 'Scheduled a post again',
  post_cancelled: 'Cancelled a post',
  post_published: 'Published',
  post_by_hand: 'Posted it themselves',
  post_not_by_hand: 'Said that it is not posted yet',
  post_failed: 'Publishing did not work',
  post_missed: 'Missed the time of a post',
  content_approved: 'Approved content',
  content_rejected: 'Rejected content',
  content_revision_requested: 'Asked for changes to content',
  media_uploaded: 'Uploaded a picture or video',
  media_removed: 'Removed a picture or video',
  content_rewrite_requested: 'Asked the AI to write content again',
}

export const actionLabel = (action) => ACTIONS[action] || action

export function detailsText(details) {
  if (!details) return ''
  const { name, period, months, month, per_week, section, email, role, from, to, by, platforms = [], fields = [] } = details
  return [
    name,
    period && PERIODS[period],
    months && STRATEGY_LENGTHS[months],
    month && formatMonth(`${month}-01`),
    per_week && TOPICS_PER_WEEK[per_week],
    section && `section ${section}`,
    email,
    role && (ROLES[role] || role),
    from && to && `${ROLES[from] || from} to ${ROLES[to] || to}`,
    by && `from the ${by}`,
    ...platforms.map((platform) => PLATFORMS[platform] || platform),
    ...fields.map((field) => FIELDS[field] || field),
  ]
    .filter(Boolean)
    .join(', ')
}

export const formatSize = (bytes) =>
  bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / 1024 / 1024).toFixed(1)} MB`

export const formatTime = (value) =>
  new Date(value).toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
