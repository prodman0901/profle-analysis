# jobhunt

Finds senior field-leadership roles in India from free sources, scores them, checks whether each posting is still open, and writes them to a Google Sheet (or a local CSV when no credentials are set).

Sources (free): jobspy (LinkedIn, Indeed, Naukri), Greenhouse/Lever/Ashby boards, plain careers pages, Adzuna and Jooble (optional keys), RSS feeds (optional).

Secrets (sheet pair required, rest optional): `GOOGLE_SERVICE_ACCOUNT_JSON`, `GOOGLE_SHEET_ID`, `PROFILE_MD`, `MY_NAME`, `MY_PHONE`, `MY_LINKEDIN`, `SMTP_USER`, `SMTP_APP_PASSWORD`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `JOOBLE_KEY`, `RSS_FEED_URLS`, `GOOGLE_CSE_KEY`, `GOOGLE_CSE_ID` (LinkedIn hiring posts, free tier), `APIFY_TOKEN` (LinkedIn hiring posts, paid; capped by `APIFY_POST_QUERIES`, `APIFY_MAX_POSTS` and a daily dollar cap `APIFY_DAILY_USD`, default 1.00, tracked in the `apify_spend` tab). Repo variables: `DRY_RUN` (default true), `APPROVAL` (default off; set to `required` to hold first emails until approved=yes in the sheet), `FOLLOWUP_DAYS`.

This repo is public: it holds code and role filters only. Logs print counts, never names or contacts. Sending is off until DRY_RUN=false, and first emails then go out automatically (set APPROVAL=required to gate them). No auto-apply form filling.

Run locally: `pip install -r requirements.txt && python -m jobhunt.main find`. Tests: `pytest`.
