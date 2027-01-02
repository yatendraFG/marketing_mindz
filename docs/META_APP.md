# Connect Facebook directly, with our own app at Meta

Built on 2027-01-02. It was tested with made-up answers of Facebook only, not with the real Facebook yet.

Somebody who signs up in MarketMind presses "Connect Facebook" on the Accounts page, signs in on Facebook's own page, agrees, and
chooses a Page. No Buffer account is needed, and MarketMind never sees a password.

Without `META_APP_ID` and `META_APP_SECRET` the page shows the button switched off, and says that it is not available yet.

## What works before and after Meta's review

| | Before the review (development mode) | After it (live) |
|---|---|---|
| Who can connect | Only people with a role on the app: admin, developer or tester | Everybody |
| Who sees the posts on Facebook | **Only those people** | Everybody |
| What it needs | A free developer account | Business Verification, App Review, a privacy policy, an address on the internet |

So before the review it is good for testing, and not for real marketing. For public posts until then, use Buffer or "Post on Facebook myself".

## Once, by the person who runs MarketMind

The names on Meta's pages can differ a little.

1. Open https://developers.facebook.com/apps with your own Facebook account, register as a developer, and press **Create app**.
2. Choose the use case for managing a Page ("Manage everything on your Page"). A business portfolio is not needed for testing.
3. In that use case, add these permissions: `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `read_insights`.
4. In the settings of Facebook Login, enter this under "Valid OAuth Redirect URIs", exactly:
   `https://localhost:8443/api/accounts/meta/callback`
5. Under App settings > Basic are the App ID and the App secret. Put them in `.env`, never in a chat or in Git:

   ```
   META_APP_ID=
   META_APP_SECRET=
   META_REDIRECT_URL=https://localhost:8443/api/accounts/meta/callback
   ```

   `SOCIAL_MODE_DEFAULT` stays `buffer` when Buffer is used too; `real` is without Buffer. `TOKEN_ENCRYPTION_KEY` must be filled in.
   When the app has "Facebook Login for Business", make a configuration there with the same permissions and a user access token, and put
   its number behind `META_CONFIG_ID=`.
6. Somebody else who wants to try it is added under App roles as a tester, and accepts that on Facebook.
7. Start the backend and the worker again.

## On the PC: a fourth terminal, only while somebody connects

```powershell
.\venv\Scripts\python.exe backend\https_callback.py
```

Facebook sends the browser back to an https address. This program receives it, and sends it on to the app. Its certificate is made on
this PC, so the browser warns once: choose "Advanced" and go on to localhost. On a server with https it is not needed.

## Limits

- Facebook Pages only: no personal profiles and no groups. Instagram is not built for this way, because it takes pictures only from a public
  web address; it works through Buffer.
- Likes, comments, shares, views and clicks come only when Facebook gives them. Views and clicks need a Page with 100 likes. Videos have none.
- The connection ends when the person changes the password, takes the permission away or loses the role on the Page. The page then asks to
  connect again, and posts fail with the reason.
- Signing out removes the tokens here. To take the permission away at Facebook too, use its settings for business integrations.
- Every version of the Graph API ends after about two years. `VERSION` in `meta.py` is v27.0 of November 2026.

## For the review, later

A registered business with its papers, a privacy policy and a way to ask for deletion of data on public addresses, a screen recording of
connecting and posting, and the app running on a server. Meta decides, and can refuse. After that, set `META_APP_IS_LIVE=true`.
