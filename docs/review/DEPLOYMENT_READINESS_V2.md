# CRDP — Deployment Readiness Assessment V2

| | |
|---|---|
| **Date** | 11 December 2026 |
| **Release** | CRDP 1.2.0: pre-production enhancement sprint ([brief](../requirements/03_CRDP_v1.1_pre_production_sprint_brief.md)) |
| **Baseline** | Production Readiness Audit: **81/100**, "Ready After Minor Fixes" ([DESIGN_REVIEW_PACK.md](DESIGN_REVIEW_PACK.md)) |
| **Supersedes** | [ENHANCEMENT_PASS_v1.1.md](ENHANCEMENT_PASS_v1.1.md) (an earlier pass on the same goals; this sprint aligned the questions and draft storage to the sprint brief) |
| **Result** | **128 / 128 tests pass · 83 % line coverage · score 87/100 (+6) · ✅ Ready After Minor Fixes** |

## Success criteria

| Criterion | Status | Evidence |
|---|---|---|
| Inventory POS V2 exists and is the default | ✅ | `questionnaires/inventory_pos_v2.yaml`; `catalog.yaml` → v2; new submissions record `questionnaire_version = 2` (`test_new_answers_stored_explicitly`) |
| Version 1 remains compatible | ✅ | `inventory_pos_v1.yaml` unchanged (lock checksum `f4ce9067c837…` identical); v1 submission exports regenerated today match the audit-era files (§2) |
| Draft save/resume works | ✅ | 6 UI tests + a real-browser run covering refresh, tab close, a 6-second internet drop, resume and discard (§3) |
| Spam protection works | ✅ | Honeypot, rate limit and duplicate tests (§4) |
| New tests pass | ✅ | `tests/test_sprint_v2.py`: 28/28 |
| Existing tests pass | ✅ | All prior suites pass; 5 tests written against the earlier v2 draft wording were replaced by 1 updated test (§6) |
| Readiness score improves | ✅ | 81 → **87** (§8) |
| No architecture regressions | ✅ | Same layering; engine and services remain Streamlit-free; one small new UI helper (`crdp/ui/browser_storage.py`, 100 lines); no new dependencies |

---

## 1. Questionnaire version 2

Questions added, with wording and options exactly as specified:

| Spec item | Question id | Label | Options / input | Shown when | Section |
|---|---|---|---|---|---|
| Inventory Costing Method | `inventory_costing_method` | How should inventory cost be calculated? | FIFO (First In First Out) · Weighted Average Cost · Not Sure (Recommend For Me) | always | A. Products & Inventory |
| Business Time Zone | `business_timezone` | What time zone does your business operate in? | Africa/Nairobi · UTC · Other → text field (stored as "Other: …") | always | I. Reporting & Analytics |
| Discount Limits Per Role | `role_discount_limits` | Should different staff roles have different discount limits? | Yes · No | Discount Permissions ≠ No Discounts | D |
| ↳ | `owner_max_discount` / `manager_max_discount` / `sales_staff_max_discount` | Owner / Manager / Sales Staff Maximum Discount | number, %, **min 0, max 100**, required | role_discount_limits = Yes | D |
| VAT Exemptions | `vat_exemptions` | Do some products qualify for VAT exemption? | Yes · No · Not Sure | Tax Handling ≠ No Tax | G |
| ↳ | `vat_exempt_products` | Describe the VAT-exempt products or categories. | textarea, required | vat_exemptions = Yes | G |
| VAT Rates | `vat_rates` | What VAT rate(s) apply to your business? | 16% · 0% · Mixed Rates · Not Sure | Tax Handling ≠ No Tax | G |
| ↳ | `vat_rates_mixed_details` | Please explain which rates apply to which products. | textarea (`conditional_question`), required | vat_rates = Mixed Rates | G |

**New question count: 10** (5 business questions + 5 follow-ups). v2 has **78 questions** (66 required, 29 conditional), up from 70 in v1.

