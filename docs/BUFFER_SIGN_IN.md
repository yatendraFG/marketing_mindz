# Each company signs in to its own Buffer account

Built on 2027-01-02. It was tested with made-up answers of Buffer only, not with the real sign-in yet.

Somebody who signs up in MarketMind makes a free account on buffer.com, connects their own Facebook Page or Instagram
business account there, and presses "Sign in to Buffer" on the Accounts page. MarketMind never sees a password.

## Once, by the person who runs MarketMind

1. Open https://publish.buffer.com/settings/api, then **App Clients** and **New Client**. If there is no such button, Buffer does not
   offer it for this account; then this sign-in cannot be used.
2. Name: `MarketMind`. Choose a private (confidential) client, which gets a secret.
3. Permissions: read the account, read and write posts, read and write assets, and offline access when it is listed.
4. Redirect address, exactly: `https://localhost:8443/api/accounts/buffer/callback`
5. Put these in `.env`, never in a chat or in Git:

   ```
   SOCIAL_MODE_DEFAULT=buffer
   BUFFER_CLIENT_ID=
   BUFFER_CLIENT_SECRET=
   BUFFER_REDIRECT_URL=https://localhost:8443/api/accounts/buffer/callback
   ```

   `TOKEN_ENCRYPTION_KEY` must be filled in too. When it changes, every company must sign in again.
6. Start the backend and the worker again.

## On the PC: a fourth terminal, only while somebody signs in

Buffer sends the browser back to an https address only, also on a PC. This small program receives it, and sends it on to the app:

```powershell
.\venv\Scripts\python.exe backend\https_callback.py
```

Its certificate is made on this PC, so the browser warns once. Choose "Advanced" and go on to localhost; do this for no other website.
On a server with its own https address this program is not needed: leave `BUFFER_REDIRECT_URL` empty and register
`https://<address>/api/accounts/buffer/callback` at Buffer.

## Try it

Use another company than the one in `BUFFER_COMPANY_ID`, because that one keeps using the key. Open Accounts, sign in to Buffer, and
connect Facebook. Nothing is posted until somebody presses "Post now" or "Schedule".

## Limits

- Likes and views are not available: Buffer gives them only to a personal key, not to an app.
- Buffer's free plan has 3 accounts for each customer.
- Somebody can take the permission away at Buffer. Then the page asks to sign in again, and posts fail with the reason.
- Signing out removes the tokens here and disconnects the real accounts. To take the permission away at Buffer too, use its settings.
- The online demo stays a mock, and never offers this.
