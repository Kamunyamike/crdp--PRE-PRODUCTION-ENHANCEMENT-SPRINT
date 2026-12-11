# Testing Guide

## Automated tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

No network, browser, or Supabase account is needed: tests use the SQLite backend in a temp
folder, and UI tests use Streamlit's built-in `AppTest` runner.

| File | Covers |
|---|---|
| `tests/test_engine.py` | YAML loading (incl. Yes/No handling), loader error reporting, forward-reference rejection, all condition operators incl. `multiple_conditions`, chained and cross-section visibility, validation rules, answer snapshots |
| `tests/test_questionnaires.py` | Every questionnaire file loads; catalog is valid; **version lock** (content changed without version bump fails); Inventory covers sections A–M; every question type is used |
| `tests/test_services.py` | Full submission (answers, files, reports, history, audit, definition snapshot), idempotency, server-side validation, hidden-answer pruning, fallback questionnaire, old-submission compatibility, workflow transitions and conflicts, CSV/Excel/export-all columns, formula-injection guard, filters, password/lockout/timeout, input sanitising, storage path traversal |
| `tests/test_audit_fixes.py` | Regression tests for audit findings: HTML escaping (SEC-01), Supabase pagination past the 1,000-row cap (DB-01), required matrix rows (QA-01), export formula guard vs phone numbers (EXP-01) |
| `tests/test_sprint_v2.py` | Sprint brief: exact v2 wording/options (costing, time zone, discount limits 0–100, VAT exemptions, VAT rates), explicit storage of new answers; browser-draft payload round trip and **untrusted-input rejection** (size, JSON, schema, expiry, tampered values); **draft save (browser only, no DB rows), resume, discard, discard while filling, cleared after submit, corrupt draft removed**; rate limit default 5/hour; honeypot rejected and logged; **double-click race → one submission** |
| `tests/test_v11_enhancements.py` | Inventory v2 questions and logic; **v1 submissions readable after v2 release** (labels, export, PDF, snapshot rebuild, mixed-version export); draft encode/save/load/delete, token never stored, malformed tokens, expiry, v1→v2 draft migration; honeypot; per-client, global and per-email throttles; retries never throttled; public-IP-only client identity |
| `tests/test_app.py` | End-to-end client journey through all 13 Inventory sections → submit → downloads; live conditional reveal; currency label; answers survive navigation; admin login, wrong password, lockout; router |

Run a subset: `pytest tests/test_engine.py -q`, or one test: `pytest -k chained -q`.

## Manual test checklist (before each release)

**Client portal (`/`)**
- [ ] Empty "Continue" on client info shows inline errors; invalid email/phone rejected.
- [ ] "Multiple Branches" reveals branch count.
- [ ] Each project type card selects; non-Inventory types show "General questionnaire for now".
- [ ] Inventory: *Supplier Credit* reveals *Track Supplier Balances*; *Purchase Approval = Yes* reveals
      *Approver*; *Customer Credit = Yes* reveals *Track Customer Balances*; *VAT Required* reveals VAT
      rate (default 16); *Offline = Important/Critical* reveals the 4 offline questions; *Max discount =
      Custom* reveals % field; choosing *No Discounts* hides both.
- [ ] "None" cannot be combined with other options (Notifications, Integrations, Existing Data).
- [ ] *Other* requires "Please specify".
- [ ] Priority Classification rows match the modules ticked.
- [ ] File upload: wrong type rejected, >10 MB rejected, remove works.
- [ ] Sidebar jump between sections keeps answers; progress counts update.
- [ ] Review shows all answers; Edit jumps to the section; Submit shows reference + 3 downloads.
- [ ] Double-clicking Submit creates only one submission.
- [ ] Mobile width (≈390 px) is usable.

**Drafts / spam**
- [ ] After step 1, refreshing shows "You have an unfinished draft" → **Resume Previous Draft** restores answers.
- [ ] Closing the tab and reopening the portal shows the prompt; **Discard Draft** removes it for good.
- [ ] With Wi-Fi off for a few seconds and back on, no answers are lost.
- [ ] No rows appear in Supabase until the final submit (browser mode).
- [ ] The honeypot field is not visible or reachable with the mouse.
- [ ] A 4th submission from the same email within 24 h is politely refused.

**Admin (`/admin`)**
- [ ] Wrong password → error; 5 failures → lockout message.
- [ ] Overview metrics and charts match data.
- [ ] Filters (type, status, search, dates) work; selecting a row opens details.
- [ ] Files open; status change enforces allowed transitions and records note + name.
- [ ] PDF / Excel / CSV download; "Regenerate & archive" adds rows to archived reports.
- [ ] Export tab: Excel has Submissions, Responses, and one Wide sheet per questionnaire.
- [ ] System tab: backend healthy, questionnaires OK.
- [ ] Session expires after the configured idle time.

**Supabase**
- [ ] Anon key cannot read any table (RLS): `curl "$SUPABASE_URL/rest/v1/submissions" -H "apikey: <anon>"`
      returns `[]`.
- [ ] Storage bucket is private (public URL returns 400/404).

## Testing a new questionnaire

1. Add the YAML and catalog entry.
2. `pytest tests/test_questionnaires.py -q` — catches syntax, unknown types/operators, forward
   references, missing options, bad file names.
3. `streamlit run app.py` and walk through it; check the PDF.
4. `python scripts/lock_questionnaires.py` before release.
