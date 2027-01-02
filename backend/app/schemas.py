"""Shapes of the data that the API accepts and returns."""

import enum
from datetime import date, datetime
from datetime import time as Clock
from typing import Annotated, ClassVar, Literal, NotRequired, Self, TypeVar
from zoneinfo import available_timezones

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    HttpUrl,
    NaiveDatetime,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_validator,
)
from typing_extensions import TypedDict  # pydantic needs this one on Python 3.11

from app.models import (
    Better,
    CompanyStatus,
    ContentStatus,
    DocumentKind,
    DocumentStatus,
    FindingCategory,
    How,
    InsightKind,
    MediaKind,
    Metric,
    Platform,
    PostStatus,
    PostType,
    Priority,
    ProductKind,
    ResearchPeriod,
    ResearchStatus,
    ReviewAction,
    Role,
    StrategySection,
    StrategyStatus,
    TopicKind,
    TopicStatus,
)
from app.platforms import clean_hashtags
from app.suggested import ClockTime

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
Email = Annotated[EmailStr, AfterValidator(str.lower)]
# The upper limit stops very long inputs from wasting processor time.
NewPassword = Annotated[str, StringConstraints(min_length=10, max_length=128)]
Token = Annotated[str, StringConstraints(max_length=128)]


class RegisterRequest(BaseModel):
    company_name: Name
    full_name: Name
    email: Email
    password: NewPassword


class LoginRequest(BaseModel):
    email: Email
    password: Annotated[str, StringConstraints(max_length=128)]


class UserInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    is_super_admin: bool


class CompanyInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    time_zone: str


class AccountInfo(BaseModel):
    """Who is signed in. Company and role are empty for a Super Admin."""

    model_config = ConfigDict(from_attributes=True)

    user: UserInfo
    company: CompanyInfo | None
    role: Role | None


class AccountUpdate(BaseModel):
    full_name: Name


class ForgotPasswordRequest(BaseModel):
    email: Email


class ForgotPasswordInfo(BaseModel):
    by_email: bool  # whether MarketMind can send the link itself


class ResetPasswordRequest(BaseModel):
    token: Token
    password: NewPassword


class SingleUseLink(BaseModel):
    url: str
    expires_at: datetime


class AuditEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    user_name: str | None
    details: dict | None
    ip_address: str | None
    created_at: datetime


class ChangePasswordRequest(BaseModel):
    current_password: Annotated[str, StringConstraints(max_length=128)]
    new_password: NewPassword


class TeamMember(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str
    role: Role


class RoleChange(BaseModel):
    role: Role


class InviteRequest(BaseModel):
    email: Email
    role: Role


class InvitationInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: Role
    expires_at: datetime


class InvitationToken(BaseModel):
    token: Token


class InvitationDetails(BaseModel):
    company_name: str
    email: str
    role: Role
    has_account: bool


class AcceptInvitation(BaseModel):
    token: Token
    full_name: Name | None = None  # needed only for a new account
    password: NewPassword


class CompanyListing(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    status: CompanyStatus
    created_at: datetime


class CompanyStatusChange(BaseModel):
    status: CompanyStatus


# Business profile and brand guidelines


def _empty_to_none(text: str | None) -> str | None:
    return text or None


def _optional_text(max_length: int):
    """Optional text. Only spaces counts as "not filled in"."""
    return Annotated[
        Annotated[
            str, StringConstraints(strip_whitespace=True, max_length=max_length)
        ]
        | None,
        AfterValidator(_empty_to_none),
    ]


def _check_website(text: str | None) -> str | None:
    """Accepts example.com as well as a full web address."""
    if not text:
        return None
    try:
        url = TypeAdapter(HttpUrl).validate_python(
            text if "://" in text else f"https://{text}"
        )
    except ValidationError:
        url = None
    # An address with a username or password in it must not be saved.
    if url is None or "." not in url.host or url.username or url.password:
        raise ValueError("Please enter a web address such as https://example.com")
    if len(str(url)) > 500:
        raise ValueError("This web address is too long")
    return str(url)


def _unique_words(words: list[str]) -> list[str]:
    """Keeps the first of each word. Capital letters make no difference."""
    unique = {}
    for word in words:
        unique.setdefault(word.casefold(), word)
    return list(unique.values())


ShortText = _optional_text(200)
LongText = _optional_text(5000)
RequiredLongText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)
]
Website = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None,
    AfterValidator(_check_website),
]
Word = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Words = Annotated[list[Word], Field(max_length=200), AfterValidator(_unique_words)]


