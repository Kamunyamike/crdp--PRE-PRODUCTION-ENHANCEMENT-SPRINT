# Questionnaire Format Reference

Questionnaires live in `questionnaires/` as YAML (preferred) or JSON. The engine renders,
validates and stores them dynamically: **adding or changing a questionnaire never requires Python
changes.**

## Adding a new questionnaire (e.g. School Platform)

1. Create `questionnaires/school_platform_v1.yaml` (copy `custom_project_v1.yaml` as a start).
2. In `questionnaires/catalog.yaml`, set `questionnaire: school_platform_v1.yaml` on the
   `school_platform` entry.
3. Run `python scripts/lock_questionnaires.py` and `pytest` (the questionnaire tests validate
   every file).
4. Commit and push — Streamlit Cloud redeploys automatically.

## Changing an existing questionnaire (versioning)

*Worked example in this repo:* `inventory_pos_v1.yaml` → `inventory_pos_v2.yaml` (v1.1). The v2
file header lists every change; `catalog.yaml` points at v2; v1 stays for older submissions and
drafts.

Versions are **immutable once released**. To change `inventory_pos_v1.yaml`:

1. Copy it to `inventory_pos_v2.yaml` and set `version: 2`.
2. Make the changes in v2.
3. Point `catalog.yaml` at `inventory_pos_v2.yaml`.
4. Run `python scripts/lock_questionnaires.py`.

Keep `v1` in the repo for reference (it is harmless). Old submissions do **not** depend on the
file: every submission stores its questionnaire snapshot in `questionnaire_definitions`, and every
answer stores the label and section the client saw.

If you edit a released file without bumping the version, `pytest` fails
(`test_versions_locked`), the admin **System** tab flags it, and the app logs a warning.

---

## File structure

```yaml
questionnaire:
  key: inventory_pos          # snake_case, stable across versions (required)
  version: 1                  # positive integer (required)
  title: Inventory & POS Management System   # (required)
  project_type: inventory_pos # informational
  description: Optional intro text shown to clients.

sections:
  - id: products_inventory    # snake_case, unique
    title: "A. Products & Inventory"
    description: Optional text under the section title.
    depends_on: {...}         # optional: hide the whole section
    questions:
      - id: product_types     # snake_case, unique across the whole questionnaire
        type: checkbox
        label: Product Types
        ...
```

## Question fields

| Field | Applies to | Meaning |
|---|---|---|
| `id` | all | snake_case, unique. Used as the stored question id — never rename in a released version |
| `type` | all | see types below |
| `label` | all | text shown to the client (snapshotted with each answer) |
| `help` | all | tooltip / helper text |
| `placeholder` | text, textarea | grey hint text |
| `required` | all | must be answered **when visible** |
| `options` | choice types | list of options |
| `allow_other` | choice types | shows "Please specify" when `other_option` is chosen |
| `other_option` | choice types | which option triggers it (default `Other`) |
| `exclusive_options` | multi-choice | options that can't be combined with others (e.g. `None`, `Everything`) |
| `default` | all | initial value (e.g. VAT `16`) |
| `depends_on` | all | condition — see below |
| `validation` | all | rules — see below |
| `rows` / `rows_from` | matrix | fixed rows, or rows taken from an earlier multi-choice answer |
| `columns` | matrix | choices for each row |
| `currency` / `currency_from` | currency | fixed code, or e.g. `client.primary_currency` |
| `unit` | number | suffix such as `%` |
| `render_as` | conditional_question | the type to render |
| `maps_to` | client info | denormalised `submissions` column (`business_name`, `contact_email`, …) |
| `tags`, `meta` | all | free-form; preserved for future analyzers/estimators |

> **Yes/No:** unquoted `Yes`, `No`, `On`, `Off` are kept as strings by the CRDP loader (standard
> YAML would turn them into booleans). Only `true`/`false` are booleans.

## Question types

| Type | Widget | Stored value |
|---|---|---|
| `text` | single line | string |
| `textarea` | multi-line | string |
| `number` | number input | number |
| `currency` | number input with currency label | number (currency kept in `details`) |
| `radio` | radio buttons | string |
| `selectbox` | dropdown | string |
| `checkbox` | **with options:** checkbox group; **without options:** single tick box | list / boolean |
| `multiselect` | multi-select dropdown | list |
| `date` | date picker | ISO date `YYYY-MM-DD` |
| `time` | time picker | `HH:MM` |
| `file_upload` | uploader (multiple files) | list of `{name, size, type, storage_path}` |
| `ranking` | pick in order of importance | ordered list |
| `matrix` | one radio row per item | `{row: column}` |
| `conditional_question` | renders as `render_as`; must have `depends_on` | as rendered type |

New types: add a `QuestionType` in `crdp/engine/registry.py` and a renderer in
`crdp/ui/widgets.py`. Nothing else changes.

## Conditions (`depends_on`)

```yaml
# single
depends_on: {question: customer_credit_sales, operator: equals, value: Yes}

# AND / OR / NOT
depends_on:
  all:
    - {question: notifications, operator: is_answered}
    - {question: notifications, operator: not_contains, value: None}
depends_on: {any: [ {...}, {...} ]}
depends_on: {not: {question: x, operator: equals, value: Y}}

# spec-named form
depends_on:
  operator: multiple_conditions
  logic: any            # or all
  conditions:
    - {question: payment_methods, operator: contains, value: M-Pesa}
    - {question: required_integrations, operator: contains, value: M-Pesa}

# client-information answers are available as client.<id>
depends_on: {question: client.business_structure, operator: equals, value: Multiple Branches}
```

| Operator | True when |
|---|---|
| `equals` | answer equals value (case-insensitive); a multi-choice equals X only if exactly `[X]` |
| `not_equals` | answered and not equal |
| `contains` | list contains value, or text contains substring |
| `not_contains` | not `contains` |
| `greater_than`, `less_than`, `greater_or_equal`, `less_or_equal` | numeric comparison (non-numbers → false) |
| `in` | answer is one of a list (`value: [Important, Critical]`) |
| `not_in` | answered and not in list |
| `is_answered`, `is_not_answered` | presence check (no `value`) |
| `multiple_conditions` | combine `conditions` with `logic: all/any` |

Rules enforced by the loader:
* a condition can only reference questions defined **earlier** (no cycles, no forward refs);
* unknown operators and missing `value` are rejected.

Hidden questions are not shown, not validated, and their answers are dropped on submit.

## Validation rules

| Rule | Types | Example |
|---|---|---|
| `min_length`, `max_length` | text, textarea | `{min_length: 10}` |
| `format` | text | `email`, `phone`, `url` |
| `pattern` (+ `pattern_message`) | text | `{pattern: "^P\\d{9}[A-Z]$", pattern_message: "Enter a valid KRA PIN"}` |
| `min`, `max`, `integer` | number, currency | `{min: 0, max: 100}` |
| `min_selections`, `max_selections` | multi-choice | `{min_selections: 2}` |
| `rank_all` | ranking | require every option ranked |
| `future_only`, `past_only` | date | `{future_only: true}` |
| `allowed_extensions`, `max_size_mb`, `max_files` | file_upload | `{allowed_extensions: [pdf, csv], max_size_mb: 10}` |
