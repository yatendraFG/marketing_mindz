# Platform capability matrix

Asked for in section 7 of the master plan. Collected on 2027-01-01 from the official developer pages below, mostly through
search results of those pages. Read each page itself again before building a real connection (Stage 12): limits and prices change often.

**Today every account and every post in MarketMind is a mock.** Nothing in this table is connected yet.

| | LinkedIn | Instagram | Facebook | X | YouTube | Pinterest |
|---|---|---|---|---|---|---|
| Account needed | Company page | Professional account | Page | Any | Channel | Business account recommended |
| Post for the user | Yes | Yes | Yes | Yes, paid | Yes, videos only | Yes |
| Picture | Yes | JPEG only | Yes | Yes | No | Yes |
| Video | Yes | Check: pages differ | Yes | Yes | Yes | Yes |
| Text without a file | Yes | No | Yes | Yes | No | No |
| Scheduling at the platform | Not found | Not found | 10 minutes to 30 days ahead (an older page says 75) | Not found | `publishAt`, for private videos | Not found |
| Numbers about posts | Yes, with page permissions | Yes, with permission | Only pages with 100 or more likes | Yes, reading is paid | Yes | Yes, details not checked |
| Permission | `w_organization_social`, `r_organization_social` | `instagram_business_basic`, `instagram_business_content_publish` | `pages_manage_posts`, `pages_read_engagement`, `read_insights` | OAuth with write access | OAuth, upload scope | `pins:read`, `pins:write` |
| Approval of our app | Yes: registered company, page verification, screen recording | Yes: App Review with screen recording | Yes: App Review with screen recording | Developer account with paid credits | Only for more than the normal quota | Trial first; then a video for Standard access |
| Limit | 500 calls a day while testing | 100 posts in 24 hours (other pages say 50) | Not found | About 100 posts in 15 minutes for a user (from a forum) | 100 uploads a day | 1,000 calls a day on Trial |
| Cost | Not found | Not found | Not found | $0.015 a post, $0.20 with a link | None within the quota | Not found |

## What this means for MarketMind

- **MarketMind does its own scheduling** in the worker, because not every platform offers it. All six then work the same way.
- **Stay mock for now:** LinkedIn needs a registered company, and Meta needs an App Review. Neither can be done from a local PC alone.
- **YouTube is the easiest first test.** Since 2026-11-02, videos from projects that Google has not verified are no longer forced
  to be private. A test should still ask for a private video, because the default is public.
- **X costs money for every post**, so it stays mock until the user approves the cost. A link makes a post much more expensive.
- **Instagram takes the picture from a public web address.** A file on this PC cannot be reached, so real posting needs hosting first.
- **Pinterest shows posts of Trial apps only to their maker**, which is good for a test.

## Numbers about one post

What MarketMind shows as "Not offered" is empty here. Read the pages again in Stage 12.

| | LinkedIn | Instagram | Facebook | X | YouTube | Pinterest |
|---|---|---|---|---|---|---|
| Views | Impressions | Views | Views; the name of the metric is changing | Impressions | Views | Impressions |
| Likes | Yes | Yes | Not confirmed | Yes | Yes | Reactions |
| Comments | Yes | Yes | Not confirmed | Replies | Yes | Yes |
| Shares | Yes | Yes | Not confirmed | Reposts | Yes, from the Analytics API | |
| Saves | | Yes | | Bookmarks | | Yes |
| Clicks | Yes | | Not confirmed | On links, for 30 days | | Outbound clicks |