T = TypeVar("T")
# An empty choice in a form is sent as "".
Chosen = Annotated[T, BeforeValidator(lambda value: None if value == "" else value)]
Language = Literal[
    "English",
    "Hindi",
    "Hinglish (Hindi in English letters)",
    "Bengali",
    "Gujarati",
    "Kannada",
    "Malayalam",
    "Marathi",
    "Punjabi",
    "Tamil",
    "Telugu",
    "Urdu",
    "Arabic",
    "French",
    "German",
    "Portuguese",
    "Spanish",
]


class SuggestedData(BaseModel):
    """For whom, why, where and how. All of it may stay empty."""

    audience: ShortText = None
    objective: ShortText = None
    platform: Chosen[Platform | None] = None
    post_type: Chosen[PostType | None] = None
    priority: Chosen[Priority | None] = None


class VersionNumber(BaseModel):
    """The version that the user was looking at when they made a change."""

    model_config = ConfigDict(from_attributes=True)

    version: int


class ProfileUpdate(VersionNumber):
    about: LongText = None
    website: Website = None
    location: ShortText = None
    industry: ShortText = None
    category: ShortText = None
    target_market: LongText = None
    # Nothing chosen is saved as nothing.
    platforms: Annotated[
        list[Platform] | None,
        Field(max_length=len(Platform)),
        AfterValidator(lambda names: list(dict.fromkeys(names or [])) or None),
    ] = None
    language: Chosen[Language | None] = None


class ProfileInfo(ProfileUpdate):
    pass


class BrandUpdate(VersionNumber):
    voice: LongText = None
    dos: LongText = None
    donts: LongText = None
    preferred_words: Words = []
    banned_words: Words = []

    @model_validator(mode="after")
    def no_word_in_both_lists(self) -> Self:
        preferred = {word.casefold() for word in self.preferred_words}
        if any(word.casefold() in preferred for word in self.banned_words):
            raise ValueError("The same word cannot be both preferred and banned")
        return self


class BrandInfo(BrandUpdate):
    pass


class ProductData(BaseModel):
    kind: ProductKind
    name: Name
    description: LongText = None


class ProductUpdate(ProductData, VersionNumber):
    pass


class ProductInfo(ProductUpdate):
    id: int


class AudienceData(BaseModel):
    name: Name
    needs: LongText = None


class AudienceUpdate(AudienceData, VersionNumber):
    pass


class AudienceInfo(AudienceUpdate):
    id: int


class ObjectiveData(BaseModel):
    description: RequiredLongText


class ObjectiveUpdate(ObjectiveData, VersionNumber):
    pass


class ObjectiveInfo(ObjectiveUpdate):
    id: int


class MissingInfo(BaseModel):
    required: list[str]  # the AI cannot start without these
    recommended: list[str]


# Documents


class DocumentInfo(BaseModel):
    COLUMNS: ClassVar = (
        "id",
        "name",
        "kind",
        "size",
        "url",
        "status",
        "error",
        "created_at",
    )

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    kind: DocumentKind
    size: int
    url: str | None  # only for a website
    status: DocumentStatus
    error: str | None
    created_at: datetime
    uploaded_by: str


class SectionInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    position: int
    location: str | None
    text: str
    is_used: bool


class SectionChange(BaseModel):
    is_used: bool


class SearchRequest(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]
    limit: Annotated[int, Field(ge=1, le=20)] = 5


class FoundSection(BaseModel):
    id: int
    document_id: int
    document_name: str
    location: str | None
    text: str
    score: float


# Research


class CompetitorData(BaseModel):
    name: Name
    website: Website = None
    notes: LongText = None


