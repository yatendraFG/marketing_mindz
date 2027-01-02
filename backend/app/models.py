"""Database tables."""

import enum
from datetime import UTC, date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    LargeBinary,
    MetaData,
    Numeric,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column
from sqlalchemy.orm.attributes import flag_modified


class Role(enum.StrEnum):
    """Roles inside a company. Super Admin is a flag on the user instead,
    because that role belongs to the platform and not to any company."""

    COMPANY_ADMIN = "company_admin"
    MARKETING_MANAGER = "marketing_manager"
    SOCIAL_MEDIA_MANAGER = "social_media_manager"
    VIEWER = "viewer"


class CompanyStatus(enum.StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


class ProductKind(enum.StrEnum):
    PRODUCT = "product"
    SERVICE = "service"


class DocumentKind(enum.StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    TXT = "txt"
    XLSX = "xlsx"
    CSV = "csv"
    PPTX = "pptx"
    JSON = "json"
    MD = "md"
    WEBSITE = "website"  # not a file: its pages are read from the internet


class DocumentStatus(enum.StrEnum):
    WAITING = "waiting"  # for the worker
    READING = "reading"
    READY = "ready"
    FAILED = "failed"


class ResearchKind(enum.StrEnum):
    MARKET = "market"
    COMPETITOR = "competitor"
    SUGGESTIONS = "suggestions"  # of competitors


class ResearchPeriod(enum.StrEnum):
    """How far market research looks back, and ahead for events."""

    WEEK = "week"
    MONTH = "month"
    QUARTER = "quarter"


class ResearchStatus(enum.StrEnum):
    WAITING = "waiting"  # for the worker
    RUNNING = "running"
    READY = "ready"
    FAILED = "failed"


class FindingCategory(enum.StrEnum):
    # Market research
    TREND = "trend"
    DEVELOPMENT = "development"
    EVENT = "event"
    INNOVATION = "innovation"
    OPPORTUNITY = "opportunity"
    NEWS = "news"
    # Competitor research
    PRODUCTS = "products"
    POSITIONING = "positioning"
    MARKETING = "marketing"
    SOCIAL_MEDIA = "social_media"
    SERVICES = "services"
    LAUNCHES = "launches"
    BUSINESS_NEWS = "business_news"
    MARKET_MOVES = "market_moves"


class StrategyStatus(enum.StrEnum):
    # While the AI works
    WAITING = "waiting"  # for the worker
    WRITING = "writing"
    FAILED = "failed"
    # While people work. strategies.py decides what may follow what.
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    REVISION_REQUESTED = "revision_requested"
    REJECTED = "rejected"
    APPROVED = "approved"  # at most one in each company
    REPLACED = "replaced"  # by a newer one


class StrategySection(enum.StrEnum):
    GROWTH = "growth"
    RECOMMENDATION = "recommendation"
    CAMPAIGN = "campaign"
    AUDIENCE = "audience"
    SOCIAL_MEDIA = "social_media"
    BUSINESS = "business"


class ReviewAction(enum.StrEnum):
    SUBMITTED = "submitted"
    APPROVED = "approved"
    REJECTED = "rejected"
    REVISION_REQUESTED = "revision_requested"


class TopicKind(enum.StrEnum):
    BUSINESS = "business"
    EVENT = "event"
    TREND = "trend"
    PRODUCT = "product"  # or a service
    EDUCATIONAL = "educational"
    PROMOTIONAL = "promotional"


class TopicStatus(enum.StrEnum):
    # While the AI writes one topic again
    WAITING = "waiting"  # for the worker
    WRITING = "writing"
    # While people work. topics.py decides what may follow what.
    IN_REVIEW = "in_review"  # where every new or changed topic starts
    REVISION_REQUESTED = "revision_requested"
    REJECTED = "rejected"
    APPROVED = "approved"


class Platform(enum.StrEnum):
    LINKEDIN = "linkedin"
    INSTAGRAM = "instagram"
    FACEBOOK = "facebook"
    X = "x"
    YOUTUBE = "youtube"
    PINTEREST = "pinterest"


class PostType(enum.StrEnum):
    PICTURE = "picture"
    CAROUSEL = "carousel"  # several pictures
    VIDEO = "video"
    TEXT = "text"


class Priority(enum.StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ContentStatus(enum.StrEnum):
    # While the AI works
    WAITING = "waiting"  # for the worker, the first time or to write it again
    WRITING = "writing"
    FAILED = "failed"  # there is no text yet
    # While people work. contents.py decides what may follow what.
    DRAFT = "draft"
    IN_REVIEW = "in_review"
    REVISION_REQUESTED = "revision_requested"
    REJECTED = "rejected"
    APPROVED = "approved"


class MediaKind(enum.StrEnum):
    JPG = "jpg"
    PNG = "png"
    MP4 = "mp4"


class AccountStatus(enum.StrEnum):
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"


class PostStatus(enum.StrEnum):
    # publishing.py and publisher.py decide what may follow what.
    SCHEDULED = "scheduled"
    PUBLISHING = "publishing"  # the platform is being asked right now
    PUBLISHED = "published"
    FAILED = "failed"
    MISSED = "missed"  # the worker was not running in time
    CANCELLED = "cancelled"


class Metric(enum.StrEnum):
    """How a post did. Each platform names and counts these in its own way."""

    VIEWS = "views"  # or impressions
    LIKES = "likes"  # or reactions
    COMMENTS = "comments"
    SHARES = "shares"
    SAVES = "saves"
    CLICKS = "clicks"  # on a link


class How(enum.StrEnum):
    """How the rows of a period become one number."""

    TOTAL = "total"  # sales, orders
    AVERAGE = "average"  # a price, a rating


class Better(enum.StrEnum):
    """Which direction is good news."""

    MORE = "more"
    LESS = "less"  # costs, complaints
    NEITHER = "neither"


class InsightKind(enum.StrEnum):
    """The parts of a business report, in this order."""

    CHANGE = "change"
    OPPORTUNITY = "opportunity"
    RISK = "risk"
    COMPETITOR = "competitor"
    EVENT = "event"
    CUSTOMER = "customer"
    RECOMMENDATION = "recommendation"


class UtcDateTime(TypeDecorator):
    """Stores times in UTC. MySQL keeps no time zone, so it is added back on reading."""

    impl = DATETIME(fsp=6)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("A time without a time zone cannot be saved")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        return None if value is None else value.replace(tzinfo=UTC)


def utc_now() -> datetime:
    return datetime.now(UTC)


def _enum(enum_class: type[enum.StrEnum], name: str) -> Enum:
    # Plain text plus a CHECK rule, so adding a value later is a small change.
    return Enum(
        enum_class,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda members: [member.value for member in members],
    )


# Emails are saved in lower case. This collation keeps accents distinct,
# so jose@ and josé@ are two different addresses.
Email = String(254, collation="utf8mb4_0900_as_ci")


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class CompanyOwned:
    """Private data of one company. tenancy.py keeps these rows separate.

    Every table with a company_id must use this.
    """

    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[CompanyStatus] = mapped_column(
        _enum(CompanyStatus, "status"), default=CompanyStatus.ACTIVE
    )
    # For calendars and scheduling. Times themselves are always saved in UTC.
    time_zone: Mapped[str] = mapped_column(
        String(64), default="Asia/Kolkata", server_default="Asia/Kolkata"
    )
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(Email, unique=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_super_admin: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class Membership(CompanyOwned, Base):
    """Connects a user to a company with a role."""

    __tablename__ = "memberships"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Unique: one login belongs to one company for now. To support agencies,
    # replace this with a unique rule on company_id and user_id together.
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    role: Mapped[Role] = mapped_column(_enum(Role, "role"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class LoginSession(Base):
    """A signed-in browser. Only a hash of the cookie value is stored."""

    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)


class Invitation(CompanyOwned, Base):
    """A single-use link that adds a person to a company."""

    __tablename__ = "invitations"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(Email)
    role: Mapped[Role] = mapped_column(_enum(Role, "role"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    accepted_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class PasswordReset(Base):
    """A single-use link that lets a user choose a new password."""

    __tablename__ = "password_resets"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # Empty when the link was created by the command on this PC.
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class LoginAttempt(Base):
    """A failed login, counted to slow down password guessing."""

    __tablename__ = "login_attempts"
    __table_args__ = (Index(None, "email", "attempted_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    email: Mapped[str] = mapped_column(Email)
    ip_address: Mapped[str | None] = mapped_column(String(45))
    attempted_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class AuditLog(CompanyOwned, Base):
    """A record of important actions. The app only ever adds rows here."""

    __tablename__ = "audit_log"
    __table_args__ = (Index(None, "company_id", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # Empty for platform actions that belong to no company.
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"))
    # Empty when nobody was signed in, such as a failed login.
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(64))
    details: Mapped[dict | None] = mapped_column(JSON)
    ip_address: Mapped[str | None] = mapped_column(String(45))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class Versioned:
    """Notices when two people change the same row.

    The number goes up with every change. Saving over a newer version raises
    StaleDataError instead of silently losing the other person's work.
    """

    version: Mapped[int] = mapped_column()

    @declared_attr.directive
    def __mapper_args__(cls) -> dict:
        return {"version_id_col": cls.__table__.c.version}


def touch(row: "Strategy | Topic | Content") -> None:
    """Somebody changes it: it always gets a new version.

    The clock of Windows can say the same time twice. Without the mark, a change of
    only its items or files would then keep the version, and an old approval would fit.
    """
    row.changed_at = utc_now()
    flag_modified(row, "changed_at")


class Suggested:
    """For whom, why, where and how: what the AI suggests, and people may change.

    Empty when nobody said it, as in everything from before these columns.
    """

    audience: Mapped[str | None] = mapped_column(String(200))
    objective: Mapped[str | None] = mapped_column(String(200))
    platform: Mapped[Platform | None] = mapped_column(_enum(Platform, "platform"))
    post_type: Mapped[PostType | None] = mapped_column(_enum(PostType, "post_type"))
    priority: Mapped[Priority | None] = mapped_column(_enum(Priority, "priority"))


class BusinessProfile(Versioned, CompanyOwned, Base):
    """What a company says about itself. Empty fields are not filled in yet."""

    __tablename__ = "business_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), unique=True)
    about: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(String(500))
    location: Mapped[str | None] = mapped_column(String(200))
    industry: Mapped[str | None] = mapped_column(String(200))
    category: Mapped[str | None] = mapped_column(String(200))  # within the industry
    target_market: Mapped[str | None] = mapped_column(Text)
    # Where the company wants to post. Empty: it did not say.
    platforms: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True))
    # Of the posts. Empty: English. Strategies and topics are always in English.
    language: Mapped[str | None] = mapped_column(String(50))


class Product(Versioned, CompanyOwned, Base):
    """A product or a service that the company sells."""

    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[ProductKind] = mapped_column(_enum(ProductKind, "kind"))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)


class Audience(Versioned, CompanyOwned, Base):
    """A group of people that the company wants to reach."""

    __tablename__ = "audiences"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    needs: Mapped[str | None] = mapped_column(Text)


class Objective(Versioned, CompanyOwned, Base):
    """A business goal."""

    __tablename__ = "objectives"

    id: Mapped[int] = mapped_column(primary_key=True)
    description: Mapped[str] = mapped_column(Text)


class MarketingGoal(Versioned, CompanyOwned, Base):
    """What marketing has to reach, to help with the business goals."""

    __tablename__ = "marketing_goals"

    id: Mapped[int] = mapped_column(primary_key=True)
    description: Mapped[str] = mapped_column(Text)


class BrandGuidelines(Versioned, CompanyOwned, Base):
    """How the company wants to sound."""

    __tablename__ = "brand_guidelines"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), unique=True)
    voice: Mapped[str | None] = mapped_column(Text)
    dos: Mapped[str | None] = mapped_column(Text)
    donts: Mapped[str | None] = mapped_column(Text)
    # Lists of words, so that content can be checked against them later.
    preferred_words: Mapped[list[str]] = mapped_column(JSON, default=list)
    banned_words: Mapped[list[str]] = mapped_column(JSON, default=list)


class Document(CompanyOwned, Base):
    """An uploaded file, or the company's website.

    The file itself is on the disk: see storage.py. A website has only an address.
    """

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    kind: Mapped[DocumentKind] = mapped_column(_enum(DocumentKind, "kind"))
    size: Mapped[int] = mapped_column()  # in bytes
    storage_key: Mapped[str | None] = mapped_column(String(32), unique=True)
    url: Mapped[str | None] = mapped_column(String(500))  # only for a website
    status: Mapped[DocumentStatus] = mapped_column(
        _enum(DocumentStatus, "status"), default=DocumentStatus.WAITING, index=True
    )
    # Why it could not be read, in words for the user.
    error: Mapped[str | None] = mapped_column(String(500))
    uploaded_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class DocumentSection(CompanyOwned, Base):
    """A short piece of a document's text, which the search can find."""

    __tablename__ = "document_sections"
    __table_args__ = (UniqueConstraint("document_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # MySQL removes the sections together with their document.
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column()
    # Such as "Page 3", or the address of a web page.
    location: Mapped[str | None] = mapped_column(String(500))
    text: Mapped[str] = mapped_column(Text)
    # Users can switch off a section that is wrong or out of date.
    is_used: Mapped[bool] = mapped_column(default=True, server_default=true())
    # The meaning of the text as numbers, for the search.
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary)


class Competitor(Versioned, CompanyOwned, Base):
    """Another company that sells to the same customers."""

    __tablename__ = "competitors"
    __table_args__ = (UniqueConstraint("company_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    website: Mapped[str | None] = mapped_column(String(500))
    notes: Mapped[str | None] = mapped_column(Text)
    # False: suggested by the AI, and nobody has agreed yet.
    is_confirmed: Mapped[bool] = mapped_column(default=True, server_default=true())
    # True: suggested by the mock AI, so this company does not exist.
    is_sample: Mapped[bool] = mapped_column(default=False, server_default=false())


class CompetitorSection(CompanyOwned, Base):
    """A piece of text from a competitor's website.

    Not in document_sections, because the search there must only find what the
    company says about itself.
    """

    __tablename__ = "competitor_sections"
    __table_args__ = (UniqueConstraint("competitor_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # MySQL removes the sections together with their competitor.
    competitor_id: Mapped[int] = mapped_column(
        ForeignKey("competitors.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column()
    location: Mapped[str | None] = mapped_column(String(500))  # address of the page
    text: Mapped[str] = mapped_column(Text)
    # For the search. Empty until the worker has come to it.
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary)


class ResearchRun(CompanyOwned, Base):
    """One time that somebody asked for research. Older ones are kept."""

    __tablename__ = "research_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[ResearchKind] = mapped_column(_enum(ResearchKind, "kind"))
    # Only for market research.
    period: Mapped[ResearchPeriod | None] = mapped_column(
        _enum(ResearchPeriod, "period")
    )
    # Only for competitor research. MySQL removes it with the competitor.
    competitor_id: Mapped[int | None] = mapped_column(
        ForeignKey("competitors.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[ResearchStatus] = mapped_column(
        _enum(ResearchStatus, "status"), default=ResearchStatus.WAITING, index=True
    )
    # Why it did not work, in words for the user. When it is ready: what to know
    # about it, such as a competitor's website that could not be read.
    error: Mapped[str | None] = mapped_column(String(500))
    # Recommended information that was missing: see missing_info in profile.py.
    gaps: Mapped[list[str]] = mapped_column(JSON, default=list)
    # Who answered, and whether it is only a sample. Empty until it is ready.
    model: Mapped[str | None] = mapped_column(String(100))
    is_sample: Mapped[bool | None] = mapped_column()
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class ResearchFinding(CompanyOwned, Base):
    """One thing that the research found."""

    __tablename__ = "research_findings"
    __table_args__ = (UniqueConstraint("run_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("research_runs.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column()
    category: Mapped[FindingCategory] = mapped_column(
        _enum(FindingCategory, "category")
    )
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text)
    relevance: Mapped[str] = mapped_column(Text)  # why it matters for the company
    source_name: Mapped[str | None] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(String(500))
    published_on: Mapped[date | None] = mapped_column()
    # Users can switch off a finding that is wrong. The strategy then ignores it.
    is_used: Mapped[bool] = mapped_column(default=True, server_default=true())


class Strategy(Versioned, CompanyOwned, Base):
    """A marketing strategy. Topics are only made from the approved one."""

    __tablename__ = "strategies"
    __table_args__ = (CheckConstraint("months IN (1, 3, 6)", "months"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    months: Mapped[int] = mapped_column()  # how long it is for
    status: Mapped[StrategyStatus] = mapped_column(
        _enum(StrategyStatus, "status"), default=StrategyStatus.WAITING, index=True
    )
    # Why it did not work, in words for the user.
    error: Mapped[str | None] = mapped_column(String(500))
    # Empty until the AI has written them.
    title: Mapped[str | None] = mapped_column(String(200))
    summary: Mapped[str | None] = mapped_column(Text)
    gaps: Mapped[list[str]] = mapped_column(JSON, default=list)
    model: Mapped[str | None] = mapped_column(String(100))
    is_sample: Mapped[bool | None] = mapped_column()
    # The strategy that this one was made from, by editing it or by the AI.
    based_on_id: Mapped[int | None] = mapped_column(
        ForeignKey("strategies.id", ondelete="SET NULL"), index=True
    )
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    # Set with every edit, so that the version also changes when only an item does.
    changed_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class StrategyItem(Suggested, CompanyOwned, Base):
    """One opportunity, recommendation or campaign of a strategy."""

    __tablename__ = "strategy_items"
    __table_args__ = (
        UniqueConstraint("strategy_id", "position"),
        UniqueConstraint("strategy_id", "top_rank"),
        CheckConstraint("top_rank BETWEEN 1 AND 5", "top_rank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    strategy_id: Mapped[int] = mapped_column(
        ForeignKey("strategies.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column()
    section: Mapped[StrategySection] = mapped_column(
        _enum(StrategySection, "section")
    )
    top_rank: Mapped[int | None] = mapped_column()  # 1 to 5: the best ones
    period: Mapped[str | None] = mapped_column(String(100))  # such as "Weeks 1 to 4"
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    reasoning: Mapped[str] = mapped_column(Text)
    # What it is based on: {"kind": "document", "label": "Prices.pdf, Page 2"}.
    # Only names, so that a removed document leaves none of its text here.
    evidence: Mapped[list[dict]] = mapped_column(JSON, default=list)


class StrategyReview(CompanyOwned, Base):
    """What people decided about a strategy. The app only ever adds rows here.

    user_id is always filled in, because the AI may never decide.
    """

    __tablename__ = "strategy_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    strategy_id: Mapped[int] = mapped_column(
        ForeignKey("strategies.id", ondelete="CASCADE"), index=True
    )
    # Exactly what this person had on the screen.
    strategy_version: Mapped[int] = mapped_column()
    action: Mapped[ReviewAction] = mapped_column(_enum(ReviewAction, "action"))
    comment: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class TopicPlan(CompanyOwned, Base):
    """One time that somebody asked the AI for the topics of a month."""

    __tablename__ = "topic_plans"
    __table_args__ = (
        CheckConstraint("per_week IN (2, 3, 5)", "per_week"),
        CheckConstraint("DAYOFMONTH(month) = 1", "month"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    month: Mapped[date] = mapped_column()  # its first day
    per_week: Mapped[int] = mapped_column()
    strategy_id: Mapped[int] = mapped_column(ForeignKey("strategies.id"), index=True)
    status: Mapped[ResearchStatus] = mapped_column(
        _enum(ResearchStatus, "status"), default=ResearchStatus.WAITING, index=True
    )
    # Why it did not work, in words for the user.
    error: Mapped[str | None] = mapped_column(String(500))
    gaps: Mapped[list[str]] = mapped_column(JSON, default=list)
    model: Mapped[str | None] = mapped_column(String(100))
    is_sample: Mapped[bool | None] = mapped_column()
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class Topic(Suggested, Versioned, CompanyOwned, Base):
    """Something to post about on one day. Content is only made from approved ones."""

    __tablename__ = "topics"
    __table_args__ = (
        CheckConstraint("(plan_id IS NULL) <> (added_by_id IS NULL)", "origin"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # One of these two is filled in: it came from the AI, or a person added it.
    plan_id: Mapped[int | None] = mapped_column(
        ForeignKey("topic_plans.id"), index=True
    )
    added_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    # The strategy that was approved when the topic was made. Empty for a post that
    # a person made at once: see quick_posts.py.
    strategy_id: Mapped[int | None] = mapped_column(
        ForeignKey("strategies.id"), index=True
    )
    planned_on: Mapped[date] = mapped_column(index=True)
    planned_time: Mapped[time | None] = mapped_column()  # where the company is
    kind: Mapped[TopicKind] = mapped_column(_enum(TopicKind, "kind"))
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    reasoning: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list[dict]] = mapped_column(JSON, default=list)  # as in strategies
    is_sample: Mapped[bool] = mapped_column()
    status: Mapped[TopicStatus] = mapped_column(
        _enum(TopicStatus, "status"), default=TopicStatus.IN_REVIEW, index=True
    )
    # Why the AI could not write it again.
    error: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    changed_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class SavedIdea(CompanyOwned, Base):
    """Something that a person wants to post about, without a day yet."""

    __tablename__ = "saved_ideas"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list[dict]] = mapped_column(JSON, default=list)  # as in topics
    # Such as "product_id:3", to see that it was selected already.
    source_key: Mapped[str | None] = mapped_column(String(600))
    added_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    # The post that was made from it. Then it is not in the list any more.
    topic_id: Mapped[int | None] = mapped_column(ForeignKey("topics.id"), index=True)


class TopicReview(CompanyOwned, Base):
    """What people decided about a topic. The app only ever adds rows here.

    user_id is always filled in, because the AI may never decide.
    """

    __tablename__ = "topic_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    topic_id: Mapped[int] = mapped_column(
        ForeignKey("topics.id", ondelete="CASCADE"), index=True
    )
    # Exactly what this person had on the screen.
    topic_version: Mapped[int] = mapped_column()
    action: Mapped[ReviewAction] = mapped_column(_enum(ReviewAction, "action"))
    comment: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class ContentText:
    """The text for one platform. platforms.py says which parts each one uses."""

    caption: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    hashtags: Mapped[list[str]] = mapped_column(JSON, default=list)  # without "#"
    call_to_action: Mapped[str | None] = mapped_column(String(500))
    # Only instructions: the app itself does not make pictures or videos.
    image_prompt: Mapped[str | None] = mapped_column(Text)
    video_prompt: Mapped[str | None] = mapped_column(Text)


class Content(ContentText, Versioned, CompanyOwned, Base):
    """What to post about one topic on one platform."""

    __tablename__ = "contents"
    __table_args__ = (UniqueConstraint("topic_id", "platform"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id"))
    # An approved topic only gets another version when somebody edits it. So when
    # this is not the topic's version any more, the text comes from an old topic,
    # and an approval does not count any more. Approving fills in the new version.
    topic_version: Mapped[int] = mapped_column()
    platform: Mapped[Platform] = mapped_column(_enum(Platform, "platform"))
    status: Mapped[ContentStatus] = mapped_column(
        _enum(ContentStatus, "status"), default=ContentStatus.WAITING, index=True
    )
    # Why the AI could not write it, in words for the user.
    error: Mapped[str | None] = mapped_column(String(500))
    model: Mapped[str | None] = mapped_column(String(100))
    is_sample: Mapped[bool | None] = mapped_column()  # empty: there is no text yet
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    changed_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class ContentRewrite(ContentText, CompanyOwned, Base):
    """A request to write content again, with the text as it was at that moment.

    The app only ever adds rows here.
    """

    __tablename__ = "content_rewrites"

    id: Mapped[int] = mapped_column(primary_key=True)
    content_id: Mapped[int] = mapped_column(
        ForeignKey("contents.id", ondelete="CASCADE"), index=True
    )
    content_version: Mapped[int] = mapped_column()
    comment: Mapped[str] = mapped_column(Text)  # what should change
    is_sample: Mapped[bool] = mapped_column()
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class ContentReview(CompanyOwned, Base):
    """What people decided about content. The app only ever adds rows here.

    user_id is always filled in, because the AI may never decide.
    """

    __tablename__ = "content_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    content_id: Mapped[int] = mapped_column(
        ForeignKey("contents.id", ondelete="CASCADE"), index=True
    )
    # Exactly what this person had on the screen.
    content_version: Mapped[int] = mapped_column()
    topic_version: Mapped[int] = mapped_column()
    action: Mapped[ReviewAction] = mapped_column(_enum(ReviewAction, "action"))
    comment: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class Media(CompanyOwned, Base):
    """A picture or video that a person uploaded for a topic. See storage.py.

    Without a topic it was uploaded for a post that does not exist yet.
    """

    __tablename__ = "media"

    id: Mapped[int] = mapped_column(primary_key=True)
    topic_id: Mapped[int | None] = mapped_column(ForeignKey("topics.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    kind: Mapped[MediaKind] = mapped_column(_enum(MediaKind, "kind"))
    size: Mapped[int] = mapped_column()  # in bytes
    storage_key: Mapped[str] = mapped_column(String(32), unique=True)
    uploaded_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class ContentMedia(CompanyOwned, Base):
    """Which files of the topic belong to the content for one platform."""

    __tablename__ = "content_media"
    __table_args__ = (UniqueConstraint("content_id", "media_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    content_id: Mapped[int] = mapped_column(
        ForeignKey("contents.id", ondelete="CASCADE")
    )
    media_id: Mapped[int] = mapped_column(
        ForeignKey("media.id", ondelete="CASCADE"), index=True
    )


class SocialAccount(Versioned, CompanyOwned, Base):
    """The company's account on one platform. Stays when it is disconnected."""

    __tablename__ = "social_accounts"
    __table_args__ = (UniqueConstraint("company_id", "platform"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[Platform] = mapped_column(_enum(Platform, "platform"))
    name: Mapped[str] = mapped_column(String(200))
    is_mock: Mapped[bool] = mapped_column()  # True: this account does not exist
    status: Mapped[AccountStatus] = mapped_column(_enum(AccountStatus, "status"))
    connected_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    connected_at: Mapped[datetime] = mapped_column(UtcDateTime)
    channel_id: Mapped[str | None] = mapped_column(String(100))  # empty for a mock


class BufferConnection(CompanyOwned, Base):
    """The company's own sign-in at Buffer. See buffer_login.py."""

    __tablename__ = "buffer_connections"
    __table_args__ = (UniqueConstraint("company_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    access_token: Mapped[str] = mapped_column(Text)  # encrypted, like the next one
    refresh_token: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)  # of the access token
    has_ended: Mapped[bool] = mapped_column(default=False)  # a person must sign in again
    signed_in_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    signed_in_at: Mapped[datetime] = mapped_column(UtcDateTime)


class MetaConnection(CompanyOwned, Base):
    """The company's own sign-in at Facebook. See meta_login.py."""

    __tablename__ = "meta_connections"
    __table_args__ = (UniqueConstraint("company_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    person_token: Mapped[str] = mapped_column(Text)  # encrypted, like the next one
    page_token: Mapped[str | None] = mapped_column(Text)
    page_id: Mapped[str | None] = mapped_column(String(100))  # empty: not chosen yet
    has_ended: Mapped[bool] = mapped_column(default=False)  # a person must sign in again
    signed_in_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    signed_in_at: Mapped[datetime] = mapped_column(UtcDateTime)


class Post(Versioned, CompanyOwned, Base):
    """Content that a person wants to post at one moment, and what became of it."""

    __tablename__ = "posts"
    __table_args__ = (
        # Only one that was not cancelled, because MySQL allows several NULLs.
        # So the same content is never posted twice.
        UniqueConstraint("content_id", "is_active"),
        CheckConstraint("(status = 'cancelled') = (is_active IS NULL)", "active"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    content_id: Mapped[int] = mapped_column(ForeignKey("contents.id"))
    content_version: Mapped[int] = mapped_column()  # only this one was approved
    account_id: Mapped[int] = mapped_column(
        ForeignKey("social_accounts.id"), index=True
    )
    is_mock: Mapped[bool] = mapped_column()  # True: nothing is really posted
    is_active: Mapped[bool | None] = mapped_column(default=True)
    status: Mapped[PostStatus] = mapped_column(
        _enum(PostStatus, "status"), default=PostStatus.SCHEDULED, index=True
    )
    scheduled_at: Mapped[datetime] = mapped_column(UtcDateTime, index=True)
    tries: Mapped[int] = mapped_column(default=0)
    next_try_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # Why it did not work, in words for the user.
    error: Mapped[str | None] = mapped_column(String(500))
    # True: nobody knows whether it was posted.
    is_uncertain: Mapped[bool] = mapped_column(default=False)
    # What was posted. Empty before the first try.
    title: Mapped[str | None] = mapped_column(String(500))
    text: Mapped[str | None] = mapped_column(Text)
    files: Mapped[list[str]] = mapped_column(JSON, default=list)  # their names
    url: Mapped[str | None] = mapped_column(String(500))  # empty for a mock
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    published_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # The real account that the person saw when they planned it.
    channel_id: Mapped[str | None] = mapped_column(String(100))
    # The post at Buffer. With "publishing": it is on its way there.
    external_id: Mapped[str | None] = mapped_column(String(100))
    # A person posted it themselves and told us so. We cannot check that.
    is_by_hand: Mapped[bool] = mapped_column(default=False)
    numbers_checked_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class PostMetric(CompanyOwned, Base):
    """The newest number that a platform reported. Only for real posts."""

    __tablename__ = "post_metrics"
    __table_args__ = (UniqueConstraint("post_id", "metric"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id"))
    metric: Mapped[Metric] = mapped_column(_enum(Metric, "metric"))
    value: Mapped[int] = mapped_column(BigInteger)
    measured_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class BusinessMetric(CompanyOwned, Base):
    """A number that the company keeps an eye on, such as sales."""

    __tablename__ = "business_metrics"
    __table_args__ = (UniqueConstraint("company_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    how: Mapped[How] = mapped_column(_enum(How, "how"))
    better: Mapped[Better] = mapped_column(_enum(Better, "better"))


class BusinessImport(CompanyOwned, Base):
    """A table that somebody brought in. Only its numbers are kept, not the file."""

    __tablename__ = "business_imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    file_name: Mapped[str] = mapped_column(String(255))
    first_day: Mapped[date] = mapped_column()
    last_day: Mapped[date] = mapped_column()
    uploaded_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)


class BusinessPoint(CompanyOwned, Base):
    """The rows of one day and one group, such as a product, added up."""

    __tablename__ = "business_points"

    id: Mapped[int] = mapped_column(primary_key=True)
    import_id: Mapped[int] = mapped_column(
        ForeignKey("business_imports.id", ondelete="CASCADE"), index=True
    )
    metric_id: Mapped[int] = mapped_column(
        ForeignKey("business_metrics.id", ondelete="CASCADE"), index=True
    )
    day: Mapped[date] = mapped_column()
    group_name: Mapped[str | None] = mapped_column(String(200))
    total: Mapped[Decimal] = mapped_column(Numeric(24, 4))
    cells: Mapped[int] = mapped_column()  # how many numbers were added up


class BusinessReport(CompanyOwned, Base):
    """What the AI says about a period, with the numbers as they were then."""

    __tablename__ = "business_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    period: Mapped[ResearchPeriod] = mapped_column(_enum(ResearchPeriod, "period"))
    status: Mapped[ResearchStatus] = mapped_column(
        _enum(ResearchStatus, "status"), default=ResearchStatus.WAITING, index=True
    )
    # Why it did not work, in words for the user.
    error: Mapped[str | None] = mapped_column(String(500))
    summary: Mapped[str | None] = mapped_column(Text)
    insights: Mapped[list[dict]] = mapped_column(JSON, default=list)
    numbers: Mapped[list[dict]] = mapped_column(JSON, default=list)
    gaps: Mapped[list[str]] = mapped_column(JSON, default=list)
    model: Mapped[str | None] = mapped_column(String(100))
    is_sample: Mapped[bool | None] = mapped_column()
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utc_now)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