Sources: [LinkedIn](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/organizations/share-statistics?view=li-lms-2026-06),
[Instagram](https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media/insights),
[Facebook](https://developers.facebook.com/documentation/pages-api/platforminsights/page/deprecated-metrics),
[X](https://docs.x.com/x-api/fundamentals/metrics), [YouTube](https://developers.google.com/youtube/analytics/metrics),
[Pinterest](https://developers.pinterest.com/docs/api/v5/pins-analytics/).

## Posts of competitors

Read on 2027-01-01. Nothing of this is built.

- Instagram: [Business Discovery](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/business_discovery)
  gives public numbers of other professional accounts: followers, and likes, comments and views of each post. Whether it also gives the
  captions and dates must still be checked. It needs a Facebook login with `instagram_basic`, `instagram_manage_insights` and
  `pages_read_engagement`.
- Facebook: [Page Public Content Access](https://developers.facebook.com/docs/features-reference/page-public-content-access) gives public posts
  of other Pages. It needs App Review and business verification.

## Our own app at Meta, used for Facebook Pages

Checked on 2027-01-02; the addresses are in `backend/app/meta.py`, the steps in `docs/META_APP.md`.

- In development mode only people with a role on the app can use it, and only they can see its posts.
- For everybody else: Advanced Access, which needs Business Verification and App Review.
- Return addresses need https by default, and must be in a list, letter for letter.
- A token of a person lasts about 60 days. The token of a Page that comes from it has no end date, but ends with a new password.
- `post_impressions` is gone; `post_media_view` takes its place.

## Buffer, used for Facebook and Instagram

Checked on 2027-01-01 in its [guides](https://developers.buffer.com/guides/posts-and-scheduling.html) and [reference](https://developers.buffer.com/reference.html).

- Free plan: 3 accounts, 10 scheduled posts for each, 150 requests in 15 minutes and 600 a day.
- Automatic: Facebook Pages, Instagram business and creator accounts. Only a reminder on a phone: personal Instagram accounts, Facebook groups.
- Files are uploaded first: pictures up to 40 MB, videos up to 100 MB in one request. No public address is needed.
- Numbers only with a personal key, once a day, until 30 days after the post.
- A personal key is for the own account only. Accounts of customers need an app at Buffer with OAuth, and that cannot read the numbers.
  Built on 2027-01-02 (`docs/BUFFER_SIGN_IN.md`), from its guide on [sign-in](https://developers.buffer.com/guides/authentication.html). Redirects must be https; a refresh token works once.
- The product may say that it uses the Buffer API, but not use Buffer's name or logo as its own.

## Not available, or not certain

- Instagram: a post needs a picture or video. PNG pictures are not accepted. Whether and how videos can be posted must be checked.
- Facebook: Meta names no text limit. `platforms.py` uses the 5,000 characters of Buffer.
- LinkedIn: the 3,000 characters come from an older page.
- X: whether an uploaded picture costs extra is not clear; developers report that it does.
- "Not found" means that the pages above did not say it. It does not mean that it is impossible or free.

## Sources

- LinkedIn: [Posts API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api?view=li-lms-2026-09),
  [Increasing Access](https://learn.microsoft.com/en-us/linkedin/marketing/increasing-access?view=li-lms-2026-06),
  [App Review](https://learn.microsoft.com/en-us/linkedin/marketing/community-management-app-review?view=li-lms-2026-06)
- Instagram: [Content Publishing](https://developers.facebook.com/documentation/instagram-platform/content-publishing),
  [Content Publishing Limit](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/content_publishing_limit)
- Facebook: [Posts](https://developers.facebook.com/documentation/pages-api/posts),
  [Page Insights](https://developers.facebook.com/docs/graph-api/reference/page/insights/)
- X: [Pricing](https://docs.x.com/x-api/getting-started/pricing)
- YouTube: [Revision History](https://developers.google.com/youtube/data/revision_history),
  [Videos: insert](https://developers.google.com/youtube/v3/docs/videos/insert),
  [Quota and Compliance Audits](https://developers.google.com/youtube/data/guides/quota_and_compliance_audits)
- Pinterest: [Access Tiers](https://developers.pinterest.com/docs/key-concepts/access-tiers/),
  [Sandbox](https://developers.pinterest.com/docs/developer-tools/sandbox/),
  [Rate Limits](https://developers.pinterest.com/docs/reference/rate-limits/)