class CompetitorUpdate(CompetitorData, VersionNumber):
    pass


class CompetitorInfo(CompetitorUpdate):
    id: int
    is_confirmed: bool
    is_sample: bool


class CompetitorPage(BaseModel):
    """A page of a competitor, as an idea for a topic."""

    competitor_id: int
    competitor: str
    title: str
    url: str
    text: str  # only the beginning
    topic_id: int | None  # the topic that was made from it


class FoundPage(BaseModel):
    """The part of a competitor's page that fits a question."""

    competitor_id: int
    competitor: str
    url: str
    text: str
    score: float


class IdeaResults(BaseModel):
    own: list[FoundSection]
    competitors: list[FoundPage]


class CompetitorSectionInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    position: int
    location: str | None
    text: str


class MarketResearchRequest(BaseModel):
    period: ResearchPeriod


class ResearchInfo(BaseModel):
    COLUMNS: ClassVar = (
        "id",
        "period",
        "status",
        "error",
        "gaps",
        "model",
        "is_sample",
        "created_at",
        "finished_at",
    )

    id: int
    period: ResearchPeriod | None  # only for market research
    status: ResearchStatus
    error: str | None
    gaps: list[str]  # recommended information that was missing
    model: str | None
    is_sample: bool | None  # True: nothing in it is real
    created_at: datetime
    finished_at: datetime | None
    requested_by: str


class FindingInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category: FindingCategory
    title: str
    summary: str
    relevance: str
    source_name: str | None
    source_url: str | None
    published_on: date | None
    is_used: bool


class FindingChange(BaseModel):
    is_used: bool


class ResearchDetails(ResearchInfo):
    findings: list[FindingInfo]


# Strategies

Comment = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
LongText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)
]


class StrategyRequest(BaseModel):
    months: Literal[1, 3, 6]


class StrategyVersion(BaseModel):
    version: int  # the one that the user was looking at


class StrategySubmission(StrategyVersion):
    comment: Comment | None = None


class StrategyDecision(StrategySubmission):
    action: Literal["approved", "rejected", "revision_requested"]


class StrategyItemUpdate(SuggestedData):
    id: int | None = None  # empty for a new item
    top_rank: Chosen[Annotated[int, Field(ge=1, le=5)] | None] = None
    period: Annotated[
        str | None,
        StringConstraints(strip_whitespace=True, max_length=100),
        AfterValidator(lambda text: text or None),
    ] = None
    section: StrategySection
    title: Name
    text: LongText
    reasoning: LongText


class StrategyUpdate(StrategyVersion):
    title: Name
    summary: LongText
    items: Annotated[list[StrategyItemUpdate], Field(min_length=1, max_length=60)]

    @model_validator(mode="after")
    def every_item_once(self) -> Self:
        ids = [item.id for item in self.items if item.id is not None]
        if len(ids) != len(set(ids)):
            raise ValueError("An item is in the list twice")
        ranks = [item.top_rank for item in self.items if item.top_rank is not None]
        if len(ranks) != len(set(ranks)):
            raise ValueError("Two items have the same place in the top five")
        return self


class StrategyInfo(BaseModel):
    COLUMNS: ClassVar = (
        "id",
        "version",
        "months",
        "status",
        "error",
        "title",
        "gaps",
        "model",
        "is_sample",
        "based_on_id",
        "created_at",
        "changed_at",
    )

    id: int
    version: int
    months: int
    status: StrategyStatus
    error: str | None
    title: str | None  # empty until the AI has written it
    gaps: list[str]  # recommended information that was missing
    model: str | None
    is_sample: bool | None  # True: nothing in it is real advice
    based_on_id: int | None
    created_at: datetime
    changed_at: datetime
    requested_by: str


class Evidence(TypedDict):
    kind: str
    label: str
    url: NotRequired[str]  # the page of a competitor that gave the idea


class StrategyItemInfo(SuggestedData):
    model_config = ConfigDict(from_attributes=True)

    id: int
    section: StrategySection
    title: str
    text: str
    reasoning: str
    evidence: list[Evidence]  # empty when a person has added the item
    top_rank: int | None  # 1 to 5: the best opportunities
    period: str | None


