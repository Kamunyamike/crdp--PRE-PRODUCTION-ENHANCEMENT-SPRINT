# CRDP V1 — Design Review Pack & Production Readiness Audit

| | |
|---|---|
| **System** | Client Requirements Discovery Portal (CRDP), Version 1.0.0 |
| **Audit date** | 11 December 2026 |
| **Audit scope** | Repository, questionnaire, database, security, exports, admin workflow, tests, assumptions, deployment |
| **Roles applied** | Principal Software Architect · Security Engineer · QA Engineer · DevOps Engineer · Database Architect |
| **Reference documents** | [`docs/requirements/01_CRDP_master_implementation_instructions.md`](../requirements/01_CRDP_master_implementation_instructions.md) (the approved specification) · [`docs/requirements/02_CRDP_production_readiness_audit_brief.md`](../requirements/02_CRDP_production_readiness_audit_brief.md) (this audit's brief) · `SALUD_COLLECTIONS_SRS_Technical_Architecture.md` (the first client's SRS, in the parent folder) |
| **Verdict** | **✅ Ready After Minor Fixes**: see [Phase 10](#phase-10--final-recommendations) |
| **Update** | ⚠️ This pack describes **v1.0** (score 81/100). The v1.1 enhancement pass (Inventory v2, save & resume, spam protection) is documented in **[ENHANCEMENT_PASS_v1.1.md](ENHANCEMENT_PASS_v1.1.md)**, with the **updated score: 85/100**. |

## How this audit was performed

Everything below was checked against the code and the running system. Nothing is asserted from memory.

| Method | Evidence |
|---|---|
| Line-by-line code inspection of every module | Findings cite file and function |
| Full automated test suite with coverage (`pytest --cov`) | 76 tests, 76 passed, 82 % line coverage |
| `supabase/schema.sql` executed on a real PostgreSQL 16 server, **twice** (idempotency), then both RPC functions exercised, and access attempted as the `anon` role | Results quoted in Phase 3 |
| The application run locally in Chrome (Playwright) with 5 seeded submissions; every screen photographed | `docs/review/assets/*.png` |
| A **live injection test**: a submission whose business name and uploaded file name contained HTML, opened in the admin dashboard | Phase 4, SEC-01 |
| Real export files generated from the seeded data | `docs/review/samples/` |
| Platform limits (Supabase, Streamlit Community Cloud, PostgREST) verified against current vendor documentation | Phase 9 |
| Questionnaire cross-checked against both the specification **and** the SALUD COLLECTIONS SRS §19 "Items Requiring Owner Confirmation" | Phase 2.6 |

### Defects found and fixed during this audit

The brief allowed module changes only where issues were discovered. Four defects were found. Each is fixed, covered by a regression test in `tests/test_audit_fixes.py`, and re-verified.

| ID | Severity | Defect | Fix | Verification |
|---|---|---|---|---|
| **SEC-01** | Medium | Client-typed text (business name, uploaded file names) was inserted into raw HTML on the admin submission view. A live test injected 2 `<img>` elements into the admin page. Streamlit's sanitiser stripped the `onerror` script, so no JavaScript ran, but arbitrary HTML (fake links, tracking images, layout overlays) could be planted in front of an administrator. | `html.escape()` on every client-derived value rendered with `unsafe_allow_html` (`crdp/ui/admin.py` `_detail`, `crdp/ui/common.py` `badge`, `crdp/ui/portal.py` `_step_done`). | Same live browser test re-run: **0** injected elements. 2 regression tests. |
| **DB-01** | High (at scale) | Supabase's API returns at most 1,000 rows per request **without raising an error**. `get_answers()` requested up to 10,000 rows per 100 submissions, so *Export All* would have silently dropped answers once roughly 15–20 submissions existed (≈60 answers each). `list_submissions()` had the same latent cap. | New `SupabaseRepository._fetch_all()` pages with `.range()` over a stable order (`... , id`) until a short page is returned. Used by `list_submissions` and `get_answers`. | Fake PostgREST client enforcing the 1,000-row cap: 2,600 answers / 2,500 submissions now returned in full. 2 regression tests. |
| **QA-01** | Low | A *required* matrix (Section M "Priority Classification") passed validation when only one module was classified. | `MatrixType.validate` now requires every row when `required: true`. | 1 regression test. |
| **EXP-01** | Low | The formula-injection guard prefixed every value beginning with `+` or `-`, so phone numbers exported as `'+254 712 345678`. In Excel the apostrophe was stored literally and visible in the cell. | CSV: values that are only digits and phone punctuation are no longer prefixed; real formula payloads still are. Excel: every client string is written as an explicit text cell (`data_type = "s"`), so `=…` is displayed but never evaluated, with no apostrophe. | Sample exports regenerated (Phase 5). 2 regression tests. |

No other module was changed.

---

# Phase 1 — Repository Review

## 1.1 Complete repository tree

```text
crdp/
├── .streamlit/
│   ├── config.toml
│   └── secrets.toml.example
├── config/
│   └── workflow.yaml
├── crdp/
│   ├── engine/
│   │   ├── __init__.py
│   │   ├── answers.py
│   │   ├── conditions.py
│   │   ├── loader.py
│   │   ├── models.py
│   │   ├── registry.py
│   │   ├── validation.py
│   │   └── versioning.py
│   ├── exports/
│   │   ├── __init__.py
│   │   ├── flatten.py
│   │   ├── pdf.py
│   │   └── tabular.py
│   ├── extensions/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   └── registry.py
│   ├── services/
│   │   ├── __init__.py
│   │   ├── auth.py
│   │   ├── events.py
│   │   ├── repository.py
│   │   ├── submission_service.py
│   │   └── workflow.py
│   ├── ui/
│   │   ├── __init__.py
│   │   ├── admin.py
│   │   ├── common.py
│   │   ├── portal.py
│   │   └── widgets.py
│   ├── __init__.py
│   ├── config.py
│   ├── container.py
│   └── logging_config.py
├── docs/
│   ├── requirements/
│   │   ├── 01_CRDP_master_implementation_instructions.md
│   │   └── 02_CRDP_production_readiness_audit_brief.md
│   ├── review/
│   │   ├── assets/
│   │   │   ├── 01_client_info_validation.png
│   │   │   ├── 02_project_type.png
│   │   │   ├── 03a_conditional_before.png
│   │   │   ├── 03b_conditional_after.png
│   │   │   ├── 03c_section_validation.png
│   │   │   ├── 04_admin_login.png
│   │   │   ├── 05_admin_overview.png
│   │   │   ├── 06_submission_detail.png
│   │   │   ├── 07a_status_before.png
│   │   │   ├── 07b_allowed_transitions.png
│   │   │   ├── 07c_status_after.png
│   │   │   ├── 08_audit_trail.png
│   │   │   ├── 09_reports_tab.png
│   │   │   ├── 10_export_all.png
│   │   │   ├── 11_system.png
│   │   │   ├── pdf_page-1.png
│   │   │   ├── pdf_page-2.png
│   │   │   ├── pdf_page-3.png
│   │   │   └── pdf_page-4.png
│   │   ├── samples/
│   │   │   ├── sample_export_all.csv
│   │   │   ├── sample_export_all.xlsx
│   │   │   ├── sample_submission.csv
│   │   │   ├── sample_submission.pdf
│   │   │   └── sample_submission.xlsx
│   │   └── DESIGN_REVIEW_PACK.md        ← this document
│   ├── ARCHITECTURE.md
│   ├── DEPLOYMENT.md
│   ├── QUESTIONNAIRE_FORMAT.md
│   └── TESTING.md
├── questionnaires/
│   ├── catalog.yaml
│   ├── client_information_v1.yaml
│   ├── custom_project_v1.yaml
│   ├── inventory_pos_v1.yaml
│   └── versions.lock.json
├── scripts/
│   ├── hash_password.py
│   └── lock_questionnaires.py
├── supabase/
│   └── schema.sql
├── tests/
│   ├── conftest.py
│   ├── test_app.py
│   ├── test_audit_fixes.py
│   ├── test_engine.py
│   ├── test_questionnaires.py
│   └── test_services.py
├── views/
│   ├── admin_page.py
│   └── portal_page.py
├── .env.example
├── .gitignore
├── app.py
├── README.md
├── requirements-dev.txt
└── requirements.txt
```

Size (Python source lines): engine ≈ 1,240, services ≈ 1,040, UI ≈ 1,000, exports ≈ 400, extensions ≈ 150, tests ≈ 800; questionnaires ≈ 820 lines of YAML; SQL 253.

## 1.2 Dependency direction

```text
views/*.py ─► crdp/ui ─► crdp/services ─► crdp/engine
                 │            │   └──────► crdp/exports ─► crdp/engine (records_by_section only)
                 │            └──► Supabase / SQLite (crdp/services/repository.py only)
                 └──► crdp/container.py (wires everything once per process)
crdp/extensions ─► crdp/services/events (subscribe only; not executed in V1)
```

Verified by inspection: **no module in `crdp/engine`, `crdp/services` or `crdp/exports` imports Streamlit.** The only Streamlit touch-points in the core are `crdp/config.py`, which reads `st.secrets` inside a `try` block and falls back to environment variables, and `crdp/ui/*`. This is what lets 68 of the 76 tests run without touching the UI layer.

## 1.3 Folder-by-folder review

| Folder | Purpose | Depends on | Future extensibility |
|---|---|---|---|
| `app.py` | Router. `st.navigation` with hidden menu: `/` → client portal, `/admin` → admin dashboard. | Streamlit, `views/` | New pages (e.g. a client "resume my draft" page or a proposal viewer) are one `st.Page(...)` line. Admin stays unlinked from the client side. |
| `views/` | Thin page scripts. They build the container, inject CSS and call `crdp.ui.portal.render` / `crdp.ui.admin.render`, with last-resort error handling. | `crdp.ui`, `crdp.ui.common` | Keep pages thin. A future FastAPI front-end would bypass this folder entirely. |
| `crdp/config.py` | Settings from Streamlit Secrets → environment → `.env` (lowest). Resolves relative paths. Exposes `resolved_backend`, `is_production`. | `os`, optional `streamlit` | New settings are one field plus one `_get()` line. Nested `[supabase]` / `[admin]` TOML tables are accepted. |
| `crdp/container.py` | Composition root: builds Repository, QuestionnaireRepository, catalog, Workflow, services and LoginThrottle once per process (cached by `st.cache_resource`). | everything below | The single place to swap implementations, e.g. a different storage backend or a real email notifier. |
| `crdp/engine/` | **Dynamic Questionnaire Engine.** `models` (dataclasses), `loader` (YAML/JSON + strict validation + catalog), `registry` (question types), `conditions` (logic engine), `validation` (visibility-aware validation and progress), `answers` (snapshot records), `versioning` (immutability lock). | `pyyaml` only | New question type = one `QuestionType` subclass + one renderer. New operator = `register_operator()`. The engine accepts any dict, so a future Questionnaire Builder or DB-stored definitions plug in without change. |
| `crdp/services/` | Business logic. `repository` (contract + Supabase + SQLite), `submission_service` (validate → upload → atomic insert → reports → audit → event), `workflow` (status machine), `auth` (password check, timeout, throttle), `events` (domain event bus). | `engine`, `exports`, `supabase` (lazy import) | The Repository contract is the seam for multi-tenancy, a different DB, or an API backend. Events are the seam for notifications and AI analysis. |
| `crdp/exports/` | CSV, Excel and PDF generators, all built from **stored** answer snapshots, never from YAML. | `pandas`, `openpyxl`, `reportlab` | New export format = one function. Future proposal and estimate documents reuse the PDF style helpers. |
| `crdp/extensions/` | Interfaces only (not implemented, per spec): `RequirementsAnalyzer`, `RiskScorer`, `CostEstimator`, `ArchitectureRecommender`, `ProposalGenerator`, `QuestionnaireBuilder`; plus a registry that subscribes them to events but **only logs** in V1. | `services.events` | Registering a plugin cannot change V1 behaviour (verified: `attach()` handlers only log). Outputs are designed to land in `generated_reports` with a new `report_type`. |
| `crdp/ui/` | Streamlit view layer. `widgets` (renderer registry: one per question type), `portal` (6-step wizard), `admin` (dashboard), `common` (cached container, session state, CSS, `badge`). | `streamlit`, `plotly`, `engine`, `services`, `exports` | Renderers never reference question IDs; all labels and options come from YAML. Verified by script: the only identifiers in `crdp/ui` that coincide with question IDs are the `submissions` *column names* `business_name` / `contact_person` (populated via `maps_to`), not question lookups. |
| `questionnaires/` | `catalog.yaml` (project types → files), `client_information_v1.yaml`, `inventory_pos_v1.yaml`, `custom_project_v1.yaml` (fallback), `versions.lock.json` (checksums of released versions). | read by `engine.loader` | Adding *School Platform* = new YAML + one catalog line + lock script. No Python. |
| `config/` | `workflow.yaml`: statuses, colours, allowed transitions, "awaiting action" set. | read by `services.workflow` | Statuses and transitions change without code. The loader rejects transitions to undefined statuses. |
| `supabase/` | `schema.sql`: 7 tables, indexes, 2 RPC functions, RLS, private bucket, reporting view. Idempotent. | PostgreSQL 15+/Supabase | Future migrations should become numbered files (`supabase/migrations/0002_*.sql`); see Phase 3.6. |
| `scripts/` | `hash_password.py` (ADMIN_PASSWORD_SHA256), `lock_questionnaires.py` (record new versions; refuses changed content under an old version). | `crdp.engine.versioning` | Natural home for a future `migrate.py`, `export_backup.py`, `keepalive.py`. |
| `tests/` | `test_engine`, `test_questionnaires`, `test_services`, `test_app` (Streamlit AppTest end-to-end), `test_audit_fixes`; `conftest.py` provides fixtures and a generic `autofill()` that answers any questionnaire validly. | `pytest`, `streamlit.testing` | `autofill()` means every future questionnaire gets a free end-to-end submission test. |
| `docs/` | `ARCHITECTURE.md`, `QUESTIONNAIRE_FORMAT.md`, `DEPLOYMENT.md`, `TESTING.md`, `requirements/` (source instructions), `review/` (this pack, screenshots, sample exports). | — | — |
| `.streamlit/` | `config.toml` (theme, XSRF on, tracebacks hidden from clients, usage stats off); `secrets.toml.example`. | Streamlit | — |
| Root files | `requirements.txt`, `requirements-dev.txt`, `.env.example`, `.gitignore`, `README.md`. | — | See Phase 9.3 for what is missing (LICENSE, CI). |

## 1.4 Architectural assessment

| Criterion | Assessment |
|---|---|
| Separation of concerns | Strong. Core is framework-free; the UI is replaceable. |
| Configuration over code | Achieved for questionnaires, client-info screen, catalog and workflow. |
| Single points of change | Container (wiring), Repository (persistence), registries (types/operators/renderers). |
| Weakness | Streamlit's execution model (full script rerun per interaction, server-held session state) shapes the UX: answers live in server memory until submit (see risk OPS-02). This is a platform trade-off accepted by the spec's choice of Streamlit, not a code defect. |

---

# Phase 2 — Questionnaire Review

The complete `questionnaires/inventory_pos_v1.yaml` is reproduced verbatim in **[Appendix A](#appendix-a--questionnairesinventory_pos_v1yaml-complete)**.

Shape: **13 sections (A–M), 70 questions, 58 required, 22 conditional.** Types used: radio 34, checkbox 22, textarea 3, number 2, file_upload 2, and one each of currency, conditional_question, multiselect, text, matrix, ranking, date.

## 2.1 Specification traceability: every specified question

✅ = present as specified · ◐ = present with an interpretation (explained in 2.4 / Phase 8) · ❌ = missing

| Spec section | Spec item | YAML `id` | Type | Status |
|---|---|---|---|---|
| A | Product Types (Beauty, Health, Cosmetics, Supplements, Other) | `product_types` | checkbox + "Other: specify" | ✅ |
| A | Version 1 Product Tracking (Expiry, Batch, Serial, None) | `product_tracking` | checkbox, `None` exclusive | ✅ |
| A | Product Variations (Yes/No) | `product_variations` | radio | ✅ |
| A | Barcode Requirements (4 options) | `barcode_requirements` | radio | ✅ |
| A | Stock Cost Calculation (Latest / Average / Not Sure) | `stock_cost_method` | radio | ✅ (but see 2.6: SRS asks FIFO) |
| A | Product Bundles | `product_bundles` | radio | ✅ |
| A | Track Stock By Location | `track_stock_by_location` | radio | ✅ |
| A | Product Units (7 incl. Custom) | `product_units` | checkbox, "Custom: specify" | ✅ |
| B | Supplier Purchase Model (3 options) | `supplier_purchase_model` | **checkbox** (multi) | ◐ A-01 |
| B | IF Supplier Credit → Track Supplier Balances | `track_supplier_balances` | radio, `contains Supplier Credit` | ✅ |
| B | Supplier Invoice Uploads | `supplier_invoice_uploads` | radio | ✅ |
| B | Purchase Approval Required | `purchase_approval_required` | radio | ✅ |
| B | If Yes → Approver (Owner/Manager/Both) | `purchase_approver` | radio, `equals Yes` | ✅ |
| C | Payment Methods (5 incl. Other) | `payment_methods` | checkbox + "Other: specify" | ✅ |
| C | Multiple Payment Methods Per Sale | `split_payments` | radio | ✅ |
| C | Customer Details Collection | `customer_details_collection` | radio | ✅ |
| C | Customer Credit Sales | `customer_credit_sales` | radio | ✅ |
| C | If Credit → Track Customer Balances | `track_customer_balances` | radio, `equals Yes` | ✅ |
| D | Discount Permissions (4) | `discount_permissions` | radio | ✅ |
| D | Maximum Discount (5%…Custom) | `max_discount` | radio, **hidden when "No Discounts"** | ◐ A-08 |
| D | Return Policy (4) | `return_policy` | radio | ✅ |
| D | Returned Products (Return To Stock / Review First) | `returned_products` | radio, **hidden when "No Returns"** | ◐ A-08 |
| E | Manual Stock Adjustments | `manual_stock_adjustments` | radio | ✅ |
| E | If Yes → Who Can Adjust? | `adjustment_roles` | checkbox, `equals Yes` | ✅ |
| E | Require Adjustment Reason | `require_adjustment_reason` | radio, `equals Yes` | ◐ A-07 |
| E | Stock Counts Required | `stock_counts_required` | radio | ✅ |
| E | If Yes → Frequency | `stock_count_frequency` | radio, `equals Yes` | ✅ |
| E | Automatic Reorder Alerts | `auto_reorder_alerts` | radio | ✅ |
| F | Manager Permissions (7) | `manager_permissions` | checkbox (optional) | ✅ |
| F | Login Method (Email/Username/Phone) | `login_method` | **radio** (single) | ◐ A-09 |
| F | Audit Trail (6 incl. Everything) | `audit_trail` | checkbox, `Everything` exclusive | ✅ |
| F | Data Ownership (3) | `data_ownership` | radio | ✅ |
| G | Tax Handling (No Tax / VAT Required / Not Sure) | `tax_handling` | radio | ✅ |
| G | If VAT → VAT Rate % | `vat_rate` | conditional_question → number, default 16, 0–100 | ✅ |
| G | Receipt Content (8) | `receipt_content` | checkbox | ✅ |
| G | Receipt Format (4 incl. Multiple Formats) | `receipt_format` | radio | ✅ |
| H | Internet Reliability (4) | `internet_reliability` | radio | ✅ |
| H | Offline Operations (4) | `offline_operations` | radio | ✅ |
| H | If Important/Critical → Functions Required Offline | `offline_functions` | checkbox, `in [Important, Critical]` | ✅ |
| H | Auto Sync | `auto_sync` | radio, same condition | ◐ A-06 |
| H | Offline Stock Handling | `offline_stock_handling` | radio, same condition | ◐ A-06 |
| H | Offline Receipts | `offline_receipts` | radio, same condition | ◐ A-06 |
| H | Installable Like Mobile App | `installable_app` | radio | ✅ |
| H | Devices (6) | `devices` | checkbox | ✅ |
| I | Required Reports (8) | `required_reports` | checkbox | ✅ |
| I | Notifications (6 incl. None) | `notifications` | checkbox, `None` exclusive | ✅ |
| I | Notification Channels (4) | `notification_channels` | checkbox, **hidden if None** | ◐ A-08 |
| J | Required Integrations (7 incl. None) | `required_integrations` | checkbox, `None` exclusive | ✅ |
| K | Existing Data (7 incl. None) | `existing_data` | checkbox, `None` exclusive | ✅ |
| K | File Uploads (CSV/Excel/PDF) | `existing_data_formats` | checkbox, **hidden if None** | ◐ A-05 |
| K | Files To Store (5 incl. Other) | `files_to_store` | checkbox + "Other: specify" | ✅ |
| L | Future Requirements (9) | `future_features` | checkbox | ✅ (label added: A-10) |
| M | Required Version 1 Modules (10) | `v1_modules` | checkbox | ✅ |
| M | Priority Classification (Must/Should/Nice) | `module_priorities` | **matrix**, rows = selected modules | ◐ A-04 |
| M | Target Launch Date | `target_launch_date` | date, future only | ✅ |
| M | Budget Range (4) | `budget_range` | radio | ✅ |
| M | Backup Expectations (3) | `backup_expectations` | radio | ✅ |
| M | Biggest Problem To Solve (long text) | `biggest_problem` | textarea, 10–5000 chars | ✅ |
| M | Primary Goal Of The System (long text) | `primary_goal` | textarea, 10–5000 chars | ✅ |

Client Information screen (`client_information_v1.yaml`): Business Name, Contact Person, Email, Phone, Business Location, Team Size (4), Current Business Structure (2), Future Branch Expansion (3), Opening Time, Closing Time, Primary Currency (KES/USD/EUR/Other): **all present ✅.**

## 2.2 Findings

| Check | Result | Evidence |
|---|---|---|
| **Missing questions** | **None.** All 59 specified Inventory questions and all 11 client-information fields are present. | Table 2.1 |
| **Duplicate questions** | **None.** The loader rejects duplicate IDs (`question 'x': duplicate id`) and duplicate options; the file loads. `custom_project_v1` repeats some *concepts* (budget, launch date) but is a separate questionnaire, used only for other project types. | `loader.parse_questionnaire`; `test_questionnaire_loads` |
| **Broken dependencies** | **None.** Every `depends_on` references an earlier question (enforced by `_check_refs`; forward references and unknown IDs fail loading). `rows_from: v1_modules` references an earlier multi-choice. The cross-section rule (`mpesa_integration_type` ← `payment_methods` in Section C) is valid because visibility is computed over the whole questionnaire in order. | `test_forward_reference_rejected`, `test_cross_section_condition` |
| **Invalid conditional logic** | **None found.** Reviewed each of the 22 conditions: (1) no condition uses `equals` against a multi-choice (which would mean "exactly that one option"); multi-choice triggers use `contains`/`not_contains`/`is_answered`; (2) `not_equals` deliberately evaluates **false when unanswered**, so `max_discount` and `returned_products` stay hidden until the parent is answered; (3) chains collapse correctly (`max_discount_custom` hides when `discount_permissions` = No Discounts, even though `max_discount` still holds "Custom"). | `test_operators` (20 cases), `test_chained_conditions_collapse`, `test_offline_block` |
| **Exclusive-option logic** | Correct. "None"/"Everything" can't be combined (validation error). | `test_validation_rules` |
| **Option-text risks** | `Yes`/`No` written unquoted are kept as strings by the custom loader (standard YAML would turn them into booleans and break every condition). Options containing `$`, `%`, `,` are quoted. | `test_unquoted_yes_no_stay_strings` |
| **Label consistency** | Three labels were adapted to read as questions where the spec gave only a heading: "Audit Trail — Track:", "File Uploads — your existing data is in:", and Section L "Features you may want later". Stored labels are snapshotted, so changing them later requires a new version. | — |

## 2.3 Questions added beyond the specification (11)

| # | Question (id) | Where | Reason added | Business value | Recommendation |
|---|---|---|---|---|---|
| 1 | **Which attributes vary?** (`variation_attributes`), conditional on Variations = Yes | A | "Variations: Yes" alone doesn't tell the developer whether to model size, shade, scent or pack-size variants; that changes the product data model. | Directly drives SKU/variant schema design and estimate. Zero cost to clients who answer "No". | **Keep** |
| 2 | **Anything else about your products?** (`products_notes`), optional | A | Captures volume ("~800 products") and special handling that no fixed option covers. | Product count is a primary sizing input for migration and performance. | **Keep** (consider making it a *number* "Approximate number of products" in v2) |
| 3 | **Approximate average daily sales value** (`average_daily_sales`), optional currency in the client's currency | C | Sizing signal for transaction volume and hosting tier; demonstrates the `currency` type the spec requires. | Helps estimate DB growth and plan cost. Some owners may consider it sensitive, which is why it's optional. | **Keep, optional** (remove if clients find it intrusive) |
| 4 | **Custom maximum discount (%)** (`max_discount_custom`), conditional on Max Discount = Custom | D | The spec offers "Custom" with no way to state the value; without it the answer is unusable. | Completes a spec question. | **Keep** (required for spec completeness) |
| 5 | **How many staff will use the system?** (`system_users_count`), optional | F | Team Size (client screen) ≠ number of system users; licences, roles and concurrency depend on the latter. Also answers SRS §19.16 "expected user volume". | Feeds role design, hosting sizing and price. | **Keep** |
| 6 | **Which formats?** (`receipt_formats_multiple`), conditional on Receipt Format = Multiple Formats, min 2 | G | The spec option "Multiple Formats" doesn't say which; printer support differs (thermal ESC/POS vs A4 vs PDF). | Avoids a clarification round-trip; hardware decisions. | **Keep** (required for spec completeness) |
| 7 | **Which accounting software?** (`accounting_software_name`), conditional on Accounting Software | J | Integration effort differs hugely between QuickBooks, Xero, Sage or local tools. | Major estimate driver. | **Keep** |
| 8 | **How do you receive M-Pesa payments?** (`mpesa_integration_type`): Till / Paybill / Send Money / Not sure; shown if M-Pesa is a payment method **or** an integration | J | Daraja API integration differs by Till vs Paybill; Send-Money-to-phone cannot be integrated automatically. Demonstrates `multiple_conditions` (spec-named operator). | Prevents a common Kenyan POS scoping error. | **Keep** |
| 9 | **Upload sample data files** (`sample_data_files`), optional, CSV/Excel/PDF ≤ 10 MB ×5 | K | The spec's "File Uploads (CSV/Excel/PDF)" plus V1's mandatory *File Uploads* capability: actual samples make migration estimates concrete. | Migration effort is usually under-estimated without samples. | **Keep, optional** |
| 10 | **Rank what matters most for this project** (`project_drivers`): Cost / Fast Launch / Ease of Use / Offline Reliability / Reporting; optional | M | Trade-off ranking for architecture and proposal framing; demonstrates the `ranking` type the spec requires. | Informs the future Proposal Generator and Architecture Recommender. | **Keep, optional** |
| 11 | **Supporting documents** (`supporting_documents`), optional, PDF/Office/images ≤ 10 MB ×5 | M | Price lists, sample receipts and current reports clarify requirements faster than text. | Higher-quality discovery with no extra questions. | **Keep, optional** |

Additions to the **client-information** screen: **branch count** (conditional on Multiple Branches; sizing), **operating days** (optional; offline/sync windows), and a **consent checkbox** (required). Consent is recommended to keep for Kenya Data Protection Act 2019 compliance; see A-14.

**Net effect on client burden:** of the 11 extras, 6 are conditional and 7 are optional; a client following the "simplest" path (no variations, no custom discount, single receipt format, no accounting software, no existing data) sees at most **4** extra optional questions.

## 2.4 Conditions added to *specified* questions (5)

| Question | Added condition | Justification |
|---|---|---|
| `max_discount` | hidden when Discount Permissions = No Discounts | A maximum discount is meaningless without discounts. |
| `returned_products` | hidden when Return Policy = No Returns | Same reasoning. |
| `notification_channels` | hidden when Notifications = None | Same reasoning. |
| `existing_data_formats` | hidden when Existing Data = None | Same reasoning. |
| `module_priorities` | shown once modules are selected (rows = selected modules) | A matrix needs rows. |

All five reduce burden and none can hide information a client needs to give. **Recommendation: keep.**

## 2.5 Spec-to-YAML interpretation risks

See Phase 8 for full treatment (A-01, A-04 … A-10).

## 2.6 Cross-check against the SALUD COLLECTIONS SRS (§19 Items Requiring Owner Confirmation)

The first real client's SRS (in the parent folder) lists 16 policies that must not be assumed. The questionnaire is the tool that should capture them, so each was traced:

| SRS §19 item | Captured by | Coverage |
|---|---|---|
| 1. Inventory costing: **weighted average or FIFO?** | `stock_cost_method` (Latest / Average / Not Sure) | **❌ Gap.** FIFO is not offered; "Latest Purchase Cost" is not FIFO. → **MF-05** |
| 2. Tax: rates, exemptions, invoice requirements | `tax_handling`, `vat_rate`, `receipt_content` (KRA PIN) | ◐ Rates yes; **exemptions/zero-rated items and KRA eTIMS invoicing not asked.** → SF-11 |
| 3. Purchase approval: Manager or Owner? | `purchase_approval_required`, `purchase_approver` | ✅ |
| 4. Discount limits **per role** | `discount_permissions`, `max_discount` | ◐ One maximum for all permitted roles; per-role limits not captured. → SF-11 |
| 5. Returns policy | `return_policy`, `returned_products` | ✅ |
| 6. Which roles record/approve expenses | `manager_permissions` → "Approve Expenses" | ◐ Approval by Manager only; *recording* roles and Sales-employee access not asked. → SF-11 |
| 7. Customer credit | `customer_credit_sales`, `track_customer_balances` | ✅ |
| 8. Supplier credit & balances | `supplier_purchase_model`, `track_supplier_balances` | ✅ |
| 9. Batch & expiry tracking | `product_tracking` | ✅ |
| 10. Payment methods | `payment_methods`, `split_payments`, `mpesa_integration_type` | ✅ |
| 11. Receipt details | `receipt_content`, `receipt_format` | ✅ |
| 12. Single outlet first, multi-branch later? | client info `business_structure`, `future_expansion`, `branch_count` | ✅ |
| 13. Currency **and timezone** | `primary_currency` | ◐ Currency yes; **timezone not asked** (defaulting to Africa/Nairobi would be the natural assumption for Kenya). |
| 14. Notifications channel | `notifications`, `notification_channels` | ✅ |
| 15. Data migration | `existing_data`, `existing_data_formats`, `sample_data_files` | ✅ |
| 16. Hosting budget & user volume | `budget_range`, `system_users_count` (extra #5) | ✅ (hosting *preference* only in the generic questionnaire) |

Also present in the SRS but not asked: **negative-stock policy** ("Prevent negative stock unless the owner approves a different policy", SRS §4.6).

**Result: 10 of 16 fully covered, 5 partially, 1 gap.** None of this is a code defect: the questionnaire matches the *approved specification* exactly. But it means a SALUD submission will not by itself settle SRS §19 items 1, 2, 4, 6 and 13. Those need either a v1 content amendment before the first real submission (cheap now: no real submissions exist, so v1 can still be re-locked) or a follow-up clarification call. See MF-05 and SF-11.

---

# Phase 3 — Database Review

The complete `supabase/schema.sql` is reproduced verbatim in **[Appendix B](#appendix-b--supabaseschemasql-complete)**.

## 3.1 Execution evidence (PostgreSQL 16.x)

Supabase-specific objects (`anon`, `authenticated`, `service_role` roles; `storage.buckets`) were stubbed, then:

| Test | Result |
|---|---|
| Run 1 of `schema.sql` | ✅ completed with `ON_ERROR_STOP=1` |
| Run 2 (idempotency) | ✅ completed; only "already exists, skipping" notices |
| `crdp_create_submission(payload)` | ✅ inserted 1 submission, 2 answers (`"Yes"`, `["x","y"]` as jsonb), 1 status-history row; returned `duplicate=false` |
| Same `idempotency_key` again | ✅ returned the existing row with `duplicate=true`; still 1 submission |
| `crdp_change_status(id, 'New', 'Under Review', …)` | ✅ status updated; history row with `changed_by='Grace'` |
| Stale change (`expected_from='New'` after it moved) | ✅ `STATUS_CONFLICT: status is now Under Review` |
| `submission_summary` view | ✅ returned counts (answer_count=2, file_count=0) |
| `SET ROLE anon; SELECT … FROM submissions` | ✅ `permission denied for table submissions` |

## 3.2 Table design

| Table | Grain | Keys & constraints | Review |
|---|---|---|---|
| `questionnaire_definitions` | one row per (key, version) ever used | PK uuid; **UNIQUE(questionnaire_key, version)**; `CHECK (version > 0)`; `definition jsonb NOT NULL`; `checksum NOT NULL` | Correct immutable-snapshot design. Upserted on first use; a concurrent duplicate insert is handled by re-select. *Gap:* immutability isn't enforced *in the DB* (an UPDATE is possible with the service key). → SF-09 |
| `submissions` | one row per client submission | PK uuid (deterministic `uuid5(draft_id)` from the app); **UNIQUE(reference_code)**; **UNIQUE(idempotency_key)**; FKs to definitions; `status NOT NULL DEFAULT 'New'`; `updated_at` trigger | Denormalised `business_name`, `contact_*` columns for listing and search; full client info in `client_info jsonb` (list of snapshot records). *Gap:* `status` has no CHECK constraint (workflow lives in YAML). → SF-09 |
| `submission_answers` | one row per answered question | identity PK; FK → submissions **ON DELETE CASCADE**; **UNIQUE(submission_id, question_id)**; `answer_value jsonb`, `answer_text`, `details jsonb`, label/section/type snapshots | The flexible EAV design the spec requires. Typed value kept for machine use; text for humans. Unique constraint prevents double answers. |
| `uploaded_files` | one row per stored file | PK uuid; FK cascade; **UNIQUE(storage_path)** | Upserted on `storage_path` (idempotent retries). *Gap:* deleting a submission cascades rows **but not Storage objects** → orphaned files. → SF-09 |
| `generated_reports` | one row per generated export | PK uuid; FK cascade (nullable for future cross-submission reports); `report_type text` | Ready for future `analysis`/`proposal`/`estimate` types. |
| `submission_status_history` | one row per status change (incl. initial) | identity PK; FK cascade; `to_status NOT NULL` | Append-only by convention; written only through the two RPCs. |
| `audit_logs` | one row per business event | identity PK; polymorphic `(entity_type, entity_id)` with **no FK** (intentional: covers admin logins, exports) | Append-only by convention. *Gap:* not protected against UPDATE/DELETE in the DB. → SF-09 |

## 3.3 Foreign keys

`submissions.definition_id` and `client_definition_id` → `questionnaire_definitions(id)` (no cascade: a definition can never be deleted while referenced, which is correct). All child tables → `submissions(id) ON DELETE CASCADE`. Audit logs are deliberately not FK-bound, so audit history survives deletion of the entity it describes.

## 3.4 Indexes

| Index | Serves |
|---|---|
| `submissions(status)`, `(project_type)`, `(submitted_at desc)`, `(lower(business_name))` | Admin filters and default sort |
| `submission_answers(submission_id, position)` | Fetch answers in display order (also covers FK lookups) |
| `submission_answers(question_id)` | Future cross-submission analytics ("how many need offline?") |
| `uploaded_files(submission_id)`, `generated_reports(submission_id, generated_at desc)`, `status_history(submission_id, changed_at)` | Detail-view tabs |
| `audit_logs(entity_type, entity_id)`, `(created_at desc)` | Audit tab, global audit |
| Implicit unique indexes | reference_code, idempotency_key, (submission_id, question_id), storage_path, (key, version) |

*Observation:* admin free-text search uses `ILIKE '%term%'` on four columns, which these B-tree indexes cannot serve. Irrelevant below ~10⁵ submissions; a `pg_trgm` GIN index is the future fix. → NH-07

## 3.5 Security controls in the database

| Control | Implementation | Verified |
|---|---|---|
| RLS | **Enabled on all 7 tables; zero policies** → `anon`/`authenticated` can read/write nothing. The app uses the `service_role` key, which bypasses RLS, server-side only. | ✅ (anon denied) |
| Function privileges | `REVOKE ALL … FROM public, anon, authenticated`; `GRANT EXECUTE … TO service_role` for both RPCs. This matters because Supabase grants EXECUTE on new functions to `anon` by default. | ✅ by inspection |
| `SECURITY DEFINER` functions | `SET search_path = public` pinned (prevents search-path hijacking). | ✅ |
| View | `submission_summary` set to `security_invoker = true` (doesn't leak through owner rights). | ✅ |
| Storage | Bucket `crdp-files` created **private** (`public=false`, 50 MB limit). **No `storage.objects` policies** → only the service role can read/write; admins get time-limited signed URLs (default 1 h). | ✅ by inspection (bucket insert stubbed locally) |

**Storage policies, explicitly:** none are defined, by design. With a private bucket and no policies, Supabase Storage denies all non-service-role access. This is the most restrictive possible configuration and is correct for this architecture.

## 3.6 Capability confirmation

| Requirement | Supported? | How |
|---|---|---|
| Dynamic questionnaires | ✅ | No column per question; `submission_answers` (EAV + jsonb) stores any question of any type. |
| Future categories | ✅ | `project_type` is free text from `catalog.yaml`; no enum or migration needed for a new category. |
| Questionnaire versioning | ✅ | `questionnaire_definitions` (immutable snapshot + checksum) + `submissions.questionnaire_version` + per-answer label/section snapshots. An old version can be rebuilt from its snapshot (`test_old_submissions_survive_questionnaire_changes`). |
| Submission history | ✅ | `submission_status_history` (from, to, note, actor, time), written atomically with each change. |
| Audit logging | ✅ | `audit_logs`: submission.created, submission.status_changed, admin.login, admin.login_failed, admin.logout, report.downloaded, export.all. |

## 3.7 Risks and improvements

| ID | Risk | Severity | Recommendation |
|---|---|---|---|
| DB-01 | 1,000-row API cap truncating exports | High | **Fixed in this audit.** |
| DB-02 | Free-plan pausing after 7 days of low activity (Phase 9) | High (operational) | **MF-03**: Pro plan or keep-alive. |
| DB-03 | No DB-level immutability for definitions / audit logs | Low | Trigger `BEFORE UPDATE OR DELETE … RAISE EXCEPTION` (SF-09). |
| DB-04 | `status` not constrained | Low | `CHECK (status IN (...))` or lookup table (SF-09). |
| DB-05 | Storage objects orphaned on submission delete | Low | Delete via an app function that removes Storage objects first (SF-09). |
| DB-06 | No migration framework (single idempotent file) | Low | Adopt `supabase/migrations/NNNN_*.sql` from the first schema change (NH-06). |
| DB-07 | Client info stored as jsonb, not as answer rows | Low | Fine for V1 (exports include it); cross-submission analytics on client fields would need a jsonb query. |
| DB-08 | No backups on the Free plan | High (operational) | Pro plan includes daily backups (MF-03). |

---

# Phase 4 — Security Review

## 4.1 Authentication

| Aspect | Implementation | Assessment |
|---|---|---|
| Who authenticates | **Only administrators.** Clients are anonymous by design (public intake form). | Appropriate for a lead-intake tool. |
| Mechanism | Single shared admin password entered at `/admin` with a free-text "Your name" field (`crdp/ui/admin.py::require_admin`). | ⚠ Shared secret; **the name is self-declared**, so audit "actor" values are attributable only on trust. → SEC-04 |
| Password storage | Never stored by the app. The **hash** lives in Streamlit Secrets as `ADMIN_PASSWORD_SHA256`. A plaintext `ADMIN_PASSWORD` is accepted as a development fallback. | ✅ not in DB or repo |
| Hashing algorithm | **SHA-256, unsalted**, hex (`services/auth.py::sha256_hex`). Comparison with `hmac.compare_digest` (constant time). | ⚠ SHA-256 is a *fast* hash. Acceptable only because the hash never leaves Secrets and online guessing is throttled. A leaked hash of a weak password could be cracked offline quickly. → SEC-03 (use bcrypt/argon2 or Supabase Auth) |
| Brute-force protection | Process-wide `LoginThrottle`: 5 failures within the window → 15-minute lockout (configurable). Not per-session, so reloading the page doesn't reset it. | ✅ effective. ⚠ Side effect: an attacker can lock out real admins for 15 min (D14 in ARCHITECTURE). |
| Session handling | Streamlit session (server memory, bound to the websocket). `AdminSessionState` holds `authenticated`, `actor`, `last_activity`; **idle timeout 30 min** checked on every rerun; explicit Sign out; login/logout/failed logins audited. | ✅. Sessions die on server restart (forces re-login, which is fine). No cookie persistence, so no session fixation or theft surface beyond the websocket. |
| Transport | HTTPS provided by Streamlit Cloud; Supabase over HTTPS. | ✅ |
| CSRF | `server.enableXsrfProtection = true`. | ✅ |

## 4.2 Authorization

| Aspect | Implementation |
|---|---|
| Route protection | `/admin` page calls `admin.render()`, whose **first statement** is `require_admin()`. If not authenticated it renders the login form and **returns before any data query runs**. This is server-side enforcement: Streamlit executes the page script on the server, so there is no client-side bypass. |
| Admin-only features | Dashboard metrics, submission list and detail, client PII, uploaded files (signed URLs), status changes, report regeneration and downloads, Export All, System tab (backend health, questionnaire status). |
| Client capabilities | Fill and submit own questionnaire; download **own** reports for the just-completed submission (held in that session only). No read path exists from the client portal to any stored submission. |
| Access-control strategy | Two trust zones: anonymous client and authenticated admin. One admin role (no RBAC). Database access only through the server-side service role; RLS denies everything else. |
| Hidden admin URL | `/admin` isn't linked (`st.navigation(position="hidden")`). This is obscurity only, **not** a control: the password is the control. |

**Privilege escalation review:** a client has no authenticated identity to escalate from. The only path from the client zone to the admin zone is the password. Submitted content is treated as data everywhere: escaped in HTML (SEC-01 fix), escaped in PDF (`xml.sax.saxutils.escape`), shown in `st.dataframe` (not HTML) for answers, and neutralised in CSV/Excel. Workflow transitions are validated server-side (`WorkflowService.change_status`) and atomically in SQL with optimistic concurrency.

## 4.3 Secrets management

| Secret | Where it lives | Never in |
|---|---|---|
| `SUPABASE_SERVICE_ROLE_KEY` | Streamlit Cloud → Secrets | repo (`.gitignore` covers `.streamlit/secrets.toml`, `.env`), browser (Streamlit renders server-side), logs (`RedactingFilter` masks JWT-shaped strings) |
| `ADMIN_PASSWORD_SHA256` | Streamlit Secrets | repo |
| Local development | `.env` (git-ignored) or `.streamlit/secrets.toml` (git-ignored) | — |

Precedence: Streamlit Secrets > real environment variables > `.env` (`config.load_dotenv` uses `setdefault`). Templates with placeholders only: `.env.example`, `.streamlit/secrets.toml.example`. A scan of the repository for JWT-shaped strings and `service_role` values found **none** apart from placeholder text.

*Note:* the service-role key bypasses RLS. If Streamlit Secrets were compromised, the whole database would be exposed. Mitigations: limit who has access to the Streamlit Cloud app settings, enable 2FA on GitHub, Streamlit and Supabase accounts, and rotate the key after any staff change (DEPLOYMENT.md §6).

## 4.4 File upload security

| Control | Value | Enforced where |
|---|---|---|
| Allowed types | `sample_data_files`: **csv, xlsx, xls, pdf**. `supporting_documents`: **pdf, docx, xlsx, xls, csv, png, jpg, jpeg**. Generic questionnaire: pdf, docx, xlsx, csv, png, jpg, jpeg. | Streamlit `file_uploader(type=…)` (extension filter) **and** server-side `FileUploadType.validate` before submit |
| Max size | **10 MB per file** (YAML `max_size_mb`, capped by `MAX_UPLOAD_MB`); Streamlit hard cap 25 MB (`server.maxUploadSize`); bucket hard cap 50 MB | widget (rejects >limit with message), validator, Supabase bucket |
| Max count | **5 files** per question (`max_files`) | widget + validator |
| File names | Original name kept for display (escaped); **storage key** sanitised: ASCII-folded, `[^A-Za-z0-9._-]` → `_`, prefixed with index, under `submissions/<uuid>/uploads/<question_id>/` | `safe_filename()`; path traversal blocked (`test_sanitize_and_filenames`, `test_sqlite_storage_path_traversal_blocked`) |
| Storage | Private bucket; uploaded only on final submit (no orphans from abandoned forms); downloads via 1-hour signed URLs | `SubmissionService.submit` |
| Content type | Browser-reported MIME stored; falls back to `mimetypes.guess_type` | — |
| **Content inspection** | **None.** No magic-byte check; no antivirus scan. | ⚠ → SEC-05 |

**Malware risk and mitigations.** Uploaded files are never executed or parsed by CRDP; the server only stores bytes. The residual risk is to the **administrator who opens them** (e.g. a macro-enabled `.docx` renamed, or a malicious PDF). Current mitigations: extension allow-list (no `.exe`, `.js`, `.html`, `.docm`, `.xlsm`), size caps, private storage, no public URLs. Recommended (SF-04): (1) verify magic bytes match the extension; (2) scan with ClamAV or a scanning API before admins download; (3) open client files in a browser viewer or sandbox, never with macros enabled; (4) serve signed URLs with `download=` so browsers don't render active content inline.

## 4.5 Vulnerability review

| Class | Analysis | Status |
|---|---|---|
| **SQL injection** | No SQL strings are built from input anywhere. Supabase calls go through PostgREST parameters; SQLite uses `?` placeholders throughout. The admin search builds a PostgREST `or=(…)` filter; metacharacters `, ( ) * % \ : " '` are stripped and the value capped at 100 chars. | ✅ |
| **PostgREST filter injection** | As above; residual risk is a malformed filter error, not data access (the service key already has full access, so there is nothing further to escalate to). | ✅ Low |
| **HTML / XSS** | SEC-01 found and fixed. Every other `unsafe_allow_html` site renders only YAML-authored or escaped content (verified list: step bar, sidebar title, widget group labels (escaped), matrix row labels (escaped), file names (escaped), badge (escaped), reference code (escaped)). Streamlit's sanitiser additionally strips event handlers and `<script>`. | ✅ after fix |
| **Markdown injection** | The client's own review screen renders their answers via `st.markdown` (no raw HTML). A client can only affect what *they* see. Admin answer views use `st.dataframe` (no markdown). | ✅ |
| **CSV / Excel formula injection** | CSV: values beginning `= + - @ \t \r` are prefixed with `'` unless they're plain numbers or phones. Excel: strings are explicit text cells, never formulas. | ✅ (EXP-01 refined) |
| **PDF injection** | ReportLab `Paragraph` markup is escaped (`escape()`); no external resource loading. | ✅ |
| **File upload risks** | See 4.4. | ⚠ SEC-05 |
| **Broken authentication** | Shared password; fast hash; self-declared admin name. | ⚠ SEC-03, SEC-04 |
| **Privilege escalation** | See 4.2. | ✅ |
| **Data leakage** | Tracebacks hidden from users (`client.showErrorDetails = false`; `try/except` in pages logs server-side). Logs carry reference codes, not answers; JWTs redacted. **But** configuration and questionnaire-load errors are shown in full on the portal (`fatal(f"Configuration error: {exc}")`), which can reveal internal file names. | ⚠ SEC-07 Low |
| **Data leakage: reports** | The confirmation-page downloads are held only in the submitting browser session. Signed URLs expire after 1 h but are bearer links: anyone given the URL within that hour can download. | ✅ / Low (SEC-08) |
| **Export abuse** | Export All and per-submission downloads are admin-only and audited (`export.all`, `report.downloaded`). There's no per-admin limit or watermark; a malicious admin can export everything. Inherent in a single-role design. | ◐ Low |
| **Denial of service / spam** | The intake form is public with no CAPTCHA, invite token or rate limit. A script could create unlimited submissions, each with up to 10 × 10 MB files, filling the 1 GB Free-plan storage. | ⚠ SEC-02 |
| **Dependency vulnerabilities** | Version ranges, not pinned; no automated scanning. | ◐ SF-06 |
| **Privacy / regulatory** | Personal data (name, email, phone) collected with explicit consent. No retention period, deletion procedure or privacy notice yet. The Kenya Data Protection Act 2019 requires purpose limitation, retention limits and data-subject rights. | ⚠ SEC-06 |

## 4.6 Security Risk Register

| ID | Risk | Likelihood | Impact | **Severity** | Status / Mitigation |
|---|---|---|---|---|---|
| SEC-01 | HTML injection into the admin view via client-typed business name / file names | Medium | Medium | **Medium** | ✅ **Fixed in audit**; verified 0 injected nodes |
| DB-01 | Silent truncation of exports at 1,000 rows (integrity) | High (certain at ~20 submissions) | High | **High** | ✅ **Fixed in audit** |
| SEC-02 | Public form spam / storage exhaustion (no rate limit, CAPTCHA or invite gating) | Medium once the link is public | Medium–High | **High** if the link is posted publicly; **Medium** if shared 1-to-1 with known clients | Open → SF-02. Interim: share the URL privately; monitor submissions; Supabase storage alerts. |
| SEC-03 | Unsalted fast hash (SHA-256) for the admin password | Low (hash only in Secrets) | High if leaked | **Medium** | Open → SF-03. Interim: ≥ 16-character random password (MF-04). |
| SEC-04 | Shared admin credential; self-declared actor name in audit trail | Medium | Medium | **Medium** | Open → SF-03 (per-user accounts). |
| SEC-05 | Malicious file uploaded and opened by an admin | Low–Medium | High | **Medium** | Partially mitigated (allow-list, size, private storage). → SF-04 |
| SEC-06 | No data-retention / deletion policy or privacy notice (KDPA 2019) | Medium | Medium | **Medium** | Open → SF-10 (policy + documented deletion procedure). |
| SEC-07 | Configuration / questionnaire error details shown to clients | Low | Low | **Low** | Open → NH-08 |
| SEC-08 | Signed URLs are bearer tokens for 1 h | Low | Low | **Low** | Accept; reduce `SIGNED_URL_TTL_SECONDS` to 300 if desired. |
| SEC-09 | Admin lockout can be triggered by an attacker (15 min DoS) | Low | Low | **Low** | Accept; or per-IP throttling behind a proxy. |
| SEC-10 | Service-role key compromise exposes everything | Low | Critical | **Medium** | Restrict Streamlit/Supabase account access, 2FA, key rotation. |
| SEC-11 | Unpinned dependencies / no vulnerability scanning | Low | Medium | **Low** | → SF-06 |

**No Critical-severity open issues.** The only High (DB-01) is fixed. SEC-02 becomes High only if the link is published openly.

---

# Phase 5 — Export Review

All samples are real outputs generated from the seeded demo data and committed in `docs/review/samples/`:

| File | What it is |
|---|---|
| `sample_submission.pdf` | Client/admin PDF report for one Inventory & POS submission (4 pages) |
| `sample_submission.xlsx` | Per-submission Excel workbook |
| `sample_submission.csv` | Per-submission CSV |
| `sample_export_all.xlsx` | Admin "Export All" workbook (5 submissions, 2 questionnaires) |
| `sample_export_all.csv` | Admin "Export All" CSV |

## 5.1 PDF

| Page 1 | Page 2 | Page 3 | Page 4 |
|---|---|---|---|
| ![PDF page 1](assets/pdf_page-1.png) | ![PDF page 2](assets/pdf_page-2.png) | ![PDF page 3](assets/pdf_page-3.png) | ![PDF page 4](assets/pdf_page-4.png) |

| Criterion | Finding |
|---|---|
| **Readability** | ✅ A4, 18 mm margins, Helvetica 9 pt body with 11.5 pt leading, two-column Question/Answer tables with wrapped cells, alternating row shading, label column shaded. Long answers wrap; nothing truncates. |
| **Branding** | ◐ Navy (`#1F3A5F`) title, rule and table headers consistent with the portal theme; organisation name and "Confidential" in every footer; "Prepared by {ORG_NAME}. {ORG_CONTACT}" closing line. **No logo**: text-only branding. → NH-03 |
| **Section grouping** | ✅ Submission metadata → Client Information → one titled table per section (A–M) in questionnaire order, each from the stored `section_title` snapshot. Only answered (visible) questions appear. |
| **Page breaks** | ✅ Sections with ≤ 6 rows are kept together (`KeepTogether`), so short sections never split. Longer tables split with **the header row repeated** (`repeatRows=1`). ◐ When a long section continues on a new page (Section M, pages 3 → 4), the *section title* isn't repeated, only the column header. → NH-04 |
| **Status field** | The "Status" in the PDF is the status at generation time: "New" in the copy generated at submission, the current status in admin-regenerated copies. Intended, but worth knowing when comparing archived PDFs. |

## 5.2 Excel

**Per-submission workbook (`sample_submission.xlsx`)**

| Sheet | Rows × Cols | Contents |
|---|---|---|
| `Summary` | 21 × 2 | **Field / Value**: Reference, Business Name, Project Type, Questionnaire (`inventory_pos V1`), Status, Submission Date; blank row; "Client Information" heading; every client-information answer |
| `Responses` | 73 × 11 | Long format: one row per answer (client info + questionnaire) |

**Export All workbook (`sample_export_all.xlsx`)**

| Sheet | Rows × Cols | Contents |
|---|---|---|
| `Submissions` | 6 × 11 | One row per submission: Reference, Business Name, Contact Person, Email, Phone, Project Type, Questionnaire, Questionnaire Version, Status, Submission Date, Submission ID |
| `Responses` | 273 × 11 | Long format across all submissions |
| `Wide - inventory_pos` | 4 × 76 | **One row per submission, one column per question** (`Label [question_id]`), for side-by-side comparison of clients |
| `Wide - custom_project` | 3 × 32 | Same for the generic questionnaire |

**Column design (`Responses`)**

| # | Column | Example |
|---|---|---|
| 1 | Submission ID *(hidden in per-submission file; kept for joins)* | `0646a1c1-9c4c-5e6f-…` |
| 2 | Reference | `CRDP-261211-YRV96` |
| 3 | Business Name | `Susan Beauty & Wellness` |
| 4 | **Project Type** | `Inventory & POS Management System` |
| 5 | Questionnaire | `inventory_pos` |
| 6 | **Questionnaire Version** | `V1` |
| 7 | **Section** | `C. Sales & POS` |
| 8 | **Question ID** | `payment_methods` |
| 9 | **Question Label** | `Payment Methods` |
| 10 | Answer *(= "Response")* | `Cash, M-Pesa` |
| 11 | **Submission Date** | `2026-12-11 10:50 UTC` |

Formatting: navy header row with white bold text, thin borders, wrapped text, **frozen header**, **auto-filter**, sized columns (Answer 60, Label 48). Every client string is stored as a text cell (formula-safe; EXP-01).

## 5.3 CSV

UTF-8 **with BOM** (so Excel opens it with the correct encoding), comma-separated, header row, one row per answer. First rows of `sample_submission.csv`:

```csv
Submission ID,Reference,Business Name,Project Type,Questionnaire,Questionnaire Version,Section,Question ID,Question Label,Answer,Submission Date
0646a1c1-9c4c-5e6f-accb-d43dd2fb1056,CRDP-261211-YRV96,Susan Beauty & Wellness,Inventory & POS Management System,inventory_pos,V1,Client Information,business_name,Business Name,Susan Beauty & Wellness,2026-12-11 10:50 UTC
0646a1c1-9c4c-5e6f-accb-d43dd2fb1056,CRDP-261211-YRV96,Susan Beauty & Wellness,Inventory & POS Management System,inventory_pos,V1,Client Information,contact_person,Contact Person,Owner,2026-12-11 10:50 UTC
0646a1c1-9c4c-5e6f-accb-d43dd2fb1056,CRDP-261211-YRV96,Susan Beauty & Wellness,Inventory & POS Management System,inventory_pos,V1,Client Information,email,Email,info0@example.com,2026-12-11 10:50 UTC
0646a1c1-9c4c-5e6f-accb-d43dd2fb1056,CRDP-261211-YRV96,Susan Beauty & Wellness,Inventory & POS Management System,inventory_pos,V1,Client Information,phone,Phone Number,+254 712 345678,2026-12-11 10:50 UTC
0646a1c1-9c4c-5e6f-accb-d43dd2fb1056,CRDP-261211-YRV96,Susan Beauty & Wellness,Inventory & POS Management System,inventory_pos,V1,Client Information,business_location,Business Location,Nairobi,2026-12-11 10:50 UTC
0646a1c1-9c4c-5e6f-accb-d43dd2fb1056,CRDP-261211-YRV96,Susan Beauty & Wellness,Inventory & POS Management System,inventory_pos,V1,Client Information,team_size,Team Size,6-20,2026-12-11 10:50 UTC
0646a1c1-9c4c-5e6f-accb-d43dd2fb1056,CRDP-261211-YRV96,Susan Beauty & Wellness,Inventory & POS Management System,inventory_pos,V1,Client Information,business_structure,Current Business Structure,Single Branch,2026-12-11 10:50 UTC
0646a1c1-9c4c-5e6f-accb-d43dd2fb1056,CRDP-261211-YRV96,Susan Beauty & Wellness,Inventory & POS Management System,inventory_pos,V1,Client Information,future_expansion,Future Branch Expansion,May Expand Later,2026-12-11 10:50 UTC
0646a1c1-9c4c-5e6f-accb-d43dd2fb1056,CRDP-261211-YRV96,Susan Beauty & Wellness,Inventory & POS Management System,inventory_pos,V1,Client Information,opening_time,Operating Hours — Opening Time,08:00,2026-12-11 10:50 UTC
0646a1c1-9c4c-5e6f-accb-d43dd2fb1056,CRDP-261211-YRV96,Susan Beauty & Wellness,Inventory & POS Management System,inventory_pos,V1,Client Information,closing_time,Operating Hours — Closing Time,20:00,2026-12-11 10:50 UTC
0646a1c1-9c4c-5e6f-accb-d43dd2fb1056,CRDP-261211-YRV96,Susan Beauty & Wellness,Inventory & POS Management System,inventory_pos,V1,Client Information,primary_currency,Primary Currency,KES,2026-12-11 10:50 UTC
0646a1c1-9c4c-5e6f-accb-d43dd2fb1056,CRDP-261211-YRV96,Susan Beauty & Wellness,Inventory & POS Management System,inventory_pos,V1,Client Information,consent,I agree that the information I provide may be stored and used to prepare a proposal for this project.,Yes,2026-12-11 10:50 UTC
0646a1c1-9c4c-5e6f-accb-d43dd2fb1056,CRDP-261211-YRV96,Susan Beauty & Wellness,Inventory & POS Management System,inventory_pos,V1,A. Products & Inventory,product_types,Product Types,"Beauty, Health",2026-12-11 10:50 UTC
0646a1c1-9c4c-5e6f-accb-d43dd2fb1056,CRDP-261211-YRV96,Susan Beauty & Wellness,Inventory & POS Management System,inventory_pos,V1,A. Products & Inventory,product_tracking,Version 1 Product Tracking Requirements,"Expiry Tracking, Batch Tracking",2026-12-11 10:50 UTC
0646a1c1-9c4c-5e6f-accb-d43dd2fb1056,CRDP-261211-YRV96,Susan Beauty & Wellness,Inventory & POS Management System,inventory_pos,V1,A. Products & Inventory,product_variations,Product Variations,Yes,2026-12-11 10:50 UTC
```

| Metadata | Present in every row |
|---|---|
| **Version metadata** | `Questionnaire` (key) + `Questionnaire Version` (`V1`) |
| **Project metadata** | `Project Type` (label), `Reference`, `Business Name`, `Submission ID`, `Submission Date` |

Because every row carries full metadata, the CSV is self-describing: rows from many submissions and versions can be concatenated or filtered without a join (this is exactly what `sample_export_all.csv` is).

## 5.4 Mandatory-field confirmation

| Required field | PDF | Excel | CSV |
|---|---|---|---|
| Project Type | ✅ Submission table | ✅ column 4 (+ Summary) | ✅ column 4 |
| Questionnaire Version | ✅ "Questionnaire: inventory_pos V1" | ✅ column 6 (+ Summary) | ✅ column 6 |
| Question Label | ✅ "Question" column | ✅ column 9 | ✅ column 9 |
| Question ID | ◐ **not shown** (deliberately: the PDF is a client-facing document) | ✅ column 8 | ✅ column 8 |
| Section | ✅ table titles | ✅ column 7 | ✅ column 7 |
| Response | ✅ "Answer" column | ✅ column 10 "Answer" | ✅ column 10 "Answer" |
| Submission Date | ✅ subtitle + Submission table | ✅ column 11 (+ Summary) | ✅ column 11 |

Two observations: (1) the column is named **"Answer"**, matching the original specification; this audit's brief calls it "Response", and they are the same field. (2) The PDF omits Question IDs by design. If the PDF must carry them, it's a one-line change (adding a small grey ID under each label). → decision requested (A-17). Times are UTC (A-16).

---

# Phase 6 — Admin Workflow Review

## 6.1 Status model (`config/workflow.yaml`)

```text
                   ┌──────────────────────────────────────────────┐
                   ▼                                              │
New ──► Under Review ──► Approved For Estimation ──► Architecture Review Complete ──► Proposal Generated ──► Closed
              ▲   │                 │                              │                        │            │
              │   ▼                 ▼                              ▼                        │            │
              └─ Requirements Clarification Needed ◄───────────────┘                        │            │
                                                                                            │            │
            (every status may move to Closed;  Proposal Generated ─► Under Review;  Closed ─► Under Review)
```

| From | Allowed transitions |
|---|---|
| New | Under Review, Closed |
| Under Review | Requirements Clarification Needed, Approved For Estimation, Closed |
| Requirements Clarification Needed | Under Review, Closed |
| Approved For Estimation | Architecture Review Complete, Requirements Clarification Needed, Closed |
| Architecture Review Complete | Proposal Generated, Requirements Clarification Needed, Closed |
| Proposal Generated | Closed, Under Review |
| Closed | Under Review (re-open) |

All seven required statuses are present, in order (`test_workflow_config_complete`).

## 6.2 Transition process (demonstrated live)

| Step | Screenshot |
|---|---|
| 1. Admin signs in (name + password) | ![login](assets/04_admin_login.png) |
| 2. Overview: totals, last 7 days, awaiting action, closed; by-status and by-type charts; recent list | ![overview](assets/05_admin_overview.png) |
| 3. Submissions: filters; select a row → detail with status badge and tabs | ![detail](assets/06_submission_detail.png) |
| 4. Status & history before: current status *Approved For Estimation*; history shows New → Under Review → Approved For Estimation | ![before](assets/07a_status_before.png) |
| 5. **Only allowed next statuses are offered** (Architecture Review Complete, Requirements Clarification Needed, Closed), driven by `workflow.yaml` | ![allowed](assets/07b_allowed_transitions.png) |
| 6. After choosing *Architecture Review Complete* with a note: badge updated; **new history row** with from, to, actor "Grace" and the note | ![after](assets/07c_status_after.png) |
| 7. **Audit tab**: `submission.status_changed` with `{"from","to","note"}` payload, actor and timestamp, above the original `submission.created` | ![audit](assets/08_audit_trail.png) |
| 8. Reports tab: on-demand PDF/Excel/CSV (download audited) and archived reports list | ![reports](assets/09_reports_tab.png) |
| 9. Export All for current filters | ![export](assets/10_export_all.png) |
| 10. System tab: backend health, questionnaire versions and lock status | ![system](assets/11_system.png) |

## 6.3 How each guarantee is implemented

| Guarantee | Implementation |
|---|---|
| Invalid transitions are impossible | UI offers only `workflow.allowed(current)`; **server** re-checks in `WorkflowService.change_status` (raises `WorkflowError`), so a crafted request can't skip steps (`test_workflow_transitions`: New → Proposal Generated is rejected). |
| Concurrent edits don't overwrite each other | `crdp_change_status(p_expected_from …)` locks the row (`FOR UPDATE`) and raises `STATUS_CONFLICT` if the status changed since the page loaded; the UI shows "Someone else changed this submission's status" (`test_status_conflict`; proven in SQL, Phase 3.1). |
| History is stored atomically | The status update and history insert run in one transaction inside the RPC (and inside one SQLite transaction locally). |
| Audit trail is generated | After every successful change: `audit_logs` row (`submission.status_changed`, actor, `{from, to, note}`), plus a `submission.status_changed` domain event for future extensions. |
| Initial status recorded | `crdp_create_submission` writes `NULL → New` "Submission received" by `client` in the same transaction as the submission. |

**Workflow gaps (not defects):** no notification is sent when a submission arrives or changes status; admins must check the dashboard (SF-07). No SLA or ageing indicator on "awaiting action" (NH-05). The "Proposal Generated" status is manual; the generator itself is a V1 non-goal.

---

# Phase 7 — Testing Review

## 7.1 Summary

| Metric | Value |
|---|---|
| **Total tests** | **76** |
| **Passed** | **76** (100 %) · 0 failed · 0 skipped |
| **Runtime** | ≈ 5 s |
| **Line coverage** (`pytest --cov=crdp`) | **82 %** (2,525 statements, 467 missed) |
| Environment | Python 3.13.18; streamlit 1.68.0, supabase 2.34.1, pandas 3.0.5, openpyxl 3.1.5, reportlab 5.0.1, plotly 7.2.0, PyYAML 6.0.3 |

**Coverage by module**

| Module | Cover | Module | Cover |
|---|---|---|---|
| engine/answers.py | 100 % | services/submission_service.py | 94 % |
| engine/validation.py | 100 % | services/auth.py | 94 % |
| exports/pdf.py | 100 % | services/workflow.py | 92 % |
| exports/tabular.py | 98 % | engine/registry.py | 85 % |
| container.py | 97 % | config.py | 85 % |
| engine/models.py | 95 % | ui/portal.py | 84 % |
| engine/loader.py | 81 % | ui/widgets.py | 78 % |
| engine/conditions.py | 77 % | services/repository.py | 75 % |
| extensions/registry.py | 55 % | ui/admin.py | **51 %** |
| engine/versioning.py | **49 %** | | |

## 7.2 Breakdown by category

| Category | Count | Files |
|---|---|---|
| Unit | 43 | `test_engine.py` (36), `test_audit_fixes.py` (7) |
| Integration (service + SQLite + storage + exports, no UI) | 27 | `test_services.py` (20), `test_questionnaires.py` (7) |
| UI (Streamlit AppTest: widgets, navigation, auth) | 5 | `test_app.py` |
| End-to-end (full client journey: 13 sections → submit → downloads) | 1 | `test_app.py::test_full_client_journey` |
| *Manual / out-of-suite* | — | Schema on PostgreSQL 16 (Phase 3.1); live browser walkthrough and XSS test (Phases 4, 6) |

## 7.3 Suite-by-suite: what it verifies and what it misses

**`test_engine.py` (36 unit)**
*Verifies:* PyYAML Yes/No handling; loader reports all errors at once; forward references rejected; conditional_question rules; JSON ≡ YAML checksum; **20 parametrised operator cases** (equals incl. case/whitespace, not_equals on unanswered, contains on lists, numeric comparisons with junk input, `in`, `is_answered`, all/any/not, `multiple_conditions` any/all); the spec's own customer-credit example; chained and cross-section visibility; offline block; validation rules (exclusive, ranges, past dates, "Other: specify"); email/phone formats; hidden required questions skipped; file-upload rules; answer snapshots (labels, sections, currency, matrix, ISO dates, ordering).
*Blind spots:* `greater_or_equal`/`less_or_equal`/`not_in` operators not individually tested; text `pattern` rule untested; `ranking` with `rank_all`; time-type parsing edge cases.

**`test_questionnaires.py` (7 integration)**
*Verifies:* every questionnaire file loads and is named `_v<version>`; catalog valid with all 8 project types; **version lock** (content changed without bump fails CI); Inventory has sections A–M; all 14 question types used.
*Blind spots:* doesn't assert the *option lists* match the specification (traceability was done manually in Phase 2); the lock-update path (`update_lock`) has no test (versioning.py 49 %).

**`test_services.py` (20 integration)**
*Verifies:* full submission persists submission, answers, files (bytes round-trip), storage paths inside answers, 3 archived reports, initial history, audit, definition snapshot; idempotent resubmission; server-side rejection of invalid client and questionnaire data; pruning of stale hidden answers; fallback questionnaire for non-Inventory types; old-submission export after YAML change + rebuild from snapshot; workflow rules and conflict; CSV/Excel mandatory columns; Export All sheets (Submissions, Responses, Wide per questionnaire); filters; password, throttle, timeout; sanitising; path traversal; strict-JSON payload (what Supabase's RPC will receive).
*Blind spots:* **all of this runs on the SQLite backend.** The Supabase implementation shares the contract but its query-building, RPC call, Storage upload and signed-URL code is covered only by inspection and by the fake client in `test_audit_fixes` (repository.py 75 %). Reference-code collision retry is untested. No concurrency or load test.

**`test_audit_fixes.py` (7 unit)**
*Verifies:* SEC-01 (escaping), DB-01 (pagination against a fake 1,000-row-capped PostgREST), QA-01 (matrix), EXP-01 (phone vs formula; Excel text cells).
*Blind spots:* the SEC-01 admin test checks the source rather than rendering the detail view (the live browser re-test in Phase 4 covers the rendered result).

**`test_app.py` (6 UI / E2E)**
*Verifies:* complete client journey through every Inventory section with real widgets, conditional reveal, sidebar navigation, validation blocking, review and submit, three download buttons; live conditional reveal and currency label; answers survive navigation; admin login, wrong password, lockout; router default page.
*Blind spots:* **admin detail, status change, export and system tabs are not driven by AppTest** (AppTest can't select dataframe rows), so ui/admin.py sits at 51 %. They were verified manually in a real browser (Phase 6). `file_uploader` isn't drivable in AppTest (uploads are covered at service level). No mobile-viewport or accessibility testing. No cross-browser testing.

## 7.4 Overall blind spots, ranked

1. **No test against a live Supabase project** (RPC over PostgREST, Storage upload/signed URL, RLS from the real API). → **MF-01**: post-deploy smoke test.
2. Admin UI flows automated at 51 % (manual evidence exists). → SF-05 (Playwright suite in CI).
3. No CI: tests only run when someone runs them. → SF-05.
4. No load test (Streamlit Community Cloud resources are modest; see Phase 9).
5. Mobile and accessibility untested.

---

# Phase 8 — Assumption Review

Every assumption made where the specification was silent or ambiguous. **Mandatory, none omitted.**

| ID | Assumption | Why it was made | Potential risk | Suggested client clarification |
|---|---|---|---|---|
| **A-01** | *Supplier Purchase Model* is **multi-select** (checkbox), not single choice. | The three options overlap ("Immediate Payment" vs "Cash / M-Pesa") and most shops use several. The spec's "IF Supplier Credit" works with `contains`. | Analysts expecting one value get a list. | "Do you pay suppliers in more than one way (e.g. some cash, some on credit)?", and should "Immediate Payment" and "Cash / M-Pesa" be merged? |
| **A-02** | Every non-Inventory project type uses the generic `custom_project_v1` questionnaire. | The spec lists 8 project types but specifies only Inventory & POS; a dead option would be worse than a general one. | School/AI/Healthcare clients receive shallow discovery. | Which project type should get the next dedicated questionnaire? |
| **A-03** | Client-information fields are **required** (except Operating Days) and Email/Phone are format-validated. | Needed to contact the client and to denormalise listing columns. | International numbers with unusual formats; clients without email. | Is email mandatory? Should WhatsApp be the preferred contact? |
| **A-04** | *Priority Classification* is a **matrix over the modules the client selected**, required for every row (after QA-01). | The spec lists modules and priorities as two separate lists; classifying each selected module is the useful reading. | A client wanting to classify modules they *didn't* select can't. | "Should unselected modules be classifiable as Nice-to-Have?" |
| **A-05** | Section K *"File Uploads: CSV / Excel / PDF"* means "the formats your existing data is in", followed by an optional actual upload. | It sits under *Existing Data*; a list of formats isn't itself an upload. | The spec author may have meant "which import formats should the new system support". | "Should the new system import CSV, Excel or PDF files, or were you describing your current files?" |
| **A-06** | In Section H, *Auto Sync*, *Offline Stock Handling* and *Offline Receipts* are shown **only** when Offline = Important/Critical (same as *Functions Required Offline*). | The spec's indentation after "If Important or Critical:" is ambiguous; asking sync questions of a client who needs no offline mode is noise. | A "Nice To Have" client's sync preferences go uncaptured. | "If offline is only nice-to-have, do you still want to state sync preferences?" |
| **A-07** | *Require Adjustment Reason* is shown only when Manual Adjustments = Yes. | Same indentation ambiguity; a reason for adjustments that can't happen is meaningless. | None material. | — |
| **A-08** | *Maximum Discount*, *Returned Products*, *Notification Channels*, *Existing data formats* are hidden when the parent answer makes them meaningless ("No Discounts", "No Returns", "None"). | Reduces burden; the spec gave no condition. | None material. | — |
| **A-09** | *Login Method* is **single choice**; *Data Ownership* single; *Manager Permissions* optional. | Spec format suggested single choice; managers may have no extra permissions. | A client wanting both email and phone login must choose one. | "Should staff be able to log in with either email or phone?" |
| **A-10** | Section L has no question label in the spec; labelled "Features you may want later", multi-select, optional. | A question needs a label. | None. | — |
| **A-11** | *Stock Cost Calculation* keeps exactly the spec's three options (Latest / Average / Not Sure). | Faithful to the approved spec. | **Conflicts with SALUD SRS §19.1 (Weighted average vs FIFO).** FIFO cannot be selected. | **"Should stock be valued by Weighted Average or FIFO (first-in, first-out)?"** (MF-05) |
| **A-12** | VAT rate defaults to **16 %** (Kenya standard rate), range 0–100. | Context: KES/KRA in the spec. | Zero-rated/exempt goods (common in health products) not captured. | "Are any of your products VAT-exempt or zero-rated? Do you need KRA eTIMS invoices?" |
| **A-13** | *Approximate average daily sales* is asked in the client's primary currency and is optional. | Sizing input; demonstrates the `currency` type. | Perceived as intrusive. | "Are you comfortable sharing an approximate daily sales figure?" |
| **A-14** | A **consent checkbox** is required before submission. | Kenya Data Protection Act 2019: lawful basis for processing personal data. | A client may hesitate; wording not reviewed by a lawyer. | Confirm consent wording; supply a privacy-notice link to display. |
| **A-15** | **Clients are anonymous**: no client login, no draft saving, no ability to view or edit after submitting. | The spec defines a client intake flow without client accounts. | Browser refresh loses an in-progress questionnaire (OPS-02); corrections need admin contact. | "Must clients be able to save and resume, or edit after submitting?" |
| **A-16** | All timestamps are stored and displayed in **UTC** (e.g. "10:50 UTC" = 13:50 in Nairobi). | Unambiguous storage standard. | Admins and clients in Kenya may misread times. | "Should reports show East Africa Time (UTC+3)?" (SF-08) |
| **A-17** | The PDF omits Question IDs (client-facing); CSV/Excel include them. | Readability for clients. | The audit brief lists Question ID as required in "all exports". | "Must the PDF show internal question IDs?" |
| **A-18** | Export column named **"Answer"** (spec wording); the audit brief says "Response". | Followed the implementation spec. | Naming inconsistency in downstream tooling. | Choose one term. |
| **A-19** | **One shared admin password**; admins type their own name. | Spec asked for an admin dashboard, not user management; fastest secure-enough V1. | Weak attribution; offboarding requires password rotation. | "How many people will review submissions? Do you need individual accounts?" |
| **A-20** | Upload limits: **10 MB per file, 5 files per question**, allow-listed types. | Streamlit memory and Free-plan storage (1 GB). | Large price lists or scanned PDFs rejected. | "What's the largest file a client is likely to send?" |
| **A-21** | Status workflow transitions as in 6.1, including re-opening Closed → Under Review and moving any status → Closed. | The spec listed statuses only, not transitions. | Team may want stricter or looser rules. | Review the transition table in 6.1. |
| **A-22** | Questionnaire versions are **immutable**; edits require a new version file. | Spec: "older submissions must remain compatible". | Small typo fixes need a version bump (or a forced re-lock before any real submission). | Agree the editing process with whoever maintains questionnaires. |
| **A-23** | Reports are generated **at submission and on demand**, and archived to Storage each time. | Spec: "Generate PDF/CSV/Excel" on submission; admins need fresh copies after status changes. | Storage grows with every "Regenerate & archive" click (≈ 30 KB per set). | — |
| **A-24** | Reference codes are `CRDP-YYMMDD-XXXXX` (5 random chars from a 32-char unambiguous alphabet). | Human-readable, phone-friendly. | ≈ 33 million combinations per day; a collision makes one submit fail and need a retry (very unlikely). | — |
| **A-25** | Client-information answers can drive questionnaire conditions (`client.<id>`) and the currency label. | Natural (e.g. multi-branch questions). | None. | — |
| **A-26** | Deployment target is **Streamlit Community Cloud** (free) + **Supabase** (plan unspecified). | The spec named Streamlit Cloud. | App sleep after inactivity; Free-plan DB pausing and no backups (Phase 9). | "Is a ~$25/month Supabase Pro plan acceptable for reliability and backups?" |
| **A-27** | The admin URL is `/admin`, not linked from the portal. | Keep the client experience clean. | None (password is the control). | — |
| **A-28** | Opening/closing times are not cross-validated (closing may equal or precede opening). | Overnight businesses exist. | Data-entry mistakes go through (observed in testing: 08:00–08:00 accepted). | — (could add a soft warning) |
| **A-29** | Kenyan context: M-Pesa follow-ups, KRA PIN on receipts, KES first. | Spec content (M-Pesa, KRA, KES). | Less suitable for non-Kenyan clients without a questionnaire variant. | — |

---

# Phase 9 — Deployment Readiness

## 9.1 Streamlit Cloud

| Check | Status |
|---|---|
| Entry point `app.py` at repo root | ✅ |
| `requirements.txt` with all runtime dependencies | ✅ (7 packages; ranges, not pins: SF-06) |
| No system packages needed (no `packages.txt`) | ✅ (ReportLab and openpyxl are pure Python wheels) |
| Secrets-based configuration; refuses to start in production without Supabase | ✅ when `APP_ENV=production` (MF-02) |
| `.streamlit/config.toml`: theme, XSRF, hidden tracebacks, upload cap | ✅ |
| Local writes | Only in SQLite fallback mode (dev). In production nothing is written to the container disk. | ✅ |
| Python version | Tested on **3.13**; choose 3.12 or 3.13 in *Advanced settings*. | ✅ |

**Deployment concerns**

1. **App hibernation.** Streamlit Community Cloud puts an app to sleep after a period without traffic (currently reported as about 12 hours) and there's no always-on setting on the free service. The first client to arrive after a quiet period sees a "wake up" screen and waits for the app to start. For a client-facing intake tool this is a **professionalism risk**, though not a data risk. Options: accept it and tell clients; schedule a periodic visit; or host on an always-on platform (Streamlit runs unchanged on Render, Railway, Fly.io or a small VM). → MF-03
2. **Resources.** Community Cloud gives one small shared container. Uploaded files are held in memory until submit (≤ 5 × 10 MB per question). Fine for tens of concurrent clients, not hundreds.
3. **Public by default.** Community Cloud apps are public URLs, which is intended for the portal. Admin protection is the password.
4. **Server restarts** (deploys, sleep) end all sessions: in-progress client answers are lost (OPS-02) and admins must sign in again.

## 9.2 Supabase

| Check | Status |
|---|---|
| Schema runs cleanly and idempotently | ✅ proven on PostgreSQL 16 |
| RPCs atomic and idempotent | ✅ proven |
| RLS denies anon | ✅ proven |
| Private bucket created by SQL (fallback: create manually) | ✅ |
| Service-role key used server-side only | ✅ |
| Pagination past 1,000-row API cap | ✅ fixed (DB-01) |

**Setup concerns**

1. **Free-plan pausing.** Supabase pauses Free-plan projects that show low activity over a 7-day period; projects on paid plans are never paused for inactivity. A discovery portal can easily go a week without submissions. While paused, **submissions fail** (the client sees "We couldn't save your submission"). → MF-03
2. **Backups.** The Free plan has no automatic backups; Pro ($25/month) includes daily backups with 7-day retention.
3. **Storage quota.** 1 GB file storage on Free. At ≤ 100 MB worst case per submission (spam scenario), ~10 abusive submissions fill it (SEC-02).
4. **Region.** Choose the region nearest to Kenya for latency (e.g. `eu-central-1` or `ap-south-1`); DPA cross-border considerations apply wherever data is hosted (SEC-06).
5. **Storage bucket SQL.** Some projects restrict `INSERT INTO storage.buckets` from the SQL editor; DEPLOYMENT.md documents the manual fallback.

## 9.3 GitHub

| File / item | Present? |
|---|---|
| Source, tests, docs, schema, questionnaires | ✅ |
| `README.md`, `requirements*.txt`, `.gitignore`, `.env.example`, `secrets.toml.example` | ✅ |
| Secrets excluded (`.env`, `.streamlit/secrets.toml`, `.local/`) | ✅ (scanned: no secrets in tree) |
| **CI workflow** (`.github/workflows/tests.yml`) | ❌ missing → SF-05 |
| **LICENSE** | ❌ missing (all rights reserved by default; fine for a private repo; decide before making it public) → NH-09 |
| `SECURITY.md`, `CODEOWNERS`, `CHANGELOG.md` | ❌ optional → NH-09 |
| Pinned lockfile | ❌ → SF-06 |

**Recommendation: make the repository *private*.** The code contains no secrets, but the questionnaires and audit pack are consulting assets.

## 9.4 Deployment Readiness Score

| Dimension | Weight | Score | Rationale |
|---|---|---|---|
| **Architecture** | 20 | **18** | Clean layering, framework-free core, config-driven questionnaires and workflow, atomic and idempotent persistence, versioned snapshots, extension seams. −2 for Streamlit's server-memory session model (OPS-02) and no draft persistence. |
| **Security** | 20 | **14** | RLS-locked DB, server-side-only key, escaping everywhere after SEC-01, formula/path/SQL injection handled, throttled login, idle timeout, audit trail. −6 for shared admin password with fast hash and self-declared identity (SEC-03/04), no spam protection (SEC-02), no content scanning (SEC-05), no retention policy (SEC-06). |
| **Maintainability** | 15 | **13** | Small modules, registries, typed dataclasses, documented formats, version lock, tests as safety net. −2 for no CI and unpinned dependencies. |
| **Scalability** | 15 | **10** | Data model and indexes scale far beyond expected volume; pagination fixed. −5 for hosting: single small Streamlit container, app sleep, Free-plan pausing, in-memory uploads. |
| **Testing** | 15 | **12** | 76 tests, 82 % coverage, true end-to-end client journey, schema proven on Postgres, live browser verification. −3 for no live-Supabase test, admin UI 51 % automated, no CI. |
| **Documentation** | 15 | **14** | README, architecture with 14 recorded decisions, questionnaire format reference, deployment and testing guides, this pack. −1 for no operational runbook (incident response, data deletion requests). |
| **Total** | **100** | **81 / 100** | |

---

# Phase 10 — Final Recommendations

Ranked within each tier by risk reduction per unit of effort. Items marked **(config)** are settings or decisions, not code.

## Must Fix Before Production

| Rank | ID | Item | Why | Effort |
|---|---|---|---|---|
| 1 | **MF-01** | **Run the post-deploy smoke test against the real Supabase project** (DEPLOYMENT.md §5): submit with a file, open it via signed URL, change status, Export All, then check all 7 tables in the Supabase Table Editor. | The Supabase code paths (RPC over PostgREST, Storage upload, signed URLs) are verified by inspection and fakes, not against the live service. | 20 min |
| 2 | **MF-02** | **(config)** Set `APP_ENV = "production"` and `DATA_BACKEND = "supabase"` in Streamlit Secrets. | Without them, a missing Supabase key makes the app fall back to SQLite on Streamlit's temporary disk: submissions would *appear* to save and then vanish on restart. With them, the app refuses to start instead. | 1 min |
| 3 | **MF-03** | **(config / cost)** Decide availability: **Supabase Pro** (no pausing, daily backups), *or* a scheduled keep-alive plus manual `pg_dump` backups; **and** either accept Streamlit app hibernation or move to an always-on host. | A paused database makes client submissions fail; Free has no backups; a sleeping app greets clients with a wake-up screen. | Decision + 10 min |
| 4 | **MF-04** | **(config)** Generate a **≥ 16-character random** admin password with `scripts/hash_password.py`; store only `ADMIN_PASSWORD_SHA256`; enable 2FA on GitHub, Streamlit and Supabase accounts. | Compensates for the fast hash and shared credential until SF-03. | 5 min |
| 5 | **MF-05** | **(content decision)** Before the first real SALUD submission, decide whether to amend `inventory_pos_v1` with: **FIFO** in *Stock Cost Calculation*; VAT exemptions / eTIMS; per-role discount limits; expense recording roles; timezone; negative-stock policy (Phase 2.6). If amended, run `scripts/lock_questionnaires.py --force` **only while no real submissions exist**; afterwards changes require `v2`. | The approved spec and the client's own SRS disagree on inventory costing; the SRS forbids assuming it. Fixing it now is free; later it costs a version. Alternatively, cover these in a follow-up call. | 30 min |
| — | ~~SEC-01, DB-01, QA-01, EXP-01~~ | ✅ **Fixed during this audit** | | done |

## Should Fix Before Production

*(Strongly recommended before sharing the link widely; acceptable to defer for a soft launch with a few known clients.)*

| Rank | ID | Item | Addresses |
|---|---|---|---|
| 1 | **SF-01** | **Draft persistence**: autosave answers (e.g. to a `drafts` table keyed by a resume link, or browser local storage) so a refresh, sleep or redeploy doesn't wipe 15 minutes of work. | OPS-02 (highest client-experience risk) |
| 2 | **SF-02** | **Abuse protection**: invite tokens in the link (`/?invite=…`) or a per-email/day cap plus an hourly submission cap; storage-usage alert in Supabase. | SEC-02 |
| 3 | **SF-03** | **Per-admin accounts** with a slow password hash (bcrypt/argon2) or Supabase Auth; record the authenticated identity as the actor. | SEC-03, SEC-04 |
| 4 | **SF-04** | **Upload hardening**: magic-byte check against the extension; antivirus scan before download; force download (`Content-Disposition: attachment`) on signed URLs. | SEC-05 |
| 5 | **SF-05** | **CI**: GitHub Actions running `pytest` (including the version-lock test) on every push; add a Playwright admin-flow test. | Testing blind spots 2–3 |
| 6 | **SF-06** | **Pin dependencies** to the tested set (Phase 7.1) in a lock file; enable Dependabot. | SEC-11, reproducibility |
| 7 | **SF-07** | **New-submission notification** to the admin (email via Supabase function or SMTP, triggered on `submission.created`). | Submissions unnoticed |
| 8 | **SF-08** | Display times in **Africa/Nairobi** (configurable `DISPLAY_TIMEZONE`), storing UTC. | A-16 |
| 9 | **SF-09** | **Database hardening**: block UPDATE/DELETE on `questionnaire_definitions` and `audit_logs` with triggers; `CHECK` on `status`; delete Storage objects when deleting a submission. | DB-03, DB-04, DB-05 |
| 10 | **SF-10** | **Privacy**: publish a privacy notice (link it from the consent text), set a retention period, document a data-deletion procedure. | SEC-06, KDPA 2019 |
| 11 | **SF-11** | If MF-05 isn't done in v1: add the SRS §19 gaps to `inventory_pos_v2`. | Phase 2.6 |

## Nice To Have

| Rank | ID | Item |
|---|---|---|
| 1 | NH-01 | Admin list pagination beyond 500 rows and a "load more" control |
| 2 | NH-02 | Cache generated report bytes per submission and `updated_at` in admin (avoid regenerating the PDF on every rerun) |
| 3 | NH-03 | Logo support in PDF (`ORG_LOGO_URL` / file) |
| 4 | NH-04 | Repeat the section title on PDF continuation pages ("M. Project Priorities (cont.)") |
| 5 | NH-05 | Ageing indicator for "awaiting action" (days since last status change) |
| 6 | NH-06 | Numbered SQL migrations from the first schema change |
| 7 | NH-07 | `pg_trgm` index for admin free-text search |
| 8 | NH-08 | Generic error message to clients for configuration failures (details to logs only) |
| 9 | NH-09 | LICENSE, SECURITY.md, CODEOWNERS, CHANGELOG |
| 10 | NH-10 | Soft warning when closing time ≤ opening time |
| 11 | NH-11 | Accessibility and mobile-viewport review (WCAG 2.1 AA) |
| 12 | NH-12 | Optional Question-ID column in the PDF (A-17) |

## Final Verdict

# ✅ Ready After Minor Fixes

**Evidence for "ready":**

- **Functionally complete against the specification.** Every V1 capability is implemented. All 59 specified Inventory questions and all client-information fields are present, with zero missing, zero duplicate, zero broken or invalid conditions (Phase 2). All 7 workflow statuses with enforced transitions, history and audit, demonstrated live (Phase 6). All three exports carry the mandated fields (Phase 5.4).
- **Data integrity proven, not assumed.** The schema was executed on real PostgreSQL twice; atomic, idempotent submission and optimistic-concurrency status changes were demonstrated; anon access is denied (Phase 3.1).
- **The audit found and fixed every code defect it uncovered**: one High (export truncation at scale), one Medium (HTML injection into the admin view), two Low. Each has a regression test and was re-verified, including a live browser re-test showing zero injected elements.
- **No Critical or open High security risks** for a controlled launch (Phase 4.6).
- **76 / 76 tests pass, 82 % coverage**, including a full end-to-end client journey (Phase 7).

**Why not "Ready For Deployment" outright:**

- The **Supabase integration has not yet run against a live project** (MF-01). This is a 20-minute check, but production shouldn't be declared before it passes.
- **Hosting defaults threaten availability**: Free-plan database pausing after a week of low activity, no backups, and app hibernation (MF-03). These are decisions and settings, not code.
- **Two configuration safeguards must be set** (MF-02, MF-04).
- **The first client's own SRS contradicts the approved specification** on inventory costing (MF-05). This is a business decision that is cheapest to resolve before the first real submission.

**Why not "Requires Significant Rework":** none of the open items requires changing the architecture. Must-fix items are configuration, a smoke test and a content decision, roughly an hour of work plus a hosting-cost decision. Should-fix items are additive (draft saving, abuse protection, per-user accounts, CI) and fit the existing seams: the Repository contract, the event bus and the container.

**Recommended launch path:** complete MF-01 to MF-05 → soft launch by sending the link privately to SALUD COLLECTIONS and a few known prospects → schedule SF-01 (draft saving) and SF-02 (abuse protection) before publishing the link more widely.

---

# Appendix A — `questionnaires/inventory_pos_v1.yaml` (complete)

```yaml
# Inventory & POS Management System — discovery questionnaire, version 1.
# Versions are immutable once used by a submission: change anything → copy to
# inventory_pos_v2.yaml, bump `version`, and point catalog.yaml at the new file.
# Unquoted Yes/No are safe here: the CRDP loader keeps them as strings.

questionnaire:
  key: inventory_pos
  version: 1
  title: Inventory & POS Management System
  project_type: inventory_pos
  description: >
    Help us understand how your business buys, stocks and sells products so we can scope the
    right system. Questions adapt to your answers; most take a single click.

sections:
  # ------------------------------------------------------------------ A
  - id: products_inventory
    title: "A. Products & Inventory"
    questions:
      - id: product_types
        type: checkbox
        label: Product Types
        required: true
        options: [Beauty, Health, Cosmetics, Supplements, Other]
        allow_other: true

      - id: product_tracking
        type: checkbox
        label: Version 1 Product Tracking Requirements
        help: Choose every kind of tracking you need from day one.
        required: true
        options: [Expiry Tracking, Batch Tracking, Serial Number Tracking, None]
        exclusive_options: [None]
        tags: [complexity:tracking]

      - id: product_variations
        type: radio
        label: Product Variations
        help: e.g. the same lotion in 100 ml and 250 ml, or several shades of one lipstick.
        required: true
        options: [Yes, No]

      - id: variation_attributes
        type: checkbox
        label: Which attributes vary?
        depends_on: {question: product_variations, operator: equals, value: Yes}
        options: [Size, Colour / Shade, Scent / Flavour, Pack Size, Other]
        allow_other: true

      - id: barcode_requirements
        type: radio
        label: Barcode Requirements
        required: true
        options: [None, Scan Existing, Generate, Scan & Generate]

      - id: stock_cost_method
        type: radio
        label: Stock Cost Calculation
        help: How should the system value stock when purchase prices change?
        required: true
        options: [Use Latest Purchase Cost, Use Average Purchase Cost, Not Sure]

      - id: product_bundles
        type: radio
        label: Product Bundles
        help: Selling several products together as one item (e.g. gift sets).
        required: true
        options: [Yes, No]

      - id: track_stock_by_location
        type: radio
        label: Track Stock By Location
        help: Shelves, stores or branches.
        required: true
        options: [Yes, No]

      - id: product_units
        type: checkbox
        label: Product Units
        required: true
        options: [Pieces, Bottles, Boxes, Packs, Kilograms, Litres, Custom]
        allow_other: true
        other_option: Custom

      - id: products_notes
        type: textarea
        label: Anything else about your products?
        placeholder: Approximate number of products, special handling, etc.

  # ------------------------------------------------------------------ B
  - id: purchasing_suppliers
    title: "B. Purchasing & Suppliers"
    questions:
      - id: supplier_purchase_model
        type: checkbox
        label: Supplier Purchase Model
        help: Select all that apply.
        required: true
        options: [Immediate Payment, Cash / M-Pesa, Supplier Credit]

      - id: track_supplier_balances
        type: radio
        label: Track Supplier Balances
        depends_on: {question: supplier_purchase_model, operator: contains, value: Supplier Credit}
        required: true
        options: [Yes, No]

      - id: supplier_invoice_uploads
        type: radio
        label: Supplier Invoice Uploads
        required: true
        options: [Yes, No]

      - id: purchase_approval_required
        type: radio
        label: Purchase Approval Required
        required: true
        options: [Yes, No]

      - id: purchase_approver
        type: radio
        label: Approver
        depends_on: {question: purchase_approval_required, operator: equals, value: Yes}
        required: true
        options: [Owner, Manager, Both]

  # ------------------------------------------------------------------ C
  - id: sales_pos
    title: "C. Sales & POS"
    questions:
      - id: payment_methods
        type: checkbox
        label: Payment Methods
        required: true
        options: [Cash, M-Pesa, Bank Transfer, Debit/Credit Card, Other]
        allow_other: true

      - id: split_payments
        type: radio
        label: Multiple Payment Methods Per Sale
        help: e.g. part cash, part M-Pesa.
        required: true
        options: [Yes, No]

      - id: customer_details_collection
        type: radio
        label: Customer Details Collection
        required: true
        options: [Not Required, Optional, Required]

      - id: customer_credit_sales
        type: radio
        label: Customer Credit Sales
        required: true
        options: [Yes, No]

      - id: track_customer_balances
        type: radio
        label: Track Customer Balances
        depends_on: {question: customer_credit_sales, operator: equals, value: Yes}
        required: true
        options: [Yes, No]

      - id: average_daily_sales
        type: currency
        label: Approximate average daily sales value
        help: A rough figure is fine; it helps us size the system.
        currency_from: client.primary_currency
        validation: {min: 0}

  # ------------------------------------------------------------------ D
  - id: discounts_returns
    title: "D. Discounts & Returns"
    questions:
      - id: discount_permissions
        type: radio
        label: Discount Permissions
        required: true
        options: [No Discounts, Owner Only, Owner & Manager, All Sales Staff]

      - id: max_discount
        type: radio
        label: Maximum Discount
        depends_on: {question: discount_permissions, operator: not_equals, value: No Discounts}
        required: true
        options: ["5%", "10%", "15%", "20%", Custom]

      - id: max_discount_custom
        type: number
        label: Custom maximum discount
        unit: "%"
        depends_on: {question: max_discount, operator: equals, value: Custom}
        required: true
        validation: {min: 0, max: 100}

      - id: return_policy
        type: radio
        label: Return Policy
        required: true
        options: [No Returns, Exchange Only, Refund Only, Refund & Exchange]

      - id: returned_products
        type: radio
        label: Returned Products
        depends_on: {question: return_policy, operator: not_equals, value: No Returns}
        required: true
        options: [Return To Stock, Review First]

  # ------------------------------------------------------------------ E
  - id: inventory_control
    title: "E. Inventory Control"
    questions:
      - id: manual_stock_adjustments
        type: radio
        label: Manual Stock Adjustments
        required: true
        options: [Yes, No]

      - id: adjustment_roles
        type: checkbox
        label: Who Can Adjust?
        depends_on: {question: manual_stock_adjustments, operator: equals, value: Yes}
        required: true
        options: [Owner, Manager, Staff]

      - id: require_adjustment_reason
        type: radio
        label: Require Adjustment Reason
        depends_on: {question: manual_stock_adjustments, operator: equals, value: Yes}
        required: true
        options: [Yes, No]

      - id: stock_counts_required
        type: radio
        label: Stock Counts Required
        required: true
        options: [Yes, No]

      - id: stock_count_frequency
        type: radio
        label: Frequency
        depends_on: {question: stock_counts_required, operator: equals, value: Yes}
        required: true
        options: [Daily, Weekly, Monthly, Quarterly]

      - id: auto_reorder_alerts
        type: radio
        label: Automatic Reorder Alerts
        required: true
        options: [Yes, No]

  # ------------------------------------------------------------------ F
  - id: staff_security
    title: "F. Staff & Security"
    questions:
      - id: system_users_count
        type: number
        label: How many staff will use the system?
        validation: {min: 1, max: 10000, integer: true}

      - id: manager_permissions
        type: checkbox
        label: Manager Permissions
        options:
          - View Buying Prices
          - View Profit Reports
          - Approve Purchases
          - Approve Expenses
          - Manage Products
          - Manage Inventory
          - Manage Users

      - id: login_method
        type: radio
        label: Login Method
        required: true
        options: [Email, Username, Phone Number]

      - id: audit_trail
        type: checkbox
        label: "Audit Trail — Track:"
        required: true
        options: [Created Records, Edited Records, Deleted Records, Approvals, User Activity, Everything]
        exclusive_options: [Everything]

      - id: data_ownership
        type: radio
        label: Data Ownership
        required: true
        options: [Business Owner, Business Owner & Consultant, Not Sure]

  # ------------------------------------------------------------------ G
  - id: tax_compliance
    title: "G. Tax & Compliance"
    questions:
      - id: tax_handling
        type: radio
        label: Tax Handling
        required: true
        options: [No Tax, VAT Required, Not Sure]

      - id: vat_rate
        type: conditional_question
        render_as: number
        label: VAT Rate %
        unit: "%"
        default: 16
        depends_on: {question: tax_handling, operator: equals, value: VAT Required}
        required: true
        validation: {min: 0, max: 100}

      - id: receipt_content
        type: checkbox
        label: Receipt Content
        required: true
        options: [Business Name, Logo, Phone, Address, Email, KRA PIN, Return Policy, Social Media]

      - id: receipt_format
        type: radio
        label: Receipt Format
        required: true
        options: [PDF, A4 Printer, Thermal Printer, Multiple Formats]

      - id: receipt_formats_multiple
        type: multiselect
        label: Which formats?
        depends_on: {question: receipt_format, operator: equals, value: Multiple Formats}
        required: true
        options: [PDF, A4 Printer, Thermal Printer]
        validation: {min_selections: 2}

  # ------------------------------------------------------------------ H
  - id: internet_offline
    title: "H. Internet & Offline Operations"
    questions:
      - id: internet_reliability
        type: radio
        label: Internet Reliability
        required: true
        options: [Reliable, Occasionally Unavailable, Frequently Unavailable, Mobile Data Only]

      - id: offline_operations
        type: radio
        label: Offline Operations
        required: true
        options: [Not Required, Nice To Have, Important, Critical]
        tags: [complexity:offline]

      - id: offline_functions
        type: checkbox
        label: Functions Required Offline
        depends_on: {question: offline_operations, operator: in, value: [Important, Critical]}
        required: true
        options: [Create Sales, Search Products, View Inventory, Customer Lookup, Print Receipts, Record Payments]

      - id: auto_sync
        type: radio
        label: Auto Sync
        depends_on: {question: offline_operations, operator: in, value: [Important, Critical]}
        required: true
        options: [Yes, No, Manager Approval]

      - id: offline_stock_handling
        type: radio
        label: Offline Stock Handling
        depends_on: {question: offline_operations, operator: in, value: [Important, Critical]}
        required: true
        options: [Automatically Sync, Review Before Sync, Not Sure]

      - id: offline_receipts
        type: radio
        label: Offline Receipts
        depends_on: {question: offline_operations, operator: in, value: [Important, Critical]}
        required: true
        options: [Yes, No]

      - id: installable_app
        type: radio
        label: Installable Like Mobile App
        required: true
        options: [Yes, No]

      - id: devices
        type: checkbox
        label: Devices
        required: true
        options: [Desktop, Laptop, Android Phone, Android Tablet, iPhone, iPad]

  # ------------------------------------------------------------------ I
  - id: reporting_analytics
    title: "I. Reporting & Analytics"
    questions:
      - id: required_reports
        type: checkbox
        label: Required Reports
        required: true
        options: [Sales, Inventory, Profitability, Expenses, Suppliers, Customers, Employee Performance, Stock Movement]

      - id: notifications
        type: checkbox
        label: Notifications
        required: true
        options: [Low Stock, Out Of Stock, Expiring Products, Daily Sales Summary, Purchases, None]
        exclusive_options: [None]

      - id: notification_channels
        type: checkbox
        label: Notification Channels
        depends_on:
          all:
            - {question: notifications, operator: is_answered}
            - {question: notifications, operator: not_contains, value: None}
        required: true
        options: [In-App, Email, SMS, WhatsApp]

  # ------------------------------------------------------------------ J
  - id: integrations
    title: "J. Integrations"
    questions:
      - id: required_integrations
        type: checkbox
        label: Required Integrations
        required: true
        options: [M-Pesa, Accounting Software, E-Commerce Store, SMS Service, WhatsApp, Email Service, None]
        exclusive_options: [None]

      - id: accounting_software_name
        type: text
        label: Which accounting software?
        placeholder: e.g. QuickBooks, Xero, Sage
        depends_on: {question: required_integrations, operator: contains, value: Accounting Software}

      - id: mpesa_integration_type
        type: checkbox
        label: How do you receive M-Pesa payments?
        depends_on:
          operator: multiple_conditions
          logic: any
          conditions:
            - {question: payment_methods, operator: contains, value: M-Pesa}
            - {question: required_integrations, operator: contains, value: M-Pesa}
        options: [Till Number (Buy Goods), Paybill, Send Money to Phone, Not Sure]

  # ------------------------------------------------------------------ K
  - id: data_migration
    title: "K. Data Migration"
    questions:
      - id: existing_data
        type: checkbox
        label: Existing Data
        help: Data you already have and want moved into the new system.
        required: true
        options: [Products, Suppliers, Customers, Purchases, Sales, Expenses, None]
        exclusive_options: [None]

      - id: existing_data_formats
        type: checkbox
        label: "File Uploads — your existing data is in:"
        depends_on:
          all:
            - {question: existing_data, operator: is_answered}
            - {question: existing_data, operator: not_contains, value: None}
        required: true
        options: [CSV, Excel, PDF]

      - id: sample_data_files
        type: file_upload
        label: Upload sample data files (optional)
        help: A small sample is enough. CSV, Excel or PDF, up to 10 MB each.
        depends_on: {question: existing_data_formats, operator: is_answered}
        validation: {allowed_extensions: [csv, xlsx, xls, pdf], max_size_mb: 10, max_files: 5}

      - id: files_to_store
        type: checkbox
        label: Files To Store In The System
        options: [Product Images, Supplier Invoices, Expense Receipts, Customer Documents, Other]
        allow_other: true

  # ------------------------------------------------------------------ L
  - id: future_requirements
    title: "L. Future Requirements"
    questions:
      - id: future_features
        type: checkbox
        label: Features you may want later
        options:
          - Mobile App
          - E-Commerce Store
          - Future Branch Expansion
          - Loyalty Program
          - WhatsApp Notifications
          - SMS Notifications
          - Accounting Integrations
          - KRA Integrations
          - Advanced Analytics

  # ------------------------------------------------------------------ M
  - id: project_priorities
    title: "M. Project Priorities"
    questions:
      - id: v1_modules
        type: checkbox
        label: Required Version 1 Modules
        required: true
        options: [Dashboard, Products, Suppliers, Customers, Purchases, Sales/POS, Inventory, Expenses, Reports, User Management]

      - id: module_priorities
        type: matrix
        label: Priority Classification
        help: Classify each module you selected.
        depends_on: {question: v1_modules, operator: is_answered}
        rows_from: v1_modules
        columns: [Must Have, Should Have, Nice To Have]
        required: true

      - id: project_drivers
        type: ranking
        label: Rank what matters most for this project
        help: Pick options in order of importance — first pick = most important.
        options: [Low Cost, Fast Launch, Ease Of Use, Reliability Offline, Detailed Reporting]

      - id: target_launch_date
        type: date
        label: Target Launch Date
        required: true
        validation: {future_only: true}

      - id: budget_range
        type: radio
        label: Budget Range
        required: true
        options: [Under $500, "$500-$2,000", "$2,000-$5,000", Above $5,000]

      - id: backup_expectations
        type: radio
        label: Backup Expectations
        required: true
        options: [Standard Backups, Daily Backups, Mission Critical Recovery]

      - id: biggest_problem
        type: textarea
        label: Biggest Problem To Solve
        required: true
        validation: {min_length: 10, max_length: 5000}

      - id: primary_goal
        type: textarea
        label: Primary Goal Of The System
        required: true
        validation: {min_length: 10, max_length: 5000}

      - id: supporting_documents
        type: file_upload
        label: Supporting documents (optional)
        help: Price lists, sample receipts, current reports, screenshots.
        validation: {allowed_extensions: [pdf, docx, xlsx, xls, csv, png, jpg, jpeg], max_size_mb: 10, max_files: 5}
```

# Appendix B — `supabase/schema.sql` (complete)

```sql
-- =============================================================================
-- Client Requirements Discovery Portal (CRDP) — Supabase / PostgreSQL schema
-- Run once in Supabase → SQL Editor. Safe to re-run (idempotent).
-- =============================================================================

create extension if not exists pgcrypto;

-- ----------------------------------------------------------------------------- helpers
create or replace function crdp_touch_updated_at() returns trigger
language plpgsql as $$
begin
  new.updated_at := now();
  return new;
end $$;

-- ----------------------------------------------------------------------------- questionnaire_definitions
-- Immutable snapshot of every questionnaire version used by a submission.
create table if not exists questionnaire_definitions (
  id                 uuid primary key default gen_random_uuid(),
  questionnaire_key  text        not null,
  version            integer     not null check (version > 0),
  title              text        not null,
  project_type       text,
  definition         jsonb       not null,
  checksum           text        not null,
  source_file        text,
  created_at         timestamptz not null default now(),
  unique (questionnaire_key, version)
);

-- ----------------------------------------------------------------------------- submissions
create table if not exists submissions (
  id                     uuid primary key default gen_random_uuid(),
  reference_code         text        not null unique,
  idempotency_key        text        not null unique,
  project_type           text        not null,
  project_type_label     text,
  questionnaire_key      text        not null,
  questionnaire_version  integer     not null,
  definition_id          uuid        references questionnaire_definitions(id),
  client_definition_id   uuid        references questionnaire_definitions(id),
  client_info            jsonb       not null default '[]'::jsonb,
  business_name          text,
  contact_person         text,
  contact_email          text,
  contact_phone          text,
  status                 text        not null default 'New',
  session_id             text,
  submitted_at           timestamptz not null default now(),
  updated_at             timestamptz not null default now(),
  metadata               jsonb       not null default '{}'::jsonb
);
create index if not exists submissions_status_idx        on submissions (status);
create index if not exists submissions_project_type_idx  on submissions (project_type);
create index if not exists submissions_submitted_at_idx  on submissions (submitted_at desc);
create index if not exists submissions_business_name_idx on submissions (lower(business_name));

drop trigger if exists submissions_touch on submissions;
create trigger submissions_touch before update on submissions
  for each row execute function crdp_touch_updated_at();

-- ----------------------------------------------------------------------------- submission_answers
-- Flexible answer store: one row per answered question, with snapshots of the label/section
-- as shown to the client. No column per question.
create table if not exists submission_answers (
  id              bigint generated always as identity primary key,
  submission_id   uuid    not null references submissions(id) on delete cascade,
  question_id     text    not null,
  question_label  text    not null,
  question_type   text    not null,
  section_id      text,
  section_title   text,
  position        integer not null default 0,
  answer_value    jsonb,
  answer_text     text,
  details         jsonb   not null default '{}'::jsonb,
  created_at      timestamptz not null default now(),
  unique (submission_id, question_id)
);
create index if not exists submission_answers_submission_idx on submission_answers (submission_id, position);
create index if not exists submission_answers_question_idx   on submission_answers (question_id);

-- ----------------------------------------------------------------------------- uploaded_files
create table if not exists uploaded_files (
  id              uuid primary key default gen_random_uuid(),
  submission_id   uuid   not null references submissions(id) on delete cascade,
  question_id     text,
  original_name   text   not null,
  storage_path    text   not null unique,
  content_type    text,
  size_bytes      bigint,
  uploaded_at     timestamptz not null default now()
);
create index if not exists uploaded_files_submission_idx on uploaded_files (submission_id);

-- ----------------------------------------------------------------------------- generated_reports
-- report_type: pdf | csv | xlsx  (future: analysis | proposal | estimate | architecture | risk)
create table if not exists generated_reports (
  id              uuid primary key default gen_random_uuid(),
  submission_id   uuid   references submissions(id) on delete cascade,
  report_type     text   not null,
  file_name       text   not null,
  storage_path    text,
  size_bytes      bigint,
  generated_by    text,
  metadata        jsonb  not null default '{}'::jsonb,
  generated_at    timestamptz not null default now()
);
create index if not exists generated_reports_submission_idx on generated_reports (submission_id, generated_at desc);

-- ----------------------------------------------------------------------------- submission_status_history
create table if not exists submission_status_history (
  id              bigint generated always as identity primary key,
  submission_id   uuid not null references submissions(id) on delete cascade,
  from_status     text,
  to_status       text not null,
  note            text,
  changed_by      text,
  changed_at      timestamptz not null default now()
);
create index if not exists status_history_submission_idx on submission_status_history (submission_id, changed_at);

-- ----------------------------------------------------------------------------- audit_logs
create table if not exists audit_logs (
  id              bigint generated always as identity primary key,
  event_type      text not null,
  entity_type     text,
  entity_id       text,
  actor           text,
  payload         jsonb not null default '{}'::jsonb,
  created_at      timestamptz not null default now()
);
create index if not exists audit_logs_entity_idx  on audit_logs (entity_type, entity_id);
create index if not exists audit_logs_created_idx on audit_logs (created_at desc);

-- ----------------------------------------------------------------------------- RPC: atomic submission
-- Inserts submission + answers + initial status in ONE transaction. Idempotent on idempotency_key.
create or replace function crdp_create_submission(payload jsonb)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  existing submissions%rowtype;
  created  submissions%rowtype;
begin
  select * into existing from submissions where idempotency_key = payload->>'idempotency_key';
  if found then
    return to_jsonb(existing) || jsonb_build_object('duplicate', true);
  end if;

  insert into submissions (
    id, reference_code, idempotency_key, project_type, project_type_label,
    questionnaire_key, questionnaire_version, definition_id, client_definition_id,
    client_info, business_name, contact_person, contact_email, contact_phone,
    status, session_id, submitted_at, metadata
  ) values (
    coalesce((payload->>'id')::uuid, gen_random_uuid()),
    payload->>'reference_code',
    payload->>'idempotency_key',
    payload->>'project_type',
    payload->>'project_type_label',
    payload->>'questionnaire_key',
    (payload->>'questionnaire_version')::int,
    nullif(payload->>'definition_id', '')::uuid,
    nullif(payload->>'client_definition_id', '')::uuid,
    coalesce(payload->'client_info', '[]'::jsonb),
    payload->>'business_name',
    payload->>'contact_person',
    payload->>'contact_email',
    payload->>'contact_phone',
    coalesce(payload->>'status', 'New'),
    payload->>'session_id',
    coalesce((payload->>'submitted_at')::timestamptz, now()),
    coalesce(payload->'metadata', '{}'::jsonb)
  ) returning * into created;

  insert into submission_answers (
    submission_id, question_id, question_label, question_type, section_id, section_title,
    position, answer_value, answer_text, details
  )
  select created.id,
         a->>'question_id', a->>'question_label', a->>'question_type',
         a->>'section_id', a->>'section_title',
         coalesce((a->>'position')::int, 0),
         a->'answer_value', a->>'answer_text', coalesce(a->'details', '{}'::jsonb)
  from jsonb_array_elements(coalesce(payload->'answers', '[]'::jsonb)) as a;

  insert into submission_status_history (submission_id, from_status, to_status, note, changed_by)
  values (created.id, null, created.status, 'Submission received', coalesce(payload->>'actor', 'client'));

  return to_jsonb(created) || jsonb_build_object('duplicate', false);
end $$;

-- ----------------------------------------------------------------------------- RPC: status change
-- Optimistic concurrency: fails if the status changed since the admin loaded the page.
create or replace function crdp_change_status(
  p_submission_id uuid, p_expected_from text, p_to text, p_note text, p_actor text
) returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  current_status text;
  updated submissions%rowtype;
begin
  select status into current_status from submissions where id = p_submission_id for update;
  if not found then
    raise exception 'Submission % not found', p_submission_id;
  end if;
  if p_expected_from is not null and current_status <> p_expected_from then
    raise exception 'STATUS_CONFLICT: status is now %', current_status;
  end if;
  update submissions set status = p_to where id = p_submission_id returning * into updated;
  insert into submission_status_history (submission_id, from_status, to_status, note, changed_by)
  values (p_submission_id, current_status, p_to, p_note, p_actor);
  return to_jsonb(updated);
end $$;

-- ----------------------------------------------------------------------------- Row Level Security
-- RLS on, NO policies for anon/authenticated: only the service-role key (server-side, held in
-- Streamlit Secrets) can read or write. The browser never talks to Supabase directly.
alter table questionnaire_definitions  enable row level security;
alter table submissions                enable row level security;
alter table submission_answers         enable row level security;
alter table uploaded_files             enable row level security;
alter table generated_reports          enable row level security;
alter table submission_status_history  enable row level security;
alter table audit_logs                 enable row level security;

revoke all on function crdp_create_submission(jsonb) from public, anon, authenticated;
revoke all on function crdp_change_status(uuid, text, text, text, text) from public, anon, authenticated;
grant execute on function crdp_create_submission(jsonb) to service_role;
grant execute on function crdp_change_status(uuid, text, text, text, text) to service_role;

-- ----------------------------------------------------------------------------- Storage bucket
-- Private bucket for client uploads and generated reports.
insert into storage.buckets (id, name, public, file_size_limit)
values ('crdp-files', 'crdp-files', false, 52428800)
on conflict (id) do nothing;

-- ----------------------------------------------------------------------------- Reporting view
create or replace view submission_summary as
select s.id, s.reference_code, s.business_name, s.contact_person, s.contact_email,
       s.project_type, s.project_type_label, s.questionnaire_key, s.questionnaire_version,
       s.status, s.submitted_at, s.updated_at,
       (select count(*) from submission_answers a where a.submission_id = s.id) as answer_count,
       (select count(*) from uploaded_files f where f.submission_id = s.id)     as file_count
from submissions s;
-- Views run with the owner's rights unless security_invoker is set; keep it invoker-only.
alter view submission_summary set (security_invoker = true);
```

# Appendix C — Evidence index

| Evidence | Location |
|---|---|
| Screenshots (portal, conditional logic, validation, admin, workflow, audit, exports, system) | `docs/review/assets/` |
| PDF page renders | `docs/review/assets/pdf_page-1..4.png` |
| Sample exports | `docs/review/samples/` |
| Audit regression tests | `tests/test_audit_fixes.py` |
| Source instructions | `docs/requirements/` |
| Version lock | `questionnaires/versions.lock.json` |
