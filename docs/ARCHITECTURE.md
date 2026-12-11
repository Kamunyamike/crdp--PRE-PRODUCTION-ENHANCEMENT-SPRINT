# CRDP — Architecture & Design

This document records the design that was completed **before** implementation, as the master
instructions required: overall architecture, Supabase schema, questionnaire engine, YAML format,
conditional-logic framework, exports, admin workflows, and the major design decisions.

---

## 1. Overall architecture

```text
┌──────────────────────────── Streamlit Cloud ─────────────────────────────┐
│                                                                          │
│  app.py (router: st.navigation)                                          │
│   ├── /       views/portal_page.py   (public client portal)              │
│   └── /admin  views/admin_page.py    (password-protected, not linked)    │
│        │                                                                 │
│        ▼                                                                 │
│  crdp/ui/  (thin view layer: wizard, review, admin views, widgets)       │
│        │                                                                 │
│        ▼                                                                 │
│  crdp/engine/      ◄── questionnaires/*.yaml  config/*.yaml              │
│   loader · models · conditions · validation · registry (question types)  │
│        │                                                                 │
│        ▼                                                                 │
│  crdp/services/                                                          │
│   submission_service · workflow · auth/session · events                  │
│        │                       │                                         │
│        ▼                       ▼                                         │
│  crdp/services/repository      crdp/exports/ (csv · excel · pdf)         │
│   ├── SupabaseRepository  ──► Supabase Postgres + Storage                │
│   └── SQLiteRepository    ──► local dev / tests (no cloud needed)        │
│                                                                          │
│  crdp/extensions/  (interfaces + registry for future AI/proposal/cost    │
│                     engines, subscribed to domain events — not built)    │
└──────────────────────────────────────────────────────────────────────────┘
```

**Layering rules**

| Layer | May depend on | Must never |
|---|---|---|
| `ui/` | engine, services, exports | talk to Supabase directly; reference a specific question id |
| `engine/` | models only | import Streamlit (except `ui/widgets.py`, which is the rendering adapter) |
| `services/` | engine, repository, exports | import Streamlit |
| `exports/` | flattened answer rows only | read questionnaire YAML (they use stored snapshots) |
| `extensions/` | services' event bus, repository | be invoked in V1 |

Because `engine/`, `services/` and `exports/` are Streamlit-free, they are unit-tested without a
browser, and the same core can later sit behind a FastAPI service or a worker.

### Request lifecycle (client)

1. `app.py` routes to the portal page, which gets the process-wide `Container`
   (`crdp/container.py`, cached with `st.cache_resource`): it configures logging, loads settings from
   `st.secrets` / env / `.env`, builds the repository, and loads the **catalog**
   (`questionnaires/catalog.yaml`).
2. Step 1 renders the **client-information questionnaire** (`client_information_v1.yaml`) — it
   goes through the same engine as every other questionnaire.
3. Step 2 lists project types from the catalog. Each maps to a questionnaire file; project types
   without a dedicated questionnaire fall back to `custom_project_v1.yaml`.
4. Step 3 renders the chosen questionnaire one section per page, with progress indicators,
   conditional visibility, and per-section validation.
5. Step 4 shows a review grouped by section with "Edit" jumps.
6. Step 5 submits: one atomic database call (Postgres function) creates the submission, its answer
   rows, and the first status-history row; files then go to Storage.
7. Step 6 generates PDF / CSV / Excel, stores them in Storage + `generated_reports`, and offers
   downloads.

---

## 2. Supabase schema

Full DDL: [`supabase/schema.sql`](../supabase/schema.sql).

```text
questionnaire_definitions 1───* submissions 1───* submission_answers
                                     │  1───* uploaded_files
                                     │  1───* generated_reports
                                     │  1───* submission_status_history
audit_logs (entity_type, entity_id) — polymorphic, append-only
```