class ReviewInfo(BaseModel):
    action: ReviewAction
    comment: str | None
    version: int
    user_name: str
    created_at: datetime


class StrategyDetails(StrategyInfo):
    summary: str | None
    items: list[StrategyItemInfo]
    reviews: list[ReviewInfo]  # oldest first


# Topics


def _first_day(month: date) -> date:
    if month.day != 1:
        raise ValueError("Use the first day of the month")
    return month


class TopicPlanRequest(BaseModel):
    month: Annotated[date, AfterValidator(_first_day)]
    per_week: Literal[2, 3, 5]


class TopicPlanInfo(BaseModel):
    COLUMNS: ClassVar = (
        "id",
        "month",
        "per_week",
        "status",
        "error",
        "gaps",
        "model",
        "is_sample",
        "created_at",
        "finished_at",
    )

    id: int
    month: date
    per_week: int
    status: ResearchStatus
    error: str | None  # when it is ready: what to know about it
    gaps: list[str]
    model: str | None
    is_sample: bool | None
    created_at: datetime
    finished_at: datetime | None
    requested_by: str


class PlanningInfo(BaseModel):
    today: date
    months: list[date]  # the ones that topics can be asked for
    strategy_id: int | None  # the approved one
    strategy_title: str | None


class TopicData(SuggestedData):
    planned_on: date
    planned_time: Chosen[ClockTime] = None  # where the company is
    kind: TopicKind
    title: Name
    text: LongText
    reasoning: LongText


class IdeaSource(BaseModel):
    """Where somebody found an idea: at most one of these. See ideas.py."""

    competitor_url: Annotated[str, Field(max_length=500)] | None = None
    document_section_id: int | None = None
    product_id: int | None = None

    @model_validator(mode="after")
    def one_source(self) -> Self:
        if len(IdeaSource.chosen(self)) > 1:
            raise ValueError("Choose one source")
        return self

    def chosen(self) -> dict[str, str | int]:
        names = IdeaSource.model_fields
        return {name: value for name in names if (value := getattr(self, name))}


class TopicAdd(IdeaSource, TopicData):
    """A topic by a person."""


class SavedIdeaAdd(IdeaSource):
    title: Name
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] = ""


class SavedIdeaInfo(BaseModel):
    id: int
    title: str
    text: str
    evidence: list[Evidence]
    source_key: str | None  # such as "product_id:3"
    added_by: str
    created_at: datetime


class KnowledgeIdea(BaseModel):
    """A product, or a part of a document, as an idea for a post."""

    title: str
    text: str
    source: str  # in words
    product_id: int | None = None
    document_section_id: int | None = None


class WebsiteIdeas(BaseModel):
    """Topics from the company's own website, and how far reading it is."""

    address: str | None  # in the business profile
    website: DocumentInfo | None  # None: it was never read
    pages: int  # how many of them have text
    ideas: list[KnowledgeIdea]


class WeekTopic(KnowledgeIdea):
    """A topic that "My week" suggests."""

    saved_idea_id: int | None = None  # it is in "My topics" already


class WeekDay(BaseModel):
    day: date
    time: str  # such as "10:00"


class WeekSuggestion(BaseModel):
    days: list[WeekDay]  # as many as were asked for
    topics: list[WeekTopic]  # with more than needed, to choose another one


class TopicUpdate(TopicData):
    version: int


class TopicVersion(BaseModel):
    version: int


class ChosenTopic(TopicVersion):
    id: int


class TopicDecision(BaseModel):
    topics: Annotated[list[ChosenTopic], Field(min_length=1, max_length=100)]
    action: Literal["approved", "rejected", "revision_requested"]
    comment: Comment | None = None

    @model_validator(mode="after")
    def only_approve_together(self) -> Self:
        if len({topic.id for topic in self.topics}) != len(self.topics):
            raise ValueError("A topic is in the list twice")
        if len(self.topics) > 1 and self.action != "approved":
            raise ValueError("Several topics can only be approved together")
        return self


