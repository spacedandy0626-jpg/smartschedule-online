# SmartSchedule Online v1.2 — GitHub → Vercel → Neon

This package uses the same frontend and FastAPI backend on ONE Vercel URL, with an independent Neon PostgreSQL database. This is the faster setup for the school demonstration, not a separate-site architecture yet.
The package also supports local SQLite if DATABASE_URL is absent (except on Vercel). Never upload a real SQLite database or .secret.
The 19-class records are demonstration data. Use a new database and share only the viewer account with unrelated testers.

## Step 1 — Create a new GitHub repository
1. Extract this ZIP.
2. Create a NEW repository named smartschedule-online (do not replace the previous repo).
3. Open the new repository, select Add file → Upload files. Upload the **contents** of SmartSchedule_Online (including assets folder); main.py, database.py and requirements.txt must be at the root. Commit.
4. Check that .env.example is empty of real secrets; ensure .gitignore exists. If hidden files don't upload, create .gitignore and .python-version manually, the latter containing 3.12.

## Step 2 — Create a database
1. Visit https://console.neon.tech/ and sign in with your own account.
2. Create a fresh PostgreSQL project for the school demo, selecting an available plan you are comfortable with and a region close to your Vercel function.
3. Use Connect and copy the connection string (pooled recommended). It starts with postgresql://.
4. Keep the connection string private. Paste it only in the Vercel environment variable UI. Do NOT put it in GitHub, HTML, chats, screenshots, or the ZIP.

## Step 3 — Create the Vercel project
1. Visit https://vercel.com/new and sign in with your GitHub account.
2. Import smartschedule-online.
3. Framework: FastAPI (automatic detection); Root Directory: repository root. Leave build/install commands on defaults.
4. Open Environment Variables before Deploy. Add these values:
   DATABASE_URL — Neon connection string.
   SMART_SESSION_SECRET — random long secret (at least 32 characters). On your PC, generate with:
   py -c "import secrets; print(secrets.token_hex(32))"
   SMART_ADMIN_PASSWORD — choose a new private password, 12+ characters.
   SMART_MANAGER_PASSWORD — choose a different new private password, 12+ characters.
   SMART_VIEWER_PASSWORD — choose a third password, 12+ characters, for teacher and student demo accounts.
5. Apply to Production. Use a separate database if you enable Preview deployments.
6. Deploy. If any variable is added later via Settings → Environment Variables, Redeploy to activate it.
7. Open the generated URL followed by /api/health. The response should show status ok, database postgresql and version 1.2. The first request initializes demo tables and may take longer.

## Step 4 — Verify the deployed version
- Open the root URL and log in. Username admin, manager, teacher or student; use the passwords you set in Vercel (local defaults are intentionally NOT valid).
- As manager, click Хуваарь боловсруулах → Автоматаар үүсгэх. Verify the result and publish.
- As student in a private browser window, confirm that the published schedule appears and cannot be edited.
- Reload from another computer and confirm the same result persists. Do not share the admin or manager passwords publicly.
- If health fails, view Vercel runtime logs. If deploying for the first time on this environment, actual PostgreSQL connectivity has not yet been verified by the authoring runtime.
- Vercel serves requests automatically; no CMD, no PC staying on. The first request after idle may take longer.

## What changed from v1.1
- database.py handles both SQLite local mode and PostgreSQL cloud mode.
- Cloud session signing secret and initial passwords are required environment variables.
- Schema is initialized on the first runtime request. No cloud local .db writes.
- Weekly local background thread is disabled online; do not rely on a permanent Vercel process. Use provider backup/restore features depending on its plan. Admin manual backup exports JSON online, containing password hashes; store securely. Automatic remote restore is not implemented.
- Health endpoint: /api/health.
- Existing schedule algorithm and UI remain unchanged. The 11 older documents are not updated for the new cloud architecture yet.
- API regression suite: SQLite mode 60/60. Live PostgreSQL/Vercel deployment still needs verification. This is not a production-certified application. Only use synthetic classroom data until security, retention and actual school permission are verified.

Official docs:
https://vercel.com/docs/frameworks/backend/fastapi
https://vercel.com/docs/environment-variables/managing-environment-variables
https://neon.com/docs/