| Table | Purpose | Key columns |
|---|---|---|
| `questionnaire_definitions` | Immutable snapshot of every questionnaire version ever used | `questionnaire_key`, `version`, `definition jsonb`, `checksum`, unique(`questionnaire_key`,`version`) |
| `submissions` | One row per client submission | `reference_code`, `project_type`, `questionnaire_key`, `questionnaire_version`, `definition_id`, `client_info jsonb`, denormalised `business_name`/`contact_email`, `status`, `idempotency_key` (unique), `submitted_at` |
| `submission_answers` | **Flexible EAV-style answer store** — one row per answered question | `question_id`, `question_label`, `question_type`, `section_id`, `section_title`, `position`, `answer_value jsonb`, `answer_text`, `details jsonb` |
| `uploaded_files` | Metadata for files in Storage | `question_id`, `original_name`, `storage_path`, `content_type`, `size_bytes` |
| `generated_reports` | Every generated export | `report_type` (`pdf`/`csv`/`xlsx`; future `analysis`, `proposal`, `estimate`), `storage_path`, `generated_by` |
| `submission_status_history` | Workflow trail | `from_status`, `to_status`, `note`, `changed_by`, `changed_at` |
| `audit_logs` | Business-event log | `event_type`, `entity_type`, `entity_id`, `actor`, `payload jsonb` |
| `submission_drafts` *(v1.1)* | Save & resume | `token_hash` (unique, 64 hex chars), `payload jsonb`, `questionnaire_key`/`version`, `expires_at` |

**Why answers carry label/section snapshots.** The answer row stores the label, section and type
*as they were shown*. Exports and the admin view read only these rows, so an old submission still
renders correctly after its questionnaire is edited, renamed, or deleted from the repo.

**Why `answer_value jsonb` + `answer_text`.** `answer_value` keeps the typed value (list, number,
matrix dict, file refs) for future machine analysis; `answer_text` is the human rendering used by
exports and full-text search.

**Atomicity.** `crdp_create_submission(payload jsonb)` is a `plpgsql` function that inserts the
submission, all answers, and the initial status row in a single transaction and is idempotent on
`idempotency_key` (a double-click returns the existing submission instead of a duplicate).

**Security.** RLS is enabled on every table with **no** anon/authenticated policies. The Streamlit
server talks to Supabase with the **service-role key**, kept in Streamlit Secrets and never sent to
the browser (Streamlit renders server-side). The storage bucket is private; admins download through
short-lived signed URLs.

---

## 3. Questionnaire engine

```text
loader.py      YAML/JSON → validated dataclasses (Questionnaire → Section → Question → Condition)
models.py      Pure dataclasses, no I/O
registry.py    Question-type registry: type name → QuestionType (normalise, validate, format, is_empty)
conditions.py  Condition evaluation (recursive all/any/not; operator table)
validation.py  Per-question + per-section + whole-questionnaire validation, visibility-aware
answers.py     Visible-answer pruning, serialisation (date/time → ISO), flattening for storage/export
ui/widgets.py  Streamlit renderer registry: type name → render function
```

Adding a **question type** = register one `QuestionType` (engine) and one renderer (UI). Nothing
else changes. Adding a **questionnaire** = drop a YAML file in `questionnaires/` and add one catalog
entry. No Python changes.

**Visibility is computed, not stored.** On every rerun the engine evaluates each question's
`depends_on` against current answers. Hidden questions are not rendered, not validated, and their
answers are pruned at submission (so a client who answers "Supplier Credit → Track balances: Yes"
and later switches to "Immediate Payment" does not leave an orphan answer). Chains work naturally:
a question that depends on a hidden question is itself hidden.

**Widget state.** Streamlit discards a widget's state when it is not rendered (e.g. on another
section page). The engine therefore keeps the canonical answers in its own dict and passes the
stored value as the widget default only when the widget key is not already in session state. This
avoids the "default value + Session State API" conflict and survives page navigation.

---

## 4. YAML format

Full reference: [`docs/QUESTIONNAIRE_FORMAT.md`](QUESTIONNAIRE_FORMAT.md). Shape:

```yaml
questionnaire:
  key: inventory_pos            # stable id across versions
  version: 1                    # integer; bump on ANY content change
  title: Inventory & POS Management System
  project_type: inventory_pos
sections:
  - id: purchasing
    title: "B. Purchasing & Suppliers"
    questions:
      - id: supplier_purchase_model
        type: checkbox
        label: Supplier Purchase Model
        required: true
        options: [Immediate Payment, Cash / M-Pesa, Supplier Credit]
      - id: track_supplier_balances
        type: radio
        label: Track Supplier Balances
        options: [Yes, No]
        depends_on: {question: supplier_purchase_model, operator: contains, value: Supplier Credit}
```