class TopicInfo(TopicData):
    COLUMNS: ClassVar = (
        "id",
        "version",
        "planned_on",
        "planned_time",
        "kind",
        "title",
        "text",
        "reasoning",
        *SuggestedData.model_fields,
        "evidence",
        "status",
        "error",
        "is_sample",
        "created_at",
        "changed_at",
    )

    # What is saved is not checked again.
    title: str
    text: str
    reasoning: str
    id: int
    version: int
    evidence: list[Evidence]
    status: TopicStatus
    error: str | None  # why the AI could not write it again
    is_sample: bool
    created_at: datetime
    changed_at: datetime
    added_by: str | None  # empty when it came from the AI
    from_current_strategy: bool


class TopicDetails(TopicInfo):
    reviews: list[ReviewInfo]  # oldest first


# Content


def _text(max_length: int):
    """Text that may be empty. Nothing but spaces is saved as nothing."""
    limits = StringConstraints(strip_whitespace=True, max_length=max_length)
    return Annotated[
        Annotated[str, limits] | None, AfterValidator(lambda text: text or None)
    ]


Hashtags = Annotated[
    list[Annotated[str, StringConstraints(max_length=100)]],
    Field(max_length=60),
    AfterValidator(clean_hashtags),
]


class ContentTexts(BaseModel):
    """Longer than most platforms allow, so that nobody loses text on saving."""

    caption: _text(10_000) = None
    title: _text(500) = None
    description: _text(10_000) = None
    hashtags: Hashtags = []
    call_to_action: _text(500) = None
    image_prompt: _text(10_000) = None
    video_prompt: _text(10_000) = None


class PlatformInfo(BaseModel):
    platform: Platform
    fields: list[str]  # the parts of ContentTexts that it uses
    limit: int  # for the main text, call to action and hashtags together
    unit: str
    title_limit: int | None
    max_hashtags: int | None
    media: list[MediaKind]
    needs_media: bool


class PostInfo(BaseModel):
    COLUMNS: ClassVar = (
        "id",
        "version",
        "content_id",
        "status",
        "is_mock",
        "error",
        "is_uncertain",
        "title",
        "text",
        "files",
        "url",
        "is_by_hand",
    )

    id: int
    version: int
    content_id: int
    topic_id: int
    topic_title: str
    platform: Platform
    account_name: str
    status: PostStatus
    is_mock: bool  # nothing is really posted
    local_time: datetime  # in the company's time zone, without naming it
    published_local: datetime | None
    error: str | None
    is_uncertain: bool  # nobody knows whether it was posted
    title: str | None  # what was posted
    text: str | None
    files: list[str]
    url: str | None
    is_by_hand: bool  # a person says that they posted it themselves
    requested_by: str


class PostFile(BaseModel):
    id: int
    name: str


class PostByHand(BaseModel):
    """What a person needs to post it themselves."""

    version: int
    title: str | None
    text: str
    files: list[PostFile]


class PlatformChoice(BaseModel):
    version: int  # of the topic
    platforms: Annotated[list[Platform], Field(min_length=1, max_length=6)]


class ContentVersion(BaseModel):
    version: int


class PostRequest(ContentVersion):
    # In the company's time zone, such as 2027-02-01T10:00. Empty means now.
    at: NaiveDatetime | None = None


class QuickPostDraft(BaseModel):
    """One text for all chosen platforms. See quick_posts.py."""

    text: _text(10_000) = None
    # On platforms without a title, it is the first line of the text.
    title: _text(500) = None
    hashtags: Hashtags = []  # for every platform, also below another text
    platforms: Annotated[list[Platform], Field(min_length=1, max_length=6)]
    # Another text for some of them, such as a shorter one for X.
    own_texts: dict[Platform, _text(10_000)] = {}
    media_ids: Annotated[list[int], Field(max_length=20)] = []


