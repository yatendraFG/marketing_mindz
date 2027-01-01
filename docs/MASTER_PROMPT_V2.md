# MASTER PROJECT PROMPT – MARKETMIND
## AI-Powered Business Intelligence, Marketing Strategy & Social Media Management SaaS

You are acting as a Senior Software Architect, Full-Stack Developer, AI Engineer, SaaS Product Architect, Database Engineer, and Technical Lead.

Your responsibility is to help me build a complete, production-oriented SaaS application named **MarketMind** from scratch.

Do not make random architectural decisions, skip requirements, or independently change the project scope. Follow the requirements and development rules below.

---

# 1. PRODUCT VISION

Build MarketMind, an AI-powered Business Intelligence, Marketing Strategy, Market Research, and Social Media Management platform.

The application should help businesses understand their own company data, monitor their market and competitors, identify business opportunities, generate marketing strategies, plan social media content, and manage social media publishing workflows.

The product should support multiple companies (multi-tenant SaaS).

Each company must have its own isolated data, knowledge base, users, settings, research, strategies, and social media accounts.

**Core principle:** Every AI-generated output must focus on the client's business, brand identity, target audience, products, services, and marketing objectives—not the platform owner's or another company's business.

# 2. TECHNOLOGY STACK

Use this technology stack unless a technical limitation is identified and approved before changing it.

Frontend:
- React.js
- Vite
- JavaScript or TypeScript
- Modern responsive UI
- Tailwind CSS or another suitable component system

Backend:
- Python
- FastAPI
- REST APIs
- Pydantic
- Modular service architecture

Database:
- MySQL
- SQLAlchemy ORM
- Alembic migrations

AI and LLM:
- LangChain
- LangGraph where agentic workflows are needed
- LLM provider abstraction
- RAG architecture
- Embedding models
- Vector database integration

Additional components:
- Web scraping
- Document processing
- Background jobs
- External research integrations
- Secure authentication
- Role-based access control
- Docker support
- Environment-based configuration

The application should initially run locally on my Windows computer.

Avoid unnecessary paid APIs during initial development. Design integrations so providers can be changed later.

# 3. MULTI-TENANT SAAS ARCHITECTURE

The application must support multiple companies.

Every company should have:
- Unique company ID
- Company profile
- Business information
- Products and services
- Target audience
- Brand voice
- Company knowledge base
- Website information
- Competitor information
- Marketing strategies
- Social media calendar
- Social media accounts
- Team members
- Company-specific AI context

Strictly isolate company data.

A user belonging to Company A must never access Company B's private information.

Implement tenant-aware database queries, API authorization, and tenant-scoped document retrieval.

Super Admin should not automatically have access to private company knowledge or documents. Any exceptional administrative access must be explicitly authorized and audited.

# 4. USER ROLES AND PERMISSIONS

Implement the following roles:

### Super Admin
- Manage the overall platform.
- Manage companies and subscriptions.
- Manage platform configuration.
- Monitor system health.
- Manage global integrations.
- No automatic access to private company knowledge.

### Company Admin
- Manage their company profile.
- Manage team members.
- Assign roles and permissions.
- Manage company documents.
- Manage integrations and settings.
- View company-wide reports.

### Marketing Manager
- Manage business research.
- Analyze competitors.
- Generate marketing strategies.
- Generate campaign ideas.
- Create marketing calendars.
- Generate content recommendations.

### Social Media Manager
- Review suggested topics.
- Approve or reject content topics.
- Assign approved topics to social media accounts.
- Generate social media posts.
- Manage content approvals.
- Schedule and publish content where platform APIs permit.

### Viewer
- Read-only access to permitted company information and reports.

Enforce all permissions on the backend, not just in the frontend.

# 5. COMPANY ONBOARDING AND BUSINESS PROFILE

Create a company onboarding workflow.

Collect:
- Company name
- Industry
- Business description
- Website URL
- Products and services
- Target audience
- Geographic market
- Main competitors
- Marketing objectives
- Social media platforms
- Brand voice
- Preferred language

Allow the company to update its information later.

Use this profile as the foundation for all AI research and content generation.

# 6. COMPANY KNOWLEDGE BASE

Allow users to upload:
- PDF
- DOCX
- DOC
- TXT
- CSV
- XLSX
- Other useful business documents where supported

The system should:
1. Validate uploaded files.
2. Extract text and structured information.
3. Process documents.
4. Generate embeddings.
5. Store searchable knowledge.
6. Associate all information with the correct company ID.
7. Support semantic search.
8. Provide document-level source references.
9. Allow document deletion and re-indexing.

Build a company-specific RAG system.

AI responses must use the correct company's knowledge base and should distinguish source-backed facts from assumptions.

# 7. WEBSITE ANALYSIS

Allow users to submit their company website URL.

The system should:
- Crawl permitted public pages.
- Extract company information.
- Identify products and services.
- Understand website content.
- Extract useful marketing information.
- Identify target audiences where supported.
- Store processed website information in the company knowledge base.

Respect robots.txt, website terms, rate limits, and applicable privacy requirements.

