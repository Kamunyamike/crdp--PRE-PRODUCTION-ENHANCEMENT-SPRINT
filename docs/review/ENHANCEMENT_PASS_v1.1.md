# CRDP v1.1 — Pre-Deployment Enhancement Pass

> ⚠️ **Superseded by [DEPLOYMENT_READINESS_V2.md](DEPLOYMENT_READINESS_V2.md)** (release 1.2.0, score 87/100).
> The follow-up sprint aligned the v2 questions to the sprint brief's exact wording and structure
> (e.g. Yes/No + three % fields for discount limits; 16% / 0% / Mixed Rates / Not Sure for VAT; UTC
> added to time zones) and made **browser storage** the default for drafts. The server resume-link
> mode described below remains available as `DRAFT_STORAGE=server`. Kept for the record.

| | |
|---|---|
| **Date** | 11 December 2026 |
| **Baseline** | v1.0 as audited in [DESIGN_REVIEW_PACK.md](DESIGN_REVIEW_PACK.md) (81/100, "Ready After Minor Fixes") |
| **Scope (as instructed)** | Inventory questionnaire v2 with five business questions · correct versioning with v1 submissions kept readable · draft saving & resume · honeypot · submission throttling. No redesign, no new major features. |
| **Result** | 104 / 104 tests pass · 83 % line coverage · updated score **85 / 100** · verdict **✅ Ready After Minor Fixes** |

---

## 1. Inventory & POS questionnaire v2

File: [`questionnaires/inventory_pos_v2.yaml`](../../questionnaires/inventory_pos_v2.yaml), generated from v1 so every unchanged question is byte-identical. The file header lists every change.

| # | Requested | Implementation | Section | Shown when |
|---|---|---|---|---|
| 1 | **Inventory Costing Method**: FIFO / Weighted Average / Not Sure | `inventory_costing_method` (radio, required, plain-language help) | A | always |
| 2 | **Business Timezone**: Africa/Nairobi / Other | `business_timezone` (radio, required; "Other" requires the zone name) | I | always |
| 3 | **Discount Limits Per Role** | `discount_limits_by_role`: matrix, rows Owner / Manager / Sales Staff, columns Not Allowed / Up to 5 / 10 / 15 / 20 % / Up to the Maximum; every row required | D | Discount Permissions = *Owner & Manager* or *All Sales Staff* |
| 4 | **VAT Exemptions** | `vat_exemptions` (radio: none / some exempt / some zero-rated / both / not sure) + `vat_exempt_products` (optional text: which products) | G | Tax = *VAT Required*; product list only if an answer starting "Yes," is chosen |
| 5 | **Applicable VAT Rates** | `applicable_vat_rates` (`conditional_question` rendered as checkboxes): 16 % (standard), 8 % (reduced), 0 % (zero-rated), Other (specify) | G | Tax = *VAT Required* |

The rate options match Kenya's current VAT treatment: 16 % standard, 0 % for zero-rated supplies, exempt supplies, and a temporary reduced 8 % rate that currently applies to specified petroleum products.

**Two v1 questions were replaced, not duplicated** (decision D19 in ARCHITECTURE.md):

| v1 question | v2 replacement | Why |
|---|---|---|
| `stock_cost_method`: Latest / Average / Not Sure | `inventory_costing_method`: FIFO / Weighted Average / Not Sure | Asking both would ask the same thing twice with conflicting option sets. A **new ID** is used because the options mean different things, so no analysis silently merges "Latest" with "FIFO". |
| `vat_rate`: one number, default 16 | `applicable_vat_rates`: multi-select | A business can sell at several rates; one number can't express that. |

Shape: **13 sections, 74 questions** (v1: 70). Coverage of the SALUD COLLECTIONS SRS §19 "owner confirmation" items rises from 10 fully + 5 partially covered to **14 fully + 1 partially + 1 not asked**:

| SRS §19 | v1 | v2 |
|---|---|---|
| 1 Inventory costing (FIFO vs weighted average) | ❌ | ✅ |
| 2 Tax rates and exemptions | ◐ | ✅ (KRA eTIMS invoicing still not asked) |
| 4 Discount limits per role | ◐ | ✅ |
| 6 Expense recording/approval roles | ◐ | ◐ (not in this pass's scope) |
| 13 Currency **and timezone** | ◐ | ✅ |
| *Negative-stock policy* (SRS §4.6) | ❌ | ❌ (not in this pass's scope) |

## 2. Questionnaire versioning: how it's done and how it's proven

| Mechanism | Detail |
|---|---|
| New file, new version | `inventory_pos_v2.yaml` with `version: 2`, same `key: inventory_pos`. v1 is **untouched**: its lock checksum is identical before and after this pass. |
| Catalog switch | `catalog.yaml` → `inventory_pos_v2.yaml`. New submissions record `questionnaire_version = 2`. |
| Lock | `versions.lock.json` now holds `inventory_pos@1` **and** `inventory_pos@2`; `test_versions_locked` fails if either changes without a new version. |
| Snapshots | On first use, v2's full definition is stored in `questionnaire_definitions`; every answer row stores the label and section shown to the client. |
| v1 drafts | A draft started on v1 and resumed after release migrates to v2: answers to questions that still exist and still validate are kept; `stock_cost_method` and `vat_rate` are dropped; the client is told how many answers to re-enter (D17). |

**Proof that v1 submissions remain readable** (`test_v1_submissions_remain_readable_after_v2_release`): a v1 and a v2 submission are created side by side. Then:

- the v1 answers still carry v1 labels ("Stock Cost Calculation") and no v2 labels;
- the CSV/Excel rows for the v1 submission all say `V1`;
- its PDF renders;
- the exact v1 questionnaire is rebuilt from its database snapshot;
- *Export All* produces one *Wide - inventory_pos* sheet holding both submissions, with `Questionnaire Version` = V1 and V2 and both the v1-only and v2-only question columns present.

Admin views read only stored rows, never the YAML, so they're version-independent by construction.

## 3. Draft saving & resume

**What the client experiences**

1. After the first screen (where consent is given), every change saves automatically.
2. The page address gains `?resume=<key>`. Refreshing, closing the tab or opening the link later continues exactly where they left off, with a "Welcome back! Your saved answers have been restored." message.
3. A "💾 Your answers are saved automatically" panel shows the private link to copy, with a plain warning that anyone with the link can see the answers and that uploaded files aren't kept in drafts.
4. On submit the draft is deleted and the link stops working ("expired or already submitted").

**On "client-side"**: Streamlit can't read browser localStorage back without a third-party JavaScript component, which would add a fragile dependency. The key therefore lives client-side (in the URL, bookmarkable, portable across devices) and the draft content lives in the database. This is the dependable equivalent (D15).

**Security and privacy design**

| Control | Implementation |
|---|---|
| Unguessable key | `secrets.token_urlsafe(24)` = 192 bits |
| No usable links in the database | Only `sha256(token)` is stored; a `CHECK (length(token_hash) = 64)` constraint rejects raw tokens (verified on PostgreSQL 16) |
| Input hygiene | Malformed `?resume=` values are rejected before any query |
| Data minimisation | Drafts start only after consent; expire after `DRAFT_RETENTION_DAYS` (30); expired drafts purged opportunistically; deleted on submit |
| Access | `submission_drafts` has RLS enabled with no policies (anon denied, verified) |
| Files | Never stored in drafts; re-attach before submitting |
| Idempotency | The draft carries the submission's idempotency key, so a submit, refresh and submit again still creates one submission |

**Real-browser verification (Chrome)**: the resume key is present in `location.href` immediately after step 1. A refresh at that moment lands back on the project-type step with answers restored. A refresh deeper in the questionnaire restored the selected answers (`VAT Required` still selected). Screenshots: `assets/14_resumed_after_refresh.png`.

## 4. Spam protection

| Layer | Implementation | Behaviour on trigger |
|---|---|---|
| **Honeypot** | A text field "Leave this field empty" on the first screen, positioned off-screen by CSS (verified at x = −10000 px, not visible), `autocomplete="off"`. Labelled so screen-reader users know to skip it. | Submission **not stored**; audit `spam.honeypot`; the visitor sees "We couldn't accept this submission… please contact us directly." |
| **Per-client throttle** | Sliding 1-hour window, default **3** per client key. Key = hashed **public** IP from `X-Forwarded-For` or the socket; private or loopback addresses are never trusted (they'd make all visitors share one key) and fall back to the browser session. | Audit `spam.throttled`; friendly "try again in about N minutes; your answers are saved." |
| **Global throttle** | Default **30** submissions per hour app-wide | Same |
| **Per-email limit** | Database-backed, default **3** per email per 24 h (survives restarts) | Same |
| **Retries are never throttled** | If the draft's submission already exists, spam checks are skipped and the existing submission is returned | — |

The admin **System** tab shows which key source the server actually sees ("X-Forwarded-For", "socket IP" or "browser session"), so this can be checked on the live deployment in seconds (DEPLOYMENT.md §5).

## 5. Verification

| Check | Result |
|---|---|
| Full test suite | **104 passed**, 0 failed (v1.0: 76) |
| Line coverage | **83 %** (v1.0: 82 %). New modules: `drafts.py` 94 %, `throttle.py` 100 %; `submission_service.py` 95 %; `portal.py` 85 % |
| New tests | `test_v11_enhancements.py` (22), plus 5 AppTest UI tests in `test_app.py`: honeypot rendered, honeypot blocks a full end-to-end submission, **resume after refresh** in a fresh session, unknown link starts fresh, draft deleted after submit |
| Schema | Applied **v1.0 then v1.1** on PostgreSQL 16 (upgrade path), then v1.1 again (idempotent): ✅. Draft upsert on `token_hash` ✅; raw-token insert rejected by CHECK ✅; `anon` denied ✅ |
| Browser | Honeypot invisible; resume key in URL right after step 1; refresh restores; v2 VAT questions render and branch correctly (`assets/12_…`, `13_…`, `14_…`) |
| v1 untouched | `inventory_pos@1` checksum unchanged |

**Suite breakdown**

| Suite | Tests |
|---|---|
| `test_engine.py` | 36 |
| `test_v11_enhancements.py` | 22 |
| `test_services.py` | 20 |
| `test_app.py` (UI + end-to-end) | 11 |
| `test_questionnaires.py` (now includes v2) | 8 |
| `test_audit_fixes.py` | 7 |
| **Total** | **104** |

**Issue found and fixed during this pass:** client identity for throttling originally trusted whatever IP the server reported. Behind a proxy that reports its own private address, every visitor would have shared one key, turning the 3-per-hour per-client limit into an app-wide limit. Now only public addresses are trusted (covered by `test_client_identity_only_trusts_public_ips`) and the System tab shows the source in use.

## 6. Risk register: changes since v1.0

| ID | Risk | v1.0 | v1.1 |
|---|---|---|---|
| OPS-02 | Refresh, redeploy or app sleep wipes an in-progress questionnaire | High (UX) | ✅ **Resolved**: autosave + resume link |
| SEC-02 | Public-form spam / storage exhaustion | High if public / Medium | **Low–Medium**: honeypot + 3 throttles. Residual: in-memory windows reset on restart; a determined attacker rotating IPs and emails is limited only by the global cap (no CAPTCHA by design) |
| MF-05 | SRS/spec contradiction on costing; VAT, discount and timezone gaps | Must fix | ✅ **Resolved** in v2 (expense roles, negative stock and eTIMS remain open, out of scope) |
| SEC-12 *(new)* | Resume link is a bearer secret: anyone with it sees that draft's answers | — | **Low**: 192-bit key; only its hash stored; 30-day expiry; deleted on submit; warning shown next to the link |
| SEC-13 *(new)* | No public client IP visible on the host → per-client throttle falls back to the session | — | **Low**: per-email and global limits still apply; visible in the System tab |
| UX-01 *(new, pre-existing)* | Sidebar progress counter lags one interaction behind (drawn before the section reads new answers) | — | **Low**, cosmetic |
| SEC-03/04 | Shared admin password, fast hash, self-declared name | Medium | Medium (unchanged; out of scope) |
| SEC-05 | No malware scanning of uploads | Medium | Medium (unchanged) |
| SEC-06 | No retention policy for **submissions** / privacy notice | Medium | Medium (drafts now have retention; submissions don't) |

## 7. Updated Deployment Readiness Score

| Dimension | Weight | v1.0 | **v1.1** | Change and reason |
|---|---|---|---|---|
| Architecture | 20 | 18 | **19** | +1: draft persistence removes the main weakness of Streamlit's in-memory sessions, using the existing seams (Repository, container, engine validation for migration). −1 remains: drafts depend on server storage; uploads still held in memory until submit. |
| Security | 20 | 14 | **16** | +2: honeypot and three-layer throttling (SEC-02 down to Low–Medium); hashed resume tokens with a DB CHECK constraint; public-IP-only client identity. Still −4: shared admin credential with a fast hash (SEC-03/04), no upload scanning (SEC-05), no submission retention policy (SEC-06). |
| Maintainability | 15 | 13 | **13** | Versioning worked exactly as designed in its first real use (v1 untouched, lock caught nothing unexpected). Still no CI; dependencies unpinned. |
| Scalability | 15 | 10 | **10** | Unchanged. Autosave adds one small database write per answered question, negligible at expected volumes. Hosting constraints (app sleep, Free-plan pausing, single container) remain. |
| Testing | 15 | 12 | **13** | +1: 104 tests (+28), 83 % coverage, resume verified in a fresh session and a real browser, schema upgrade path verified. Still no live-Supabase test; admin UI automation at 51 %. |
| Documentation | 15 | 14 | **14** | This report, decisions D15–D19, updated deployment, testing and format guides. Still no operational runbook. |
| **Total** | **100** | **81** | **85 / 100** | **+4** |

## 8. What still stands before go-live

| Rank | Item | Status |
|---|---|---|
| MF-01 | Smoke test against the live Supabase project (DEPLOYMENT.md §5, now including the resume and spam-settings steps) | **Open**: needs your Supabase project |
| MF-02 | `APP_ENV = "production"` and `DATA_BACKEND = "supabase"` in Streamlit Secrets | **Open** (config, 1 min) |
| MF-03 | Hosting decision: Supabase Pro (no pausing, backups) and app-sleep acceptance or an always-on host | **Open** (decision) |
| MF-04 | Strong admin password hash; 2FA on GitHub, Streamlit and Supabase accounts | **Open** (config) |
| MF-05 | Questionnaire gaps vs SALUD SRS | ✅ Done in v2 |
| SF-01 | Draft persistence | ✅ Done |
| SF-02 | Abuse protection | ✅ Done (lightweight, as requested) |
| SF-03 to SF-10 | Per-admin accounts, upload scanning, CI, pinned dependencies, notifications, local-time display, DB hardening, privacy notice | Open (unchanged) |

## Verdict

### ✅ Ready After Minor Fixes (85 / 100)

The verdict holds because the four remaining must-fix items are **configuration, a live smoke test and a hosting decision**, not code: about an hour of work plus a cost decision. Everything requested in this pass is implemented, tested at unit, service and UI level, and verified in a real browser and on PostgreSQL. v1 submissions are proven to remain readable alongside v2.
