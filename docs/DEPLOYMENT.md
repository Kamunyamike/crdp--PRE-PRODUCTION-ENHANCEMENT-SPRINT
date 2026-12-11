# Deployment Guide — GitHub + Supabase + Streamlit Cloud

Time needed: about 20 minutes.

## 1. Supabase

1. Create a project at <https://supabase.com> (choose the region closest to your clients — e.g.
   `eu-central-1` or `ap-south-1` for East Africa).
2. **SQL Editor → New query** → paste all of [`supabase/schema.sql`](../supabase/schema.sql) → **Run**.
   This creates the 8 tables (incl. `submission_drafts`, added in v1.1), indexes, the two RPC functions, RLS, the `submission_summary` view, and the
   private `crdp-files` storage bucket. It is safe to re-run.
3. Check **Storage**: a private bucket named `crdp-files` exists. (If your project restricts SQL access
   to `storage.buckets`, create it manually: *New bucket → name `crdp-files` → Public OFF*.)
4. **Project Settings → API**: copy the **Project URL** and the **service_role** key.

> The service-role key bypasses RLS. It is only ever used server-side by Streamlit and lives in
> Streamlit Secrets. Never put it in the repo, in client-side code, or in a public place.

## 2. GitHub

```bash
cd crdp
git init
git add .
git commit -m "CRDP v1"
git branch -M main
git remote add origin https://github.com/<you>/crdp.git
git push -u origin main
```

`.gitignore` already excludes `.env`, `.streamlit/secrets.toml` and `.local/`. Double-check with
`git status` that no secrets are staged.

## 3. Admin password hash

```bash
python scripts/hash_password.py      # prompts twice, prints a SHA-256 hex string
```

## 4. Streamlit Cloud

1. <https://share.streamlit.io> → **Create app** → pick the repo, branch `main`, main file **`app.py`**.
2. **Advanced settings → Python version:** 3.11 or 3.12.
3. **Secrets:** paste the contents of [`.streamlit/secrets.toml.example`](../.streamlit/secrets.toml.example)
   with your real values:
   ```toml
   APP_ENV = "production"
   DATA_BACKEND = "supabase"
   SUPABASE_URL = "https://xxxx.supabase.co"
   SUPABASE_SERVICE_ROLE_KEY = "eyJ..."
   SUPABASE_BUCKET = "crdp-files"
   ADMIN_PASSWORD_SHA256 = "<from step 3>"
   ORG_NAME = "Your Consultancy"
   ORG_CONTACT = "hello@you.com"
   ```
4. **Deploy.**

URLs:

| Who | URL |
|---|---|
| Clients | `https://<your-app>.streamlit.app/` |
| Admins | `https://<your-app>.streamlit.app/admin` (not linked from the portal) |

> **Upgrading from v1.0?** Re-run the whole `schema.sql`. It is idempotent: it adds
> `submission_drafts` and one index and changes nothing else (verified by applying v1.0 then v1.1 on
> PostgreSQL 16).

## 5. Smoke test after deploy

1. Open `/admin`, sign in → **System** tab shows `supabase — ✅ Supabase reachable` and all
   questionnaires `OK`.
2. Submit a test entry on `/` (any project type) with a small file upload. Download the PDF on the
   confirmation screen.
3. In `/admin` → **Submissions**, select it: answers, file (opens via signed URL), status history
   (`New`), and reports are present. Move it to *Under Review* and back to *Closed*.
4. **Drafts:** start a new submission, pass the first screen, answer a question, then **refresh the
   browser**: you should see "💾 You have an unfinished draft" with **Resume Previous Draft** and
   **Discard Draft**. Resume restores your answers. Nothing appears in Supabase until you submit
   (default `DRAFT_STORAGE = "browser"`). After submitting, the prompt no longer appears.
   *(If you set `DRAFT_STORAGE = "server"`, the address gains `?resume=…` and a row appears in
   `submission_drafts` instead.)*
5. **Spam settings:** `/admin` → **System** shows which throttling key source the app sees. If it
   says "browser session", Streamlit Cloud isn't exposing a public client IP; per-email and overall
   limits still apply.
6. In Supabase → Table Editor, confirm rows in `submissions`, `submission_answers`, `uploaded_files`,
   `generated_reports`, `submission_status_history`, `audit_logs`.

## 6. Operations

| Task | How |
|---|---|
| Update questionnaires | Edit YAML (new version file), run `python scripts/lock_questionnaires.py`, push. Streamlit Cloud redeploys. |
| Rotate admin password | New hash → update Secrets → app restarts automatically. |
| Rotate Supabase key | Supabase → API → roll key → update Secrets. |
| Logs | Streamlit Cloud → *Manage app* → logs (structured `crdp.*` lines; JWT-looking strings are redacted). |
| Backups | Supabase daily backups (Pro plan) or `pg_dump`; storage via Supabase CLI. |
| Custom domain | Streamlit Cloud supports custom subdomains; for a full custom domain, front it with a reverse proxy. |

## Local development

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                   # uses local SQLite by default
streamlit run app.py
```

Local mode stores data in `.local/` (SQLite + files) — no Supabase account needed. To develop
against Supabase, set `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` in `.env` or
`.streamlit/secrets.toml`.

`APP_ENV=production` refuses to start without Supabase, so a misconfigured cloud deploy can never
silently write to the (ephemeral) local disk.