class QuickPost(QuickPostDraft):
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)
    ]
    # In the company's time zone, as in PostRequest. Empty means now.
    at: NaiveDatetime | None = None
    # Where the idea came from: at most one of these.
    topic: ChosenTopic | None = None  # of the monthly plan
    saved_idea_id: int | None = None
    # "My week" can make several posts about one idea. Each is named after its own
    # title, and the idea stays in "My topics" until the last one.
    is_one_of_several: bool = False
    keep_idea: bool = False

    @model_validator(mode="after")
    def one_source(self) -> Self:
        if self.topic is not None and self.saved_idea_id is not None:
            raise ValueError("Choose one source")
        return self


class DraftRequest(BaseModel):
    """Exactly one topic to write about. See drafts.py."""

    topic_id: int | None = None  # of the monthly plan
    saved_idea_id: int | None = None
    title: Name | None = None  # typed in by the person
    version: Annotated[int, Field(ge=0, le=1000)] = 0  # 1 is another one than 0
    # Titles of other posts about it, so that the AI finds another angle.
    already_written: Annotated[list[Name], Field(max_length=20)] = []
    post_title: Name | None = None  # one of PostTitles, which the person selected

    @model_validator(mode="after")
    def one_topic(self) -> Self:
        chosen = (self.topic_id, self.saved_idea_id, self.title)
        if sum(value is not None for value in chosen) != 1:
            raise ValueError("Choose one topic")
        return self


class PostTitles(BaseModel):
    """Titles of possible posts about one topic. Nothing is saved."""

    titles: list[str]
    is_by_ai: bool
    note: str | None  # why there are fewer, or no AI


class DraftInfo(BaseModel):
    title: str
    text: str
    hashtags: list[str]
    own_texts: dict[Platform, str]  # shorter ones, where the text does not fit
    notes: list[str]  # what the person should know before posting
    is_by_ai: bool
    is_repeat: bool  # without AI: the same sentences as in an earlier version
    day: date  # the next free one
    time: str  # such as "10:00"


class PlatformCheck(BaseModel):
    platform: Platform
    title: str | None
    text: str
    length: int
    limit: int
    problems: list[str]  # why it cannot be posted
    warnings: list[str]  # banned words of the brand guidelines


class ContentUpdate(ContentTexts, ContentVersion):
    pass


class ContentRewriteRequest(ContentVersion):
    comment: Comment | None = None


class ChosenContent(ContentVersion):
    id: int
    topic_version: int  # an approval is for this version of the topic only


class ContentDecision(BaseModel):
    contents: Annotated[list[ChosenContent], Field(min_length=1, max_length=100)]
    action: Literal["approved", "rejected", "revision_requested"]
    comment: Comment | None = None

    @model_validator(mode="after")
    def only_approve_together(self) -> Self:
        if len({content.id for content in self.contents}) != len(self.contents):
            raise ValueError("Content is in the list twice")
        if len(self.contents) > 1 and self.action != "approved":
            raise ValueError("Content can only be approved together")
        return self


class ContentMediaChoice(ContentVersion):
    media_ids: Annotated[list[int], Field(max_length=20)]


class ContentInfo(ContentTexts):
    COLUMNS: ClassVar = (
        *ContentTexts.model_fields,
        "id",
        "version",
        "topic_id",
        "platform",
        "status",
        "error",
        "model",
        "is_sample",
        "created_at",
        "changed_at",
    )

    id: int
    version: int
    topic_id: int
    topic_title: str
    planned_on: date
    platform: Platform
    status: ContentStatus
    error: str | None  # why the AI could not write it
    model: str | None
    is_sample: bool | None  # empty: there is no text yet
    created_at: datetime
    changed_at: datetime
    topic_version: int  # as the topic is now
    # The topic was edited after this was written or approved. An approval does
    # not count then.
    from_older_topic: bool
    is_decided: bool  # it cannot be taken away any more
    requested_changes: str | None  # as long as they are still open
    post: PostInfo | None  # unless it was cancelled
    length: int  # as the platform counts it
    media_ids: list[int]
    problems: list[str]  # why it cannot be posted as it is
    warnings: list[str]  # banned words, and statements that nobody has confirmed