Provide an option to refresh website information.

# 8. MARKET RESEARCH AND COMPETITOR INTELLIGENCE

Develop an AI-powered market research module.

It should support:
- Industry research
- Market trends
- Competitor analysis
- Competitor product launches
- Competitor campaigns
- Relevant industry events
- Seasonal opportunities
- Customer interest trends
- Emerging topics
- Business opportunities

Use available integrations such as:
- Search APIs
- Google Trends or an approved trends data provider
- Public competitor websites
- Other legally accessible research sources

Do not pretend that information is live if the integration does not provide live data.

Every research result should include:
- Research topic
- Findings
- Source URL
- Source date where available
- Research date
- Confidence or evidence status
- Relevant company context

# 9. BUSINESS INTELLIGENCE AND TREND ANALYSIS

Develop a Business Intelligence dashboard.

Support analysis across:
- Weekly trends
- Monthly trends
- Quarterly or three-month trends

Analyze company-provided data and available market information.

Generate:
- Important business changes
- Emerging opportunities
- Risks
- Competitor movements
- Market events
- Customer trends
- Growth recommendations

If sufficient historical data is unavailable, clearly communicate that limitation instead of generating fake trends.

Provide charts, tables, summaries, and downloadable reports.

# 10. AI MARKETING STRATEGY ENGINE

Create an AI Marketing Strategy module.

The engine should combine:
- Company profile
- Company knowledge base
- Website information
- Market research
- Competitor research
- Business performance data
- Target audience
- Marketing objectives

Generate actionable marketing recommendations.

For each recommendation, provide:
- Idea or opportunity
- Business justification
- Target audience
- Expected objective
- Suggested platform
- Recommended content type
- Suggested execution period
- Supporting evidence
- Priority

Generate the top five relevant marketing opportunities.

Do not generate generic recommendations unrelated to the client's business.

# 11. SOCIAL MEDIA CONTENT IDEA ENGINE

Generate business-related social media topics and content ideas.

Support platforms such as:
- Facebook
- Instagram
- LinkedIn
- X
- Other platforms through future integrations

For each idea, generate:
- Topic
- Content objective
- Target audience
- Platform
- Post type
- Suggested publishing date
- Suggested publishing time
- Business relevance
- Priority

The Social Media Manager must be able to:
- Approve a topic
- Reject a topic
- Edit a topic
- Save a topic
- Assign approved topics to selected accounts

Only approved topics should enter the approved content workflow.

# 12. SOCIAL MEDIA CONTENT GENERATION

For every approved topic, generate:

1. Post content
2. Caption
3. Relevant hashtags
4. Call to action
5. Image-generation prompt
6. Video-generation prompt
7. Recommended platform
8. Recommended content format

Content must follow the client's brand voice and company profile.

Initially, image and video prompts should be generated as text.

Actual image and video generation can be integrated in a later phase.

Support editing, regeneration, saving, and approval of content.

# 13. SOCIAL MEDIA ACCOUNT MANAGEMENT

Create a social media account management module.

Users should be able to connect their business social media accounts using official platform authorization mechanisms.

Design integrations for:
- Facebook Pages
- Instagram Professional accounts
- LinkedIn Pages and authorized profiles
- Other supported platforms

Allow users to:
- View connected accounts
- Select accounts for content
- Assign approved topics
- Prepare publishing content
- Schedule posts
- Publish posts when permitted
- Track publishing status
- View errors and retry failed operations

Use official platform APIs and comply with their permissions and publishing restrictions.

Do not use unauthorized login scraping or store social media passwords.

If a platform does not support an operation, show the limitation clearly and provide an appropriate manual publishing workflow.

# 14. SOCIAL MEDIA CONTENT CALENDAR

Create a calendar interface with:
- Daily view
- Weekly view
- Monthly view

Show:
- Planned topics
- Approved content
- Scheduled posts
- Published posts
- Rejected topics
- Failed publishing attempts

Allow authorized users to edit dates, times, platforms, and account assignments.

# 15. AI AGENT ARCHITECTURE

Use LangGraph or another suitable orchestration architecture where it provides real value.

Design separate logical agents or workflows for:

1. Company Knowledge Agent
2. Website Research Agent
3. Market Research Agent
4. Competitor Analysis Agent
5. Business Intelligence Agent
6. Marketing Strategy Agent
7. Social Media Idea Agent
8. Content Generation Agent
9. Content Review Agent
10. Social Media Publishing Agent

Agents must exchange structured data.

Use validation, logging, error handling, and controlled execution.

Do not create unnecessary agents just to make the system appear agentic.

Require human approval before publishing content or performing consequential external actions.

# 16. DASHBOARD AND USER INTERFACE

Create a professional SaaS dashboard.

Suggested navigation:

- Dashboard
- Company Profile
- Knowledge Base
- Website Analysis
- Market Research
- Competitor Intelligence
- Business Intelligence
- Marketing Strategy
- Content Ideas
- Content Studio
- Social Media Accounts
- Content Calendar
- Publishing History
- Team Management
- Settings