The loader uses a YAML loader where only `true/false` are booleans, so unquoted `Yes`/`No` stay
strings (stock PyYAML would turn them into `True`/`False` and silently break conditions).

---

## 5. Conditional-logic framework

```yaml
depends_on: {question: q, operator: equals, value: Yes}           # single condition
depends_on: {all: [ {...}, {...} ]}                                 # AND
depends_on: {any: [ {...}, {...} ]}                                 # OR
depends_on: {not: {...}}                                            # negation
depends_on: {operator: multiple_conditions, logic: any, conditions: [...]}   # spec-named form
```

Operators: `equals`, `not_equals`, `contains`, `not_contains`, `greater_than`, `less_than`,
`greater_or_equal`, `less_or_equal`, `in`, `not_in`, `is_answered`, `is_not_answered`,
`multiple_conditions`. Operators live in a dict, so a new operator is one function.
`contains` works on lists (multi-selects) and strings. Comparisons on missing/non-numeric values are
`False`, never an exception. The loader rejects conditions that reference unknown questions or
questions defined *after* the dependant (prevents cycles and forward references).

---

## 6. Exports

All three exports are built from the same **flattened rows** — exactly the columns the spec
requires — produced from the stored answer snapshots:

`Submission ID · Reference · Business Name · Project Type · Questionnaire Version · Section ·
Question ID · Question Label · Answer · Submission Date`

| Format | Contents |
|---|---|
| CSV | Long format, UTF-8 with BOM (opens cleanly in Excel) |
| Excel | `Summary` sheet (metadata + client info), `Responses` sheet (styled header, frozen pane, filters, wrapped text); "Export All" adds a `Submissions` sheet |
| PDF | ReportLab Platypus: header, metadata table, client info, one table per section with wrapped cells, page numbers |

Exports are generated at submission and stored; the admin can regenerate them on demand (e.g.
after a status change), and each generation is recorded in `generated_reports`.

---

## 7. Admin workflows

* **Access:** password from Streamlit Secrets (`ADMIN_PASSWORD_SHA256` preferred, plain
  `ADMIN_PASSWORD` accepted), constant-time compare, lockout after 5 failed attempts, idle
  session timeout (default 30 min), explicit logout.
* **Dashboard:** total submissions, new this week, awaiting action, by-status and by-project-type
  charts (Plotly).
* **List:** filter by project type, status, free text (business/contact/reference), date range.
* **Detail:** client info, answers by section, files (signed URLs), status history, change status
  with a note, regenerate/download PDF · Excel · CSV.
* **Export all:** CSV/Excel of all responses matching the current filters.

**Status workflow** (`config/workflow.yaml`, transitions enforced by `WorkflowService`):

```text
New → Under Review → Approved For Estimation → Architecture Review Complete → Proposal Generated → Closed
            ↕
 Requirements Clarification Needed
(any status may move to Closed; Closed may be reopened to Under Review)
```

Every change writes `submission_status_history` and an `audit_logs` row.

---

## 8. Future extension points (designed, not implemented)

`crdp/extensions/base.py` defines the interfaces; `crdp/extensions/registry.py` holds plugins;
`crdp/services/events.py` is the in-process event bus.

| Future feature | Interface | Hook |
|---|---|---|
| Questionnaire Builder | `QuestionnaireBuilder` (load/save definitions) | writes YAML or `questionnaire_definitions`; the engine already validates any dict |
| AI Requirements Analyzer | `RequirementsAnalyzer.analyze(submission) -> AnalysisResult` | `submission.created` event |
| Proposal Generator | `ProposalGenerator.generate(...)` | output stored as `generated_reports.report_type='proposal'` |
| Cost Estimation Engine | `CostEstimator.estimate(...)` | triggered on status `Approved For Estimation` |
| Architecture Recommendation | `ArchitectureRecommender.recommend(...)` | status `Architecture Review Complete` |
| Risk Scoring | `RiskScorer.score(...)` | `submission.created` |

Questions may already carry free-form `tags` and `meta` (e.g. `tags: [offline, complexity:high]`)
which are preserved in snapshots — the hook future analyzers and estimators will key on.

---

## 9. Major design decisions