**Decisions to confirm** (the brief didn't specify these):

| Decision | Why | Alternative |
|---|---|---|
| v2 **replaces** v1's `stock_cost_method` (Latest / Average / Not Sure) with `inventory_costing_method`, and `vat_rate` (one number) with `vat_rates` | Keeping both would ask the same thing twice with conflicting options. New IDs keep cross-version analysis honest. v1 itself still contains both and is untouched. | Re-add both to v2 (one-line YAML change each) |
| VAT questions hidden when Tax Handling = *No Tax*; per-role discount questions hidden when Discount Permissions = *No Discounts* | They're meaningless in those cases and the brief's goal is fewer, sharper questions | Show unconditionally |
| Time zone sits in Section I | It governs business-day boundaries for reports | Move to Section A or client info |

**Versioning note.** The earlier v1.1 pass had created a different v2. The lock script correctly **refused** this sprint's change ("content changed — bump version"). Because v2 had never been deployed and has no real submissions, and the brief requires the file name `inventory_pos_v2.yaml`, v2 was re-pinned with `--force`, the documented pre-release procedure. After go-live, any change must become v3.

## 2. Versioning validation (Task 3)

| Check | Method | Result |
|---|---|---|
| v1 file intact | Lock checksum before and after | ✅ identical |
| Existing submissions still load | `test_v1_submissions_remain_readable_after_v2_release`: v1 and v2 submissions side by side; v1 answers keep v1 labels | ✅ |
| Existing exports still work | Same test (CSV/Excel rows say `V1`; mixed-version Export All); **plus** a real v1 submission from the audit database exported with today's code and diffed against the archived audit samples: CSV **byte-identical**; Excel *Responses* sheet identical (73 rows) | ✅ |
| Existing PDFs unaffected | Same submission's PDF regenerated and its text diffed against the archived audit PDF: **identical except the Status line**, which correctly shows the submission's current status | ✅ |
| v1 definition reconstructable | Rebuilt from its `questionnaire_definitions` snapshot | ✅ |
| v1-era drafts | Resuming a draft saved against v1 drops only the replaced questions and tells the client | ✅ (`test_v1_draft_migrates_to_v2`) |

## 3. Draft saving & resume (Task 4)

**Storage: the client's own browser (localStorage).** No database writes happen until the final submit, no authentication is needed, and drafts are fully separate from submissions.

| Requirement | Implementation |
|---|---|
| Automatic save | After the first screen (where consent is given), every change writes the draft to `localStorage["crdp.draft.v1"]`. Writes happen only when content changes. |
| Store locally in browser storage | Inline Streamlit Components v2 script (`crdp/ui/browser_storage.py`): runs in the app page, writes/reads/clears localStorage, never renders HTML. No third-party package. |
| "Resume Previous Draft" on revisit | Opening the portal with a saved draft shows *"💾 You have an unfinished draft"* (business, project type, last-saved time) with **Resume Previous Draft** and **Discard Draft** |
| "Discard Draft" | On the prompt, and inside the questionnaire ("Discard Draft and start over") |
| No database submissions | Verified: 0 rows in `submissions` and `submission_drafts` throughout drafting (UI test + browser run) |
| Cleared on submit | Draft removed after a successful submit; no prompt on the next visit |
| Version safety | Drafts carry their questionnaire version; on resume, unknown or no-longer-valid answers are dropped and the client is told |
| Configurable | `DRAFT_STORAGE = browser` (default) · `server` (the earlier database + private resume-link mode, kept rather than removed) · `off` |

**Real-browser verification (Chrome, against real localStorage):**

| Scenario | Result |
|---|---|
| Answer questions → localStorage | ✅ draft present (`crdp-draft/1`, business name, *FIFO (First In First Out)*); DB `(submissions, drafts) = (0, 0)` |
| **Internet drops** (browser offline 6 s, then back) | ✅ no answers lost; session continued |
| **Browser refresh** | ✅ prompt shown with both buttons → **Resume** → "Welcome back! Your draft has been restored.", answer restored |
| **Tab closed**, portal opened in a new tab | ✅ prompt shown |
| **Discard** | ✅ localStorage emptied; "Draft discarded…"; no prompt after reload; DB still `(0, 0)` |

Screenshots: `assets/15_resume_prompt.png`, `assets/16_resumed.png`.

## 4. Anti-spam (Task 5)

| Control | Implementation | Test |
|---|---|---|
| Honeypot | Off-screen field "Leave this field empty" (verified at x = −10000 px), `autocomplete="off"`. If filled, the submission is **rejected, not stored**, an audit row `spam.honeypot` is written, and a warning is logged. | `test_honeypot_rejected_and_logged`, `test_honeypot_blocks_submission_end_to_end`, `test_honeypot_rejects_and_stores_nothing` |
| Rate limiting | **5 submissions per hour per client** (default, `THROTTLE_PER_CLIENT_PER_HOUR`). The client key is the visitor's public IP when the server can see one, otherwise the browser session. Also 60/hour app-wide (`THROTTLE_GLOBAL_PER_HOUR`) and 3/email/day (`THROTTLE_PER_EMAIL_PER_DAY`). Friendly "try again in N minutes; your answers are saved." | `test_rate_limit_default_is_five_per_hour_per_client`, `test_rate_limit_enforced_through_service`, `test_per_client_throttle`, `test_global_throttle`, `test_per_email_daily_limit`, `test_throttle_window_slides` |
| Duplicate / double-click | Unchanged and re-verified: deterministic submission ID + DB-unique idempotency key + atomic RPC. **Two simultaneous submits of the same draft produce exactly one submission.** Retries are never throttled. | `test_double_click_creates_one_submission` (threads), `test_submit_is_idempotent`, `test_retry_of_saved_submission_is_never_throttled` |
| No reCAPTCHA / external services | ✅ | — |

The admin **System** tab shows the draft mode, the throttle limits, and which client-identity source the server sees.

## 5. Security verification (Task 6)

| Area | Checks performed | Findings |
|---|---|---|
| **HTML injection** | (a) Audit's live admin test re-run on current code: a business name and file name containing `<img onerror>` → **0** injected elements. (b) **New:** a hostile draft planted in localStorage with an HTML business name → the resume prompt shows it as literal text, **0** injected elements, page title unchanged; after resume the value sits inert in a text input and is escaped wherever an admin later sees it. | ✅ No issue |
| **Draft storage** | Browser drafts are untrusted input. Python validates them: size cap 256 KB, JSON-only, schema marker, expiry, field types, **every answer re-validated against the current questionnaire** (bad option values and unknown questionnaires dropped), client answers likewise. Oversized or corrupt drafts are removed immediately (browser-verified). The JS never uses `innerHTML`. | **2 defects found and fixed during the sprint:** (1) tampered drafts whose version matched skipped re-validation; (2) invalid drafts were removed only after the next interaction. Both now covered by tests. Residual risk: draft PII stays in plain text on the visitor's device until submit, discard or expiry (§9, Low). |
| **File uploads** | Unchanged: extension allow-list (widget + server), 10 MB / 5 files per question, sanitised storage keys, path-traversal blocked, private bucket, signed URLs. Files are never stored in drafts. | ✅ No change; malware scanning still absent (Medium, unchanged) |
| **Export generation** | Formula-injection guard (CSV prefix, Excel text cells); PDF markup escaped; v1 exports byte- and text-identical to audit samples | ✅ |
| **Session handling** | Admin: 30-min idle timeout, process-wide lockout after 5 failures, audited login/logout (tests pass). Client: server-side session; drafts carry the idempotency key so a resumed draft can't double-submit. | ✅ |
| **Schema** | v1.1 schema applied over v1.0 and re-applied on PostgreSQL 16: idempotent; `submission_drafts` RLS-locked; raw tokens rejected by CHECK. (The table is used only in `server` mode.) | ✅ |

## 6. Test summary (Task 7)

| Metric | Value |
|---|---|
| **Total** | **128 tests** |
| **Passed** | **128** (100 %) · 0 failed · 0 skipped |
| Line coverage | **83 %** (3,054 statements) |
| New this sprint | **28** (`tests/test_sprint_v2.py`) |
| Changed | 5 tests from the earlier pass that asserted the old v2 wording were replaced by 1 updated test; 3 server-draft UI tests now opt into `DRAFT_STORAGE=server`; the UI test fixture uses a simulated browser store |

| Category | Count | Suites |
|---|---|---|
| Unit | 61 | `test_engine` (36), `test_audit_fixes` (7), unit parts of `test_sprint_v2` (18) |
| Integration (services + SQLite + storage + exports) | 50 | `test_services` (20), `test_v11_enhancements` (18), `test_questionnaires` (8), service-level parts of `test_sprint_v2` (4) |
| UI (AppTest) | 15 | `test_app` (10), `test_sprint_v2` draft UI tests (5) |
| End-to-end (full 13-section journey → submit) | 2 | `test_full_client_journey`, `test_browser_draft_cleared_after_submit` |

Required coverage from the brief:

| Required | Tests |
|---|---|
| Questionnaire Version 2 | `test_v2_changes_against_v1`, `test_catalog_serves_v2_and_v1_is_kept`, `test_new_answers_stored_explicitly`, `test_questionnaire_loads[inventory_pos_v2.yaml]`, `test_versions_locked` |
| Draft Save | `test_draft_saved_in_browser_not_database`, `test_browser_draft_roundtrip` |
| Draft Resume | `test_resume_previous_draft`, `test_browser_draft_tampered_values_dropped`, `test_v1_draft_migrates_to_v2` |
| Draft Discard | `test_discard_draft`, `test_discard_inline_while_filling`, `test_browser_draft_cleared_after_submit` |
| Honeypot Rejection | `test_honeypot_rejected_and_logged`, `test_honeypot_blocks_submission_end_to_end` |
| Rate Limiting | `test_rate_limit_default_is_five_per_hour_per_client`, `test_rate_limit_enforced_through_service` (+4 earlier) |
| VAT Questions | `test_vat_exemption_questions`, `test_vat_rate_questions`, `test_vat_questions_hidden_for_no_tax` |
| Costing Method | `test_costing_method_question` |

**Blind spots:** AppTest can't run JavaScript, so the real localStorage path (`browser_storage.py` 76 %) is covered by the scripted Chrome run in §3, not by the suite. The live Supabase API is still untested (MF-01). Admin UI automation remains at 52 %.

## 7. Files

**Added**
- `crdp/ui/browser_storage.py`: localStorage draft component + test double
- `tests/test_sprint_v2.py`: 28 sprint tests
- `docs/review/DEPLOYMENT_READINESS_V2.md`: this report
- `docs/review/assets/15_resume_prompt.png`, `16_resumed.png`
- `docs/requirements/03_CRDP_v1.1_pre_production_sprint_brief.md`: the sprint brief

**Modified**
- `questionnaires/inventory_pos_v2.yaml` (questions aligned to the brief), `questionnaires/versions.lock.json` (v2 re-pinned pre-release; v1 unchanged)
- `crdp/services/drafts.py` (shared payload format; untrusted browser-draft parser; always-validate option)
- `crdp/ui/portal.py` (browser-draft prompt, notice, autosave, clear on submit; mode switch)
- `crdp/ui/common.py` (hidden component holder), `crdp/ui/admin.py` (System tab: draft mode)
- `crdp/config.py` (`DRAFT_STORAGE`; rate-limit defaults 5/hour per client, 60/hour global)
- `crdp/__init__.py` (1.2.0)
- `tests/test_app.py`, `tests/test_v11_enhancements.py`
- `README.md`, `docs/ARCHITECTURE.md`, `docs/DEPLOYMENT.md`, `docs/TESTING.md`, `.env.example`, `.streamlit/secrets.toml.example`, `docs/review/ENHANCEMENT_PASS_v1.1.md` (superseded banner), `docs/review/DESIGN_REVIEW_PACK.md` (pointer)

## 8. Scores

| Dimension | Weight | Audit (v1.0) | **V2** | Rationale |
|---|---|---|---|---|
| **Architecture** | 20 | 18 | **19** | Drafts resolve the biggest weakness of Streamlit's in-memory sessions without new layers: one small UI helper, shared payload format in services, engine validation reused for migration and untrusted input. −1: uploads still held in memory until submit; two draft modes add a little branching. |
| **Security** | 20 | 14 | **17** | +3: honeypot and layered rate limits; no personal data stored server-side before submit (browser mode); hostile-draft handling verified in a browser; HTML injection re-verified. −3: shared admin password with a fast hash (SEC-03/04), no upload malware scanning (SEC-05), no submission retention policy or privacy notice (SEC-06). |
| **Maintainability** | 15 | 13 | **13** | The versioning guard worked as intended (refused the silent v2 change; the force path is documented). Still no CI; dependencies unpinned. |
| **Scalability** | 15 | 10 | **11** | +1: drafting causes zero database traffic in browser mode. Hosting limits unchanged (single container, app sleep, Free-plan pausing). |
| **Test Coverage** | 15 | 12 | **13** | +1: 128 tests (+52 since the audit), 83 % coverage, every brief-required area tested, double-click race tested with threads, real-browser draft verification. −2: no live-Supabase test; admin UI 52 %; JS path verified outside the suite. |
| **Documentation** | 15 | 14 | **14** | This report, decisions D15–D20, updated deployment, testing and settings guides. −1: no operational runbook. |
| **Overall** | **100** | **81** | **87 / 100** | **+6** |

## 9. Remaining risks

| Severity | ID | Risk | Mitigation / next step |
|---|---|---|---|
| **Critical** | — | None | — |
| **High** | OPS-01 | Supabase integration (RPC, Storage, signed URLs) not yet exercised against a live project | MF-01: 20-minute smoke test in DEPLOYMENT.md §5 before sharing the link |
| **High** | OPS-03 | Supabase Free plan pauses after ~7 days of low activity (submissions would then fail) and has no backups | MF-03: Pro plan, or a keep-alive plus manual backups |
| **Medium** | SEC-03/04 | One shared admin password, SHA-256 (fast) hash, self-declared admin name | MF-04 interim: ≥16-char random password, 2FA on GitHub, Streamlit and Supabase. Later: per-admin accounts with bcrypt/argon2 or Supabase Auth |
| **Medium** | SEC-05 | Uploaded files aren't malware-scanned before admins open them | Open client files in a browser or sandbox; add scanning later |
| **Medium** | SEC-06 | No retention period or privacy notice for **submissions** (Kenya DPA 2019) | Publish a notice, link it from the consent text, set retention |
| **Medium** | OPS-04 | Streamlit Community Cloud sleeps idle apps; the first visitor sees a wake-up screen | Accept, or host always-on |
| **Low** | SEC-14 | Draft answers (incl. name, email, phone) sit in plain text in the visitor's browser until submit, discard or 30-day expiry; a later user of a shared computer could resume them | Saved only after consent; visible Discard on the prompt and in the form; shared-computer warning; expiry; cleared on submit |
| **Low** | SEC-13 | If the host doesn't reveal client IPs, the per-client limit falls back to the browser session (bypassable by a new session) | Per-email and global limits still apply; System tab shows the source |
| **Low** | SEC-02r | In-memory rate windows reset on server restart | Per-email limit is database-backed |
| **Low** | MNT-01 | No CI; dependencies unpinned | Add GitHub Actions + pinned lock file |
| **Low** | UX-01 | Sidebar progress counter lags one interaction behind | Cosmetic |
| **Low** | UX-02 | Browsers with storage disabled (some private modes) can't keep drafts | Fails silently and safely; the form still works |

## Verdict

### ✅ Ready After Minor Fixes: 87/100

All eight sprint success criteria are met, with automated tests and real-browser evidence. The only items between this build and real clients are operational: a live Supabase smoke test, production secrets (`APP_ENV`, strong admin password hash), and a hosting decision. None require code changes.