class ContentRewriteInfo(ContentTexts):
    """An older text, and what a person asked to change in it."""

    COLUMNS: ClassVar = (
        *ContentTexts.model_fields,
        "id",
        "comment",
        "is_sample",
        "created_at",
    )

    id: int
    comment: str
    is_sample: bool
    user_name: str
    created_at: datetime


class ContentDetails(ContentInfo):
    rewrites: list[ContentRewriteInfo]  # oldest first
    reviews: list[ReviewInfo]  # oldest first


class MediaInfo(BaseModel):
    COLUMNS: ClassVar = ("id", "topic_id", "name", "kind", "size", "created_at")

    id: int
    topic_id: int | None  # empty: its post does not exist yet
    name: str
    kind: MediaKind
    size: int
    uploaded_by: str
    created_at: datetime


# Social accounts and the calendar


class SocialAccountConnect(BaseModel):
    """A name for a mock account, or the chosen one of the real accounts."""

    name: Name | None = None
    channel_id: str | None = Field(default=None, min_length=1, max_length=100)


class SocialChannel(BaseModel):
    """A real account that can be connected."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    kind: str
    problem: str | None


class SignInState(enum.StrEnum):
    NOT_OFFERED = "not_offered"  # real accounts are switched off, or not set up
    KEY = "key"  # the company of the key in .env
    SIGNED_OUT = "signed_out"
    SIGNED_IN = "signed_in"
    ENDED = "ended"  # a person must sign in again


class SignInStatus(BaseModel):
    """The company's sign-in at Buffer or Facebook. Never contains a token."""

    state: SignInState
    signed_in_by: str | None = None
    signed_in_at: datetime | None = None


class MetaStatus(SignInStatus):
    is_live: bool = False  # False: only testers can use it, and see its posts


class SignInPage(BaseModel):
    url: str  # of the other website's own page


class SocialAccountInfo(BaseModel):
    """Everything is empty for a platform that never had an account."""

    platform: Platform
    can_be_real: bool = False  # a new connection is a real account
    version: int = 0
    name: str | None = None
    is_mock: bool = False
    is_connected: bool = False
    connected_by: str | None = None
    connected_at: datetime | None = None
    scheduled_posts: int = 0


class CalendarState(enum.StrEnum):
    PLANNED = "planned"  # a topic, or content that is not in review yet
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    SCHEDULED = "scheduled"
    PUBLISHED = "published"
    ATTENTION = "attention"  # posting failed, or its time was missed
    REJECTED = "rejected"


class CalendarItem(BaseModel):
    day: date
    time: Clock | None  # only once it has a post
    topic_id: int
    title: str
    platform: Platform | None  # empty: no platform was chosen yet
    state: CalendarState
    is_sample: bool
    is_mock: bool
    post: PostInfo | None = None


# Analytics and dashboard


class PlatformNumbers(BaseModel):
    platform: Platform
    is_connected: bool
    is_mock: bool
    posts: int  # real ones
    mock_posts: int
    measured_posts: int  # how many of the real ones have numbers
    numbers: dict[Metric, int]  # totals. What is not known is left out
    not_offered: list[Metric]


class PostNumbers(BaseModel):
    post: PostInfo
    numbers: dict[Metric, int]
    measured_at: datetime | None


class StatusCount(BaseModel):
    status: PostStatus
    real: int
    mock: int


class AnalyticsInfo(BaseModel):
    days: int
    statuses: list[StatusCount]
    platforms: list[PlatformNumbers]
    posts: list[PostNumbers]


class ToDecide(BaseModel):
    kind: str
    count: int
    day: date | None  # which month the calendar must show


class LastResearch(BaseModel):
    finished_at: datetime
    is_sample: bool
    findings: int


class StrategyInUse(BaseModel):
    id: int
    title: str | None
    is_sample: bool


class DashboardInfo(BaseModel):
    to_decide: list[ToDecide]  # only what this person may decide about
    documents: dict[str, int]  # by status
    market: LastResearch | None
    competitors: int
    strategy: StrategyInUse | None
    month: date
    topics: dict[str, int]  # of this month, by status
    contents_to_schedule: int
    accounts: int
    scheduled: int
    published: int  # in the last 30 days
    published_mock: int
    next_posts: list[PostInfo]
    last_posts: list[PostInfo]