| # | Decision | Why | Trade-off |
|---|---|---|---|
| D1 | Questionnaires (and the client-info screen, catalog and workflow) are YAML config | Spec: never hardcode; non-developers can add questionnaires | Config errors surface at runtime → mitigated by strict loader + `tests/test_questionnaires.py` validating every file |
| D2 | EAV-style `submission_answers` with jsonb value + snapshot label/section | Flexible schema, no column per question, old submissions stay readable | Cross-submission analytics need pivoting (pandas does it in exports) |
| D3 | Versions are immutable; checksums in `questionnaires/versions.lock.json` detect edits without a version bump | Guarantees an old submission's questionnaire can always be reconstructed | Authors must bump `version` — if they forget, `pytest` fails, the admin System tab flags it, and the app logs a warning when the stored snapshot differs |
| D4 | Repository abstraction with Supabase + SQLite backends | Run/test locally with zero cloud setup; swap storage later | Two backends to keep consistent → shared contract tests |
| D5 | Atomic submission via Postgres function + idempotency key | supabase-py has no client transactions; prevents partial/duplicate submissions | Logic split between Python and SQL (kept minimal) |
| D6 | Service-role key server-side, RLS on, no public policies | Streamlit is server-rendered; simplest secure setup | All authorisation lives in the app — fine for a single-tenant consultancy tool; multi-tenant later would add Supabase Auth + policies |
| D7 | Shared admin password, not user accounts, in V1 | Small team; keeps V1 deployable in minutes | No per-admin identity beyond a display name entered at login (recorded in history/audit) |
| D8 | Files held in session until submit, then uploaded | No orphan files from abandoned forms | Large files use server memory → size limits in config (default 10 MB/file) |
| D9 | `checkbox` with options = multi-choice checkbox group; without options = single boolean | Matches how the spec lists multi-answer questions | — |
| D10 | `matrix` rows can come from another answer (`rows_from`) | "Priority Classification" ranks only the modules the client picked | — |
| D11 | Unselected project types fall back to `custom_project_v1` | Every catalog option is usable on day one | Generic questions until dedicated YAMLs exist |
| D12 | `st.navigation` router with hidden nav; admin at `/admin` | Clients never see an admin link; clean URLs | Admins bookmark `/admin` |
| D13 | Widgets always receive their value from the canonical answers dict | Streamlit drops state for widgets not rendered (other sections); avoids Session-State-API conflicts | Values flow one way: answers → widget → answers |
| D14 | Process-wide login throttle (not per session) | Per-session counters reset on page reload | A brute-force attempt can temporarily lock real admins out (15 min default) |
| D15 | *(1.1, now optional)* `DRAFT_STORAGE=server`: drafts stored server-side, keyed by SHA-256 of a random 192-bit token carried in the page URL (`?resume=`) | Cross-device resume; hashing means a DB leak exposes no working links | The link is a bearer secret; files aren't kept in drafts |
| D20 | *(1.2, default)* `DRAFT_STORAGE=browser`: drafts kept in the client's localStorage through an inline Streamlit Components v2 script (no third-party package); Resume / Discard prompt on revisit | Sprint brief: browser storage, no DB writes before submit, no auth. Personal data stays on the client's device until they submit | Drafts are per device/browser; on shared computers they persist until discarded, submitted or expired (mitigated by consent gating, Discard buttons and a warning). Browser data is treated as untrusted: size cap, schema, expiry, full re-validation |
| D16 | *(v1.1)* Drafts start only after step 1 (where consent is given) and expire after 30 days; deleted on submit | Data minimisation (Kenya DPA) | — |
| D17 | *(v1.1)* Draft answers carry their questionnaire version; on resume after a version change, only answers whose question still exists and whose value still validates are kept | A client can never submit an option that no longer exists | The client is told how many answers need re-entering |
| D18 | *(v1.1)* Spam protection = honeypot + in-memory per-client and global windows + DB-backed per-email daily limit; only public IPs are trusted as client identity | Lightweight, no external service, no CAPTCHA friction | In-memory windows reset on restart; behind a proxy that hides client IPs, per-client limits fall back to the session |
| D19 | Inventory v2 *replaces* `stock_cost_method` → `inventory_costing_method` and `vat_rate` → `vat_rates` (new IDs) rather than editing them | Options changed meaning; new IDs keep cross-version analytics honest | Analysts compare v1 and v2 fields explicitly |