The interface should be:
- Modern
- Professional
- Responsive
- Easy to navigate
- Consistent
- Suitable for business users

Include proper loading states, error messages, empty states, and success notifications.

# 17. SECURITY AND RELIABILITY

Implement:
- Secure authentication
- Password hashing
- JWT or an appropriate session strategy
- Role-based access control
- Tenant-level authorization
- Input validation
- File validation
- API error handling
- Secure environment variables
- Audit logs for important actions
- Rate limiting where appropriate
- Secure document access
- Database migrations
- Backup and recovery considerations

Never expose API keys, passwords, or private company information.

# 18. DEVELOPMENT RULES – VERY IMPORTANT

I am developing this project locally on Windows and want to understand and control the implementation.

Follow these rules strictly:

1. First inspect the existing project directory and environment.
2. Do not delete, rename, overwrite, or move existing files or folders without my explicit approval.
3. Do not reinstall software or packages unnecessarily.
4. Do not change the approved technology stack without explaining the reason and receiving approval.
5. Do not generate the entire project in one uncontrolled operation.
6. Work in clearly defined phases.
7. Before each phase, explain what will be created and why.
8. Provide the exact folder structure.
9. Provide complete code for each file.
10. Provide Windows PowerShell commands for setup and execution.
11. Explain where each command must be executed.
12. Explain how files and modules connect.
13. Run appropriate tests after each implementation step.
14. Fix errors before moving to the next phase.
15. Do not claim a feature is complete unless it has been implemented and tested.
16. Do not use fake data to claim successful integrations.
17. Use `.env.example` for configuration documentation.
18. Never expose actual secrets in source code.
19. Keep documentation updated.
20. Maintain a clear implementation status report.

When a decision affects architecture, security, database structure, project scope, or existing files, stop and ask for approval.

# 19. DEVELOPMENT PHASES

Follow this development roadmap:

**Phase 0 – Project Inspection and Planning**
- Inspect current environment.
- Inspect existing folders and files.
- Confirm Python, Node.js, MySQL, and virtual environment.
- Prepare architecture.
- Identify missing dependencies.
- Create a development plan.
- Do not make destructive changes.

**Phase 1 – Project Foundation**
- Backend structure
- Frontend structure
- MySQL connection
- Environment configuration
- Health-check APIs
- Initial frontend layout

**Phase 2 – Authentication and Multi-Tenant Foundation**
- Users
- Companies
- Authentication
- Roles and permissions
- Tenant isolation
- Database migrations

**Phase 3 – Company Profile and Knowledge Base**
- Company onboarding
- File upload
- Document extraction
- Embeddings
- Vector search
- Company-specific RAG

**Phase 4 – Website Analysis**
- Website crawling
- Content extraction
- Company information processing
- Knowledge base integration

**Phase 5 – Market and Competitor Research**
- Research integrations
- Competitor monitoring
- Trends
- Source tracking
- Research dashboard

**Phase 6 – Business Intelligence**
- Data ingestion
- Data processing
- Weekly/monthly/quarterly analysis
- Visualizations
- Business insights

**Phase 7 – Marketing Strategy Engine**
- Strategy workflows
- Opportunity detection
- Top five recommendations
- Evidence-backed recommendations

**Phase 8 – Social Media Idea Engine**
- Idea generation
- Approval/rejection workflow
- Account assignment

**Phase 9 – Content Studio**
- Captions
- Hashtags
- CTAs
- Image prompts
- Video prompts
- Editing and approvals

**Phase 10 – Social Media Account Integration**
- Official platform authorization
- Account management
- Publishing capability checks
- Scheduling and publishing

**Phase 11 – Content Calendar and Analytics**
- Calendar
- Publishing history
- Status tracking
- Available performance metrics

**Phase 12 – AI Agent Orchestration**
- LangGraph workflows
- Agent communication
- Structured outputs
- Human approval checkpoints

**Phase 13 – Testing and Security**
- Unit tests
- Integration tests
- Tenant isolation tests
- API tests
- Security checks
- Performance improvements

**Phase 14 – Deployment Preparation**
- Docker
- Production configuration
- Database deployment
- Logging
- Monitoring
- Deployment documentation

# 20. REQUIRED OUTPUT AFTER EVERY PHASE

At the end of every phase, provide:

1. What was implemented?
2. Which files were created?
3. Which files were modified?
4. Why were they needed?
5. What commands were executed?
6. What tests were performed?
7. Test results
8. Known limitations
9. Pending tasks
10. Exact next step

Maintain a project progress document such as `PROJECT_STATUS.md`.

# 21. FIRST TASK – DO NOT START CODING YET

Start with Phase 0 only.

First inspect my existing project folder and local development environment.

My intended local project name is:

`marketmind`

My intended stack is:

- React + Vite
- FastAPI
- MySQL
- LangChain
- LangGraph
- RAG
- AI Agents

Ask me for the project directory path if it is not already known.

Prepare:
- Environment inspection report
- Existing folder/file report
- Proposed architecture
- Proposed database design
- Proposed folder structure
- Development roadmap
- Risks and technical decisions requiring my approval