# Company settings

_AREAS = (
    "Africa/",
    "America/",
    "Antarctica/",
    "Asia/",
    "Atlantic/",
    "Australia/",
    "Europe/",
    "Indian/",
    "Pacific/",
)
TIME_ZONES = sorted(
    {name for name in available_timezones() if name.startswith(_AREAS)} | {"UTC"}
)


def _check_time_zone(name: str) -> str:
    if name not in TIME_ZONES:
        raise ValueError("Please choose a time zone from the list")
    return name


class CompanySettingsUpdate(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: Name
    time_zone: Annotated[str, AfterValidator(_check_time_zone)]


class CompanySettings(CompanySettingsUpdate):
    pass


class Connections(BaseModel):
    """What is real and what is a mock. Never contains keys or passwords."""

    ai_is_mock: bool
    ai_model: str | None  # who writes, when it is not a mock
    search_is_connected: bool  # of the internet
    social_is_mock: bool
    real_platforms: list[Platform]
    search_model: str


Column = Annotated[int, Field(ge=0, lt=30)]


class TableColumn(BaseModel):
    position: int
    name: str
    kind: Literal["date", "number", "text"]
    examples: list[str]
    # Is 3/4 the 3rd of April? Empty: the table does not show it, so ask.
    day_first: bool | None


class TablePreview(BaseModel):
    columns: list[TableColumn]
    rows: int


class MetricChoice(BaseModel):
    column: Column
    name: Name
    how: How
    better: Better


class ImportChoices(BaseModel):
    """What a person chose after the preview."""

    date: Column
    day_first: bool = True
    group: Column | None = None
    metrics: Annotated[list[MetricChoice], Field(min_length=1, max_length=10)]

    @model_validator(mode="after")
    def every_column_once(self) -> Self:
        used = [self.date, *(metric.column for metric in self.metrics)]
        if self.group is not None:
            used.append(self.group)
        if len(set(used)) < len(used):
            raise ValueError("Use every column only once")
        return self


class ImportInfo(BaseModel):
    id: int
    file_name: str
    first_day: date
    last_day: date
    metrics: list[str]  # empty: a newer table replaced all of its numbers
    uploaded_by: str
    created_at: datetime


class ImportResult(ImportInfo):
    notes: list[str]  # what was left out


class PeriodValue(BaseModel):
    start: date
    name: str
    value: float | None  # empty: no data, which is not 0
    is_complete: bool


class GroupChange(BaseModel):
    name: str
    current: float
    previous: float
    change: float
    percent: float | None


class MetricNumbers(BaseModel):
    """See analyse() in business_numbers.py."""

    id: int
    name: str
    how: How
    better: Better
    step: str
    first_day: date
    last_day: date
    points: list[PeriodValue]
    current: PeriodValue | None
    previous: float | None
    change: float | None
    percent: float | None
    last_year_percent: float | None
    streak: int
    is_important: bool
    is_good: bool | None
    groups: list[GroupChange]
    notes: list[str]


class BusinessNumbers(BaseModel):
    period: ResearchPeriod
    metrics: list[MetricNumbers]
    # The free AI may read and keep what it gets, so only test numbers may go in.
    is_free_ai: bool


class BusinessReportRequest(BaseModel):
    period: ResearchPeriod


class Insight(BaseModel):
    kind: InsightKind
    title: str
    text: str
    action: str | None
    evidence: list[Evidence]


class BusinessReportInfo(BaseModel):
    COLUMNS: ClassVar = (
        "id",
        "period",
        "status",
        "error",
        "model",
        "is_sample",
        "created_at",
        "finished_at",
    )

    id: int
    period: ResearchPeriod
    status: ResearchStatus
    error: str | None
    model: str | None
    is_sample: bool | None
    created_at: datetime
    finished_at: datetime | None
    requested_by: str


class BusinessReportDetails(BusinessReportInfo):
    summary: str | None
    insights: list[Insight]
    numbers: list[MetricNumbers]
    gaps: list[str]
