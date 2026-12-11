# Client Requirements Discovery Portal (CRDP)

A production-ready Streamlit + Supabase portal for gathering software requirements from prospective
clients before development begins — and the foundation of a reusable requirements-engineering
platform.

**Version 1.2** ships a fully dynamic questionnaire engine, the **Inventory & POS** questionnaire
(**v2**, sections A–M, incl. costing method, time zone, per-role discount limits and VAT; v1
retained so earlier submissions stay readable), a general questionnaire for all other project
types, conditional logic, file uploads, PDF/Excel/CSV reports, questionnaire versioning,
**automatic draft saving in the client's browser** with Resume / Discard, **spam protection**
(honeypot + rate limiting + double-submit protection), and an admin dashboard with a status workflow.

| | |
|---|---|
| Client portal | `/` — 6-step wizard: Client Info → Project Type → Questionnaire → Review → Submit → Reports |
| Admin dashboard | `/admin` — metrics, filters, submission detail, status workflow, downloads, export-all, system health |

## Quick start (local, no cloud account needed)

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env            # local SQLite + admin password "change-me-locally"
streamlit run app.py            # portal: http://localhost:8501   admin: http://localhost:8501/admin
pytest -q                       # 128 tests: engine, services, exports, drafts, spam, end-to-end UI
```

For production (Supabase + Streamlit Cloud) follow **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**.

## Key ideas

* **No hardcoded questionnaires.** Every question — even the client-information screen — comes from
  YAML/JSON in `questionnaires/`. Add a questionnaire by dropping in a file and one line in
  `catalog.yaml`. See **[docs/QUESTIONNAIRE_FORMAT.md](docs/QUESTIONNAIRE_FORMAT.md)**.
* **Conditional logic engine** — `equals`, `not_equals`, `contains`, `greater_than`, `less_than`,
  `in`, `is_answered`, nested `all`/`any`/`not`, and `multiple_conditions`. Hidden questions aren't
  validated and their answers are dropped.
* **Immutable versions.** Each submission stores the questionnaire snapshot and per-answer label/section
  snapshots, so old submissions render and export correctly forever.
* **Flexible schema.** One `submission_answers` row per answer (`jsonb` value + text rendering) —
  no column per question.
* **Atomic, idempotent submissions** via a Postgres function; double-clicks can't duplicate.
* **Drafts in the browser.** After the first screen, answers save automatically to the client's own
  browser (localStorage); nothing is stored server-side until they submit. On revisit they choose
  **Resume Previous Draft** or **Discard Draft**. Drafts are validated as untrusted input and
  migrate safely across questionnaire versions. (`DRAFT_STORAGE=server` switches to database drafts
  with a private resume link.)
* **Spam protection.** Hidden honeypot field; 5 submissions/hour per client, 3/email/day,
  60/hour overall (all configurable); double-clicks can't create duplicates.
* **Extension seams** for the AI analyzer, proposal generator, cost estimator, architecture
  recommender, risk scorer and questionnaire builder — interfaces and event hooks only, not
  implemented in V1.

## Folder structure

```text
crdp/
├── app.py                         # router: / → portal, /admin → admin
├── views/
│   ├── portal_page.py             # client portal page
│   └── admin_page.py              # admin dashboard page
├── crdp/                          # application package
│   ├── config.py                  # settings: Streamlit Secrets → env → .env
│   ├── container.py               # composition root (built once per process)
│   ├── logging_config.py          # structured logs with secret redaction
│   ├── engine/                    # Dynamic Questionnaire Engine (Streamlit-free)
│   │   ├── models.py              #   Questionnaire / Section / Question / Condition
│   │   ├── loader.py              #   YAML/JSON loading + strict validation + catalog
│   │   ├── registry.py            #   question-type registry (validate/serialise/format)
│   │   ├── conditions.py          #   conditional-logic engine
│   │   ├── validation.py          #   visibility-aware validation & progress
│   │   ├── answers.py             #   answer records with label/section snapshots
│   │   └── versioning.py          #   version lock (immutability checks)
│   ├── services/                  # business logic (Streamlit-free)
│   │   ├── repository.py          #   Repository contract + Supabase & SQLite backends
│   │   ├── submission_service.py  #   validate → upload → atomic insert → reports → audit
│   │   ├── workflow.py            #   status workflow (config/workflow.yaml)
│   │   ├── auth.py                #   password check, session timeout, login throttle
│   │   ├── drafts.py              #   save & resume (hashed tokens, version migration)
│   │   ├── throttle.py            #   submission throttling
│   │   └── events.py              #   domain event bus (extension hook)
│   ├── exports/                   # CSV, Excel, PDF from stored snapshots
│   ├── extensions/                # future-feature interfaces + registry (not implemented)
│   └── ui/                        # Streamlit view layer
│       ├── widgets.py             #   renderer registry, one per question type
│       ├── portal.py              #   client wizard
│       ├── browser_storage.py     #   localStorage draft component (Components v2)
│       ├── admin.py               #   admin dashboard
│       └── common.py              #   cached container, session state, CSS
├── questionnaires/
│   ├── catalog.yaml               # project types → questionnaire files
│   ├── client_information_v1.yaml
│   ├── inventory_pos_v1.yaml      # Inventory & POS v1 (kept: older submissions/drafts)
│   ├── inventory_pos_v2.yaml      # Inventory & POS v2 (current): costing, timezone, VAT, discount limits
│   ├── custom_project_v1.yaml     # fallback for project types without a dedicated file
│   └── versions.lock.json         # checksums of released versions
├── config/workflow.yaml           # statuses + allowed transitions
├── supabase/schema.sql            # tables, indexes, RPCs, RLS, bucket, view
├── scripts/
│   ├── hash_password.py           # ADMIN_PASSWORD_SHA256 generator
│   └── lock_questionnaires.py     # record new questionnaire versions
├── tests/                         # pytest + Streamlit AppTest
├── docs/
│   ├── review/                    # production-readiness audit, screenshots, sample exports
│   ├── requirements/              # original instructions (traceability)
│   ├── ARCHITECTURE.md            # design + decisions (written before implementation)
│   ├── QUESTIONNAIRE_FORMAT.md
│   ├── DEPLOYMENT.md
│   └── TESTING.md
├── .streamlit/config.toml         # theme + safe client settings
├── .streamlit/secrets.toml.example
├── .env.example
├── requirements.txt / requirements-dev.txt
└── .gitignore
```

## Configuration

All settings come from Streamlit Secrets (production) or environment / `.env` (local). See
[`.streamlit/secrets.toml.example`](.streamlit/secrets.toml.example) and [`.env.example`](.env.example).

| Setting | Default | Notes |
|---|---|---|
| `APP_ENV` | `development` | `production` refuses to run without Supabase |
| `DATA_BACKEND` | `auto` | `auto` = Supabase if configured, else SQLite |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_BUCKET` | — / — / `crdp-files` | server-side only |
| `ADMIN_PASSWORD_SHA256` (or `ADMIN_PASSWORD`) | — | admin access |
| `ADMIN_SESSION_TIMEOUT_MINUTES` | 30 | idle timeout |
| `ADMIN_MAX_FAILED_ATTEMPTS` / `ADMIN_LOCKOUT_MINUTES` | 5 / 15 | brute-force protection |
| `MAX_UPLOAD_MB` | 10 | per file (YAML can set lower) |
| `DRAFT_STORAGE` | `browser` | `browser` · `server` · `off` |
| `DRAFT_RETENTION_DAYS` | 30 | unfinished drafts expire after this |
| `THROTTLE_PER_CLIENT_PER_HOUR` / `THROTTLE_PER_EMAIL_PER_DAY` / `THROTTLE_GLOBAL_PER_HOUR` | 5 / 3 / 60 | spam limits |
| `ORG_NAME`, `ORG_CONTACT` | — | branding on reports |

## Security summary

Secrets only in Streamlit Secrets / env · service-role key never reaches the browser · RLS on every
table with no public policies · private storage bucket with short-lived signed URLs · server-side
re-validation of every submission · input sanitising (control characters, filenames, path
traversal) · CSV/Excel formula-injection guard · hashed admin password with constant-time compare,
lockout and idle timeout · audit log of submissions, logins, status changes and downloads ·
tracebacks hidden from clients and logged server-side.

## Documentation

* [Architecture & design decisions](docs/ARCHITECTURE.md)
* [Questionnaire format](docs/QUESTIONNAIRE_FORMAT.md)
* [Deployment guide](docs/DEPLOYMENT.md)
* [Testing guide](docs/TESTING.md)
* **[Design Review Pack & Production Readiness Audit](docs/review/DESIGN_REVIEW_PACK.md)**: verdict, risk register, must-fix list
* **[Deployment Readiness Assessment V2](docs/review/DEPLOYMENT_READINESS_V2.md)**: current score (87/100), sprint results, remaining risks
* [v1.1 Enhancement Pass](docs/review/ENHANCEMENT_PASS_v1.1.md) (superseded by the V2 assessment)
